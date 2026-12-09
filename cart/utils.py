"""
Cart stored in session: { product_id: { quantity, price, name, image_url } }

The stored price is a snapshot from when the item was added. It is
never trusted for money: get_cart_items() re-prices every line from
the live database product, so a cart filled before a reprice is
charged the current price (Phase 2.6).
"""

from products.models import Product


CART_SESSION_KEY = 'cart'

# Phase 1 (demo-wine separation): wines are demo-only and can never
# be bought with real money. Restricted products (is_restricted) must
# never enter a new cart, checkout or payment session. The message is
# shared so every rejection tells the customer the same thing.
DEMO_ONLY_MESSAGE = (
    'Wines are demo-only and can’t be purchased — please remove them '
    'from your cart to check out.'
)


def get_cart(request):
    """Return the cart dict from session."""
    if not hasattr(request, 'session'):
        return {}
    return request.session.get(CART_SESSION_KEY, {})


def save_cart(request, cart):
    """Save cart dict to session."""
    request.session[CART_SESSION_KEY] = cart
    request.session.modified = True


def clamp_to_stock(product, quantity):
    """How many units of this product may be in the cart at most.

    Returns None when the stock is unknown (stock_quantity blank) —
    the store has not counted this product, so orders are not limited
    by it. Otherwise the counted stock on hand.
    """
    if product.stock_quantity is None:
        return None
    return max(0, product.stock_quantity)


def add_to_cart(request, product_id, quantity=1):
    """Add or update quantity for a product in cart.

    Refuses products that cannot be bought (inactive, out of stock,
    counted stock at zero — and, since Phase 1, restricted/demo-only
    products, which can never be purchased) and never lets the cart
    hold more than the counted stock. Returns True when at least one
    unit was added.
    """
    try:
        product = Product.objects.get(pk=product_id)
    except Product.DoesNotExist:
        return False
    if not product.is_available:
        return False
    # Phase 1: demo-only (restricted) products never enter a cart.
    # This is the backstop for every caller — cart_add, history
    # re-add, reorder — so a direct POST cannot bypass the views.
    # Carts that already hold a wine (from before Phase 1) are dealt
    # with by cart_update / checkout, which remove or refuse them.
    if product.is_restricted:
        return False
    cart = get_cart(request)
    pid = str(product.id)
    existing = cart.get(pid, {}).get('quantity', 0) if isinstance(
        cart.get(pid), dict) else 0
    limit = clamp_to_stock(product, quantity)
    if limit is not None:
        quantity = min(quantity, limit - existing)
        if quantity <= 0:
            return False
    if pid in cart:
        cart[pid]['quantity'] += quantity
    else:
        cart[pid] = {
            'quantity': quantity,
            'price': str(product.price),
            'name': product.name,
            'image_url': product.image_url if hasattr(product, 'image_url') else '',
        }
    save_cart(request, cart)

    # If user is authenticated, save/update CartHistory record
    if hasattr(request, 'user') and request.user.is_authenticated:
        try:
            from .models import CartHistory
            cart_item_qty = cart[pid]['quantity']
            CartHistory.objects.update_or_create(
                user=request.user,
                product=product,
                defaults={
                    'quantity': cart_item_qty,
                    'price': product.price,
                }
            )
        except Exception:
            pass

    return True


def update_cart_item(request, product_id, quantity):
    """Set quantity for a cart item. Remove if quantity <= 0.

    Clamps to the counted stock when the product has one, so the
    cart can never hold more than is on hand.
    """
    cart = get_cart(request)
    pid = str(product_id)
    if pid not in cart:
        return
    if quantity <= 0:
        del cart[pid]
    else:
        try:
            product = Product.objects.get(pk=product_id)
        except Product.DoesNotExist:
            product = None
        if product is not None:
            limit = clamp_to_stock(product, quantity)
            if limit is not None:
                quantity = min(quantity, limit)
                if quantity <= 0:
                    del cart[pid]
                    save_cart(request, cart)
                    return
        cart[pid]['quantity'] = quantity
    save_cart(request, cart)


def remove_from_cart(request, product_id):
    """Remove product from cart."""
    cart = get_cart(request)
    pid = str(product_id)
    if pid in cart:
        del cart[pid]
        save_cart(request, cart)


def get_cart_items(request):
    """
    Return list of dicts with product, quantity, price, line_total for template.

    One query for all products in the cart, not one per item.

    The price ALWAYS comes from the live database product, never from
    the price snapshotted in the session cart when the item was added
    (cart/utils.py add_to_cart stores one). The session copy is a
    display snapshot only: it goes stale on a reprice, and the signed
    cookie session is client-readable, so it must never decide what
    is charged. Checkout, the cart page and every total built from
    these items therefore charge the current database price.
    """
    try:
        cart = get_cart(request)
        if not isinstance(cart, dict):
            return []
        ids = []
        for pid in cart:
            try:
                ids.append(int(pid))
            except (TypeError, ValueError):
                continue
        products = {
            p.id: p for p in Product.objects.filter(pk__in=ids)
        }
        items = []
        for pid, data in cart.items():
            try:
                product = products[int(pid)]
            except (KeyError, TypeError, ValueError):
                continue
            try:
                qty = int(data.get('quantity', 1)) if isinstance(data, dict) else 1
                # Live database price: the session-stored price is
                # never trusted (see docstring above).
                price = float(product.price)
                items.append({
                    'product': product,
                    'quantity': qty,
                    'price': price,
                    'line_total': round(qty * price, 2),
                })
            except Exception:
                continue
        return items
    except Exception:
        return []
