"""
User authentication: login, signup, logout.
Card history and staff admin dashboard.
"""

import functools

from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import (
    login, logout, authenticate, get_user_model, update_session_auth_hash,
)
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import (
    ValidationError as PasswordValidationError, validate_password,
)
from django.utils.http import url_has_allowed_host_and_scheme
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Sum
from django.db.models import Q
from django.utils.dateparse import parse_date
from products.forms import ProductForm
from products.models import Product, Category
from orders.models import Order
from payments.models import Payment, Refund
from cart.models import CartHistory
from .models import CustomerProfile, SavedAddress
from .forms import ProfileForm, SavedAddressForm

User = get_user_model()


def signup_view(request):
    """User registration with username, email, and password."""
    if request.user.is_authenticated:
        return redirect('main:home')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        date_of_birth_raw = request.POST.get('date_of_birth', '').strip()
        password = request.POST.get('password1', '')
        password_confirm = request.POST.get('password2', '')

        errors = []
        date_of_birth = parse_date(date_of_birth_raw) if date_of_birth_raw else None
        if not username:
            errors.append('Username is required.')
        elif User.objects.filter(username__iexact=username).exists():
            errors.append('Username is already taken.')

        if email and User.objects.filter(email__iexact=email).exists():
            errors.append('An account with this email already exists.')

        if not date_of_birth:
            errors.append('Date of birth is required.')

        if not password:
            errors.append('Password is required.')
        elif password != password_confirm:
            errors.append('Passwords do not match.')
        else:
            # Django's password validators (minimum 8 characters,
            # not a common password, not all numbers, not too similar
            # to the username/email). The old code only checked for 6
            # characters, so "123456" and "password" were accepted.
            try:
                validate_password(
                    password,
                    user=User(username=username, email=email))
            except PasswordValidationError as exc:
                errors.extend(exc.messages)

        if errors:
            for err in errors:
                messages.error(request, err)
            return render(request, 'accounts/signup.html', {
                'username': username,
                'email': email,
                'date_of_birth': date_of_birth_raw,
            })

        user = User.objects.create_user(
            username=username,
            email=email,
            password=password
        )
        CustomerProfile.objects.create(user=user, date_of_birth=date_of_birth)

        authenticated_user = authenticate(request, username=username, password=password)
        if authenticated_user:
            login(request, authenticated_user)

        messages.success(request, f'Welcome to The Hangover, {user.username}! Your account has been created.')
        return redirect('main:home')

    return render(request, 'accounts/signup.html')


