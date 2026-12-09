"""Update the shipping policy draft for the owner-stated delivery
fees and times (Dec 2026).

Delivery is available all over India. When no delivery zone covers
the PIN, the all-India fallback applies: orders of Rs. 499 or more
ship free, smaller orders pay a Rs. 49 flat fee. This supersedes
the 0005 wording ("no delivery charge" for uncovered PINs). Zone
rules are unchanged: a matching zone applies its own fee and limits.
The dispatch and delivery times are the owner's stated policy.
Editing the seed in 0002 alone would not change rows that already
exist, so this migration updates them in place.
"""

from django.db import migrations


UPDATES = {
    'shipping-policy': """The Hangover sells beverages online in India. Delivery is arranged by the store after an order is placed and its payment is verified.

Delivery areas, charges and times are set by the store in its delivery zones. Delivery is available all over India: enter your delivery PIN code at checkout and the delivery charge (if any) is shown before the order is placed and added to the total. If a delivery zone covers the PIN, its charge applies; if no zone covers the PIN, the all-India fallback applies — free delivery on orders of Rs. 499 or more, and a Rs. 49 flat fee on smaller orders.

Orders are dispatched within 24-48 hours. Standard delivery takes 3-5 business days for metro cities and 5-7 business days across the rest of India.

Delivery times shown at checkout are estimates given by the store for that zone.

This policy is a draft: delivery areas, charges and timelines are not final until the business owner sets them.""",
}


def update_policy_bodies(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    for slug, body in UPDATES.items():
        PolicyPage.objects.filter(slug=slug).update(body=body)


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0005_all_india_delivery'),
    ]

    operations = [
        migrations.RunPython(update_policy_bodies, migrations.RunPython.noop),
    ]
