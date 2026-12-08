"""Admin for payments. Verified payment references are read-only:
an admin marks a payment paid only through the actions below, which
require a customer-submitted transaction reference and log an audit
event with the admin's username.
"""

from django.contrib import admin, messages

from .models import Payment, PaymentAttempt, PaymentEvent, Refund
from .services import (
    approve_refund,
    complete_refund,
    mark_payment_failed,
    mark_payment_paid,
    reject_refund,
)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'provider_order_ref', 'order', 'user', 'amount',
        'method', 'status', 'created_at',
    )
    list_filter = ('status', 'method', 'provider', 'created_at')
    search_fields = (
        'provider_order_ref', 'verified_reference',
        'customer_reference', 'order__email',
    )
    readonly_fields = (
        'uuid', 'provider_order_ref', 'verified_reference', 'amount',
        'currency', 'created_at', 'paid_at', 'updated_at',
    )
    actions = ['mark_paid_verified', 'mark_failed']

    @admin.action(description='Mark selected as PAID (verified via submitted UTR)')
    def mark_paid_verified(self, request, queryset):
        done, skipped = 0, 0
        for payment in queryset:
            if payment.status in ('paid', 'failed', 'expired', 'cancelled', 'refunded'):
                skipped += 1
                continue
            reference = (payment.customer_reference or '').strip()
            if not reference:
                skipped += 1
                continue
            if mark_payment_paid(
                payment, verified_reference=reference,
                actor=f'admin:{request.user.username}',
            ):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request,
            f'{done} payment(s) marked paid. {skipped} skipped '
            '(already final, or no customer transaction reference on file).',
            messages.SUCCESS if done else messages.WARNING,
        )

    @admin.action(description='Mark selected as FAILED')
    def mark_failed(self, request, queryset):
        done, skipped = 0, 0
        for payment in queryset:
            if mark_payment_failed(
                payment, reason='Marked failed by admin.',
                actor=f'admin:{request.user.username}',
            ):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request, f'{done} payment(s) marked failed. {skipped} skipped.',
            messages.SUCCESS if done else messages.WARNING,
        )


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(admin.ModelAdmin):
    list_display = ('payment', 'attempt_no', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('payment__provider_order_ref',)


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ('payment', 'old_status', 'new_status', 'actor', 'created_at')
    list_filter = ('new_status', 'created_at')
    search_fields = ('payment__provider_order_ref', 'actor')


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = (
        'refund_id', 'order', 'user', 'requested_amount',
        'approved_amount', 'status', 'requested_at',
    )
    list_filter = ('status', 'requested_at')
    search_fields = ('order__email', 'provider_refund_ref')
    readonly_fields = ('refund_id', 'requested_at', 'updated_at')
    actions = ['approve_refunds', 'complete_refunds', 'reject_refunds']

    @admin.action(description='Approve selected refunds (money is promised back)')
    def approve_refunds(self, request, queryset):
        done, skipped = 0, 0
        for refund in queryset:
            try:
                if approve_refund(refund, actor=f'admin:{request.user.username}'):
                    done += 1
                else:
                    skipped += 1
            except ValueError as exc:
                skipped += 1
                self.message_user(request, f'{refund.refund_id}: {exc}', messages.WARNING)
        self.message_user(
            request, f'{done} refund(s) approved. {skipped} skipped.',
            messages.SUCCESS if done else messages.WARNING,
        )

    @admin.action(description='Mark selected refunds as COMPLETED (money returned)')
    def complete_refunds(self, request, queryset):
        done, skipped = 0, 0
        for refund in queryset:
            if complete_refund(refund, actor=f'admin:{request.user.username}'):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request, f'{done} refund(s) completed. {skipped} skipped.',
            messages.SUCCESS if done else messages.WARNING,
        )

    @admin.action(description='Reject selected refunds')
    def reject_refunds(self, request, queryset):
        done, skipped = 0, 0
        for refund in queryset:
            if reject_refund(refund, actor=f'admin:{request.user.username}'):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request, f'{done} refund(s) rejected. {skipped} skipped.',
            messages.SUCCESS if done else messages.WARNING,
        )
