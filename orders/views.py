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
import hmac
import re
import uuid

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib import messages
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required
from django.utils.dateparse import parse_date
from .models import Order, OrderItem
from cart.utils import (
    DEMO_ONLY_MESSAGE, get_cart_items, save_cart, add_to_cart,
)
from accounts.models import CustomerProfile, calculate_age
from delivery.services import delivery_for
from django.template.loader import render_to_string
from django.http import HttpResponse
from payments.services import (
    can_access_order,
    create_payment_for_order,
    refresh_payment_status,
)

import logging


def _login_redirect(request):
    """Send a guest to sign in, remembering where they were going,
    so after signing in they land back on the order page instead
    of the home page."""
    return redirect(f"{reverse('accounts:login')}?next={request.path}")


def _user_can_view_order(user, order):
    """Return True when a user owns the order or is staff."""
    return user.is_authenticated and (order.user_id == user.id or user.is_staff)

def _get_last_address_data(request):
    """Prefill for the checkout form, least specific first so each
    layer below overrides the one above:

    1. The address from their most recent order.
    2. The customer's default saved address (Phase 8).
    3. The address from the last checkout where they ticked
       "Save this address" (session) — the most recent one used.
    4. An explicitly chosen saved address (?saved_address=<id>).
    A chosen address that is not theirs is ignored silently.
    """
    default_data = {
        'email': '',
        'first_name': '',
        'last_name': '',
        'address': '',
        'address_line2': '',
        'landmark': '',
        'city': '',
        'state': '',
        'postal_code': '',
        'country': 'INDIA',
        'phone': '',
        'save_address': 'on',
    }
    data = dict(default_data)

    if request.user.is_authenticated:
        from accounts.models import SavedAddress

        last_order = Order.objects.filter(user=request.user).order_by('-created_at').first()
        if last_order:
            data.update({
                'email': last_order.email,
                'first_name': last_order.first_name,
                'last_name': last_order.last_name,
                'address': last_order.address,
                'address_line2': last_order.address_line2,
                'landmark': last_order.landmark,
                'city': last_order.city,
                'state': last_order.state,
                'postal_code': last_order.postal_code,
                'country': last_order.country,
                'phone': last_order.phone,
            })
        default_address = SavedAddress.objects.filter(
            user=request.user, is_default=True).first()
        if default_address is not None:
            data.update(default_address.as_checkout_data())

    saved_data = request.session.get('last_address', {})
    data.update(saved_data)

    if request.user.is_authenticated:
        from accounts.models import SavedAddress
        chosen_id = request.GET.get('saved_address', '').strip()
        if chosen_id.isdigit():
            chosen = SavedAddress.objects.filter(
                id=int(chosen_id), user=request.user).first()
            if chosen is not None:
                data.update(chosen.as_checkout_data())
                data['email'] = request.user.email or data.get('email', '')

    data['saved_addresses'] = _saved_addresses_for(request)
    return data


def _saved_addresses_for(request):
    """The logged-in customer's saved addresses, for the checkout
    picker. Guests get an empty list."""
    if not request.user.is_authenticated:
        return []
    from accounts.models import SavedAddress
    return list(SavedAddress.objects.filter(user=request.user))


def _save_address_for_user(request, form_data):
    """Save the checkout address as a SavedAddress for a logged-in
    customer who ticked "Save this address". An identical address is
    never duplicated; the first saved address becomes the default."""
    if not request.user.is_authenticated:
        return None
    from accounts.models import SavedAddress
    data = {
        'first_name': form_data.get('first_name', ''),
        'last_name': form_data.get('last_name', ''),
        'phone': form_data.get('phone', ''),
        'address': form_data.get('address', ''),
        'address_line2': form_data.get('address_line2', ''),
        'landmark': form_data.get('landmark', ''),
        'city': form_data.get('city', ''),
        'state': form_data.get('state', ''),
        'postal_code': form_data.get('postal_code', ''),
        'country': form_data.get('country', 'INDIA'),
    }
    if SavedAddress.find_duplicate(request.user, data) is not None:
        return None
    address = SavedAddress.objects.create(user=request.user, **data)
    if not SavedAddress.objects.filter(
            user=request.user, is_default=True).exclude(
            pk=address.pk).exists():
        address.set_default()
    return address


