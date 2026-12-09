from django.contrib import admin
from payments.models import Payment
from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'quantity', 'price')


class PaymentInline(admin.TabularInline):
    """Payments for this order, read-only here — money moves only
    through the payment admin's actions (see payments/admin.py)."""
    model = Payment
    extra = 0
    readonly_fields = (
        'provider_order_ref', 'amount', 'method', 'status', 'created_at')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'email', 'first_name', 'last_name', 'total', 'status', 'payment_status', 'created_at')
    list_filter = ('status', 'delivery_zone', 'created_at')
    search_fields = ('email', 'first_name', 'last_name')
    readonly_fields = ('created_at', 'updated_at', 'tracking_token')
    date_hierarchy = 'created_at'
    list_per_page = 25
    inlines = [OrderItemInline, PaymentInline]

    def payment_status(self, obj):
        payment = obj.payments.order_by('-created_at').first()
        return payment.get_status_display() if payment else '—'
    payment_status.short_description = 'Payment'

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
