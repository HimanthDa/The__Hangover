"""Admin for accounts (Phase 11).

The user list is customised so staff can find customers by name or
email, filter by staff/active status and see the profile (date of
birth, adult flag) inline. The profile inline is read-only for the
date of birth — it is identity data, not something to edit casually.
"""

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import CustomerProfile, SavedCard, SavedAddress

User = get_user_model()


class CustomerProfileInline(admin.StackedInline):
    model = CustomerProfile
    extra = 0
    readonly_fields = ('date_of_birth', 'age', 'is_adult')
    can_delete = False


class UserAdmin(BaseUserAdmin):
    inlines = [CustomerProfileInline]
    list_display = (
        'username', 'email', 'first_name', 'last_name',
        'is_staff', 'is_active', 'date_joined',
    )
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'date_joined')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    list_per_page = 50


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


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
