"""Admin for support requests (Phase 11).

The admin list is the support inbox: new requests first, filterable
by status and subject, searchable by name, email and order number.
Changing a status is the workflow here (unlike payments, no money
moves), and Django's admin log records who changed what.
"""

from django.contrib import admin, messages

from .models import SupportRequest


@admin.register(SupportRequest)
class SupportRequestAdmin(admin.ModelAdmin):
    list_display = (
        'subject', 'name', 'email', 'order_number', 'status', 'created_at',
    )
    list_filter = ('status', 'subject', 'created_at')
    search_fields = ('name', 'email', 'message', 'order_number')
    list_per_page = 25
    date_hierarchy = 'created_at'
    readonly_fields = ('created_at', 'updated_at')
    actions = ['mark_in_progress', 'mark_resolved']

    @admin.action(description='Mark selected as In progress')
    def mark_in_progress(self, request, queryset):
        updated = queryset.update(status='in_progress')
        self.message_user(
            request, f'{updated} request(s) marked in progress.',
            messages.SUCCESS)

    @admin.action(description='Mark selected as Resolved')
    def mark_resolved(self, request, queryset):
        updated = queryset.update(status='resolved')
        self.message_user(
            request, f'{updated} request(s) marked resolved.',
            messages.SUCCESS)
