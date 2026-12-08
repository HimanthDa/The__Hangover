"""Add the is_restricted flag to Product.

All wines (products with an alcohol percentage, or in the wines
category) are marked restricted. The flag — not the category — is
what the age gate checks from now on, so an admin can restrict or
unrestrict any product without code changes.
"""

from django.db import migrations, models
from django.db.models import Q


def mark_wines_restricted(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Product.objects.filter(
        Q(alcohol_percentage__isnull=False) | Q(category__slug='wines')
    ).update(is_restricted=True)


def unmark_all_restricted(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Product.objects.update(is_restricted=False)


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0002_product_volume'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='is_restricted',
            field=models.BooleanField(
                default=False,
                help_text='Age-restricted product (for example wine).',
            ),
        ),
        migrations.RunPython(mark_wines_restricted, unmark_all_restricted),
    ]
