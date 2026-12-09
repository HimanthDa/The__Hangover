"""Admin for delivery zones."""

from django.contrib import admin

from .models import DeliveryZone


@admin.register(DeliveryZone)
class DeliveryZoneAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'city', 'state', 'pin_prefixes', 'delivery_fee',
        'free_delivery_threshold', 'is_active', 'updated_at',
    )
    list_filter = ('is_active', 'state')
    search_fields = ('name', 'city', 'state', 'pin_prefixes')
    list_editable = ('delivery_fee', 'is_active')
