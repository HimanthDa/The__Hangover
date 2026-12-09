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
from django.db.models import F
from django.utils import timezone

from .models import (
    PAYMENT_FINAL_STATUSES,
    PAYMENT_VERIFIED_STATUSES,
    Payment,
    PaymentAttempt,
    PaymentEvent,
    Refund,
)

logger = logging.getLogger(__name__)

DEMO_PROVIDER = 'demo'
FINAL_STATUSES = set(PAYMENT_FINAL_STATUSES)
OPEN_STATUSES = {'pending', 'submitted'}


def is_demo_mode():
    return getattr(settings, 'PAYMENTS_MODE', 'demo').lower() == 'demo'


def order_has_restricted_products(order):
    """True when any line item is a restricted product (wine)."""
    return order.items.filter(product__is_restricted=True).exists()


def real_upi_available_for_order(order):
    """True when this order can be paid for real by UPI.

    Only when real UPI is explicitly enabled (REAL_UPI_ENABLED), the
    order has no restricted products — wines stay demo-only until
    the store is licensed to sell them — and the real UPI QR image
    is installed in the static files. The explicit flag matters:
    real money must never start being collected just because a file
    happens to exist, and it gives the owner a kill switch.
    """
    if not getattr(settings, 'REAL_UPI_ENABLED', False):
        return False
    if order_has_restricted_products(order):
        return False
    from django.contrib.staticfiles import finders
    path = getattr(
        settings, 'REAL_UPI_QR_STATIC_PATH', 'payments/upi-qr.png')
    return finders.find(path) is not None


