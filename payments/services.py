"""
Payment business logic. Views stay thin; everything that changes
money state lives here, inside database transactions, and is
idempotent so a double click, a refresh or a repeated webhook can
never process the same payment twice.
"""

import base64
import io
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Payment, PaymentAttempt, PaymentEvent

logger = logging.getLogger(__name__)

DEMO_PROVIDER = 'demo'
FINAL_STATUSES = {'paid', 'failed', 'expired', 'cancelled', 'refunded'}
OPEN_STATUSES = {'pending', 'processing'}


def is_demo_mode():
    return getattr(settings, 'PAYMENTS_MODE', 'demo').lower() == 'demo'


def generate_provider_order_ref(order):
    """Unique, customer-facing payment reference, e.g. THG-20261208-000123."""
    return f"THG-{timezone.localdate().strftime('%Y%m%d')}-{order.id:06d}"


def _log_event(payment, old_status, new_status, actor='', note=''):
    PaymentEvent.objects.create(
        payment=payment,
        old_status=old_status or '',
        new_status=new_status,
        actor=actor or '',
        note=note or '',
    )


def _next_attempt_no(payment):
    last = payment.attempts.order_by('-attempt_no').first()
    return (last.attempt_no + 1) if last else 1


def create_payment_for_order(order, user=None):
    """Create (or reuse) the open Payment for an order.

    Idempotent: if the order already has an open, unexpired payment,
    that payment is returned instead of creating a duplicate.
    """
    existing = (
        Payment.objects.filter(order=order, status__in=OPEN_STATUSES)
        .order_by('-created_at')
        .first()
    )
    if existing and not existing.is_expired:
        return existing
    if existing and existing.is_expired:
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=existing.pk)
            if locked.status in OPEN_STATUSES:
                old = locked.status
                locked.status = 'expired'
                locked.save(update_fields=['status', 'updated_at'])
                _log_event(locked, old, 'expired', actor='system',
                           note='Expired before a new attempt was created.')

    expiry_minutes = getattr(settings, 'PAYMENTS_QR_EXPIRY_MINUTES', 30)
    with transaction.atomic():
        payment = Payment.objects.create(
            order=order,
            user=user if getattr(user, 'is_authenticated', False) else None,
            amount=Decimal(str(order.total)),
            currency='INR',
            method='demo' if is_demo_mode() else 'upi_qr',
            provider='demo' if is_demo_mode() else 'upi',
            provider_order_ref=generate_provider_order_ref(order),
            status='pending',
            expires_at=timezone.now() + timedelta(minutes=expiry_minutes),
        )
        PaymentAttempt.objects.create(
            payment=payment, attempt_no=1, status='pending',
            note='Payment session created at checkout.',
        )
        _log_event(payment, '', 'pending', actor='system',
                   note='Payment session created.')
    return payment


def get_payment_qr_data_uri(payment):
    """QR image for the payment page.

    Demo mode encodes a harmless text payload — never a real personal
    UPI ID. A real provider integration would replace this with the
    provider-generated QR.
    """
    try:
        import qrcode
    except ImportError:
        logger.warning('qrcode library missing; payment QR unavailable')
        return None
    payload = (
        f"DEMO|THE-HANGOVER|order:{payment.order_id}"
        f"|payment:{payment.provider_order_ref}"
        f"|amount:{payment.amount:.2f}|NO-REAL-PAYMENT"
    )
    qr_img = qrcode.make(payload)
    buf = io.BytesIO()
    qr_img.save(buf, format='PNG')
    qr_b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{qr_b64}"


def mark_payment_paid(payment, verified_reference, actor=''):
    """Mark a payment paid after verification. Idempotent and atomic.

    Only call this with a reference verified against the provider or
    the bank statement. Returns True when this call performed the
    transition, False when the payment was already in a final state.
    """
    if not verified_reference:
        raise ValueError('A verified payment reference is required.')
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status in FINAL_STATUSES:
            return False
        old = locked.status
        locked.status = 'paid'
        locked.verified_reference = verified_reference
        locked.paid_at = timezone.now()
        locked.save(update_fields=[
            'status', 'verified_reference', 'paid_at', 'updated_at',
        ])
        PaymentAttempt.objects.create(
            payment=locked, attempt_no=_next_attempt_no(locked),
            status='paid', note=f'Verified: {verified_reference}',
        )
        _log_event(locked, old, 'paid', actor=actor,
                   note=f'Verified reference {verified_reference}.')
        order = locked.order
        if order.status in ('awaiting_payment', 'pending'):
            order.status = 'confirmed'
            order.save(update_fields=['status', 'updated_at'])
    return True


