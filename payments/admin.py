"""Admin for payments (Phases 1, 4, 11).

Money never moves from this screen by hand. The payment and refund
statuses are read-only in the form: the only way to change them is
through the actions below, which go through the service layer, need
a customer-submitted transaction reference where one applies, and
log an audit event with the admin's username. The actions are
superuser-only — a staff account can look, but cannot move money.
Payment attempts and events are the audit trail itself, so they are
view-only: nobody can add, edit or delete them from admin.

Two actions need an input from the verifying admin, so they open an
intermediate form instead of acting at once: marking a payment paid
with the amount actually received (the service layer refuses a
mismatch), and completing a refund with the real refund reference
the bank or provider gave (left blank where there is none — a
reference is never invented).
"""

from decimal import Decimal

from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect, render
from django.urls import path, reverse

from .models import Payment, PaymentAttempt, PaymentEvent, Refund
from .services import (
    approve_refund,
    complete_refund,
    mark_payment_failed,
    mark_payment_paid,
    mark_refund_processing,
    mark_refund_under_review,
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


class _VerifyWithAmountForm(forms.Form):
    """One verified-amount field per selected payment.

    Pre-filled with the expected amount, so the admin only changes
    it when the amount actually received differs. The service layer
    refuses a mismatch, so a wrong entry never marks anything paid.
    """

    def __init__(self, payments, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for payment in payments:
            self.fields[f'amount_{payment.pk}'] = forms.DecimalField(
                max_digits=10, decimal_places=2,
                min_value=Decimal('0.01'),
                label=f'{payment.provider_order_ref} '
                      f'(expected ₹{payment.amount})',
                initial=payment.amount,
            )


class _CompleteRefundForm(forms.Form):
    """One refund-reference field per selected refund.

    Optional: the actual reference the bank or provider gave for the
    refund. Left blank where no real reference exists — a reference
    is never invented.
    """

    def __init__(self, refunds, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for refund in refunds:
            self.fields[f'ref_{refund.pk}'] = forms.CharField(
                max_length=200, required=False,
                label=f'{refund.refund_id} — '
                      f'₹{refund.approved_amount or refund.requested_amount} '
                      f'(refund reference, if the bank or provider gave one)',
            )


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
    actions = ['mark_paid_verified', 'mark_paid_with_amount', 'mark_failed']

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                'verify-with-amount/',
                self.admin_site.admin_view(self.verify_with_amount_view),
                name='payments_payment_verify_amount',
            ),
        ]
        return custom + urls

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            actions.pop('mark_paid_verified', None)
            actions.pop('mark_paid_with_amount', None)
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
            if payment.status in ('paid', 'failed', 'expired', 'cancelled', 'refunded', 'partially_refunded'):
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

    @admin.action(description='Mark selected as PAID with an entered verified amount')
    def mark_paid_with_amount(self, request, queryset):
        """Open the intermediate form to enter the amount received."""
        if _superuser_only(request, self):
            return
        ids = ','.join(
            str(pk) for pk in queryset.values_list('pk', flat=True))
        if not ids:
            self.message_user(
                request, 'No payments selected.', messages.WARNING)
            return
        url = reverse('admin:payments_payment_verify_amount')
        return redirect(f'{url}?ids={ids}')

    def verify_with_amount_view(self, request):
        """Intermediate form: enter the amount actually received.

        Superuser-only. Each payment is verified with its own
        entered amount; a mismatch is refused by the service layer
        and that payment is left waiting for verification.
        """
        if not request.user.is_superuser:
            self.message_user(
                request,
                'Only the site owner can do that. Ask the owner to '
                'complete this step.',
                messages.ERROR)
            return redirect('admin:payments_payment_changelist')
        ids = request.GET.get('ids', '')
        pks = [int(pk) for pk in ids.split(',') if pk.strip().isdigit()]
        payments = list(
            Payment.objects.filter(pk__in=pks).order_by('provider_order_ref'))
        if not payments:
            self.message_user(
                request, 'No payments selected.', messages.WARNING)
            return redirect('admin:payments_payment_changelist')
        if request.method == 'POST':
            form = _VerifyWithAmountForm(payments, request.POST)
            if form.is_valid():
                done, skipped = 0, 0
                for payment in payments:
                    if payment.status in ('paid', 'failed', 'expired', 'cancelled', 'refunded', 'partially_refunded'):
                        skipped += 1
                        continue
                    reference = (payment.customer_reference or '').strip()
                    if not reference:
                        skipped += 1
                        continue
                    amount = form.cleaned_data[f'amount_{payment.pk}']
                    try:
                        if mark_payment_paid(
                            payment, verified_reference=reference,
                            actor=f'admin:{request.user.username}',
                            verified_amount=amount,
                        ):
                            done += 1
                        else:
                            skipped += 1
                    except ValueError as exc:
                        skipped += 1
                        self.message_user(
                            request,
                            f'{payment.provider_order_ref}: {exc}',
                            messages.ERROR)
                self.message_user(
                    request,
                    f'{done} payment(s) marked paid. {skipped} skipped '
                    '(already final, no reference on file, or amount '
                    'did not match).',
                    messages.SUCCESS if done else messages.WARNING,
                )
                return redirect('admin:payments_payment_changelist')
        else:
            form = _VerifyWithAmountForm(payments)
        context = {
            **self.admin_site.each_context(request),
            'title': 'Mark as PAID with verified amount',
            'form': form,
            'payments': payments,
            'ids': ids,
            'opts': self.model._meta,
        }
        return render(
            request, 'admin/payments/verify_with_amount.html', context)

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
    actions = [
        'mark_under_review', 'approve_refunds', 'mark_processing',
        'complete_refunds', 'reject_refunds',
    ]

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                'complete-with-reference/',
                self.admin_site.admin_view(self.complete_with_reference_view),
                name='payments_refund_complete_with_reference',
            ),
        ]
        return custom + urls

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            for name in ('mark_under_review', 'approve_refunds',
                         'mark_processing', 'complete_refunds',
                         'reject_refunds'):
                actions.pop(name, None)
        return actions

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    @admin.action(description='Mark selected refunds as UNDER REVIEW')
    def mark_under_review(self, request, queryset):
        if _superuser_only(request, self):
            return
        done, skipped = 0, 0
        for refund in queryset:
            if mark_refund_under_review(
                refund, actor=f'admin:{request.user.username}',
            ):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request,
            f'{done} refund(s) under review. {skipped} skipped '
            '(not awaiting review).',
            messages.SUCCESS if done else messages.WARNING,
        )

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

    @admin.action(description='Mark selected refunds as PROCESSING (refund transfer started)')
    def mark_processing(self, request, queryset):
        if _superuser_only(request, self):
            return
        done, skipped = 0, 0
        for refund in queryset:
            if mark_refund_processing(
                refund, actor=f'admin:{request.user.username}',
            ):
                done += 1
            else:
                skipped += 1
        self.message_user(
            request,
            f'{done} refund(s) processing. {skipped} skipped '
            '(not approved).',
            messages.SUCCESS if done else messages.WARNING,
        )

    @admin.action(description='Mark selected refunds as COMPLETED (money returned)')
    def complete_refunds(self, request, queryset):
        """Open the intermediate form to enter the refund reference."""
        if _superuser_only(request, self):
            return
        ids = ','.join(
            str(pk) for pk in queryset.values_list('pk', flat=True))
        if not ids:
            self.message_user(
                request, 'No refunds selected.', messages.WARNING)
            return
        url = reverse('admin:payments_refund_complete_with_reference')
        return redirect(f'{url}?ids={ids}')

    def complete_with_reference_view(self, request):
        """Intermediate form: enter the real refund reference, if any.

        Superuser-only. The reference is the one the bank or provider
        gave for the refund; it is left blank where there is none.
        Completing the refund is what moves the money state — the
        reference itself is only a record.
        """
        if not request.user.is_superuser:
            self.message_user(
                request,
                'Only the site owner can do that. Ask the owner to '
                'complete this step.',
                messages.ERROR)
            return redirect('admin:payments_refund_changelist')
        ids = request.GET.get('ids', '')
        pks = [int(pk) for pk in ids.split(',') if pk.strip().isdigit()]
        refunds = list(
            Refund.objects.filter(pk__in=pks).order_by('requested_at'))
        if not refunds:
            self.message_user(
                request, 'No refunds selected.', messages.WARNING)
            return redirect('admin:payments_refund_changelist')
        if request.method == 'POST':
            form = _CompleteRefundForm(refunds, request.POST)
            if form.is_valid():
                done, skipped = 0, 0
                for refund in refunds:
                    provider_ref = (
                        form.cleaned_data[f'ref_{refund.pk}'] or '').strip()
                    if complete_refund(
                        refund, provider_refund_ref=provider_ref,
                        actor=f'admin:{request.user.username}',
                    ):
                        done += 1
                    else:
                        skipped += 1
                self.message_user(
                    request,
                    f'{done} refund(s) completed. {skipped} skipped.',
                    messages.SUCCESS if done else messages.WARNING,
                )
                return redirect('admin:payments_refund_changelist')
        else:
            form = _CompleteRefundForm(refunds)
        context = {
            **self.admin_site.each_context(request),
            'title': 'Mark refunds as COMPLETED',
            'form': form,
            'refunds': refunds,
            'ids': ids,
            'opts': self.model._meta,
        }
        return render(
            request, 'admin/payments/complete_refund.html', context)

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
