"""
Product listing and detail views.
Supports individual and combined category pages.
"""

from datetime import date

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from accounts.models import CustomerProfile, calculate_age
from main.seo import (
    breadcrumb_list, graph_json_ld, json_ld, product_json_ld,
)
from .models import Product, Category

# Products per list page: 53 products would otherwise load on one page.
PRODUCTS_PER_PAGE = 24


def _canonical_for_page(request, page_number):
    """Canonical URL for a list page: plain path for page 1, with
    ?page=N for later pages. Filters (?q=, price) never appear in it."""
    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    url = canonical_host + request.path
    if page_number and page_number > 1:
        url += f'?page={page_number}'
    return url


def _age_verified(request):
    """True when the visitor has proven the minimum age server-side.

    Accepts the age-gate session flag or a logged-in profile's DOB.
    The raw date of birth is deliberately not kept in the session.
    """
    if request.session.get('age_verified'):
        return True
    if request.user.is_authenticated:
        try:
            dob = request.user.customer_profile.date_of_birth
        except CustomerProfile.DoesNotExist:
            dob = None
        if dob and calculate_age(dob) >= getattr(settings, 'MINIMUM_AGE', 20):
            return True
    return False


def _restricted_gate_redirect():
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

    # Restricted products are age-gated on the server side, not just by
    # the browser gate: if the category being browsed contains any
    # restricted product, an unverified visitor is sent back to the
    # age gate. (Unrestricted categories are freely browsable.)
    if category is not None and products.filter(is_restricted=True).exists() \
            and not _age_verified(request):
        return _restricted_gate_redirect()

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

    # Pagination: 24 per page, with the current filters kept in the
    # page links (the template rebuilds the query string without page).
    paginator = Paginator(products, PRODUCTS_PER_PAGE)
    page = paginator.get_page(request.GET.get('page'))
    query_string = '&'.join(
        f'{k}={v}' for k, v in request.GET.items() if k != 'page')

    # Breadcrumbs + matching structured data.
    list_title = category_title or 'All Drinks'
    trail = [('Home', '/')]
    if category_slug:
        trail.append(('All Drinks', reverse('products:list')))
    trail.append((list_title, None))
    canonical_host = settings.CANONICAL_HOST.rstrip('/')

    if q:
        description = (
            f'Search results for “{q}” at The Hangover — '
            f'{paginator.count} drink(s) found.')
    elif category_title:
        description = (
            f'Shop {category_title} at The Hangover — '
            f'{paginator.count} drink(s) in this category.')
    else:
        description = (
            'Shop all drinks at The Hangover — soft drinks, cold drinks, '
            'tea, coffee and wines, 53 drinks in one place.')

    return render(request, 'products/product_list.html', {
        'products': page.object_list,
        'page': page,
        'result_count': paginator.count,
        'query_string': query_string,
        'category': category,
        'category_title': category_title,
        'category_slug': category_slug,
        'categories': categories,
        'search_query': q,
        'min_price': min_price,
        'max_price': max_price,
        'breadcrumbs': trail,
        'structured_data': json_ld(
            breadcrumb_list(canonical_host, trail)),
        'meta_description': description,
        'canonical_url': _canonical_for_page(request, page.number),
    })


def product_detail(request, slug):
    """Product detail page with full info and add to cart."""
    product = get_object_or_404(
        Product.objects.select_related('category'), slug=slug)
    if product.is_restricted and not _age_verified(request):
        return _restricted_gate_redirect()
    product_path = reverse('products:detail', args=[product.slug])
    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    trail = [
        ('Home', '/'),
        ('All Drinks', reverse('products:list')),
        (product.category.name,
         reverse('products:list_by_category',
                 args=[product.category.slug])),
        (product.name, None),
    ]
    description = (
        f'{product.name} by {product.brand} — '
        f'₹{product.price:.0f} at The Hangover. '
        f'{product.description or ""}'.strip())
    og_image = None
    if product.image_url:
        og_image = (
            canonical_host + product.image_url
            if product.image_url.startswith('/')
            else product.image_url)
    return render(request, 'products/product_detail.html', {
        'product': product,
        'breadcrumbs': trail,
        'structured_data': json_ld(graph_json_ld(
            breadcrumb_list(canonical_host, trail),
            product_json_ld(product, canonical_host, product_path))),
        'meta_description': description,
        'og_title': f'{product.name} | The Hangover',
        'og_description': description,
        'og_type': 'product',
        'og_image': og_image,
    })