def _cart_contains_restricted(items):
    return any(
        getattr(item['product'], 'is_restricted', False) for item in items
    )


def _cart_stock_problems(items):
    """[(product, wanted, available)] for cart items that exceed the
    counted stock, re-read from the database.

    Products with an unknown stock (stock_quantity blank) never
    appear here — the store has not counted them, so they are not
    limited. A product that has gone inactive or out of stock since
    it was added to the cart appears with 0 available.
    """
    problems = []
    for item in items:
        product = item['product']
        # Fresh read: the cart snapshot may be stale.
        product.refresh_from_db()
        wanted = item['quantity']
        if not product.is_active or not product.in_stock:
            problems.append((product, wanted, 0))
        elif (product.stock_quantity is not None
                and wanted > product.stock_quantity):
            problems.append((product, wanted, product.stock_quantity))
    return problems


def _known_underage_for_restricted(user):
    if not user.is_authenticated:
        return False
    try:
        profile = user.customer_profile
    except CustomerProfile.DoesNotExist:
        return False
    return profile.date_of_birth and not profile.is_adult


def _get_saved_date_of_birth(request):
    """DOB from the logged-in profile, for the restricted-product check.

    Guests enter their DOB in the checkout form each time; it is not
    stored in the session (privacy: a date of birth is personal data
    and the signed-cookie session is not the place to keep it).
    """
    if request.user.is_authenticated:
        try:
            return request.user.customer_profile.date_of_birth
        except CustomerProfile.DoesNotExist:
            return None
    return None


def _delivery_preview(postal_code, country, subtotal):
    """(zone, fee, error) for the checkout summary.

    Delivery is available all over India: a PIN no active zone
    covers is still serviceable, with no delivery charge. Only a
    matching zone can add a fee or refuse the subtotal.
    """
    return delivery_for(postal_code, country, subtotal)