def login_view(request):
    """User login supporting Username or Email (case-insensitive & space-trimmed)."""
    if request.user.is_authenticated:
        return redirect('main:home')

    if request.method == 'POST':
        login_input = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        if not login_input or not password:
            messages.error(request, 'Please enter both username/email and password.')
            return render(request, 'accounts/login.html', {'login_input': login_input})

        user = authenticate(request, username=login_input, password=password)

        if user is not None:
            login(request, user)
            messages.success(request, f'Welcome back, {user.username}!')
            next_url = request.POST.get('next') or request.GET.get('next') or 'main:home'
            # Only allow redirects to this site. A bare startswith('/')
            # check would also accept '//evil.com' (a protocol-relative
            # URL), which sends the user off-site after signing in.
            if url_has_allowed_host_and_scheme(
                    next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect('main:home')
        else:
            messages.error(request, 'Invalid username/email or password. Please check your credentials and try again.')
            return render(request, 'accounts/login.html', {'login_input': login_input})

    return render(request, 'accounts/login.html')


def logout_view(request):
    """User logout."""
    logout(request)
    messages.info(request, 'You have been logged out safely.')
    return redirect('main:home')


@login_required(login_url='accounts:login')
def card_history_view(request):
    """Saved Cards were removed: the site has no tokenized card
    payments, so this page now redirects to Payment History."""
    messages.info(request, 'Saved Cards has been replaced by Payment History.')
    return redirect('payments:history')


@login_required
def account_view(request):
    """Customer account dashboard: orders, payments, refunds, receipts,
    cart history and saved addresses in one place.

    Staff keep the admin dashboard at /accounts/dashboard/; this page
    is for every logged-in customer.
    """
    user = request.user
    recent_orders = Order.objects.filter(user=user).order_by(
        '-created_at')[:5]
    recent_payments = Payment.objects.filter(
        user=user).order_by('-created_at')[:5]
    recent_refunds = Refund.objects.filter(
        payment__user=user).order_by('-requested_at')[:5]
    recent_receipts = Order.objects.filter(
        user=user, payments__status='paid').distinct().order_by(
        '-created_at')[:5]
    recent_cart = CartHistory.objects.filter(
        user=user).select_related('product').order_by('-updated_at')[:5]
    addresses = SavedAddress.objects.filter(user=user)
    return render(request, 'accounts/account.html', {
        'recent_orders': recent_orders,
        'recent_payments': recent_payments,
        'recent_refunds': recent_refunds,
        'recent_receipts': recent_receipts,
        'recent_cart': recent_cart,
        'addresses': addresses,
        'address_form': SavedAddressForm(),
        'order_count': Order.objects.filter(user=user).count(),
        'payment_count': Payment.objects.filter(user=user).count(),
        'refund_count': Refund.objects.filter(payment__user=user).count(),
    })


@login_required
def settings_view(request):
    """Account settings: name/email and password change.

    The password change happens in-session (Django's
    PasswordChangeForm), so no email backend is needed. The date of
    birth is shown read-only: it is used for age-restricted products
    and is set at checkout, not edited here.
    """
    profile = getattr(request.user, 'customer_profile', None)
    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = ProfileForm(
                request.POST, instance=request.user)
            password_form = PasswordChangeForm(request.user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, 'Your details were updated.')
                return redirect('accounts:settings')
        elif 'change_password' in request.POST:
            profile_form = ProfileForm(instance=request.user)
            password_form = PasswordChangeForm(request.user, request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(
                    request, 'Your password was changed. You stay signed in.')
                return redirect('accounts:settings')
    else:
        profile_form = ProfileForm(instance=request.user)
        password_form = PasswordChangeForm(request.user)
    return render(request, 'accounts/settings.html', {
        'profile_form': profile_form,
        'password_form': password_form,
        'date_of_birth': profile.date_of_birth if profile else None,
    })


@login_required
def add_address_view(request):
    """Save a new delivery address from the My Account page."""
    if request.method != 'POST':
        return redirect('accounts:account')
    form = SavedAddressForm(request.POST)
    if not form.is_valid():
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, f'{field}: {error}')
        return redirect('accounts:account')
    address = form.save(commit=False)
    address.user = request.user
    duplicate = SavedAddress.find_duplicate(
        request.user, form.cleaned_data)
    if duplicate is not None:
        messages.info(
            request, 'That address is already saved.')
        return redirect('accounts:account')
    address.save()
    if address.is_default:
        address.set_default()
    elif not SavedAddress.objects.filter(
            user=request.user, is_default=True).exists():
        # The first saved address becomes the default.
        address.set_default()
    messages.success(request, 'Address saved.')
    return redirect('accounts:account')


@login_required
def set_default_address_view(request, address_id):
    """Make one saved address the default for checkout prefill."""
    address = get_object_or_404(
        SavedAddress, id=address_id, user=request.user)
    if request.method == 'POST':
        address.set_default()
        messages.success(request, 'Default address updated.')
    return redirect('accounts:account')


@login_required
def delete_address_view(request, address_id):
    """Delete one of the customer's saved addresses."""
    address = get_object_or_404(
        SavedAddress, id=address_id, user=request.user)
    if request.method == 'POST':
        was_default = address.is_default
        address.delete()
        if was_default:
            messages.info(
                request,
                'Address deleted. No default address is set now — '
                'pick another one as default from My Account.')
        else:
            messages.success(request, 'Address deleted.')
    return redirect('accounts:account')


def is_owner(user):
    """True only for the store owner's account: authenticated and
    the email matches settings.OWNER_EMAIL (case-insensitive).
    This is the only account allowed into the owner/product-manager
    dashboard — any other staff user is refused."""
    return bool(
        user.is_authenticated
        and user.email
        and user.email.strip().lower()
        == getattr(settings, 'OWNER_EMAIL', '').strip().lower())


@login_required
def dashboard_view(request):
    """Owner dashboard (Phases 1, 11). Only the store owner's
    account (settings.OWNER_EMAIL) may open it — other staff
    users are refused, same as for product management."""
    if not is_owner(request.user):
        messages.warning(request, 'Access denied. Owner only.')
        return redirect('main:home')

    from datetime import timedelta
    from django.contrib.admin.models import LogEntry
    from django.utils import timezone
    from support.models import SupportRequest

    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)

    product_count = Product.objects.count()
    category_count = Category.objects.count()
    order_count = Order.objects.count()
    # Revenue counts verified payments only — unpaid orders are not revenue.
    paid = Payment.objects.filter(status='paid')
    total_revenue = paid.aggregate(s=Sum('amount'))['s'] or 0
    revenue_today = paid.filter(
        paid_at__gte=today_start).aggregate(s=Sum('amount'))['s'] or 0
    revenue_week = paid.filter(
        paid_at__gte=week_ago).aggregate(s=Sum('amount'))['s'] or 0
    revenue_month = paid.filter(
        paid_at__gte=month_ago).aggregate(s=Sum('amount'))['s'] or 0
    pending_payments = Payment.objects.filter(status__in=('pending', 'processing')).count()
    # Orders grouped by status, so a stuck state is visible at a glance.
    orders_by_status = (
        Order.objects.values('status').annotate(count=Count('id')).order_by('status'))
    new_customers_week = User.objects.filter(date_joined__gte=week_ago).count()
    refunds_awaiting = Refund.objects.filter(
        status__in=('requested', 'under_review')).count()
    support_new = SupportRequest.objects.filter(status='new').count()
    recent_support = SupportRequest.objects.order_by('-created_at')[:5]
    recent_activity = LogEntry.objects.select_related(
        'user', 'content_type').order_by('-action_time')[:10]
    recent_orders = Order.objects.select_related('user').order_by('-created_at')[:10]

    return render(request, 'accounts/dashboard.html', {
        'product_count': product_count,
        'category_count': category_count,
        'order_count': order_count,
        'total_revenue': total_revenue,
        'revenue_today': revenue_today,
        'revenue_week': revenue_week,
        'revenue_month': revenue_month,
        'pending_payments': pending_payments,
        'orders_by_status': orders_by_status,
        'new_customers_week': new_customers_week,
        'refunds_awaiting': refunds_awaiting,
        'support_new': support_new,
        'recent_support': recent_support,
        'recent_activity': recent_activity,
        'recent_orders': recent_orders,
    })


