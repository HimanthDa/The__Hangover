"""
Admin panel for products and categories.
Admin can add/edit/delete drinks, upload images, manage prices.
"""

from django.contrib import admin
from django.utils.html import format_html
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('thumb', 'name', 'brand', 'category', 'sku', 'price',
                    'stock_quantity', 'in_stock', 'is_active',
                    'is_restricted', 'featured', 'is_best_seller',
                    'created_at')
    # is_restricted is deliberately NOT list-editable: it drives the
    # age gate, and a misclick in the list could unrestrict a wine.
    # It is edited in the form, one product at a time. Stock and
    # active status are safe to edit in the list.
    list_editable = ('price', 'stock_quantity', 'in_stock', 'is_active',
                     'featured', 'is_best_seller')
    list_filter = ('category', 'featured', 'is_best_seller', 'in_stock',
                   'is_active', 'is_restricted')
    search_fields = ('name', 'brand', 'description', 'sku', 'subcategory')
    prepopulated_fields = {'slug': ('name',)}
    list_per_page = 50
    readonly_fields = ('created_at', 'updated_at')

    def thumb(self, obj):
        url = obj.image_url
        if not url:
            return '—'
        return format_html(
            '<img src="{}" alt="" style="width:40px;height:40px;object-fit:cover;">',
            url)
    thumb.short_description = 'Image'
    fieldsets = (

        (None, {
            'fields': ('name', 'slug', 'category', 'subcategory', 'variant',
                       'brand', 'price', 'description')
        }),
        ('Catalogue', {
            'fields': ('sku', 'package_size', 'net_quantity',
                       'quantity_unit', 'flavour', 'sugar_info',
                       'packaging_type', 'manufacturer',
                       'country_of_origin', 'alcohol_percentage')
        }),
        ('Tea & Coffee', {
            'fields': ('tea_type', 'bean_variety', 'roast_level',
                       'grind_type', 'caffeine_info',
                       'brewing_recommendations')
        }),
        ('Details', {
            'fields': ('ingredients', 'history', 'storage_instructions',
                       'preparation_instructions', 'nutritional_info')
        }),
        ('Stock & Status', {
            'fields': ('stock_quantity', 'in_stock', 'is_active',
                       'featured', 'is_best_seller', 'is_restricted')
        }),
        ('Media', {
            'fields': ('image',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )
