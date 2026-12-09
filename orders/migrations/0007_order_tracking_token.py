"""Add the guest-tracking token to orders.

The token is added nullable first, then backfilled with a unique
random token per existing order, then made required and unique.
Adding it directly with a callable default would have given every
existing order the same token, because Django evaluates the default
once for the column.
"""

import secrets

import orders.models
from django.db import migrations, models


def backfill_tracking_tokens(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    for order in Order.objects.filter(tracking_token__isnull=True):
        token = secrets.token_urlsafe(32)
        while Order.objects.filter(tracking_token=token).exists():
            token = secrets.token_urlsafe(32)
        order.tracking_token = token
        order.save(update_fields=['tracking_token'])


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0006_order_delivery'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='tracking_token',
            field=models.CharField(max_length=64, null=True, blank=True),
        ),
        migrations.RunPython(
            backfill_tracking_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='order',
            name='tracking_token',
            field=models.CharField(
                default=orders.models.generate_tracking_token,
                help_text='Guest tracking code. Shown only to the '
                          'order owner.',
                max_length=64, unique=True),
        ),
    ]