def generate_provider_order_ref(order):
    """Unique, customer-facing payment reference, e.g. THG-20261208-000123.

    One order can have several payment sessions (a failed attempt
    followed by a retry), so the reference must be unique per payment,
    not per order. Retries get a -2, -3 suffix on the same base.
    """
    base = f"THG-{timezone.localdate().strftime('%Y%m%d')}-{order.id:06d}"
    ref = base
    n = 2
    while Payment.objects.filter(provider_order_ref=ref).exists():
        ref = f"{base}-{n}"
        n += 1
    return ref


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

    Phase 1 note: this deliberately does NOT refuse restricted
    (demo-only) orders. New restricted orders cannot exist — checkout
    rejects any cart holding a restricted product before an order is
    created — but already-created wine orders (placed before Phase 1)
    must keep their demo payment sessions working, including a fresh
    session when an old one expired. Refusing here would break those
    legacy orders and their demo payment pages.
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
        # A real-UPI order records a real UPI payment method, never
        # 'demo', so it can never be completed by simulation.
        if real_upi_available_for_order(order):
            method, provider = 'upi_qr', 'upi'
        elif is_demo_mode():
            method, provider = 'demo', 'demo'
        else:
            method, provider = 'upi_qr', 'upi'
        payment = Payment.objects.create(
            order=order,
            user=user if getattr(user, 'is_authenticated', False) else None,
            amount=Decimal(str(order.total)),
            currency='INR',
            method=method,
            provider=provider,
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


def _decrement_stock(order):
    """Take the ordered quantities out of the counted stock.

    Runs only on the single transition to paid, so a successful
    order updates inventory exactly once. Products with an unknown
    stock (stock_quantity blank) are untouched. The update is
    guarded so stock can never go below zero: if another order took
    the last units first, the shortfall is recorded in the audit
    trail instead of driving the count negative.
    Returns a list of shortfall notes, empty when all went through.
    """
    from products.models import Product

    shortfalls = []
    for item in order.items.select_related('product').all():
        product = item.product
        if product is None or product.stock_quantity is None:
            continue
        updated = Product.objects.filter(
            pk=product.pk,
            stock_quantity__gte=item.quantity,
        ).update(stock_quantity=F('stock_quantity') - item.quantity)
        if updated == 0:
            shortfalls.append(
                f'{product.name}: wanted {item.quantity}, only '
                f'{product.stock_quantity} in stock at confirmation.')
    return shortfalls


def mark_payment_paid(payment, verified_reference, actor='',
                      verified_amount=None):
    """Mark a payment paid after verification. Idempotent and atomic.

    Only call this with a reference verified against the provider or
    the bank statement. The verified amount is recorded (it must
    equal the payment amount) and so is who verified it. Any other
    open payment session for the same order is cancelled, so a late
    verification can never leave the customer able to pay twice for
    one order. Returns True when this call performed the transition,
    False when the payment was already in a final state.
    """
    if not verified_reference:
        raise ValueError('A verified payment reference is required.')
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status in PAYMENT_VERIFIED_STATUSES:
            # Already verified (paid, partly or fully refunded): never
            # verify the same money twice — that would re-confirm the
            # order and decrement stock a second time.
            return False
        if locked.status in FINAL_STATUSES:
            return False
        amount = (
            Decimal(str(verified_amount))
            if verified_amount is not None
            else Decimal(str(locked.amount))
        )
        if amount != Decimal(str(locked.amount)):
            raise ValueError(
                f'Verified amount {amount} does not match '
                f'payment amount {locked.amount}.'
            )
        old = locked.status
        locked.status = 'paid'
        locked.verified_reference = verified_reference
        locked.verified_amount = amount
        locked.verified_by = (actor or '')[:150]
        locked.paid_at = timezone.now()
        locked.save(update_fields=[
            'status', 'verified_reference', 'verified_amount',
            'verified_by', 'paid_at', 'updated_at',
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
        shortfalls = _decrement_stock(order)
        if shortfalls:
            _log_event(locked, 'paid', 'paid', actor=actor,
                       note='Stock shortfall at confirmation: '
                            + '; '.join(shortfalls))
        # Cancel any other open session for this order: the order is
        # now confirmed, so no other session may collect money for it.
        others = Payment.objects.filter(
            order=order, status__in=OPEN_STATUSES,
        ).exclude(pk=locked.pk)
        for other in others:
            other_old = other.status
            other.status = 'cancelled'
            other.save(update_fields=['status', 'updated_at'])
            _log_event(other, other_old, 'cancelled', actor=actor,
                       note='Cancelled: order confirmed through another '
                            'payment session.')
    return True


def mark_payment_failed(payment, reason, actor=''):
    """Mark a payment failed. Idempotent and atomic.

    A verified payment (paid, partly or fully refunded) can never be
    failed: the money was received, so the refund path is the only
    way back.
    """
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status in PAYMENT_VERIFIED_STATUSES:
            return False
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

    This does NOT mark the payment paid. It moves it to 'submitted'
    so an admin can verify the reference against the bank statement.
    Rejected up front: a reference that is not 12 digits, a reference
    already submitted for this payment (repeated submission while
    verification is pending), a reference already submitted on another
    payment (one transaction cannot pay for two orders), and a
    submission for an order that already has a verified payment (a
    second payment for the same order must be reconciled by hand, not
    collected again). Rejections are logged in the audit trail so
    duplicate attempts stay visible for reconciliation.
    """
    if not customer_reference or not customer_reference.strip():
        raise ValueError('A transaction reference is required.')
    reference = ''.join(customer_reference.split())[:100]
    try:
        if not reference.isdigit() or len(reference) != 12:
            raise ValueError(
                'Enter the 12-digit UTR from your UPI app. It is the '
                'number shown next to the payment in your transaction '
                'history.'
            )
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if locked.status in FINAL_STATUSES:
                return False
            if locked.status == 'submitted':
                raise ValueError(
                    'A transaction reference has already been submitted '
                    'for this payment and is being verified. Please wait '
                    'for the result instead of submitting again.'
                )
            verified = (
                Payment.objects.filter(
                    order_id=locked.order_id,
                    status__in=PAYMENT_VERIFIED_STATUSES,
                )
                .exclude(pk=locked.pk)
                .values_list('provider_order_ref', flat=True)
                .first()
            )
            if verified:
                logger.warning(
                    'Second UTR submission for order %s (already paid '
                    'through %s)', locked.order_id, verified,
                )
                raise ValueError(
                    'This order already has a verified payment. Do not '
                    'submit another reference or pay again — if you paid '
                    'a second time by mistake, write to '
                    'support@thehangover.in with your order number and '
                    'both transaction references so the extra payment '
                    'can be reconciled and refunded.'
                )
            duplicate = (
                Payment.objects.filter(customer_reference=reference)
                .exclude(pk=locked.pk)
                .values_list('provider_order_ref', flat=True)
                .first()
            )
            if duplicate:
                logger.warning(
                    'Duplicate UTR %s submitted on %s (also on %s)',
                    reference, locked.provider_order_ref, duplicate,
                )
                raise ValueError(
                    'Duplicate reference: this transaction reference was '
                    'already submitted for another order. Check the '
                    'reference in your UPI app — if the money was '
                    'debited, contact support with your order number '
                    'instead of submitting again.'
                )
            old = locked.status
            locked.status = 'submitted'
            locked.customer_reference = reference
            locked.verification_requested_at = timezone.now()
            locked.save(update_fields=[
                'status', 'customer_reference', 'verification_requested_at',
                'updated_at',
            ])
            PaymentAttempt.objects.create(
                payment=locked, attempt_no=_next_attempt_no(locked),
                status='submitted',
                note=f'Customer submitted reference {reference}.'[:255],
            )
            _log_event(locked, old, 'submitted', actor=actor or 'customer',
                       note='Manual verification requested.')
    except ValueError as exc:
        # The atomic block rolled back, so the rejection is logged
        # here in its own transaction — otherwise the audit trail
        # would lose the attempt entirely.
        PaymentEvent.objects.create(
            payment=payment,
            old_status=payment.status or '',
            new_status=payment.status or '',
            actor=actor or 'customer',
            note=str(exc)[:255],
        )
        raise
    return True


def correct_customer_reference(payment, new_reference, actor=''):
    """Customer fixes a mistyped UTR while verification is pending.

    Only a payment in 'submitted' can be corrected: nothing has been
    verified yet, so no money state changes and the customer does not
    pay again. The original reference is kept in the audit trail (a
    PaymentEvent note and a PaymentAttempt row) — it is never silently
    overwritten. The replacement goes through the same 12-digit and
    duplicate checks as a first submission. Rejections are logged in
    the audit trail, like first-submission rejections.
    """
    if not new_reference or not new_reference.strip():
        raise ValueError('A transaction reference is required.')
    reference = ''.join(new_reference.split())[:100]
    try:
        if not reference.isdigit() or len(reference) != 12:
            raise ValueError(
                'Enter the 12-digit UTR from your UPI app. It is the '
                'number shown next to the payment in your transaction '
                'history.'
            )
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if locked.status != 'submitted':
                raise ValueError(
                    'The transaction reference can only be corrected '
                    'while the payment is waiting for verification. '
                    'This payment is no longer waiting — check its '
                    'status, or write to support@thehangover.in with '
                    'your order number.'
                )
            if locked.customer_reference == reference:
                raise ValueError(
                    'That is already the submitted reference for this '
                    'payment.'
                )
            duplicate = (
                Payment.objects.filter(customer_reference=reference)
                .exclude(pk=locked.pk)
                .values_list('provider_order_ref', flat=True)
                .first()
            )
            if duplicate:
                logger.warning(
                    'Duplicate UTR %s submitted as a correction on %s '
                    '(also on %s)',
                    reference, locked.provider_order_ref, duplicate,
                )
                raise ValueError(
                    'Duplicate reference: this transaction reference was '
                    'already submitted for another order. Check the '
                    'reference in your UPI app — if the money was '
                    'debited, contact support with your order number '
                    'instead of submitting again.'
                )
            old = locked.customer_reference
            locked.customer_reference = reference
            locked.save(update_fields=['customer_reference', 'updated_at'])
            PaymentAttempt.objects.create(
                payment=locked, attempt_no=_next_attempt_no(locked),
                status='submitted',
                note=f'Customer corrected reference {old} to '
                     f'{reference}.'[:255],
            )
            _log_event(locked, 'submitted', 'submitted',
                       actor=actor or 'customer',
                       note=f'UTR corrected: {old} -> {reference}.')
    except ValueError as exc:
        # Same as request_manual_verification: the atomic block rolled
        # back, so the rejection is logged in its own transaction.
        PaymentEvent.objects.create(
            payment=payment,
            old_status=payment.status or '',
            new_status=payment.status or '',
            actor=actor or 'customer',
            note=str(exc)[:255],
        )
        raise
    return True


def apply_provider_success(payment, provider_payment_ref, amount, currency,
                           actor=''):
    """Apply a provider's success notification. For the future webhook.

    The amount and currency are checked against the Payment record
    before anything is marked paid, so a wrong-amount or wrong-
    currency notification can never confirm an order. Idempotent:
    a duplicate success notification for an already-paid payment
    returns False and changes nothing.
    """
    amount = Decimal(str(amount))
    if amount != Decimal(str(payment.amount)):
        raise ValueError(
            f'Provider amount {amount} does not match '
            f'payment amount {payment.amount}.'
        )
    if (currency or '').upper() != (payment.currency or '').upper():
        raise ValueError(
            f'Provider currency {currency} does not match '
            f'payment currency {payment.currency}.'
        )
    if provider_payment_ref:
        Payment.objects.filter(pk=payment.pk).update(
            provider_payment_ref=provider_payment_ref[:200],
        )
    return mark_payment_paid(
        payment, verified_reference=provider_payment_ref or '',
        actor=actor, verified_amount=amount,
    )


def simulate_payment(payment, outcome, actor='demo'):
    """Demo-mode simulation of a payment outcome.

    Refuses to run outside demo mode, so simulated payments can never
    be enabled in production. Outcome is 'success' or 'failed'.
    """
    if not is_demo_mode():
        raise RuntimeError('Simulated payments are disabled outside demo mode.')
    if real_upi_available_for_order(payment.order):
        raise RuntimeError(
            'Simulated payments are disabled for orders payable by real UPI.')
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


# ----------------------------------------------------------------------
# Refunds
# ----------------------------------------------------------------------

REFUND_COMMITTED_STATUSES = {'approved', 'processing', 'completed'}
# A refund request is still undecided while it awaits an admin decision.
# Once it is approved (money committed) or rejected, the customer may
# open a new request for the remainder — the refundable balance cap
# still applies, so the total can never exceed what was paid.
REFUND_UNDECIDED_STATUSES = {'requested', 'under_review'}


def _committed_refund_total(payment):
    """Money already promised back for this payment (approved or later)."""
    from django.db.models import Sum
    total = payment.refunds.filter(
        status__in=REFUND_COMMITTED_STATUSES,
    ).aggregate(total=Sum('approved_amount'))['total']
    return total or Decimal('0')


def refundable_balance(payment):
    """How much of this payment can still be refunded.

    Zero unless the payment is paid (or partly refunded already).
    The cumulative total of all refunds can never exceed what was paid.
    """
    if payment.status not in ('paid', 'partially_refunded'):
        return Decimal('0')
    balance = Decimal(str(payment.amount)) - _committed_refund_total(payment)
    return max(balance, Decimal('0'))


def _sync_payment_refund_state(payment):
    """Recompute refunded_amount and payment status from the refunds.

    Called after any refund approval, completion, failure or rejection
    that changes the committed total. Keeps the payment status honest:
    'refunded' only when everything paid is promised back.
    """
    total = _committed_refund_total(payment)
    payment.refunded_amount = total
    if total >= Decimal(str(payment.amount)):
        payment.status = 'refunded'
    elif total > 0:
        payment.status = 'partially_refunded'
    elif payment.status in ('partially_refunded', 'refunded'):
        payment.status = 'paid'
    payment.save(update_fields=['refunded_amount', 'status', 'updated_at'])


def request_refund(payment, user, amount, reason, actor=''):
    """Customer requests a refund for a verified payment.

    A request never moves money by itself: it creates a Refund in
    'requested' for an admin to review. Validates eligibility —
    the payment must be paid, the amount must be positive and within
    the refundable balance, and there must be no other open refund
    request for the same payment.
    """
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValueError('Refund amount must be more than zero.')
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status not in ('paid', 'partially_refunded'):
            raise ValueError(
                'Refunds can only be requested for a verified payment.'
            )
        if amount > refundable_balance(locked):
            raise ValueError(
                f'Only ₹{refundable_balance(locked)} can still be refunded '
                f'for this payment.'
            )
        if locked.refunds.filter(status__in=REFUND_UNDECIDED_STATUSES).exists():
            raise ValueError(
                'A refund request for this payment is already open.'
            )
        refund = Refund.objects.create(
            payment=locked,
            order=locked.order,
            user=user if getattr(user, 'is_authenticated', False) else None,
            requested_amount=amount,
            reason=(reason or '').strip(),
            status='requested',
        )
        _log_event(
            locked, locked.status, locked.status, actor=actor or 'customer',
            note=f'Refund requested: ₹{amount}.',
        )
    return refund


def mark_refund_under_review(refund, actor=''):
    """Admin starts reviewing a refund request.

    Moves a 'requested' refund to 'under_review'. Nothing about the
    money changes: the request is still undecided, so the customer
    cannot open a second request for the same payment yet. Returns
    False when the refund is not awaiting review.
    """
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status != 'requested':
            return False
        locked_refund.status = 'under_review'
        locked_refund.save(update_fields=['status', 'updated_at'])
        _log_event(
            locked_refund.payment, locked_refund.payment.status,
            locked_refund.payment.status, actor=actor,
            note=f'Refund {locked_refund.refund_id} under review.',
        )
    return True


def mark_refund_processing(refund, actor=''):
    """Admin records that an approved refund is being sent.

    Moves an 'approved' refund to 'processing': the money transfer
    has been started but is not confirmed yet. The amount stays
    committed to the payment's refunded total. Returns False when
    the refund is not approved. Completion (or failure) is still
    recorded through complete_refund / fail_refund.
    """
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status != 'approved':
            return False
        locked_refund.status = 'processing'
        locked_refund.save(update_fields=['status', 'updated_at'])
        _log_event(
            locked_refund.payment, locked_refund.payment.status,
            locked_refund.payment.status, actor=actor,
            note=f'Refund {locked_refund.refund_id} processing: '
                 f'₹{locked_refund.approved_amount} being sent.',
        )
    return True


def approve_refund(refund, amount=None, actor=''):
    """Admin approves a refund request (money is promised back).

    The approved amount defaults to the requested amount and may be
    reduced, but never raised above the refundable balance. The
    payment's refunded total and status are updated; the money itself
    moves only when the refund is completed.
    """
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status not in ('requested', 'under_review'):
            return False
        payment = Payment.objects.select_for_update().get(
            pk=locked_refund.payment_id,
        )
        approved = (
            Decimal(str(amount)) if amount is not None
            else Decimal(str(locked_refund.requested_amount))
        )
        if approved <= 0:
            raise ValueError('Approved amount must be more than zero.')
        if approved > refundable_balance(payment):
            raise ValueError(
                f'Only ₹{refundable_balance(payment)} can still be refunded '
                f'for this payment.'
            )
        locked_refund.approved_amount = approved
        locked_refund.status = 'approved'
        locked_refund.approved_at = timezone.now()
        locked_refund.save(update_fields=[
            'approved_amount', 'status', 'approved_at', 'updated_at',
        ])
        old_status = payment.status
        _sync_payment_refund_state(payment)
        _log_event(
            payment, old_status, payment.status, actor=actor,
            note=f'Refund approved: ₹{approved}.',
        )
    return True


def complete_refund(refund, provider_refund_ref='', actor=''):
    """Admin records that the refund money was actually returned."""
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status not in ('approved', 'processing'):
            return False
        payment = Payment.objects.select_for_update().get(
            pk=locked_refund.payment_id,
        )
        locked_refund.status = 'completed'
        locked_refund.completed_at = timezone.now()
        if provider_refund_ref:
            locked_refund.provider_refund_ref = provider_refund_ref[:200]
        locked_refund.save(update_fields=[
            'status', 'completed_at', 'provider_refund_ref', 'updated_at',
        ])
        old_status = payment.status
        _sync_payment_refund_state(payment)
        _log_event(
            payment, old_status, payment.status, actor=actor,
            note=f'Refund completed: ₹{locked_refund.approved_amount}.',
        )
    return True


def reject_refund(refund, actor='', note=''):
    """Admin rejects a refund request. The payment is untouched."""
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status not in ('requested', 'under_review'):
            return False
        locked_refund.status = 'rejected'
        if note:
            locked_refund.admin_notes = note[:1000]
        locked_refund.save(update_fields=[
            'status', 'admin_notes', 'updated_at',
        ])
        _log_event(
            locked_refund.payment, locked_refund.payment.status,
            locked_refund.payment.status, actor=actor,
            note=f'Refund rejected: ₹{locked_refund.requested_amount}.',
        )
    return True


def fail_refund(refund, actor=''):
    """An approved refund failed to go through (provider/bank error).

    The promised money is released back to the refundable balance.
    """
    with transaction.atomic():
        locked_refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if locked_refund.status not in ('approved', 'processing'):
            return False
        payment = Payment.objects.select_for_update().get(
            pk=locked_refund.payment_id,
        )
        locked_refund.status = 'failed'
        locked_refund.save(update_fields=['status', 'updated_at'])
        old_status = payment.status
        _sync_payment_refund_state(payment)
        _log_event(
            payment, old_status, payment.status, actor=actor,
            note=f'Refund failed: ₹{locked_refund.approved_amount}.',
        )
    return True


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
