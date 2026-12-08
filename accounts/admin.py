# Use Django's default User admin
from django.contrib import admin

from .models import CustomerProfile, SavedCard, SavedAddress


@admin.register(SavedAddress)
class SavedAddressAdmin(admin.ModelAdmin):
    list_display = (
        'user', 'label', 'city', 'postal_code', 'is_default', 'updated_at')
    list_filter = ('is_default', 'city')
    search_fields = ('user__username', 'label', 'city', 'postal_code')


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'date_of_birth', 'age', 'is_adult')
    search_fields = ('user__username', 'user__email')


@admin.register(SavedCard)
class SavedCardAdmin(admin.ModelAdmin):
    list_display = ('user', 'card_brand', 'last_four', 'cardholder_name', 'last_used')
    search_fields = ('user__username', 'cardholder_name', 'last_four')
