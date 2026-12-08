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

    def test_submit_reference_moves_to_processing_not_paid(self):
        self._checkout(self.cola)
        payment = Payment.objects.get()
        response = self.client.post(
            reverse('payments:submit_reference', args=[payment.uuid]),
            {'customer_reference': '123456789012'},
        )
        payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(payment.status, 'processing')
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
        response = self._checkout(self.wine, dob='2010-01-01')
        self.assertEqual(response.status_code, 200)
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
