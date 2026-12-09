"""Delivery lookup: PIN -> zone -> fee.

The fee is always computed server-side from the zone, never from
anything the browser sends. Delivery is available all over India:
a PIN with no active zone is still serviceable. When no zone covers
the PIN, the all-India fallback applies: orders of Rs. 499 or more
ship free, smaller orders pay a Rs. 49 flat fee. A zone that matches
applies its own fee and limits instead (it can also refuse the
order when the subtotal is below its minimum or above its maximum).
"""

from decimal import Decimal

from .models import DeliveryZone

# All-India fallback (owner-stated policy, Dec 2026): no-zone orders
# of this subtotal or more ship free; smaller ones pay the flat fee.
FREE_DELIVERY_THRESHOLD = Decimal('499')
FALLBACK_FLAT_FEE = Decimal('49')


def find_zone_for_pin(pin):
    """First active zone whose PIN prefixes match, or None."""
    if not pin:
        return None
    for zone in DeliveryZone.objects.filter(is_active=True).order_by('id'):
        if zone.matches_pin(pin):
            return zone
    return None


def delivery_for(postal_code, country, subtotal):
    """Return (zone, fee, error) for this PIN and subtotal.

    zone is None when the PIN is not covered (or the country is not
    India). For an uncovered Indian PIN the all-India fallback
    applies: fee is 0 at or above Rs. 499, else the Rs. 49 flat fee;
    error is None. error is set only when a matching zone refuses
    the subtotal (below its minimum or above its maximum).
    """
    if (country or '').upper() != 'INDIA':
        return (None, Decimal('0'), None)
    zone = find_zone_for_pin(postal_code)
    if zone is None:
        subtotal = Decimal(str(subtotal))
        if subtotal >= FREE_DELIVERY_THRESHOLD:
            return (None, Decimal('0'), None)
        return (None, FALLBACK_FLAT_FEE, None)
    error = zone.limit_error(subtotal)
    if error:
        return (zone, Decimal('0'), error)
    return (zone, zone.fee_for(subtotal), None)