def _checkout_context(items, subtotal, total, data, contains_restricted,
                      date_of_birth='', checkout_key='', delivery_zone=None,
                      delivery_fee=0):
    # Real UPI applies to this cart when the switch is on, nothing in
    # the cart is restricted, and the real QR image is installed —
    # the same rule the payment page uses for a placed order. The
    # checkout note must match it: telling a real-paying customer
    # "no real money is collected" would be wrong.
    qr_path = getattr(
        settings, 'REAL_UPI_QR_STATIC_PATH', 'payments/upi-qr.png')
    real_upi = (
        getattr(settings, 'REAL_UPI_ENABLED', False)
        and not contains_restricted
        and finders.find(qr_path) is not None
    )
    return {
        'cart_items': items,
        'subtotal': subtotal,
        'total': total,
        'real_upi': real_upi,
        'contains_restricted': contains_restricted,
        'date_of_birth': date_of_birth,
        'checkout_key': checkout_key,
        'delivery_zone': delivery_zone,
        'delivery_fee': delivery_fee,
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
        # The banner is per payment, not per site: real UPI runs while
        # PAYMENTS_MODE stays 'demo', so a real-paid order must never
        # be labelled a demo receipt.
        'demo_mode': payment is not None and payment.method == 'demo',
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

    if request.method == 'POST':
        # Duplicate submission (refresh / double click) is checked
        # before anything else: after a successful checkout the cart
        # is empty, so this must run before the empty-cart redirect.
        # A repeat POST with the same key goes back to the order it
        # already created instead of making a second one.
        submitted_key = request.POST.get('checkout_key', '').strip()
        if submitted_key and submitted_key == request.session.get('checkout_key_used'):
            old_order_id = request.session.get('checkout_key_order_id')
            old_order = Order.objects.filter(id=old_order_id).first() if old_order_id else None
            if old_order is not None:
                old_payment = old_order.payments.order_by('-created_at').first()
                if old_payment is not None:
                    messages.info(request, 'This order was already placed — here is its payment page.')
                    return redirect('payments:pay', payment_uuid=old_payment.uuid)

    if not items:
        messages.warning(request, 'Your cart is empty.')
        return redirect('cart:cart')

    subtotal = sum(item['line_total'] for item in items)
    total = subtotal
    contains_restricted = _cart_contains_restricted(items)
    minimum_age = getattr(settings, 'MINIMUM_AGE', 20)

    # Phase 1: a cart holding any restricted (demo-only) product —
    # wine-only or mixed — cannot proceed to checkout at all, on GET
    # or POST. No order and no payment session is created for it.
    # This is the gate that keeps demo wines out of real checkout:
    # the old "demo note" wording that used to paper over mixed carts
    # is gone with it. The age check below stays as defence in depth
    # for any cart that ever reaches it again.
    if contains_restricted:
        messages.error(request, DEMO_ONLY_MESSAGE)
        return redirect('cart:cart')

    # Idempotency key: one fresh UUID per checkout attempt. The form
    # carries it; a repeat POST with the same key (refresh / double
    # click) is sent back to the order it already created instead of
    # creating a second order.
    checkout_key = request.session.get('checkout_key')
    if not checkout_key:
        checkout_key = uuid.uuid4().hex
        request.session['checkout_key'] = checkout_key

    initial_data = _get_last_address_data(request)
    saved_date_of_birth = _get_saved_date_of_birth(request)
    initial_date_of_birth = saved_date_of_birth.isoformat() if saved_date_of_birth else ''

    # Delivery preview for the summary: from the saved address on GET,
    # recomputed from the submitted PIN on POST below.
    delivery_zone, delivery_fee, _delivery_error = _delivery_preview(
        initial_data.get('postal_code', ''),
        initial_data.get('country', 'INDIA'),
        subtotal,
    )
    total = Decimal(str(subtotal)) + delivery_fee

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        address = request.POST.get('address', '').strip()
        address_line2 = request.POST.get('address_line2', '').strip()
        landmark = request.POST.get('landmark', '').strip()
        city = request.POST.get('city', '').strip()
        state = request.POST.get('state', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()
        country = request.POST.get('country', 'INDIA').strip()
        phone = request.POST.get('phone', '').strip()
        save_address = request.POST.get('save_address', '')
        submitted_key = request.POST.get('checkout_key', '').strip()
        date_of_birth_raw = request.POST.get('date_of_birth', '').strip()
        posted_date_of_birth = parse_date(date_of_birth_raw) if date_of_birth_raw else None
        effective_date_of_birth = posted_date_of_birth or saved_date_of_birth

        form_data = {
            'email': email,
            'first_name': first_name,
            'last_name': last_name,
            'address': address,
            'address_line2': address_line2,
            'landmark': landmark,
            'city': city,
            'state': state,
            'postal_code': postal_code,
            'country': country,
            'phone': phone,
            'save_address': save_address,
            'saved_addresses': _saved_addresses_for(request),
        }

        # Delivery for the submitted PIN: the fee is computed from the
        # zone, never from the browser, and added to the total.
        delivery_zone, delivery_fee, delivery_error = _delivery_preview(
            postal_code, country, subtotal,
        )
        total = Decimal(str(subtotal)) + delivery_fee

        if not all([email, first_name, last_name, address, city, state, postal_code, country]):
            messages.error(request, 'Please fill in all required fields.')
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))

        # Format validation: a real email, a 6-digit Indian PIN and a
        # 10-digit Indian mobile (optional, but validated when given).
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))
        if country.upper() == 'INDIA' and not re.fullmatch(r'\d{6}', postal_code):
            messages.error(request, 'Please enter a valid 6-digit PIN code.')
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))
        if phone and not re.fullmatch(r'(\+91[\s-]?|0)?[6-9]\d{9}', phone):
            messages.error(request, 'Please enter a valid 10-digit mobile number.')
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))

        # Server-side age enforcement for restricted products: the
        # browser gate alone is not enough at the point of sale.
        if contains_restricted:
            if effective_date_of_birth:
                if calculate_age(effective_date_of_birth) < minimum_age:
                    messages.error(request, f'You must be {minimum_age} or older to order restricted products.')
                    return render(request, 'orders/checkout.html', _checkout_context(
                        items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
                    ))
            else:
                messages.error(request, 'Please enter your date of birth — restricted products need age verification.')
                return render(request, 'orders/checkout.html', _checkout_context(
                    items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
                ))

        # A matching delivery zone can refuse this subtotal (below its
        # minimum or above its maximum order).
        if delivery_error:
            messages.error(request, delivery_error)
            return render(request, 'orders/checkout.html', _checkout_context(
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))

        # Stock re-check, fresh from the database: the cart may hold
        # more than is on hand if stock dropped after the item was
        # added. The order is refused rather than oversold.
        stock_problems = _cart_stock_problems(items)
        if stock_problems:
            for product, wanted, available in stock_problems:
                if available == 0:
                    messages.error(
                        request,
                        f'{product.name} is no longer available — '
                        'please remove it from your cart.')
                else:
                    messages.error(
                        request,
                        f'Only {available} of {product.name} left in '
                        f'stock — you asked for {wanted}. Please update '
                        'your cart.')
            return redirect('cart:cart')

        try:
            if effective_date_of_birth and request.user.is_authenticated:
                CustomerProfile.objects.update_or_create(
                    user=request.user,
                    defaults={'date_of_birth': effective_date_of_birth},
                )

            order = Order(
                user=request.user if request.user.is_authenticated else None,
                email=email,
                first_name=first_name,
                last_name=last_name,
                address=address,
                address_line2=address_line2,
                landmark=landmark,
                city=city,
                state=state,
                postal_code=postal_code,
                country=country,
                phone=phone,
                subtotal=Decimal(str(subtotal)),
                delivery_fee=Decimal(str(delivery_fee)),
                delivery_zone=delivery_zone,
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
                # Save the address only with the customer's consent.
                if save_address:
                    request.session['last_address'] = {
                        'email': email,
                        'first_name': first_name,
                        'last_name': last_name,
                        'address': address,
                        'address_line2': address_line2,
                        'landmark': landmark,
                        'city': city,
                        'state': state,
                        'postal_code': postal_code,
                        'country': country,
                        'phone': phone,
                    }
                    # For a signed-in customer, also keep it as a saved
                    # address for My Account and the next checkout.
                    _save_address_for_user(request, form_data)
                my_order_ids = request.session.get('my_order_ids', []) or []
                if order.id not in my_order_ids:
                    my_order_ids.append(order.id)
                request.session['my_order_ids'] = my_order_ids
                # Mark this key used and rotate it, so a repeat POST
                # can never create a second order.
                request.session['checkout_key_used'] = submitted_key or checkout_key
                request.session['checkout_key_order_id'] = order.id
                request.session['checkout_key'] = uuid.uuid4().hex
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
                items, subtotal, total, form_data, contains_restricted, date_of_birth_raw, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
            ))

    return render(request, 'orders/checkout.html', _checkout_context(
        items, subtotal, total, initial_data, contains_restricted, initial_date_of_birth, checkout_key, delivery_zone=delivery_zone, delivery_fee=delivery_fee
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
    verified = order.payments.filter(
        status__in=('paid', 'partially_refunded', 'refunded'),
    ).order_by('-paid_at').first()
    if verified is not None:
        # The order already has a verified payment: never open a
        # second payment session for it (a second UTR submission
        # would have to be reconciled and refunded by hand). Send
        # the customer to the verified payment instead.
        return redirect('payments:pay', payment_uuid=verified.uuid)
    payment = order.payments.order_by('-created_at').first()
    needs_new_session = (
        payment is None
        or payment.status in ('failed', 'expired', 'cancelled')
    )
    if payment is not None and payment.status in (
            'pending', 'submitted'):
        # The stored status may be stale: a payment whose time ran
        # out is expired even if nobody has visited its page yet.
        # Refresh it first, so a dead session is never handed back.
        if refresh_payment_status(payment) in ('failed', 'expired'):
            needs_new_session = True
    if needs_new_session:
        # Delivery is available all over India, so no PIN check is
        # needed here: any Indian PIN can reach payment.
        payment = create_payment_for_order(order, request.user)
    return redirect('payments:pay', payment_uuid=payment.uuid)


def receipt(request, order_id):
    """HTML receipt page (printable). Only for verified payments."""
    order = get_object_or_404(Order, id=order_id)
    if not can_access_order(request, order):
        messages.warning(request, 'You can only view your own orders.')
        if request.user.is_authenticated:
            return redirect('orders:history')
        return _login_redirect(request)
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
        return _login_redirect(request)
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
        return _login_redirect(request)
    orders = Order.objects.filter(user=request.user).order_by('-created_at')
    paginator = Paginator(orders, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'orders/order_history.html', {
        'orders': page.object_list,
        'page': page,
    })


# Fulfilment stages shown on the tracking page, in order.
TRACKING_STAGES = [
    'awaiting_payment', 'confirmed', 'processing', 'packed',
    'shipped', 'out_for_delivery', 'delivered',
]


def track_order(request):
    """Public order tracking: order number + the tracking code shown
    on the order page and the receipt. No login needed, so guests
    can follow their order.

    The order number alone shows nothing, and neither does the
    checkout email — only the unpredictable tracking code unlocks
    the order. A wrong pair gives the same generic message either
    way, so the page never reveals whether the number or the code
    was wrong. Lookups are rate-limited per IP (10 per hour) and a
    single order number locks out after 5 failed attempts per hour,
    so the sequential order numbers cannot be swept by guessing.
    """
    order = None
    if request.method == 'POST':
        ip = request.META.get('REMOTE_ADDR', 'unknown')
        key = f'ordertrack:{ip}'
        attempts = cache.get(key, 0)
        if attempts >= 10:
            messages.error(
                request,
                'Too many lookups. Please try again in an hour.')
            return render(request, 'orders/track.html', {'order': None})
        cache.set(key, attempts + 1, timeout=3600)

        number_raw = (request.POST.get('order_number') or '').strip()
        token = (request.POST.get('tracking_code') or '').strip()
        try:
            number = int(number_raw)
        except (TypeError, ValueError):
            number = None
        if number is not None and token:
            order_key = f'ordertrack:order:{number}'
            failed = cache.get(order_key, 0)
            if failed < 5:
                candidate = Order.objects.filter(
                    id=number,
                ).select_related('delivery_zone').prefetch_related(
                    'items').first()
                if (candidate is not None
                        and hmac.compare_digest(
                            candidate.tracking_token or '', token)):
                    order = candidate
                else:
                    cache.set(order_key, failed + 1, timeout=3600)
        if order is None:
            messages.error(
                request,
                'No order matches that order number and tracking code. '
                'Check both and try again.')
    payment = None
    stages = None
    if order is not None:
        payment = order.payments.order_by('-created_at').first()
        if order.status in TRACKING_STAGES:
            labels = dict(Order.STATUS_CHOICES)
            current = TRACKING_STAGES.index(order.status)
            stages = [(stage, labels.get(stage, stage), i < current,
                       i == current)
                      for i, stage in enumerate(TRACKING_STAGES)]
    return render(request, 'orders/track.html', {
        'order': order,
        'payment': payment,
        'stages': stages,
    })


def order_detail(request, order_id):
    """Single order detail (owner, staff, or the guest session that made it)."""
    order = get_object_or_404(
        Order.objects.select_related('delivery_zone').prefetch_related('items'),
        id=order_id)
    if not can_access_order(request, order):
        if request.user.is_authenticated:
            messages.warning(request, 'You can only view your own orders.')
            return redirect('orders:history')
        return _login_redirect(request)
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
    skipped_demo_count = 0
    for item in order.items.all():
        # Phase 1: demo-only products are never re-added from an old
        # order — a past wine order stays viewable, but its wines
        # cannot come back into a new cart.
        if item.product and item.product.is_restricted:
            skipped_demo_count += item.quantity
            continue
        if item.product and item.product.in_stock:
            if add_to_cart(request, item.product.id, item.quantity):
                added_count += item.quantity
            else:
                skipped_count += item.quantity
        else:
            skipped_count += item.quantity


    if added_count:
        messages.success(request, f'Added {added_count} item(s) from order #{order.id} to your cart.')
    if skipped_demo_count:
        messages.warning(
            request,
            f'{skipped_demo_count} wine item(s) from that order are '
            'demo-only and can’t be purchased.')
    if skipped_count:
        messages.warning(request, f'{skipped_count} item(s) from that order are no longer available.')
    if not added_count and not skipped_count:
        messages.info(request, 'That order has no items to add.')

    return redirect('cart:cart')
