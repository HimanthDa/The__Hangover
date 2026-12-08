"""Admin for policy pages (Phases 6, 11).

A draft page is not the store's final policy. The publish action is
the moment a draft becomes final — it clears the draft flag and the
DRAFT banner disappears from the public page.
"""

from django.contrib import admin, messages

from .models import PolicyPage


@admin.register(PolicyPage)
class PolicyPageAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'is_draft', 'updated_at')
    list_filter = ('is_draft',)
    search_fields = ('title', 'slug', 'body')
    prepopulated_fields = {'slug': ('title',)}
    actions = ['mark_published', 'mark_draft']

    @admin.action(description='Publish selected pages (remove DRAFT status)')
    def mark_published(self, request, queryset):
        updated = queryset.update(is_draft=False)
        self.message_user(
            request,
            f'{updated} page(s) published. They are now the live policy.',
            messages.SUCCESS)

    @admin.action(description='Mark selected pages as DRAFT')
    def mark_draft(self, request, queryset):
        updated = queryset.update(is_draft=True)
        self.message_user(
            request, f'{updated} page(s) marked as draft.',
            messages.SUCCESS)
