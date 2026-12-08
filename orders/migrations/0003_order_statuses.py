"""Order status model update (Phase 1 upgrade).

* 'pending' becomes 'awaiting_payment' so payment state and
  fulfilment state are no longer confused. Existing 'pending'
  orders are renamed by the data migration below — no rows deleted.
* Adds the fulfilment states 'packed', 'out_for_delivery' and
  'returned' to the choices.
"""

from django.db import migrations, models


def rename_pending_to_awaiting(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    Order.objects.filter(status='pending').update(status='awaiting_payment')


def rename_awaiting_to_pending(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    Order.objects.filter(status='awaiting_payment').update(status='pending')


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0002_order_state'),
    ]

    operations = [
        migrations.AlterField(
            model_name='order',
            name='status',
            field=models.CharField(
                choices=[
                    ('awaiting_payment', 'Awaiting Payment'),
                    ('confirmed', 'Confirmed'),
                    ('processing', 'Processing'),
                    ('packed', 'Packed'),
                    ('shipped', 'Shipped'),
                    ('out_for_delivery', 'Out for Delivery'),
                    ('delivered', 'Delivered'),
                    ('cancelled', 'Cancelled'),
                    ('returned', 'Returned'),
                ],
                default='awaiting_payment',
                max_length=20,
            ),
        ),
        migrations.RunPython(
            rename_pending_to_awaiting, rename_awaiting_to_pending,
        ),
    ]
