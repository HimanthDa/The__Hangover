"""
Reconcile payments: expire stale payment sessions and report the
payments and refunds that still need a human decision.

Run on a schedule (for example daily) and after any provider outage:

    python manage.py reconcile_payments

This command never marks a payment paid and never moves refund money.
Payments awaiting manual verification, failed payments, verifications
stuck for more than a day, and refunds awaiting review are listed,
not auto-resolved.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from payments.models import Payment, Refund
from payments.services import expire_stale_payments


class Command(BaseCommand):
    help = 'Expire stale payment sessions and report payments needing attention.'

    def handle(self, *args, **options):
        expired = expire_stale_payments()
        counts = {
            status: Payment.objects.filter(status=status).count()
            for status, _ in Payment._meta.get_field('status').choices
        }
        awaiting = Payment.objects.filter(
            status__in=('submitted', 'processing'),
        ).values_list('provider_order_ref', flat=True)
        failed = Payment.objects.filter(
            status='failed',
        ).values_list('provider_order_ref', 'failure_reason')
        stuck_since = timezone.now() - timedelta(hours=24)
        stuck = Payment.objects.filter(
            status__in=('submitted', 'processing'),
            verification_requested_at__lt=stuck_since,
        ).values_list('provider_order_ref', flat=True)
        refunds_open = Refund.objects.filter(
            status__in=('requested', 'under_review'),
        ).values_list('payment__provider_order_ref', 'requested_amount', 'status')

        self.stdout.write(f'Expired stale payments: {expired}')
        for status, count in counts.items():
            self.stdout.write(f'  {status}: {count}')
        if awaiting:
            self.stdout.write(
                'Payments awaiting manual verification '
                '(submitted / processing):'
            )
            for ref in awaiting:
                self.stdout.write(f'  - {ref}')
        else:
            self.stdout.write('No payments awaiting manual verification.')
        if stuck:
            self.stdout.write(
                'Verifications stuck over 24 hours (check with the customer):'
            )
            for ref in stuck:
                self.stdout.write(f'  - {ref}')
        if failed:
            self.stdout.write('Failed payments (review before retrying the customer):')
            for ref, reason in failed:
                self.stdout.write(f'  - {ref}: {reason or "no reason recorded"}')
        else:
            self.stdout.write('No failed payments.')
        if refunds_open:
            self.stdout.write('Refunds awaiting review:')
            for ref, amount, status in refunds_open:
                self.stdout.write(f'  - {ref}: Rs. {amount} ({status})')
        else:
            self.stdout.write('No refunds awaiting review.')
