"""Tests for the payments app: the verified payment lifecycle.

The core guarantee under test: a customer can never mark an unpaid
order as paid by clicking a button. Only a verified payment
(simulated in demo mode, or admin-verified against a real reference)
moves an order to confirmed.
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from orders.models import Order
from payments.models import Payment, PaymentEvent
from products.models import Category, Product


def _checkout_data(dob='2000-01-01'):
    return {
        'email': 'buyer@example.com',
        'first_name': 'Test',
        'last_name': 'Buyer',
        'address': '1 Test Street',
        'city': 'Ludhiana',
        'state': 'Punjab',
        'postal_code': '141001',
        'country': 'INDIA',
        'phone': '9876543210',
        'date_of_birth': dob,
    }


def _add_to_cart(client, product):
    response = client.post(
        reverse('cart:add', args=[product.id]), {'quantity': '1'},
    )
    assert response.status_code == 302, response.status_code
    return response


def _checkout(client, product, dob='2000-01-01'):
    # Checkout is blocked for PINs no delivery zone covers, so the
    # shared test helper makes sure a zone covers the test PIN. The
    # zone charges no fee, so payment and refund amounts stay equal
    # to the product prices the tests assert.
    from delivery.models import DeliveryZone
    DeliveryZone.objects.get_or_create(
        name='Test Zone',
        defaults={'pin_prefixes': '141, 142', 'delivery_fee': 0},
    )
    _add_to_cart(client, product)
    return client.post(reverse('orders:checkout'), _checkout_data(dob))


class PaymentFlowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_wine = Category.objects.create(name='Wines', slug='wines')
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.wine = Product.objects.create(
            category=self.cat_wine, name='Test Red', slug='test-red',
            brand='Test Vineyard', price=999, description='Red wine',
            alcohol_percentage=13.0, is_restricted=True,
        )
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def _add_to_cart(self, product):
        response = self.client.post(
            reverse('cart:add', args=[product.id]), {'quantity': '1'},
        )
        self.assertEqual(response.status_code, 302)

    def _checkout(self, product, dob='2000-01-01'):
        # Checkout is blocked for PINs no delivery zone covers.
        from delivery.models import DeliveryZone
        DeliveryZone.objects.get_or_create(
            name='Test Zone',
            defaults={'pin_prefixes': '141, 142', 'delivery_fee': 0},
        )
        self._add_to_cart(product)
        return self.client.post(reverse('orders:checkout'), _checkout_data(dob))

    def test_checkout_creates_payment_and_awaiting_order(self):
        response = self._checkout(self.cola)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.status, 'awaiting_payment')
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(payment.amount, order.total)
        self.assertTrue(payment.provider_order_ref.startswith('THG-'))
        self.assertEqual(response.url, reverse('payments:pay', args=[payment.uuid]))

    def test_old_confirmation_url_cannot_mark_paid(self):
        self._checkout(self.cola)
        order = Order.objects.get()
        response = self.client.post(
            reverse('orders:confirmation', args=[order.id]), follow=True,
        )
        order.refresh_from_db()
        self.assertNotEqual(order.status, 'confirmed')
        self.assertEqual(order.status, 'awaiting_payment')
        self.assertFalse(Payment.objects.filter(status='paid').exists())

    def test_check_status_never_marks_paid(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        response = self.client.post(
            reverse('payments:check_status', args=[payment.uuid]),
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(response.status_code, 302)

    def test_demo_simulate_success_marks_paid_once(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        order = payment.order
        url = reverse('payments:simulate', args=[payment.uuid])
        self.client.post(url, {'outcome': 'success'})
        self.client.post(url, {'outcome': 'success'})
        payment.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(
            PaymentEvent.objects.filter(
                payment=payment, new_status='paid',
            ).count(), 1,
        )

    def test_demo_simulate_failed_keeps_order_awaiting(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'failed'},
        )
        payment.refresh_from_db()
        payment.order.refresh_from_db()
        self.assertEqual(payment.status, 'failed')
        self.assertEqual(payment.order.status, 'awaiting_payment')

    @override_settings(PAYMENTS_MODE='production')
    def test_simulation_disabled_in_production(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        response = self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'},
        )
        self.assertEqual(response.status_code, 404)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_submit_reference_moves_to_submitted_not_paid(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        response = self.client.post(
            reverse('payments:submit_reference', args=[payment.uuid]),
            {'customer_reference': '123456789012'},
        )
        payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(payment.status, 'submitted')
        self.assertEqual(payment.customer_reference, '123456789012')
        self.assertEqual(payment.order.status, 'awaiting_payment')

    def test_receipt_requires_paid(self):
        self._checkout(self.cola)
        order = Order.objects.get()
        receipt_url = reverse('orders:receipt', args=[order.id])
        response = self.client.get(receipt_url)
        self.assertNotEqual(response.status_code, 200)
        payment = Payment.objects.get()
        self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'},
        )
        response = self.client.get(receipt_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'DEMO-')

    def test_receipt_ownership(self):
        self._checkout(self.cola)
        order = Order.objects.get()
        payment = Payment.objects.get()
        self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'},
        )
        receipt_url = reverse('orders:receipt', args=[order.id])
        # The guest session that created the order can see it.
        response = self.client.get(receipt_url)
        self.assertEqual(response.status_code, 200)
        # A different logged-in user cannot.
        other = User.objects.create_user(username='other', password='pass1234')
        self.client.force_login(other)
        response = self.client.get(receipt_url)
        self.assertNotEqual(response.status_code, 200)
        # A fresh anonymous session cannot either.
        fresh = Client()
        response = fresh.get(receipt_url)
        self.assertNotEqual(response.status_code, 200)

    def test_payment_history_shows_only_own_payments(self):
        alice = User.objects.create_user(
            username='alice', email='alice@example.com', password='pass1234',
        )
        bob = User.objects.create_user(
            username='bob', email='bob@example.com', password='pass1234',
        )
        self.client.force_login(alice)
        self._checkout(self.cola)
        alice_payment = Payment.objects.get()
        self.client.force_login(bob)
        response = self.client.get(reverse('payments:history'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, alice_payment.provider_order_ref)

    def test_underage_wine_checkout_still_blocked(self):
        # Phase 1: a wine cannot even enter the cart, so checkout is
        # never reached — for an underage date of birth or any other.
        # The cart add is refused, the empty cart sends checkout back
        # to the cart page, and no order or payment is created.
        response = self._checkout(self.wine, dob='2010-01-01')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('cart:cart'))
        self.assertEqual(Order.objects.count(), 0)
        self.assertFalse(Payment.objects.exists())

    def test_payment_references_are_unique(self):
        self._checkout(self.cola)
        first = Payment.objects.get()
        self._add_to_cart(self.cola)
        self.client.post(reverse('orders:checkout'), _checkout_data())
        payments = list(Payment.objects.order_by('id'))
        self.assertEqual(len(payments), 2)
        self.assertNotEqual(
            payments[0].provider_order_ref,
            payments[1].provider_order_ref,
        )
        self.assertIn(first.provider_order_ref,
                      [p.provider_order_ref for p in payments])


from decimal import Decimal

from django.core.management import call_command
from io import StringIO

from payments.models import Refund
from payments.services import (
    apply_provider_success,
    approve_refund,
    complete_refund,
    fail_refund,
    refundable_balance,
    reject_refund,
    request_manual_verification,
    request_refund,
)


def _paid_payment_for(testcase, product):
    """Checkout + simulated success; returns the (order, payment) just made."""
    _checkout(testcase.client, product)
    order = Order.objects.order_by('-id').first()
    payment = Payment.objects.filter(order=order).order_by('-id').first()
    testcase.client.post(
        reverse('payments:simulate', args=[payment.uuid]),
        {'outcome': 'success'},
    )
    payment.refresh_from_db()
    order.refresh_from_db()
    return order, payment


class RefundServiceTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.user = User.objects.create_user(username='buyer', password='x')
        self.client.force_login(self.user)

    def test_request_full_refund(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('99'), 'Damaged bottle')
        self.assertEqual(refund.status, 'requested')
        self.assertEqual(refund.requested_amount, Decimal('99'))
        payment.refresh_from_db()
        # A request moves no money and does not change the payment.
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.refunded_amount, Decimal('0'))

    def test_request_partial_refund(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('40'), 'Wrong item')
        self.assertEqual(refund.status, 'requested')
        self.assertEqual(refundable_balance(payment), Decimal('99'))

    def test_request_over_balance_rejected(self):
        _, payment = _paid_payment_for(self, self.cola)
        with self.assertRaises(ValueError):
            request_refund(payment, self.user, Decimal('100'), 'Too much')
        self.assertFalse(Refund.objects.exists())

    def test_second_open_request_rejected(self):
        _, payment = _paid_payment_for(self, self.cola)
        request_refund(payment, self.user, Decimal('40'), 'First')
        with self.assertRaises(ValueError):
            request_refund(payment, self.user, Decimal('10'), 'Second')
        self.assertEqual(Refund.objects.count(), 1)

    def test_request_on_unpaid_payment_rejected(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        with self.assertRaises(ValueError):
            request_refund(payment, self.user, Decimal('10'), 'Not paid yet')

    def test_approve_partial_then_rest(self):
        _, payment = _paid_payment_for(self, self.cola)
        first = request_refund(payment, self.user, Decimal('40'), 'Part 1')
        self.assertTrue(approve_refund(first, actor='admin:test'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'partially_refunded')
        self.assertEqual(payment.refunded_amount, Decimal('40'))
        self.assertEqual(refundable_balance(payment), Decimal('59'))
        second = request_refund(payment, self.user, Decimal('59'), 'Part 2')
        self.assertTrue(approve_refund(second, actor='admin:test'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'refunded')
        self.assertEqual(payment.refunded_amount, Decimal('99'))
        self.assertTrue(complete_refund(second, actor='admin:test'))
        second.refresh_from_db()
        self.assertEqual(second.status, 'completed')

    def test_approve_above_balance_rejected(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('40'), 'Part')
        with self.assertRaises(ValueError):
            approve_refund(refund, amount=Decimal('100'), actor='admin:test')

    def test_reject_leaves_payment_unchanged(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('40'), 'Nope')
        self.assertTrue(reject_refund(refund, actor='admin:test'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.refunded_amount, Decimal('0'))
        # A new request is allowed once the old one is closed.
        request_refund(payment, self.user, Decimal('10'), 'Again')
        self.assertEqual(Refund.objects.count(), 2)

    def test_complete_requires_approval(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('40'), 'Part')
        self.assertFalse(complete_refund(refund, actor='admin:test'))

    def test_fail_refund_releases_balance(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(payment, self.user, Decimal('40'), 'Part')
        approve_refund(refund, actor='admin:test')
        self.assertTrue(fail_refund(refund, actor='admin:test'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.refunded_amount, Decimal('0'))
        self.assertEqual(refundable_balance(payment), Decimal('99'))


class ProviderSuccessTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_wrong_amount_rejected(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        with self.assertRaises(ValueError):
            apply_provider_success(payment, 'PROV-1', Decimal('50'), 'INR')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_wrong_currency_rejected(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        with self.assertRaises(ValueError):
            apply_provider_success(payment, 'PROV-1', Decimal('99'), 'USD')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_correct_success_marks_paid_once(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        self.assertTrue(
            apply_provider_success(payment, 'PROV-1', Decimal('99'), 'INR')
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.verified_reference, 'PROV-1')
        self.assertEqual(payment.provider_payment_ref, 'PROV-1')
        # A duplicate success notification changes nothing.
        self.assertFalse(
            apply_provider_success(payment, 'PROV-1', Decimal('99'), 'INR')
        )
        paid_events = PaymentEvent.objects.filter(
            payment=payment, new_status='paid',
        ).count()
        self.assertEqual(paid_events, 1)


class DuplicateUtrTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_same_utr_on_two_payments_is_rejected(self):
        _checkout(self.client, self.cola)
        first = Payment.objects.get()
        request_manual_verification(first, '123456789012', actor='guest')
        first.refresh_from_db()
        self.assertEqual(first.status, 'submitted')
        _add_to_cart(self.client, self.cola)
        self.client.post(reverse('orders:checkout'), _checkout_data())
        second = Payment.objects.exclude(pk=first.pk).get()
        with self.assertRaisesMessage(ValueError, 'already submitted'):
            request_manual_verification(
                second, '123456789012', actor='guest')
        second.refresh_from_db()
        self.assertEqual(second.status, 'pending')
        self.assertEqual(second.customer_reference, '')
        # The rejected attempt is still visible in the audit trail.
        flagged = PaymentEvent.objects.filter(
            payment=second, note__icontains='duplicate',
        ).first()
        self.assertIsNotNone(flagged)


class FailedPaymentRetryTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_failed_payment_can_start_a_new_attempt(self):
        _checkout(self.client, self.cola)
        order = Order.objects.get()
        first = Payment.objects.get()
        self.client.post(
            reverse('payments:simulate', args=[first.uuid]),
            {'outcome': 'failed'},
        )
        first.refresh_from_db()
        self.assertEqual(first.status, 'failed')
        response = self.client.get(reverse('orders:confirmation', args=[order.id]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Payment.objects.count(), 2)
        second = Payment.objects.exclude(pk=first.pk).get()
        self.assertEqual(second.status, 'pending')
        self.assertNotEqual(second.uuid, first.uuid)
        self.assertIn(str(second.uuid), response.url)


class RefundViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.user = User.objects.create_user(username='buyer', password='x')
        self.client.force_login(self.user)

    def test_request_refund_page_and_submit(self):
        _, payment = _paid_payment_for(self, self.cola)
        url = reverse('payments:request_refund', args=[payment.uuid])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '99')
        response = self.client.post(url, {'amount': '40.00', 'reason': 'Damaged'})
        self.assertRedirects(response, reverse('payments:refunds'))
        self.assertEqual(Refund.objects.count(), 1)
        self.assertEqual(Refund.objects.get().requested_amount, Decimal('40'))

    def test_request_over_balance_shows_error(self):
        _, payment = _paid_payment_for(self, self.cola)
        url = reverse('payments:request_refund', args=[payment.uuid])
        response = self.client.post(url, {'amount': '150.00', 'reason': 'Too much'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Refund.objects.count(), 0)

    def test_refund_list_shows_only_own_refunds(self):
        _, payment = _paid_payment_for(self, self.cola)
        request_refund(payment, self.user, Decimal('10'), 'Mine')
        other = User.objects.create_user(username='other', password='x')
        self.client.force_login(other)
        response = self.client.get(reverse('payments:refunds'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, payment.provider_order_ref)

    def test_guest_can_request_refund(self):
        # A fresh anonymous client: no logged-in user attaches to the order.
        anon = Client()
        _checkout(anon, self.cola)
        payment = Payment.objects.get()
        anon.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'},
        )
        url = reverse('payments:request_refund', args=[payment.uuid])
        response = anon.post(url, {'amount': '25.00', 'reason': 'Guest refund'})
        self.assertEqual(response.status_code, 302)
        self.assertIn(str(payment.uuid), response.url)
        self.assertEqual(Refund.objects.count(), 1)


class ReconcileCommandTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.user = User.objects.create_user(username='buyer', password='x')

    def test_reconcile_lists_failed_payments_and_open_refunds(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'failed'},
        )
        _, paid = _paid_payment_for(self, self.cola)
        request_refund(paid, self.user, Decimal('20'), 'Check')
        out = StringIO()
        call_command('reconcile_payments', stdout=out)
        text = out.getvalue()
        self.assertIn('Failed payments', text)
        self.assertIn('Refunds awaiting review', text)


class LegacyWineOrderPaymentTests(TestCase):
    """Phase 1: an order placed before wines became demo-only keeps
    working — its payment page still renders the demo payment, and a
    fresh demo session can still be created for it when the old one
    has expired. Nothing here creates a NEW wine order."""

    def setUp(self):
        self.client = Client()
        self.cat_wine = Category.objects.create(name='Wines', slug='wines')
        self.wine = Product.objects.create(
            category=self.cat_wine, name='Test Red', slug='test-red',
            brand='Test Vineyard', price=999, description='Red wine',
            alcohol_percentage=13.0, is_restricted=True,
        )
        from datetime import timedelta
        from django.utils import timezone
        from orders.models import OrderItem
        from payments.services import create_payment_for_order
        self.order = Order.objects.create(
            first_name='Test', last_name='Buyer',
            email='buyer@example.com', phone='9876543210',
            address='1 Test Street', city='Ludhiana', state='Punjab',
            country='INDIA', postal_code='141001',
            subtotal=Decimal('999'), delivery_fee=0,
            total=Decimal('999'), status='awaiting_payment')
        OrderItem.objects.create(
            order=self.order, product=self.wine,
            product_name='Test Red', quantity=1, price=Decimal('999'))
        # The legacy order's existing demo payment, as checkout
        # would have created it before Phase 1.
        self.payment = Payment.objects.create(
            order=self.order, amount=Decimal('999'), currency='INR',
            method='demo', provider='demo',
            provider_order_ref='THG-20261209-000001',
            status='pending',
            expires_at=timezone.now() + timedelta(minutes=30))
        session = self.client.session
        session['my_order_ids'] = [self.order.id]
        session.save()
        # Signed-cookie sessions: the client's cookie must be
        # updated to the new signed key, or the next request sees
        # an empty session and the guest cannot view the order.
        from django.conf import settings
        self.client.cookies[settings.SESSION_COOKIE_NAME] = (
            session.session_key)

    def test_legacy_wine_order_payment_page_renders_demo(self):
        response = self.client.get(
            reverse('payments:pay', args=[self.payment.uuid]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Demo QR', content)
        self.assertIn('Simulate successful payment', content)
        self.assertIn('Test Red', content)

    def test_legacy_wine_order_can_get_a_fresh_demo_session(self):
        from payments.services import create_payment_for_order
        self.payment.status = 'failed'
        self.payment.save()
        fresh = create_payment_for_order(self.order)
        self.assertEqual(fresh.status, 'pending')
        self.assertEqual(fresh.method, 'demo')
        response = self.client.get(
            reverse('payments:pay', args=[fresh.uuid]))
        self.assertEqual(response.status_code, 200)


# ----------------------------------------------------------------------
# Phases 2/3/4 (third audit, Dec 2026): UTR correction, refund pay-page
# states, verification wording, admin verified amount, double-payment
# path, live refund states, UTR uniqueness, refund references, guest
# refund visibility.
# ----------------------------------------------------------------------

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import override_settings

from payments.models import PAYMENT_STATUSES, REFUND_STATUSES
from payments.services import (
    correct_customer_reference,
    mark_payment_failed,
    mark_payment_paid,
    mark_refund_processing,
    mark_refund_under_review,
)


def _submitted_payment_for(testcase, product, utr='123456789012'):
    """Checkout + UTR submission; returns the (order, payment)."""
    _checkout(testcase.client, product)
    order = Order.objects.order_by('-id').first()
    payment = Payment.objects.filter(order=order).order_by('-id').first()
    request_manual_verification(payment, utr, actor='guest')
    payment.refresh_from_db()
    return order, payment


def _make_direct_order(total=99):
    """An order made directly (no checkout), for multi-payment tests."""
    return Order.objects.create(
        first_name='Test', last_name='Buyer',
        email='buyer@example.com', phone='9876543210',
        address='1 Test Street', city='Ludhiana', state='Punjab',
        country='INDIA', postal_code='141001',
        subtotal=Decimal(total), delivery_fee=0,
        total=Decimal(total), status='awaiting_payment')


def _make_direct_payment(order, ref, status='pending', **kwargs):
    kwargs.setdefault('amount', order.total)
    return Payment.objects.create(
        order=order, amount=kwargs.pop('amount'),
        provider_order_ref=ref, status=status, **kwargs)


class UtrCorrectionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_correct_submitted_utr_works_and_keeps_original(self):
        _, payment = _submitted_payment_for(self, self.cola)
        self.assertEqual(payment.customer_reference, '123456789012')
        self.assertTrue(correct_customer_reference(
            payment, '  9999 8888 7777 ', actor='guest'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'submitted')
        self.assertEqual(payment.customer_reference, '999988887777')
        # The original reference stays in the audit trail.
        event = PaymentEvent.objects.filter(
            payment=payment, note__icontains='UTR corrected').first()
        self.assertIsNotNone(event)
        self.assertIn('123456789012', event.note)
        self.assertIn('999988887777', event.note)
        attempt = payment.attempts.order_by('-attempt_no').first()
        self.assertIn('123456789012', attempt.note)
        self.assertIn('999988887777', attempt.note)

    def test_correct_with_duplicate_utr_rejected(self):
        _, first = _submitted_payment_for(self, self.cola, '111111111111')
        _add_to_cart(self.client, self.cola)
        self.client.post(reverse('orders:checkout'), _checkout_data())
        second = Payment.objects.exclude(pk=first.pk).get()
        request_manual_verification(second, '222222222222', actor='guest')
        with self.assertRaisesMessage(ValueError, 'Duplicate reference'):
            correct_customer_reference(second, '111111111111', actor='guest')
        second.refresh_from_db()
        self.assertEqual(second.customer_reference, '222222222222')

    def test_correct_with_bad_format_rejected(self):
        _, payment = _submitted_payment_for(self, self.cola)
        with self.assertRaisesMessage(ValueError, '12-digit'):
            correct_customer_reference(payment, 'ABC', actor='guest')
        payment.refresh_from_db()
        self.assertEqual(payment.customer_reference, '123456789012')

    def test_correct_same_reference_rejected(self):
        _, payment = _submitted_payment_for(self, self.cola)
        with self.assertRaisesMessage(ValueError, 'already the submitted'):
            correct_customer_reference(
                payment, '123456789012', actor='guest')

    def test_correct_paid_payment_rejected(self):
        _, payment = _paid_payment_for(self, self.cola)
        with self.assertRaisesMessage(ValueError, 'only be corrected'):
            correct_customer_reference(
                payment, '999988887777', actor='guest')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.verified_reference, 'DEMO-' + str(payment.uuid))

    def test_correct_pending_payment_rejected(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        with self.assertRaisesMessage(ValueError, 'only be corrected'):
            correct_customer_reference(
                payment, '999988887777', actor='guest')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')
        self.assertEqual(payment.customer_reference, '')

    def test_correct_via_view(self):
        _, payment = _submitted_payment_for(self, self.cola)
        url = reverse('payments:correct_reference', args=[payment.uuid])
        response = self.client.post(
            url, {'customer_reference': '999988887777'}, follow=True)
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.customer_reference, '999988887777')
        content = response.content.decode()
        self.assertIn('999988887777', content)
        self.assertIn('Reference corrected', content)
        self.assertIn('Correct it', content)

    def test_submitted_page_shows_correction_form(self):
        _, payment = _submitted_payment_for(self, self.cola)
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Correct it')
        self.assertContains(response, 'correct-reference')


class DoublePaymentTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_second_utr_on_open_session_blocked_after_order_paid(self):
        order, paid = _paid_payment_for(self, self.cola)
        second = _make_direct_payment(
            order, 'THG-20261209-000099', status='pending')
        with self.assertRaisesMessage(
                ValueError, 'already has a verified payment'):
            request_manual_verification(
                second, '222222222222', actor='guest')
        second.refresh_from_db()
        self.assertEqual(second.status, 'pending')
        self.assertEqual(second.customer_reference, '')
        paid.refresh_from_db()
        self.assertEqual(paid.status, 'paid')

    def test_second_utr_view_blocked_with_support_message(self):
        order, paid = _paid_payment_for(self, self.cola)
        second = _make_direct_payment(
            order, 'THG-20261209-000099', status='pending')
        response = self.client.post(
            reverse('payments:submit_reference', args=[second.uuid]),
            {'customer_reference': '222222222222'}, follow=True)
        self.assertContains(response, 'already has a verified payment')
        self.assertContains(response, 'support@thehangover.in')
        second.refresh_from_db()
        self.assertEqual(second.status, 'pending')

    def test_confirmation_url_never_opens_new_session_for_paid_order(self):
        order, paid = _paid_payment_for(self, self.cola)
        # A later cancelled session exists (e.g. cancelled when the
        # order was confirmed through the paid one).
        _make_direct_payment(
            order, 'THG-20261209-000098', status='cancelled')
        count_before = Payment.objects.filter(order=order).count()
        response = self.client.get(
            reverse('orders:confirmation', args=[order.id]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(str(paid.uuid), response.url)
        self.assertEqual(
            Payment.objects.filter(order=order).count(), count_before)

    def test_reconcile_flags_double_submitted_paid_order(self):
        order = _make_direct_order()
        first = _make_direct_payment(
            order, 'THG-20261209-000101', status='submitted',
            customer_reference='111111111111')
        _make_direct_payment(
            order, 'THG-20261209-000102', status='paid',
            customer_reference='222222222222',
            verified_reference='222222222222')
        out = StringIO()
        call_command('reconcile_payments', stdout=out)
        text = out.getvalue()
        self.assertIn('more than one submitted/verified payment', text)
        self.assertIn(f'order #{order.id}', text)
        self.assertIn('THG-20261209-000101 (submitted)', text)
        self.assertIn('THG-20261209-000102 (paid)', text)

    def test_reconcile_reports_no_double_payment_when_clean(self):
        _checkout(self.client, self.cola)
        out = StringIO()
        call_command('reconcile_payments', stdout=out)
        self.assertIn(
            'No orders with more than one submitted/verified payment.',
            out.getvalue())


class PayPageRefundStateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.user = User.objects.create_user(username='buyer', password='<redacted>')
        self.client.force_login(self.user)

    def _refunded_payment(self, amount):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.user, Decimal(amount), 'Damaged bottle')
        approve_refund(refund, actor='admin:owner')
        complete_refund(
            refund, provider_refund_ref='BANK-REF-123',
            actor='admin:owner')
        payment.refresh_from_db()
        return payment, refund

    def test_fully_refunded_pay_page_shows_refund_not_payment_form(self):
        payment, _ = self._refunded_payment('99')
        self.assertEqual(payment.status, 'refunded')
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Payment refunded', content)
        self.assertIn('BANK-REF-123', content)
        self.assertNotIn('Submit for Verification', content)
        self.assertNotIn('Simulate successful payment', content)
        self.assertNotIn('Demo QR', content)
        self.assertNotIn('Pay with any UPI app', content)

    def test_partially_refunded_pay_page_shows_refund_and_remainder(self):
        payment, _ = self._refunded_payment('40')
        self.assertEqual(payment.status, 'partially_refunded')
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('partially refunded', content)
        self.assertIn('BANK-REF-123', content)
        self.assertNotIn('Submit for Verification', content)
        self.assertNotIn('Simulate successful payment', content)
        self.assertNotIn('Demo QR', content)
        self.assertIn('Request a Refund', content)


class VerificationNoteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_pending_pay_page_states_manual_verification(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertContains(response, 'Verification is manual')
        self.assertContains(response, 'support@thehangover.in')
        # No invented time promise anywhere on the page.
        self.assertNotContains(response, 'within 24 hours')
        self.assertNotContains(response, 'instantly')

    def test_submitted_pay_page_states_manual_verification(self):
        _, payment = _submitted_payment_for(self, self.cola)
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertContains(response, 'Verification is manual')

    @override_settings(PAYMENT_VERIFICATION_NOTE='Custom owner wording.')
    def test_custom_note_from_settings_is_used(self):
        _checkout(self.client, self.cola)
        payment = Payment.objects.get()
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertContains(response, 'Custom owner wording.')
        self.assertNotContains(response, 'Verification is manual')


class RefundStateTransitionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.user = User.objects.create_user(username='buyer', password='<redacted>')
        self.client.force_login(self.user)

    def test_review_approve_process_complete_lifecycle(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.user, Decimal('40'), 'Damaged bottle')
        self.assertTrue(
            mark_refund_under_review(refund, actor='admin:owner'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'under_review')
        # Still undecided: no second request can be opened.
        with self.assertRaisesMessage(ValueError, 'already open'):
            request_refund(payment, self.user, Decimal('10'), 'Second')
        self.assertTrue(approve_refund(refund, actor='admin:owner'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'approved')
        self.assertTrue(
            mark_refund_processing(refund, actor='admin:owner'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'processing')
        self.assertTrue(complete_refund(
            refund, provider_refund_ref='NEFT-REF-9',
            actor='admin:owner'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'completed')
        self.assertEqual(refund.provider_refund_ref, 'NEFT-REF-9')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'partially_refunded')
        self.assertEqual(payment.refunded_amount, Decimal('40'))

    def test_wrong_refund_transitions_return_false(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.user, Decimal('40'), 'Damaged bottle')
        # processing needs an approved refund, not a requested one.
        self.assertFalse(mark_refund_processing(refund, actor='admin:owner'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'requested')
        approve_refund(refund, actor='admin:owner')
        # under_review needs a requested refund, not an approved one.
        self.assertFalse(
            mark_refund_under_review(refund, actor='admin:owner'))

    def test_mark_paid_refuses_partially_refunded_payment(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.user, Decimal('40'), 'Damaged bottle')
        approve_refund(refund, actor='admin:owner')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'partially_refunded')
        self.assertFalse(mark_payment_paid(
            payment, verified_reference='123456789012',
            actor='admin:owner'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'partially_refunded')

    def test_mark_failed_refuses_verified_payment(self):
        _, payment = _paid_payment_for(self, self.cola)
        self.assertFalse(mark_payment_failed(
            payment, reason='Mistake.', actor='admin:owner'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')


class AdminVerifiedAmountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        # The admin superuser in these tests must be the store
        # owner (settings.OWNER_EMAIL): Django admin now refuses
        # any other account, superuser or not.
        self.owner = User.objects.create_superuser(
            username='owner', email=settings.OWNER_EMAIL, password='<redacted>')
        self.staff = User.objects.create_user(
            username='staff', email='staff@example.com', password='<redacted>')
        self.staff.is_staff = True
        self.staff.save()

    def _submitted_payment(self):
        _, payment = _submitted_payment_for(self, self.cola)
        return payment

    def test_verify_with_entered_amount_marks_paid(self):
        payment = self._submitted_payment()
        self.client.force_login(self.owner)
        url = reverse('admin:payments_payment_verify_amount')
        response = self.client.get(url, {'ids': str(payment.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, payment.provider_order_ref)
        response = self.client.post(
            f'{url}?ids={payment.pk}',
            {f'amount_{payment.pk}': '99.00'})
        self.assertRedirects(
            response, reverse('admin:payments_payment_changelist'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.verified_amount, Decimal('99'))
        self.assertEqual(payment.verified_by, 'admin:owner')
        self.assertEqual(payment.verified_reference, '123456789012')

    def test_verify_with_wrong_amount_is_refused(self):
        payment = self._submitted_payment()
        self.client.force_login(self.owner)
        url = reverse('admin:payments_payment_verify_amount')
        response = self.client.post(
            f'{url}?ids={payment.pk}',
            {f'amount_{payment.pk}': '50.00'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'does not match')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'submitted')
        self.assertIsNone(payment.verified_amount)

    def test_verify_with_amount_blocked_for_non_superuser(self):
        payment = self._submitted_payment()
        self.client.force_login(self.staff)
        url = reverse('admin:payments_payment_verify_amount')
        response = self.client.get(url, {'ids': str(payment.pk)})
        # Refused with a redirect to the admin login. The owner-only
        # admin lock refuses a non-owner staff user before the
        # view's own superuser check ever runs, so they no longer
        # reach the changelist redirect the old version expected.
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('admin:login'), response.url)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'submitted')

    def _approved_refund(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.owner, Decimal('40'), 'Damaged bottle')
        approve_refund(refund, actor='admin:owner')
        refund.refresh_from_db()
        return refund

    def test_complete_refund_with_reference_stores_it(self):
        refund = self._approved_refund()
        self.client.force_login(self.owner)
        url = reverse('admin:payments_refund_complete_with_reference')
        response = self.client.get(url, {'ids': str(refund.pk)})
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            f'{url}?ids={refund.pk}',
            {f'ref_{refund.pk}': 'UTR-REF-77'})
        self.assertRedirects(
            response, reverse('admin:payments_refund_changelist'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'completed')
        self.assertEqual(refund.provider_refund_ref, 'UTR-REF-77')

    def test_complete_refund_without_reference_leaves_it_blank(self):
        refund = self._approved_refund()
        self.client.force_login(self.owner)
        url = reverse('admin:payments_refund_complete_with_reference')
        response = self.client.post(
            f'{url}?ids={refund.pk}', {f'ref_{refund.pk}': ''})
        self.assertRedirects(
            response, reverse('admin:payments_refund_changelist'))
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'completed')
        self.assertEqual(refund.provider_refund_ref, '')

    def test_admin_refund_review_and_processing_actions(self):
        _, payment = _paid_payment_for(self, self.cola)
        refund = request_refund(
            payment, self.owner, Decimal('40'), 'Damaged bottle')
        self.client.force_login(self.owner)
        changelist = reverse('admin:payments_refund_changelist')
        response = self.client.post(changelist, {
            'action': 'mark_under_review',
            '_selected_action': [refund.pk],
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'under_review')
        approve_refund(refund, actor='admin:owner')
        response = self.client.post(changelist, {
            'action': 'mark_processing',
            '_selected_action': [refund.pk],
        }, follow=True)
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'processing')


class GuestRefundListTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def _guest_refund(self, client, amount='25.00'):
        _checkout(client, self.cola)
        payment = Payment.objects.order_by('-id').first()
        client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'},
        )
        url = reverse('payments:request_refund', args=[payment.uuid])
        response = client.post(
            url, {'amount': amount, 'reason': 'Guest refund'})
        self.assertEqual(response.status_code, 302)
        return Payment.objects.get(pk=payment.pk)

    def test_guest_sees_own_refund_without_login(self):
        anon = Client()
        payment = self._guest_refund(anon)
        response = anon.get(reverse('payments:refunds'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, payment.provider_order_ref)
        self.assertContains(response, '25.00')
        # No login-required link for a guest.
        self.assertNotContains(response, 'Back to Payment History')

    def test_guest_does_not_see_another_guest_refund(self):
        first = Client()
        first_payment = self._guest_refund(first)
        second = Client()
        self._guest_refund(second)
        response = first.get(reverse('payments:refunds'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, first_payment.provider_order_ref)
        other = Payment.objects.exclude(pk=first_payment.pk).get()
        self.assertNotContains(response, other.provider_order_ref)

    def test_guest_with_no_orders_gets_empty_page_not_login(self):
        anon = Client()
        response = anon.get(reverse('payments:refunds'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'no refund requests')


class UtrUniquenessTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_duplicate_live_utr_blocked_by_database(self):
        first_order = _make_direct_order()
        _make_direct_payment(
            first_order, 'THG-20261209-000201', status='submitted',
            customer_reference='123456789012')
        second_order = _make_direct_order()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                _make_direct_payment(
                    second_order, 'THG-20261209-000202',
                    status='submitted',
                    customer_reference='123456789012')

    def test_blank_utr_not_constrained(self):
        first_order = _make_direct_order()
        _make_direct_payment(first_order, 'THG-20261209-000203')
        second_order = _make_direct_order()
        # Two pending payments with no reference must coexist.
        _make_direct_payment(second_order, 'THG-20261209-000204')
        self.assertEqual(Payment.objects.count(), 2)

    def test_same_utr_allowed_after_first_payment_is_terminal(self):
        first_order = _make_direct_order()
        _make_direct_payment(
            first_order, 'THG-20261209-000205', status='failed',
            customer_reference='123456789012')
        second_order = _make_direct_order()
        # The old payment is terminal, so the reference is free for a
        # new attempt at the database level.
        _make_direct_payment(
            second_order, 'THG-20261209-000206', status='submitted',
            customer_reference='123456789012')
        self.assertEqual(Payment.objects.count(), 2)


class DeadPaymentProcessingTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_processing_is_not_a_payment_status(self):
        self.assertNotIn('processing', dict(PAYMENT_STATUSES))
        # The refund statuses are untouched: under_review and
        # processing are live refund states now (see
        # RefundStateTransitionTests).
        self.assertIn('under_review', dict(REFUND_STATUSES))
        self.assertIn('processing', dict(REFUND_STATUSES))

    def test_reconcile_output_no_longer_mentions_processing(self):
        _checkout(self.client, self.cola)
        out = StringIO()
        call_command('reconcile_payments', stdout=out)
        self.assertNotIn('processing', out.getvalue())