def _owner_required(view_func):
    """Owner-only guard, same behaviour as dashboard_view: anonymous
    users go to the login page, logged-in non-owners go home
    with a warning message."""
    @login_required
    @functools.wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not is_owner(request.user):
            messages.warning(request, 'Access denied. Owner only.')
            return redirect('main:home')
        return view_func(request, *args, **kwargs)
    return _wrapped


@_owner_required
def dashboard_product_list(request):
    """Staff product list: search by name/brand, filter by category.

    Inactive products are shown too — staff need to see and
    re-activate them. There is no delete action anywhere: hiding a
    product is done by unticking "Active" on its edit page.
    """
    products = Product.objects.select_related('category').all()
    query = (request.GET.get('q') or '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query) | Q(brand__icontains=query))
    category_id = request.GET.get('category') or ''
    if category_id.isdigit():
        products = products.filter(category_id=int(category_id))
    query_string = ''
    params = {}
    if query:
        params['q'] = query
    if category_id:
        params['category'] = category_id
    if params:
        from urllib.parse import urlencode
        query_string = urlencode(params)
    paginator = Paginator(products, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'accounts/dashboard_products.html', {
        'products': page,
        'categories': Category.objects.all(),
        'query': query,
        'category_id': category_id,
        'query_string': query_string,
    })


@_owner_required
def dashboard_product_add(request):
    """Staff adds a product from the dashboard (no Django admin needed)."""
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save()
            messages.success(
                request, f'Product "{product.name}" added.')
            return redirect('accounts:dashboard_products')
    else:
        form = ProductForm()
    return render(request, 'accounts/dashboard_product_form.html', {
        'form': form,
        'product': None,
    })


@_owner_required
def dashboard_product_edit(request, product_id):
    """Staff edits a product's price, stock, details or image."""
    product = get_object_or_404(Product, pk=product_id)
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()
            messages.success(
                request, f'Product "{product.name}" updated.')
            return redirect('accounts:dashboard_products')
    else:
        form = ProductForm(instance=product)
    return render(request, 'accounts/dashboard_product_form.html', {
        'form': form,
        'product': product,
    })
