"""
Order and OrderItem models for checkout and order management.
"""

import secrets

from django.db import models
from django.conf import settings
from products.models import Product


def generate_tracking_token():
    """Unpredictable guest-tracking token (43 URL-safe characters,
    ~256 bits of entropy). Shown only to the order's owner, on the
    order page and the receipt, and needed to track the order
    without signing in. It is never derived from the order number
    or the customer's email."""
    return secrets.token_urlsafe(32)


class Order(models.Model):
    """Customer order after checkout.

    Payment state lives on the Payment record (payments app); this
    status tracks fulfilment. 'awaiting_payment' replaces the old
    'pending' value (see migration 0003).
    """
    STATUS_CHOICES = [
        ('awaiting_payment', 'Awaiting Payment'),
        ('confirmed', 'Confirmed'),
        ('processing', 'Processing'),
        ('packed', 'Packed'),
        ('shipped', 'Shipped'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
        ('returned', 'Returned'),
    ]
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    # Guest or session order may have no user
    email = models.EmailField()
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    address = models.TextField()
    address_line2 = models.CharField(
        max_length=255, blank=True, default='',
        help_text='Street, locality or area',
    )
    landmark = models.CharField(max_length=255, blank=True, default='')
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True)
    # Totals (stored for history even if product prices change)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivery_zone = models.ForeignKey(
        'delivery.DeliveryZone', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='orders',
    )
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='awaiting_payment')
    # Payment method used at checkout (e.g. 'upi_qr'); the payment
    # itself is recorded on the Payment model in the payments app.
    payment_method = models.CharField(max_length=50, default='upi_qr')
    payment_id = models.CharField(max_length=100, blank=True)
    # Guest-tracking token: the order number alone must never be
    # enough to see an order. The token is shown only to the order's
    # owner (order page and receipt); support staff can read it in
    # the admin to help a customer who lost it. It never expires —
    # an order stays trackable for its whole life — but guessing is
    # blocked by the rate limit and the per-order lockout on the
    # tracking page.
    tracking_token = models.CharField(
        max_length=64, unique=True, default=generate_tracking_token,
        help_text='Guest tracking code. Shown only to the order owner.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Order #{self.id} - {self.email} ({self.created_at.date()})'


class OrderItem(models.Model):
    """Single line item in an order."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, related_name='order_items')
    product_name = models.CharField(max_length=200)  # Snapshot at order time
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)  # Price at order time

    def __str__(self):
        return f'{self.product_name} x {self.quantity}'

    @property
    def line_total(self):
        return self.quantity * self.price
