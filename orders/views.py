"""
Checkout and order management.

Payment flow (see the payments app for the money side):
  checkout POST -> Order (status 'awaiting_payment') + Payment
  (status 'pending') -> payments:pay page -> verified payment ->
  Order 'confirmed' -> receipt.

An order is never marked paid by a customer clicking a button.
Receipts are only served for verified payments (or legacy orders
confirmed before verification existed), and only to the order's
owner, staff, or the guest session that created the order.
"""

from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required
from django.utils.dateparse import parse_date
from .models import Order, OrderItem
from cart.utils import get_cart_items, save_cart, add_to_cart
from accounts.models import CustomerProfile, calculate_age
from django.template.loader import render_to_string
from django.http import HttpResponse
from payments.services import (
    can_access_order,
    create_payment_for_order,
    is_demo_mode,
)

import logging


def _user_can_view_order(user, order):
    """Return True when a user owns the order or is staff."""
    return user.is_authenticated and (order.user_id == user.id or user.is_staff)

def _get_last_address_data(request):
    default_data = {
        'email': '',
        'first_name': '',
        'last_name': '',
        'address': '',
        'city': '',
        'state': '',
        'postal_code': '',
        'country': 'INDIA',
        'phone': '',
    }

    saved_data = request.session.get('last_address', {})
    data = {**default_data, **saved_data}

    if request.user.is_authenticated:
        last_order = Order.objects.filter(user=request.user).order_by('-created_at').first()
        if last_order:
            data.update({
                'email': last_order.email,
                'first_name': last_order.first_name,
                'last_name': last_order.last_name,
                'address': last_order.address,
                'city': last_order.city,
                'state': last_order.state,
                'postal_code': last_order.postal_code,
                'country': last_order.country,
                'phone': last_order.phone,
            })

    return data


def _cart_contains_wine(items):
    return any(item['product'].is_wine for item in items)


def _known_underage_for_wine(user):
    if not user.is_authenticated:
        return False
    try:
        profile = user.customer_profile
    except CustomerProfile.DoesNotExist:
        return False
    return profile.date_of_birth and not profile.is_adult


def _get_saved_date_of_birth(request):
    if request.user.is_authenticated:
        try:
            return request.user.customer_profile.date_of_birth
        except CustomerProfile.DoesNotExist:
            return None

    date_of_birth_raw = request.session.get('date_of_birth')
    return parse_date(date_of_birth_raw) if date_of_birth_raw else None


def _checkout_context(items, subtotal, total, data, contains_wine, date_of_birth=''):
    return {
        'cart_items': items,
        'subtotal': subtotal,
        'total': total,
        'contains_wine': contains_wine,
        'date_of_birth': date_of_birth,
        **data,
    }


def _paid_payment_for_order(order):
    """The verified payment for an order, or None."""
    return order.payments.filter(status='paid').order_by('-paid_at').first()


def _receipt_context(order):
    payment = _paid_payment_for_order(order)
    legacy = payment is None and order.status == 'confirmed'
    return {
        'order': order,
        'payment': payment,
        'legacy_unverified': legacy,
        'demo_mode': is_demo_mode(),
    }


@require_http_methods(['GET', 'POST'])
def checkout(request):
    """
    Checkout page: show form and cart summary.
    On POST: validate, create order + payment, redirect to the payment page.
    """
    try:
        items = get_cart_items(request)
    except Exception as e:
        logging.getLogger(__name__).error(f"Cart retrieval error: {e}")
        items = []

    if not items:
        messages.warning(request, 'Your cart is empty.')
        return redirect('cart:cart')

    subtotal = sum(item['line_total'] for item in items)
    total = subtotal
    contains_wine = _cart_contains_wine(items)

    initial_data = _get_last_address_data(request)
    saved_date_of_birth = _get_saved_date_of_birth(request)
    initial_date_of_birth = saved_date_of_birth.isoformat() if saved_date_of_birth else ''

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        state = request.POST.get('state', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()
        country = request.POST.get('country', 'INDIA').strip()
        phone = request.POST.get('phone', '').strip()
        date_of_birth_raw = request.POST.get('date_of_birth', '').strip()
        posted_date_of_birth = parse_date(date_of_birth_raw) if date_of_birth_raw else None
        effective_date_of_birth = posted_date_of_birth or saved_date_of_birth

        form_data = {
            'email': email,
            'first_name': first_name,
            'last_name': last_name,
            'address': address,
            'city': city,
            'state': state,
            'postal_code': postal_code,
            'country': country,
            'phone': phone,
        }

        if not all([email, first_name, last_name, address, city, state, postal_code, country]):
            messages.error(request, 'Please fill in all required fields.')
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_wine, date_of_birth_raw
            ))

        # Server-side age enforcement for wine: the browser gate alone is
        # not enough at the point of sale. Wine orders need a proven 20+.
        if contains_wine:
            if effective_date_of_birth:
                if calculate_age(effective_date_of_birth) < 20:
                    messages.error(request, 'You must be 20 or older to order wine.')
                    return render(request, 'orders/checkout.html', _checkout_context(
                        items, subtotal, total, form_data, contains_wine, date_of_birth_raw
                    ))
            else:
                messages.error(request, 'Please enter your date of birth — wine orders need age verification.')
                return render(request, 'orders/checkout.html', _checkout_context(
                    items, subtotal, total, form_data, contains_wine, date_of_birth_raw
                ))

        try:
            if effective_date_of_birth:
                if request.user.is_authenticated:
                    CustomerProfile.objects.update_or_create(
                        user=request.user,
                        defaults={'date_of_birth': effective_date_of_birth},
                    )
                else:
                    request.session['date_of_birth'] = effective_date_of_birth.isoformat()

            order = Order(
                user=request.user if request.user.is_authenticated else None,
                email=email,
                first_name=first_name,
                last_name=last_name,
                address=address,
                city=city,
                state=state,
                postal_code=postal_code,
                country=country,
                phone=phone,
                subtotal=Decimal(str(subtotal)),
                total=Decimal(str(total)),
                status='awaiting_payment',
                payment_method='upi_qr',
            )
            order.save()

            for item in items:
                OrderItem.objects.create(
                    order=order,
                    product=item['product'],
                    product_name=item['product'].name,
                    quantity=item['quantity'],
                    price=Decimal(str(item['price'])),
                )

            # The order is now payable: create its payment session.
            payment = create_payment_for_order(order, request.user)
            order.payment_id = payment.provider_order_ref
            order.save(update_fields=['payment_id'])

            try:
                request.session['last_address'] = {
                    'email': email,
                    'first_name': first_name,
                    'last_name': last_name,
                    'address': address,
                    'city': city,
                    'state': state,
                    'postal_code': postal_code,
                    'country': country,
                    'phone': phone,
                }
                my_order_ids = request.session.get('my_order_ids', []) or []
                if order.id not in my_order_ids:
                    my_order_ids.append(order.id)
                request.session['my_order_ids'] = my_order_ids
            except Exception:
                pass

            # Clear cart
            save_cart(request, {})
            messages.success(request, 'Order placed. Complete your payment to confirm it.')
            return redirect('payments:pay', payment_uuid=payment.uuid)

        except Exception as err:
            logging.getLogger(__name__).error(f"Checkout POST error: {err}")
            messages.error(request, f"There was an error placing your order ({err}). Please try again.")
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_wine, date_of_birth_raw
            ))

    return render(request, 'orders/checkout.html', _checkout_context(
        items, subtotal, total, initial_data, contains_wine, initial_date_of_birth
    ))


