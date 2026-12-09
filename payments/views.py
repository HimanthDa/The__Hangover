"""
Payment views. Thin by design: every state change goes through
payments.services, which enforces transactions, idempotency and
audit logging.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.views.decorators.http import require_POST

from .forms import ManualVerificationForm, RefundRequestForm
from .models import PAYMENT_STATUSES, Payment, Refund
from .ratelimit import rate_limit
from .services import (
    can_access_payment,
    correct_customer_reference,
    get_payment_qr_data_uri,
    is_demo_mode,
    real_upi_available_for_order,
    refundable_balance,
    refresh_payment_status,
    request_manual_verification,
    request_refund,
    simulate_payment,
)
from .webhooks import handle_provider_webhook


def _get_payment_for_request(request, payment_uuid):
    payment = get_object_or_404(
        Payment.objects.select_related('order'), uuid=payment_uuid,
    )
    if not can_access_payment(request, payment):
        messages.warning(request, 'You can only view your own payments.')
        return None
    return payment


def pay(request, payment_uuid):
    """Payment page: order summary, QR, status, and actions."""
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    refresh_payment_status(payment)
    payment.refresh_from_db()
    # A real-UPI order shows the owner's real QR and no demo content:
    # the demo banner, demo QR and simulate buttons must never appear
    # next to a real payment.
    real_upi = real_upi_available_for_order(payment.order)
    qr_path = getattr(
        settings, 'REAL_UPI_QR_STATIC_PATH', 'payments/upi-qr.png')
    return render(request, 'payments/pay.html', {
        'payment': payment,
        'order': payment.order,
        'qr_data_uri': (
            get_payment_qr_data_uri(payment)
            if is_demo_mode() and not real_upi else None
        ),
        'demo_mode': is_demo_mode() and not real_upi,
        'real_upi': real_upi,
        'real_qr_url': static(qr_path) if real_upi else None,
        'verify_form': ManualVerificationForm(),
        'correct_form': ManualVerificationForm(),
        # Honest verification expectation (see settings
        # PAYMENT_VERIFICATION_NOTE): manual checking by a person,
        # no promised time, how to check status and reach support.
        'verification_note': getattr(
            settings, 'PAYMENT_VERIFICATION_NOTE', ''),
        'attempts': payment.attempts.order_by('-created_at')[:5],
        'checkout_step': 'confirmation' if payment.status == 'paid' else 'payment',
        'refunds': payment.refunds.order_by('-requested_at'),
        'refundable': refundable_balance(payment),
    })


@require_POST
@rate_limit('payment_status', limit=10, window_seconds=60)
def check_status(request, payment_uuid):
    """Re-check the payment's actual status. Never marks paid by itself."""
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    status = refresh_payment_status(payment)
    if status == 'paid':
        messages.success(request, 'Payment verified. Your order is confirmed.')
    elif status == 'expired':
        messages.warning(
            request,
            'This payment session has expired. Start a new payment attempt '
            'from your order to try again.',
        )
    elif status == 'failed':
        messages.error(request, 'This payment failed. You can retry from your order.')
    elif status == 'submitted':
        messages.info(
            request,
            'Your transaction reference has been received and is waiting '
            'for verification. We will confirm it once the reference has '
            'been checked.',
        )
    else:
        messages.info(request, 'Payment still pending. No payment received yet.')
    return redirect('payments:pay', payment_uuid=payment.uuid)


@require_POST
@rate_limit(
    'utr_submit', limit=10, window_seconds=60,
    message='Too many reference submissions. Please wait a minute and try again.',
)
def submit_reference(request, payment_uuid):
    """Customer submits a UPI transaction reference for manual verification."""
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    form = ManualVerificationForm(request.POST)
    if not form.is_valid():
        errors = form.errors.get('customer_reference')
        messages.error(
            request,
            errors[0] if errors else
            'Enter your UPI transaction reference (UTR).',
        )
        return redirect('payments:pay', payment_uuid=payment.uuid)
    try:
        changed = request_manual_verification(
            payment, form.cleaned_data['customer_reference'],
            actor=request.user.username if request.user.is_authenticated else 'guest',
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('payments:pay', payment_uuid=payment.uuid)
    if changed:
        messages.success(
            request,
            'Reference received. Your payment is now being verified — '
            'we will confirm your order once the transaction is checked.',
        )
    else:
        messages.info(request, 'This payment is already in a final state.')
    return redirect('payments:pay', payment_uuid=payment.uuid)


@require_POST
@rate_limit(
    'utr_submit', limit=10, window_seconds=60,
    message='Too many reference submissions. Please wait a minute and try again.',
)
def correct_reference(request, payment_uuid):
    """Customer corrects a mistyped UTR while verification is pending.

    Only a payment in 'submitted' can be corrected (see
    services.correct_customer_reference): nothing has been verified
    yet, so no money state changes and the customer does not pay
    again. The original reference stays in the audit trail.
    """
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    form = ManualVerificationForm(request.POST)
    if not form.is_valid():
        errors = form.errors.get('customer_reference')
        messages.error(
            request,
            errors[0] if errors else
            'Enter your UPI transaction reference (UTR).',
        )
        return redirect('payments:pay', payment_uuid=payment.uuid)
    try:
        changed = correct_customer_reference(
            payment, form.cleaned_data['customer_reference'],
            actor=request.user.username if request.user.is_authenticated else 'guest',
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('payments:pay', payment_uuid=payment.uuid)
    if changed:
        messages.success(
            request,
            'Reference corrected. Your payment is still being verified — '
            'we will confirm your order once the corrected reference '
            'has been checked.',
        )
    else:
        messages.info(request, 'This payment is already in a final state.')
    return redirect('payments:pay', payment_uuid=payment.uuid)


@require_POST
def simulate(request, payment_uuid):
    """Demo-mode simulation of a payment outcome. Disabled in production."""
    if not is_demo_mode():
        raise Http404('Simulated payments are disabled.')
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    outcome = request.POST.get('outcome', '')
    try:
        changed = simulate_payment(payment, outcome, actor='demo')
    except (ValueError, RuntimeError) as exc:
        messages.error(request, str(exc))
        return redirect('payments:pay', payment_uuid=payment.uuid)
    if changed:
        if outcome == 'success':
            messages.success(
                request,
                'Demo payment simulated as successful. This is a test '
                'transaction — no real money moved.',
            )
        else:
            messages.error(request, 'Demo payment simulated as failed.')
    else:
        messages.info(request, 'This payment is already in a final state.')
    return redirect('payments:pay', payment_uuid=payment.uuid)


def webhook(request):
    """Provider webhook entry point.

    No live provider is configured, so this always declines with the
    placeholder response from webhooks.handle_provider_webhook (503).
    When a provider is approved, verify its signature there (see
    webhooks.py) and apply the result through
    apply_provider_success, which checks the amount and currency
    against the Payment record and is idempotent, so a duplicate
    webhook cannot double-process a payment.
    """
    return handle_provider_webhook(request)


def request_refund_view(request, payment_uuid):
    """Customer requests a refund for a verified payment.

    Works for logged-in customers and for guests from the session
    that created the order. A request only opens a review — no money
    moves until an admin approves and completes it.
    """
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    balance = refundable_balance(payment)
    existing = payment.refunds.order_by('-requested_at')
    if request.method == 'POST':
        if payment.status not in ('paid', 'partially_refunded'):
            messages.error(
                request, 'Refunds can only be requested for a verified payment.',
            )
            return redirect('payments:pay', payment_uuid=payment.uuid)
        form = RefundRequestForm(request.POST)
        if form.is_valid():
            try:
                refund = request_refund(
                    payment, request.user,
                    form.cleaned_data['amount'],
                    form.cleaned_data['reason'],
                    actor=request.user.username if request.user.is_authenticated else 'guest',
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(
                    request,
                    f'Refund request received for ₹{refund.requested_amount}. '
                    'The store will review it and update the status here.',
                )
                if request.user.is_authenticated:
                    return redirect('payments:refunds')
                return redirect('payments:pay', payment_uuid=payment.uuid)
        else:
            messages.error(request, 'Check the refund amount and reason.')
    else:
        form = RefundRequestForm(initial={'amount': balance})
    return render(request, 'payments/refund_request.html', {
        'payment': payment,
        'order': payment.order,
        'form': form,
        'balance': balance,
        'refunds': existing,
        'demo_mode': is_demo_mode(),
    })


def refund_list(request):
    """Customer refund history: every request, with its current status.

    Logged-in customers see their own refunds. Guests see refunds for
    orders from the session that created them — the same session
    ownership the guest order tracking and payment pages use — so a
    guest who requested a refund can follow it without an account.
    """
    if request.user.is_authenticated:
        refunds = Refund.objects.filter(user=request.user)
    else:
        my_order_ids = request.session.get('my_order_ids', []) or []
        refunds = Refund.objects.filter(order_id__in=my_order_ids)
    refunds = refunds.select_related('payment', 'order').order_by('-requested_at')
    paginator = Paginator(refunds, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'payments/refunds.html', {'page': page})


@login_required(login_url='accounts:login')
def history(request):
    """Customer payment history, filtered and paginated. Own records only."""
    payments = Payment.objects.filter(
        user=request.user,
    ).select_related('order').order_by('-created_at')

    status = request.GET.get('status', '').strip()
    method = request.GET.get('method', '').strip()
    order_q = request.GET.get('order', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    if status:
        payments = payments.filter(status=status)
    if method:
        payments = payments.filter(method=method)
    if order_q:
        payments = payments.filter(order__id__icontains=order_q)
    if date_from:
        payments = payments.filter(created_at__date__gte=date_from)
    if date_to:
        payments = payments.filter(created_at__date__lte=date_to)

    paginator = Paginator(payments, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'payments/history.html', {
        'page': page,
        'payment_statuses': PAYMENT_STATUSES,
        'status_filter': status,
        'method_filter': method,
        'order_filter': order_q,
        'date_from': date_from,
        'date_to': date_to,
    })
