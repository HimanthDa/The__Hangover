"""Phase 5: product catalogue and inventory fields.

Every new field is optional (blank / nullable, or defaulted), so the
migration preserves all 53 existing products unchanged: no prices,
names, images or stock behaviour change. No product information is
invented — the fields are empty until the store fills them in admin.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0003_product_is_restricted'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='sku',
            field=models.CharField(
                blank=True, max_length=50, null=True, unique=True,
                help_text='Leave blank to auto-generate from the category and id.'),
        ),
        migrations.AddField(
            model_name='product',
            name='subcategory',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='product',
            name='variant',
            field=models.CharField(
                blank=True, help_text='Product variant, for example "Classic" or "Diet".',
                max_length=100),
        ),
        migrations.AddField(
            model_name='product',
            name='net_quantity',
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=8, null=True),
        ),
        migrations.AddField(
            model_name='product',
            name='quantity_unit',
            field=models.CharField(
                blank=True, choices=[('ml', 'ml'), ('L', 'L'), ('g', 'g'), ('kg', 'kg')],
                help_text='Unit for the net quantity: ml, L, g or kg.',
                max_length=10),
        ),
        migrations.AddField(
            model_name='product',
            name='package_size',
            field=models.CharField(
                blank=True,
                help_text='Display pack size, for example "750 ml bottle".',
                max_length=50),
        ),
        migrations.AddField(
            model_name='product',
            name='stock_quantity',
            field=models.PositiveIntegerField(
                blank=True,
                help_text='Units in stock. Leave blank when unknown — orders are then not limited by stock.',
                null=True),
        ),
        migrations.AddField(
            model_name='product',
            name='manufacturer',
            field=models.CharField(blank=True, max_length=150),
        ),
        migrations.AddField(
            model_name='product',
            name='storage_instructions',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='product',
            name='preparation_instructions',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='product',
            name='nutritional_info',
            field=models.TextField(
                blank=True,
                help_text='Nutritional information where applicable.'),
        ),
        migrations.AddField(
            model_name='product',
            name='flavour',
            field=models.CharField(
                blank=True, help_text='Flavour / flavour profile.',
                max_length=150),
        ),
        migrations.AddField(
            model_name='product',
            name='sugar_info',
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name='product',
            name='packaging_type',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='product',
            name='tea_type',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='product',
            name='bean_variety',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='product',
            name='roast_level',
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name='product',
            name='grind_type',
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name='product',
            name='caffeine_info',
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name='product',
            name='brewing_recommendations',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='product',
            name='is_active',
            field=models.BooleanField(
                default=True,
                help_text='Untick to hide this product from the shop without deleting it.'),
        ),
    ]
