"""
Payment views. Thin by design: every state change goes through
payments.services, which enforces transactions, idempotency and
audit logging.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ManualVerificationForm
from .models import PAYMENT_STATUSES, Payment
from .ratelimit import rate_limit
from .services import (
    can_access_payment,
    get_payment_qr_data_uri,
    is_demo_mode,
    refresh_payment_status,
    request_manual_verification,
    simulate_payment,
)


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
    return render(request, 'payments/pay.html', {
        'payment': payment,
        'order': payment.order,
        'qr_data_uri': get_payment_qr_data_uri(payment) if is_demo_mode() else None,
        'demo_mode': is_demo_mode(),
        'verify_form': ManualVerificationForm(),
        'attempts': payment.attempts.order_by('-created_at')[:5],
        'checkout_step': 'confirmation' if payment.status == 'paid' else 'payment',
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
    elif status == 'processing':
        messages.info(
            request,
            'Your payment is being verified. We will confirm it once the '
            'transaction reference has been checked.',
        )
    else:
        messages.info(request, 'Payment still pending. No payment received yet.')
    return redirect('payments:pay', payment_uuid=payment.uuid)


@require_POST
def submit_reference(request, payment_uuid):
    """Customer submits a UPI transaction reference for manual verification."""
    payment = _get_payment_for_request(request, payment_uuid)
    if payment is None:
        return redirect('main:home')
    form = ManualVerificationForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter your UPI transaction reference (UTR).')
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

    No live provider is configured, so this always declines. When a
    provider is approved, verify its signature here (see webhooks.py)
    and apply the result through the services layer.
    """
    raise Http404('No payment provider is configured.')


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
