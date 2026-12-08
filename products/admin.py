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
    list_display = ('thumb', 'name', 'brand', 'category', 'price', 'in_stock', 'is_restricted', 'featured', 'created_at')
    # is_restricted is deliberately NOT list-editable: it drives the
    # age gate, and a misclick in the list could unrestrict a wine.
    # It is edited in the form, one product at a time.
    list_editable = ('price', 'in_stock', 'featured')
    list_filter = ('category', 'featured', 'in_stock', 'is_restricted')
    search_fields = ('name', 'brand', 'description')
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
            'fields': ('name', 'slug', 'category', 'brand', 'price', 'description')
        }),
        ('Details', {
            'fields': ('ingredients', 'history', 'country_of_origin', 'alcohol_percentage')
        }),
        ('Media & Status', {
            'fields': ('image', 'featured', 'in_stock', 'is_restricted')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )
