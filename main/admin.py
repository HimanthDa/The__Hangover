"""Admin for homepage content: testimonials and newsletter signups."""

from django.contrib import admin

from .models import NewsletterSignup, Testimonial


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ('customer_name', 'location', 'is_approved',
                    'display_order', 'created_at')
    list_filter = ('is_approved',)
    list_editable = ('is_approved', 'display_order')
    search_fields = ('customer_name', 'quote')


@admin.register(NewsletterSignup)
class NewsletterSignupAdmin(admin.ModelAdmin):
    list_display = ('email', 'created_at')
    search_fields = ('email',)
    readonly_fields = ('created_at',)