def mark_payment_failed(payment, reason, actor=''):
    """Mark a payment failed. Idempotent and atomic."""
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status in FINAL_STATUSES:
            return False
        old = locked.status
        locked.status = 'failed'
        locked.failure_reason = (reason or '')[:255]
        locked.save(update_fields=['status', 'failure_reason', 'updated_at'])
        PaymentAttempt.objects.create(
            payment=locked, attempt_no=_next_attempt_no(locked),
            status='failed', note=(reason or '')[:255],
        )
        _log_event(locked, old, 'failed', actor=actor,
                   note=(reason or '')[:255])
    return True


def request_manual_verification(payment, customer_reference, actor=''):
    """Customer says they paid and submits a UPI transaction reference.

    This does NOT mark the payment paid. It moves it to 'processing'
    so an admin can verify the reference against the bank statement.
    """
    if not customer_reference or not customer_reference.strip():
        raise ValueError('A transaction reference is required.')
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status in FINAL_STATUSES:
            return False
        old = locked.status
        locked.status = 'processing'
        locked.customer_reference = customer_reference.strip()[:100]
        locked.verification_requested_at = timezone.now()
        locked.save(update_fields=[
            'status', 'customer_reference', 'verification_requested_at',
            'updated_at',
        ])
        PaymentAttempt.objects.create(
            payment=locked, attempt_no=_next_attempt_no(locked),
            status='processing',
            note=f'Customer submitted reference {locked.customer_reference}.',
        )
        _log_event(locked, old, 'processing', actor=actor or 'customer',
                   note='Manual verification requested.')
    return True


def simulate_payment(payment, outcome, actor='demo'):
    """Demo-mode simulation of a payment outcome.

    Refuses to run outside demo mode, so simulated payments can never
    be enabled in production. Outcome is 'success' or 'failed'.
    """
    if not is_demo_mode():
        raise RuntimeError('Simulated payments are disabled outside demo mode.')
    if outcome == 'success':
        return mark_payment_paid(
            payment,
            verified_reference=f'DEMO-{payment.uuid}',
            actor=actor,
        )
    if outcome == 'failed':
        return mark_payment_failed(
            payment, reason='Simulated payment failure (demo mode).',
            actor=actor,
        )
    raise ValueError("Outcome must be 'success' or 'failed'.")


def refresh_payment_status(payment):
    """Re-check a payment's status and expire it if its time ran out.

    Demo mode has no live provider to poll, so this reconciles the
    stored state (mainly expiry). A real provider integration would
    query the provider API here and apply the verified result through
    mark_payment_paid / mark_payment_failed.
    """
    if payment.status in FINAL_STATUSES:
        return payment.status
    if payment.is_expired:
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if locked.status in OPEN_STATUSES:
                old = locked.status
                locked.status = 'expired'
                locked.save(update_fields=['status', 'updated_at'])
                _log_event(locked, old, 'expired', actor='system',
                           note='Payment session expired.')
                return 'expired'
    return payment.status


def expire_stale_payments():
    """Expire every open payment whose expiry time has passed."""
    now = timezone.now()
    stale = Payment.objects.filter(
        status__in=OPEN_STATUSES, expires_at__lt=now,
    )
    count = 0
    for payment in stale:
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if locked.status in OPEN_STATUSES:
                old = locked.status
                locked.status = 'expired'
                locked.save(update_fields=['status', 'updated_at'])
                _log_event(locked, old, 'expired', actor='system',
                           note='Expired by reconciliation.')
                count += 1
    return count


def can_access_order(request, order):
    """True when the request may view this order.

    A logged-in user may view their own orders (or any order if
    staff). A guest may view an order only from the same anonymous
    session that created it. A logged-in user never inherits guest
    session access, so logging in as someone else cannot expose
    another customer's order.
    """
    if request.user.is_authenticated:
        return request.user.is_staff or order.user_id == request.user.id
    my_order_ids = request.session.get('my_order_ids', []) or []
    return order.id in my_order_ids


def can_access_payment(request, payment):
    return can_access_order(request, payment.order)
