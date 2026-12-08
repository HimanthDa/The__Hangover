"""
Product listing and detail views.
Supports individual and combined category pages.
"""

from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from accounts.models import CustomerProfile, calculate_age
from .models import Product, Category


def _age_verified(request):
    """True when the visitor has proven 20+ on the server side.

    Accepts the age-gate session flag, a date of birth stored in the
    session (age gate or checkout), or a logged-in profile's DOB.
    """
    if request.session.get('age_verified'):
        return True
    dob_raw = request.session.get('date_of_birth')
    if dob_raw:
        try:
            year, month, day = (int(part) for part in str(dob_raw).split('-'))
            if calculate_age(date(year, month, day)) >= 20:
                return True
        except (ValueError, TypeError):
            pass
    if request.user.is_authenticated:
        try:
            dob = request.user.customer_profile.date_of_birth
        except CustomerProfile.DoesNotExist:
            dob = None
        if dob and calculate_age(dob) >= 20:
            return True
    return False


def _wine_gate_redirect():
    """Send an unverified visitor back home with the age gate forced open."""
    return redirect(reverse('main:home') + '?verify=1')


def product_list(request, category_slug=None):
    """
    List products, optionally filtered by category.
    Supports individual categories and combined category pages:
    - soft-cold-drinks (Soft Drinks & Cold Drinks)
    - tea-coffee (Tea & Coffee)
    - wines (Wines)
    """
    products = Product.objects.filter(in_stock=True).select_related('category')
    category = None
    category_title = None

    if category_slug:
        slug_lower = category_slug.lower()

        if slug_lower in ['soft-cold-drinks', 'soft-drinks-cold-drinks', 'soft-and-cold-drinks']:
            products = products.filter(category__slug__in=['soft-drinks', 'cold-drinks'])
            category_title = "Soft Drinks & Cold Drinks"
        elif slug_lower in ['tea-coffee', 'teas-coffees', 'tea-and-coffee']:
            products = products.filter(category__slug__in=['tea', 'coffee'])
            category_title = "Tea & Coffee"
        elif slug_lower in ['wines', 'wine']:
            category = get_object_or_404(Category, slug='wines')
            products = products.filter(category=category)
            category_title = category.name
        else:
            category = get_object_or_404(Category, slug=category_slug)
            products = products.filter(category=category)
            category_title = category.name

    # Wine pages are age-restricted on the server side, not just by the
    # browser gate: an unverified visitor is sent back to the age gate.
    if category is not None and category.slug == 'wines' and not _age_verified(request):
        return _wine_gate_redirect()

    # Search
    q = request.GET.get('q', '').strip()
    if q:
        products = products.filter(
            Q(name__icontains=q) | Q(brand__icontains=q) | Q(description__icontains=q)
        )

    # Price filter
    min_price = request.GET.get('min_price')
    max_price = request.GET.get('max_price')
    if min_price:
        try:
            products = products.filter(price__gte=float(min_price))
        except ValueError:
            pass
    if max_price:
        try:
            products = products.filter(price__lte=float(max_price))
        except ValueError:
            pass

    products = products.order_by('name')
    categories = Category.objects.all()

    return render(request, 'products/product_list.html', {
        'products': products,
        'category': category,
        'category_title': category_title,
        'category_slug': category_slug,
        'categories': categories,
        'search_query': q,
        'min_price': min_price,
        'max_price': max_price,
    })


def product_detail(request, slug):
    """Product detail page with full info and add to cart."""
    product = get_object_or_404(Product, slug=slug)
    if product.is_wine and not _age_verified(request):
        return _wine_gate_redirect()
    return render(request, 'products/product_detail.html', {'product': product})
