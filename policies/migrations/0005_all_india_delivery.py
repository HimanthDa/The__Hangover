"""Update the shipping policy draft for all-India delivery.

Delivery is available all over India: a PIN no delivery zone covers
is still serviceable, with no delivery charge. The old draft said an
uncovered PIN could not be ordered for, which is no longer true.
Editing the seed in 0002 alone would not change rows that already
exist, so this migration updates them in place.
"""

from django.db import migrations


UPDATES = {
    'shipping-policy': """The Hangover sells beverages online in India. Delivery is arranged by the store after an order is placed and its payment is verified.

Delivery areas, charges and times are set by the store in its delivery zones. Delivery is available all over India: enter your delivery PIN code at checkout and the delivery charge (if any) is shown before the order is placed and added to the total. If a delivery zone covers the PIN, its charge applies; if no zone covers the PIN, there is no delivery charge.

Delivery times shown at checkout are estimates given by the store for that zone.

This policy is a draft: delivery areas, charges and timelines are not final until the business owner sets them.""",
}


def update_policy_bodies(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    for slug, body in UPDATES.items():
        PolicyPage.objects.filter(slug=slug).update(body=body)


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0004_real_upi_payment_wording'),
    ]

    operations = [
        migrations.RunPython(update_policy_bodies, migrations.RunPython.noop),
    ]
