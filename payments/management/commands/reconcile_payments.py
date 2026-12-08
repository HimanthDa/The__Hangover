"""
Reconcile payments: expire stale payment sessions and report the
payments that still need a human decision.

Run on a schedule (for example daily) and after any provider outage:

    python manage.py reconcile_payments

This command never marks a payment paid. Payments awaiting manual
verification are listed, not auto-resolved.
"""

from django.core.management.base import BaseCommand

from payments.models import Payment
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
            status='processing',
        ).values_list('provider_order_ref', flat=True)
        self.stdout.write(f'Expired stale payments: {expired}')
        for status, count in counts.items():
            self.stdout.write(f'  {status}: {count}')
        if awaiting:
            self.stdout.write(
                'Payments awaiting manual verification (processing):'
            )
            for ref in awaiting:
                self.stdout.write(f'  - {ref}')
        else:
            self.stdout.write('No payments awaiting manual verification.')
