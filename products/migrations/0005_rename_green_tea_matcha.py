"""Rename the Green Tea / Matcha product so its name matches its slug
and its ingredients.

The seed listed the product as "Green Tea" with slug
"green-tea-matcha" and ingredients "Green tea leaves, Matcha
powder." The name, slug and ingredients disagreed. Renaming the
product to "Green Tea Matcha" aligns all three without changing the
URL (the slug stays) or the product image (mapped by slug).

Editing the seed alone would not change rows that already exist,
so this migration renames the row in place.
"""

from django.db import migrations


def rename_green_tea_matcha(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Product.objects.filter(
        slug='green-tea-matcha', name='Green Tea',
    ).update(name='Green Tea Matcha')


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0004_product_phase5_fields'),
    ]

    operations = [
        migrations.RunPython(
            rename_green_tea_matcha, migrations.RunPython.noop),
    ]
