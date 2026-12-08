"""Structured delivery address: street/locality and landmark fields."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0004_alter_order_payment_method'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='address_line2',
            field=models.CharField(
                blank=True, default='', help_text='Street, locality or area',
                max_length=255,
            ),
        ),
        migrations.AddField(
            model_name='order',
            name='landmark',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
    ]
