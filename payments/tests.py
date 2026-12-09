"""Tests for the payments app: the verified payment lifecycle.

The core guarantee under test: a customer can never mark an unpaid
order as paid by clicking a button. Only a verified payment
(simulated in demo mode, or admin-verified against a real reference)
moves an order to confirmed.
"""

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
