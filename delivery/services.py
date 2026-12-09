"""Delivery lookup: PIN -> zone -> fee.

The fee is always computed server-side from the zone, never from
anything the browser sends. Delivery is available all over India:
a PIN with no active zone is still serviceable, with no delivery
charge — only a zone that matches can add a fee (or refuse the
order when the subtotal is below its minimum or above its maximum).
"""

from decimal import Decimal

from .models import DeliveryZone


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
    India). fee is 0 then, and error is None: delivery is available
    all over India, so an uncovered PIN is serviceable with no
    delivery charge. error is set only when a matching zone refuses
    the subtotal (below its minimum or above its maximum).
    """
    if (country or '').upper() != 'INDIA':
        return (None, Decimal('0'), None)
    zone = find_zone_for_pin(postal_code)
    if zone is None:
        return (None, Decimal('0'), None)
    error = zone.limit_error(subtotal)
    if error:
        return (zone, Decimal('0'), error)
    return (zone, zone.fee_for(subtotal), None)
