"""Admin for cart history (Phase 11).

Cart history is a record of what customers added to their carts.
It is view-only: staff can look at it, but cannot invent or edit
entries. Only the site owner can delete entries.
"""

from django.contrib import admin

from .models import CartHistory


@admin.register(CartHistory)
class CartHistoryAdmin(admin.ModelAdmin):
    list_display = ('user', 'product', 'added_at')
    list_filter = ('added_at',)
    search_fields = ('user__username', 'product__name')
    date_hierarchy = 'added_at'
    list_per_page = 50
    readonly_fields = ('user', 'product', 'added_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