def order_confirmation(request, order_id):
    """Legacy confirmation URL: send visitors to the payment page.

    This used to let anyone mark an order paid by clicking a button.
    It now only redirects — payment state is decided by the payments
    app, never here.
    """
    order = get_object_or_404(Order, id=order_id)
    if not can_access_order(request, order):
        messages.warning(request, 'You can only view your own orders.')
        return redirect('main:home')
    if order.status == 'confirmed' and _paid_payment_for_order(order) is None:
        # Legacy order confirmed before payment verification existed.
        return redirect('orders:receipt', order_id=order.id)
    payment = order.payments.order_by('-created_at').first()
    if payment is None:
        payment = create_payment_for_order(order, request.user)
    return redirect('payments:pay', payment_uuid=payment.uuid)


def receipt(request, order_id):
    """HTML receipt page (printable). Only for verified payments."""
    order = get_object_or_404(Order, id=order_id)
    if not can_access_order(request, order):
        messages.warning(request, 'You can only view your own orders.')
        if request.user.is_authenticated:
            return redirect('orders:history')
        return redirect('accounts:login')
    if _paid_payment_for_order(order) is None and order.status != 'confirmed':
        messages.info(request, 'This order has no verified payment yet.')
        return redirect('orders:confirmation', order_id=order.id)
    return render(request, 'orders/receipt.html', _receipt_context(order))


def receipt_pdf(request, order_id):
    """Render and return PDF of receipt when possible."""
    order = get_object_or_404(Order, id=order_id)
    if not can_access_order(request, order):
        messages.warning(request, 'You can only view your own orders.')
        if request.user.is_authenticated:
            return redirect('orders:history')
        return redirect('accounts:login')
    if _paid_payment_for_order(order) is None and order.status != 'confirmed':
        messages.info(request, 'This order has no verified payment yet.')
        return redirect('orders:confirmation', order_id=order.id)

    html = render_to_string('orders/receipt.html', _receipt_context(order))

    try:
        from weasyprint import HTML
    except Exception:
        return HttpResponse(html, content_type='text/html')

    try:
        pdf = HTML(string=html, base_url=request.build_absolute_uri('/')).write_pdf()
    except Exception:
        return HttpResponse(html, content_type='text/html')

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="receipt-{order.id}.pdf"'
    return response


def order_history(request):
    """List of user's orders (requires login)."""
    if not request.user.is_authenticated:
        return redirect('accounts:login')
    orders = Order.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'orders/order_history.html', {'orders': orders})


def order_detail(request, order_id):
    """Single order detail (owner, staff, or the guest session that made it)."""
    order = get_object_or_404(Order, id=order_id)
    if not can_access_order(request, order):
        if request.user.is_authenticated:
            messages.warning(request, 'You can only view your own orders.')
            return redirect('orders:history')
        return redirect('accounts:login')
    return render(request, 'orders/order_detail.html', {
        'order': order,
        'payment': order.payments.order_by('-created_at').first(),
    })


@login_required(login_url='accounts:login')
@require_POST
def add_order_to_cart(request, order_id):
    """Add available items from a previous order back to the cart."""
    order = get_object_or_404(Order.objects.prefetch_related('items__product'), id=order_id)
    if not _user_can_view_order(request.user, order):
        messages.warning(request, 'You can only reorder your own orders.')
        return redirect('orders:history')

    added_count = 0
    skipped_count = 0
    for item in order.items.all():
        if item.product and item.product.in_stock:
            if add_to_cart(request, item.product.id, item.quantity):
                added_count += item.quantity
            else:
                skipped_count += item.quantity
        else:
            skipped_count += item.quantity


    if added_count:
        messages.success(request, f'Added {added_count} item(s) from order #{order.id} to your cart.')
    if skipped_count:
        messages.warning(request, f'{skipped_count} item(s) from that order are no longer available.')
    if not added_count and not skipped_count:
        messages.info(request, 'That order has no items to add.')

    return redirect('cart:cart')
