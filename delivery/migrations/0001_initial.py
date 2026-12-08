from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='DeliveryZone',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('pin_prefixes', models.CharField(help_text='Comma-separated PIN prefixes, e.g. 141, 142. A PIN matches when it starts with one of these.', max_length=255)),
                ('delivery_fee', models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ('free_delivery_threshold', models.DecimalField(blank=True, decimal_places=2, help_text='Order subtotal at or above which delivery is free. Leave empty for no free delivery.', max_digits=10, null=True)),
                ('min_order_amount', models.DecimalField(blank=True, decimal_places=2, help_text='Smallest subtotal this zone delivers. Leave empty for none.', max_digits=10, null=True)),
                ('max_order_amount', models.DecimalField(blank=True, decimal_places=2, help_text='Largest subtotal this zone delivers. Leave empty for none.', max_digits=10, null=True)),
                ('delivery_time_text', models.CharField(blank=True, help_text='Shown to the customer, e.g. 1-2 business days.', max_length=100)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
    ]
