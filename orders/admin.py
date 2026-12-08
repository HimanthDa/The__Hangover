from django.contrib import admin
from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'quantity', 'price')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'email', 'first_name', 'last_name', 'total', 'status', 'payment_status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('email', 'first_name', 'last_name')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [OrderItemInline]

    def payment_status(self, obj):
        payment = obj.payments.order_by('-created_at').first()
        return payment.get_status_display() if payment else '—'
    payment_status.short_description = 'Payment'
