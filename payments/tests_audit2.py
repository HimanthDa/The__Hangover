"""Second-audit Phase 2 tests: UTR validation, the 'submitted' payment
state, verified amount/recorder, duplicate and repeat protection, and
the late-payment double-charge guard.
"""

from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from payments.forms import ManualVerificationForm
from payments.models import Payment, PaymentEvent
from payments.services import (
    create_payment_for_order,
    mark_payment_failed,
    mark_payment_paid,
    request_manual_verification,
)
from products.models import Category, Product

from .tests import _add_to_cart, _checkout, _checkout_data


def _make_cola():
    cat = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
    return Product.objects.create(
        category=cat, name='Test Cola', slug='test-cola',
        brand='Test Cola Co', price=99, description='Cola',
    )


class UtrFormTests(TestCase):
    def test_valid_12_digit_utr_passes(self):
        form = ManualVerificationForm(
            {'customer_reference': '123456789012'})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['customer_reference'],
                         '123456789012')

    def test_whitespace_is_stripped(self):
        form = ManualVerificationForm(
            {'customer_reference': ' 1234 5678 9012 '})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['customer_reference'],
                         '123456789012')

    def test_short_utr_rejected(self):
        form = ManualVerificationForm(
            {'customer_reference': '12345678901'})
        self.assertFalse(form.is_valid())
        self.assertIn('12-digit', form.errors['customer_reference'][0])

    def test_letters_rejected(self):
        form = ManualVerificationForm(
            {'customer_reference': 'UTR1234567890'})
        self.assertFalse(form.is_valid())

    def test_empty_rejected(self):
        form = ManualVerificationForm({'customer_reference': '   '})
        self.assertFalse(form.is_valid())


class SubmittedStateTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cola = _make_cola()

    def test_repeat_submission_rejected(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        with self.assertRaisesMessage(ValueError, 'already been submitted'):
            request_manual_verification(
                payment, '123456789012', actor='guest')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'submitted')

    def test_invalid_utr_shows_specific_error(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        response = self.client.post(
            reverse('payments:submit_reference', args=[payment.uuid]),
            {'customer_reference': 'ABC'},
        )
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')
        messages = list(response.wsgi_request._messages)
        self.assertTrue(any('12-digit' in str(m) for m in messages))

    def test_submitted_payment_does_not_expire(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        payment.expires_at = timezone.now() - timedelta(minutes=1)
        payment.save(update_fields=['expires_at'])
        payment.refresh_from_db()
        self.assertFalse(payment.is_expired)

    def test_retry_blocked_while_submitted(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        same = create_payment_for_order(payment.order)
        self.assertEqual(same.pk, payment.pk)
        self.assertEqual(Payment.objects.count(), 1)

    def test_submitted_page_shows_reference_and_warning(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('123456789012', content)
        self.assertIn('pending verification', content.lower())
        self.assertIn('Do not pay again', content)
        self.assertIn('Check Verification Status', content)

    def test_failed_page_has_accurate_wording(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        mark_payment_failed(payment, reason='Bank declined.', actor='demo')
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn('You have not been charged for this attempt',
                         content)
        self.assertNotIn('will not charge you twice', content)
        self.assertIn('check the transaction status in your UPI',
                         content)


class VerifiedPaymentRecordTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cola = _make_cola()

    def test_verify_records_amount_and_verifier(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        self.assertTrue(mark_payment_paid(
            payment, verified_reference='123456789012',
            actor='admin:owner',
        ))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.verified_amount, Decimal('99.00'))
        self.assertEqual(payment.verified_by, 'admin:owner')
        self.assertIsNotNone(payment.paid_at)

    def test_verify_rejects_wrong_amount(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        with self.assertRaisesMessage(ValueError, 'does not match'):
            mark_payment_paid(
                payment, verified_reference='123456789012',
                actor='admin:owner', verified_amount=Decimal('50.00'),
            )
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_verify_cancels_other_open_sessions(self):
        _checkout(self.client, self.cola)
        first = Payment.objects.get()
        # A second session for the same order (e.g. created before the
        # first was verified) must not be able to collect money too.
        second = Payment.objects.create(
            order=first.order, amount=Decimal('99.00'),
            provider_order_ref='THG-TEST-SECOND', status='pending',
            expires_at=timezone.now() + timedelta(minutes=30),
        )
        self.assertTrue(mark_payment_paid(
            first, verified_reference='123456789012', actor='admin:owner',
        ))
        second.refresh_from_db()
        self.assertEqual(second.status, 'cancelled')
        event = PaymentEvent.objects.filter(
            payment=second, new_status='cancelled').first()
        self.assertIsNotNone(event)


class ReconcileSubmittedTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cola = _make_cola()

    def test_reconcile_lists_submitted_payments(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        request_manual_verification(payment, '123456789012', actor='guest')
        out = StringIO()
        call_command('reconcile_payments', stdout=out)
        self.assertIn(payment.provider_order_ref, out.getvalue())
        self.assertIn('awaiting manual verification', out.getvalue())
