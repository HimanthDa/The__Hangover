"""Admin for payments (Phases 1, 4, 11).

Money never moves from this screen by hand. The payment and refund
statuses are read-only in the form: the only way to change them is
through the actions below, which go through the service layer, need
a customer-submitted transaction reference where one applies, and
log an audit event with the admin's username. The actions are
superuser-only — a staff account can look, but cannot move money.
Payment attempts and events are the audit trail itself, so they are
view-only: nobody can add, edit or delete them from admin.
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


def _superuser_only(request, admin_obj):
    """Refuse a money-moving action from a non-superuser."""
    if not request.user.is_superuser:
        admin_obj.message_user(
            request,
            'Only the site owner can do that. Ask the owner to '
            'complete this step.',
            messages.ERROR)
        return True
    return False


class PaymentAttemptInline(admin.TabularInline):
    model = PaymentAttempt
    extra = 0
    readonly_fields = ('attempt_no', 'status', 'created_at')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class PaymentEventInline(admin.TabularInline):
    model = PaymentEvent
    extra = 0
    readonly_fields = ('old_status', 'new_status', 'actor', 'note', 'created_at')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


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
    list_per_page = 25
    # status and refunded_amount are deliberately NOT editable here:
    # changing them by hand would bypass verification and the audit
    # trail. Use the actions below.
    readonly_fields = (
        'uuid', 'provider_order_ref', 'verified_reference',
        'verified_amount', 'verified_by', 'amount',
        'currency', 'status', 'refunded_amount', 'created_at', 'paid_at',
        'updated_at',
    )
    inlines = [PaymentAttemptInline, PaymentEventInline]
    actions = ['mark_paid_verified', 'mark_failed']

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            actions.pop('mark_paid_verified', None)
            actions.pop('mark_failed', None)
        return actions

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    @admin.action(description='Mark selected as PAID (verified via submitted UTR)')
    def mark_paid_verified(self, request, queryset):
        if _superuser_only(request, self):
            return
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
        if _superuser_only(request, self):
            return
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
    readonly_fields = ('payment', 'attempt_no', 'status', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ('payment', 'old_status', 'new_status', 'actor', 'created_at')
    list_filter = ('new_status', 'created_at')
    search_fields = ('payment__provider_order_ref', 'actor')
    readonly_fields = ('payment', 'old_status', 'new_status', 'actor', 'note', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = (
        'refund_id', 'order', 'user', 'requested_amount',
        'approved_amount', 'status', 'requested_at',
    )
    list_filter = ('status', 'requested_at')
    search_fields = ('order__email', 'provider_refund_ref')
    list_per_page = 25
    # status and approved_amount are read-only: refunds move only
    # through the actions below, which enforce the balance rules and
    # log an audit event.
    readonly_fields = (
        'refund_id', 'status', 'approved_amount',
        'requested_at', 'updated_at',
    )
    actions = ['approve_refunds', 'complete_refunds', 'reject_refunds']

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            for name in ('approve_refunds', 'complete_refunds', 'reject_refunds'):
                actions.pop(name, None)
        return actions

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    @admin.action(description='Approve selected refunds (money is promised back)')
    def approve_refunds(self, request, queryset):
        if _superuser_only(request, self):
            return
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
        if _superuser_only(request, self):
            return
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
        if _superuser_only(request, self):
            return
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
