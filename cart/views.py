"""
Cart views: view cart, add, update quantity, remove, and cart history.
"""

from django.conf import settings
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from products.models import Product
from accounts.models import CustomerProfile
from .models import CartHistory
from .utils import (
    get_cart_items, add_to_cart, update_cart_item, remove_from_cart,
    clamp_to_stock, get_cart,
)


def _known_underage_for_wine(user):
    if not user.is_authenticated:
        return False
    try:
        profile = user.customer_profile
    except CustomerProfile.DoesNotExist:
        return False
    return profile.date_of_birth and not profile.is_adult


def cart_view(request):
    """Shopping cart page."""
    items = get_cart_items(request)
    subtotal = sum(item['line_total'] for item in items)
    recommended_products = Product.objects.filter(
        is_active=True, in_stock=True,
    ).select_related('category').order_by('-featured', 'name')[:4]
    return render(request, 'cart/cart.html', {
        'cart_items': items,
        'subtotal': subtotal,
        'recommended_products': recommended_products,
    })


@require_POST
def cart_add(request, product_id):
    """Add product to cart (POST)."""
    try:
        quantity = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        quantity = 1
    max_quantity = getattr(settings, 'PAYMENTS_MAX_QUANTITY_PER_ITEM', 10)
    if quantity < 1:
        quantity = 1
    if quantity > max_quantity:
        quantity = max_quantity
        messages.warning(request, f'You can add at most {max_quantity} of one item at a time.')
    product = get_object_or_404(Product, pk=product_id)

    # Stock limit: never add more than the counted stock on hand.
    # add_to_cart enforces the same limit as a backstop; the warning
    # here tells the customer why fewer units were added.
    already_in_cart = 0
    cart = get_cart(request)
    if isinstance(cart.get(str(product_id)), dict):
        already_in_cart = cart[str(product_id)].get('quantity', 0)
    limit = clamp_to_stock(product, quantity)
    addable = quantity if limit is None else max(0, limit - already_in_cart)

    if add_to_cart(request, product_id, quantity):
        if addable < quantity:
            messages.warning(
                request,
                f'Only {addable} more of {product.name} could be added — '
                f'that is all that is left in stock.')
        else:
            messages.success(request, 'Item added to cart.')
    else:
        messages.error(request, 'Product not found or out of stock.')
    # Redirect back to referrer or product detail
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'main:home'
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('main:home')


@require_POST
def cart_update(request, product_id):
    """Update quantity in cart (POST)."""
    try:
        quantity = int(request.POST.get('quantity', 0))
    except (TypeError, ValueError):
        quantity = 0
    max_quantity = getattr(settings, 'PAYMENTS_MAX_QUANTITY_PER_ITEM', 10)
    if quantity > max_quantity:
        quantity = max_quantity
        messages.warning(request, f'You can add at most {max_quantity} of one item at a time.')
    # Stock limit: the cart can never hold more than is on hand.
    product = Product.objects.filter(pk=product_id).first()
    if product is not None and quantity > 0:
        limit = clamp_to_stock(product, quantity)
        if limit is not None and quantity > limit:
            quantity = limit
            messages.warning(
                request,
                f'Only {limit} of {product.name} left in stock — '
                'quantity updated to what is available.')
    update_cart_item(request, product_id, quantity)
    messages.info(request, 'Cart updated.')
    return redirect('cart:cart')


@require_POST
def cart_remove(request, product_id):
    """Remove item from cart (POST)."""
    remove_from_cart(request, product_id)
    messages.info(request, 'Item removed from cart.')
    return redirect('cart:cart')


@login_required(login_url='accounts:login')
def cart_history_view(request):
    """View customer's cart history."""
    history_items = CartHistory.objects.filter(user=request.user).select_related('product').order_by('-updated_at')
    paginator = Paginator(history_items, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'cart/cart_history.html', {
        'history_items': page.object_list,
        'page': page,
    })


@login_required(login_url='accounts:login')
@require_POST
def cart_history_readd(request, history_id):
    """Re-add an item from cart history back into current active cart."""
    item = get_object_or_404(CartHistory, id=history_id, user=request.user)

    if item.product and item.product.is_available:
        add_to_cart(request, item.product.id, item.quantity)
        messages.success(request, f'Added {item.product.name} (x{item.quantity}) back to your cart.')
    else:
        messages.warning(request, f'{item.product.name if item.product else "Item"} is currently out of stock.')
    return redirect('cart:cart')

