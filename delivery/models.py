"""Delivery zones: where the store delivers, and what it costs.

A zone is a set of PIN code prefixes (e.g. 141, 142 for Ludhiana).
No zones are seeded: the store owner creates them in the admin with
the real areas, fees and thresholds. An order whose PIN matches no
active zone is still accepted — delivery is then confirmed by the
store after ordering, and no delivery fee is charged automatically.
"""
from decimal import Decimal

from django.db import models


class DeliveryZone(models.Model):
    """One deliverable area, defined by PIN prefixes."""

    name = models.CharField(max_length=100)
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
