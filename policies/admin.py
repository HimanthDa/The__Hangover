"""Admin for policy pages."""

from django.contrib import admin

from .models import PolicyPage


@admin.register(PolicyPage)
class PolicyPageAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'is_draft', 'updated_at')
    list_filter = ('is_draft',)
    search_fields = ('title', 'slug', 'body')
    prepopulated_fields = {'slug': ('title',)}
