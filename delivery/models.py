"""Delivery zones: where the store delivers, and what it costs.

A zone is a set of PIN code prefixes (e.g. 141, 142 for Ludhiana).
No zones are seeded: the store owner creates them in the admin with
the real areas, fees and thresholds. An order whose PIN matches no
active zone is blocked at checkout — it must never reach payment.
Only an explicitly configured free-delivery zone charges zero.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models


class DeliveryZone(models.Model):
    """One deliverable area, defined by PIN prefixes."""

    name = models.CharField(max_length=100)
    city = models.CharField(
        max_length=100, blank=True,
        help_text='Main city this zone covers, e.g. Ludhiana.',
    )
    state = models.CharField(
        max_length=100, blank=True,
        help_text='State this zone covers, e.g. Punjab.',
    )
    pin_prefixes = models.CharField(
        max_length=255,
        help_text='Comma-separated PIN prefixes, e.g. 141, 142. '
                  'A PIN matches when it starts with one of these.',
    )
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    free_delivery_threshold = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Order subtotal at or above which delivery is free. '
                  'Leave empty for no free delivery.',
    )
    min_order_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Smallest subtotal this zone delivers. Leave empty for none.',
    )
    max_order_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Largest subtotal this zone delivers. Leave empty for none.',
    )
    delivery_time_text = models.CharField(
        max_length=100, blank=True,
        help_text='Shown to the customer, e.g. 1-2 business days.',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.pin_prefixes})'

    def clean(self):
        """Reject impossible zone configuration before it is saved."""
        if self.delivery_fee is not None and self.delivery_fee < 0:
            raise ValidationError(
                {'delivery_fee': 'Delivery fee cannot be negative.'})
        if (self.free_delivery_threshold is not None
                and self.free_delivery_threshold < 0):
            raise ValidationError(
                {'free_delivery_threshold':
                 'Free-delivery threshold cannot be negative.'})
        if (self.min_order_amount is not None
                and self.min_order_amount < 0):
            raise ValidationError(
                {'min_order_amount':
                 'Minimum order amount cannot be negative.'})
        if (self.max_order_amount is not None
                and self.max_order_amount < 0):
            raise ValidationError(
                {'max_order_amount':
                 'Maximum order amount cannot be negative.'})
        if (self.min_order_amount is not None
                and self.max_order_amount is not None
                and self.min_order_amount > self.max_order_amount):
            raise ValidationError(
                {'max_order_amount':
                 'Maximum order amount cannot be below the minimum.'})

    def prefixes(self):
        return [p.strip() for p in self.pin_prefixes.split(',') if p.strip()]

    def matches_pin(self, pin):
        pin = (pin or '').strip()
        return bool(pin) and any(pin.startswith(p) for p in self.prefixes())

    def fee_for(self, subtotal):
        """Delivery fee for this subtotal (0 when the free threshold is met)."""
        subtotal = Decimal(str(subtotal))
        if (
            self.free_delivery_threshold is not None
            and subtotal >= self.free_delivery_threshold
        ):
            return Decimal('0')
        return self.delivery_fee

    def limit_error(self, subtotal):
        """Human-readable error when the subtotal is outside this zone's limits."""
        subtotal = Decimal(str(subtotal))
        if self.min_order_amount is not None and subtotal < self.min_order_amount:
            return (
                f'This delivery zone needs a minimum order of '
                f'₹{self.min_order_amount}.'
            )
        if self.max_order_amount is not None and subtotal > self.max_order_amount:
            return (
                f'This delivery zone does not deliver orders above '
                f'₹{self.max_order_amount}.'
            )
        return None
