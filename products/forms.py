"""Product form for the staff (owner) dashboard.

The owner adds and edits products from /accounts/dashboard/products/
instead of the Django admin. The slug is derived from the name on
creation (the seed hardcodes slugs; the model does not auto-generate
one), and a clash surfaces as a form error on the name field.
"""

from django import forms
from django.utils.text import slugify

from .models import Product


class ProductForm(forms.ModelForm):
    """Add or edit a product from the staff dashboard."""

    class Meta:
        model = Product
        fields = [
            'name', 'category', 'brand', 'price', 'description',
            'ingredients', 'subcategory', 'stock_quantity',
            'is_active', 'is_restricted', 'is_best_seller', 'image',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'ingredients': forms.Textarea(attrs={'rows': 3}),
            'price': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
            'stock_quantity': forms.NumberInput(attrs={'min': '0'}),
        }

    def clean_price(self):
        price = self.cleaned_data.get('price')
        if price is not None and price < 0:
            raise forms.ValidationError('Price cannot be negative.')
        return price

    def clean(self):
        cleaned = super().clean()
        # On creation only, derive the slug from the name. On edit the
        # slug stays as it is: changing it would break the product's
        # public URL and any links to it.
        if not self.instance.pk:
            name = (cleaned.get('name') or '').strip()
            if not name:
                # The name field's own "required" error already covers
                # this; do not pile a slug error on top of it.
                return cleaned
            slug = slugify(name)
            if not slug:
                self.add_error(
                    'name',
                    'Enter a name that can be used for the product '
                    'web address.')
            elif Product.objects.filter(slug=slug).exists():
                self.add_error(
                    'name',
                    'A product with this name already exists — choose '
                    'a different name so the web address stays unique.')
            else:
                self._derived_slug = slug
        return cleaned

    def save(self, commit=True):
        product = super().save(commit=False)
        if not product.pk:
            product.slug = getattr(
                self, '_derived_slug', None) or slugify(product.name)
        if commit:
            product.save()
        return product
