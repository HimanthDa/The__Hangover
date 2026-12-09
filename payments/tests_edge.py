"""Phase 12 tests: payment edge cases.

Expiry, the status-check limit, the webhook, ownership of the
payment page, and retrying an expired payment.
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from orders.models import Order
from payments.models import Payment
from payments.services import refresh_payment_status
from products.models import Category, Product


def _checkout(client, product):
    """Run a real guest checkout (cart add + checkout POST) and
    return the payment it created. The session that results is the
    one the site itself sets — writing to client.session directly
    does not work with the signed-cookie session backend."""
    # Checkout is blocked for PINs no delivery zone covers, so the
    # shared test helper makes sure a zone covers the test PIN. The
    # zone charges no fee, so payment amounts stay equal to the
    # product prices the tests assert.
    from delivery.models import DeliveryZone
    DeliveryZone.objects.get_or_create(
        name='Test Zone',
        defaults={'pin_prefixes': '141, 142', 'delivery_fee': 0},
    )
    response = client.post(
        reverse('cart:add', args=[product.id]), {'quantity': '1'})
    assert response.status_code == 302, response.status_code
    response = client.post(reverse('orders:checkout'), {
        'email': 'buyer@example.com',
        'first_name': 'Test',
        'last_name': 'Buyer',
        'address': '1 Test Street',
        'city': 'Ludhiana',
        'state': 'Punjab',
        'postal_code': '141001',
        'country': 'INDIA',
        'phone': '9876543210',
        'date_of_birth': '2000-01-01',
    })
    assert response.status_code == 302, response.status_code
    return Payment.objects.get()


class PaymentExpiryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.product = Product.objects.create(
            category=category, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola')

    def _expired_payment(self):
        payment = _checkout(self.client, self.product)
        payment.expires_at = timezone.now() - timedelta(minutes=1)
        payment.save(update_fields=['expires_at'])
        return payment

    def test_expired_payment_is_marked_expired_on_visit(self):
        payment = self._expired_payment()
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'expired')
        self.assertContains(response, 'expired')

    def test_check_status_on_expired_payment_stays_expired(self):
        payment = self._expired_payment()
        self.client.post(
            reverse('payments:check_status', args=[payment.uuid]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'expired')

    def test_refresh_never_marks_an_open_payment_paid(self):
        payment = _checkout(self.client, self.product)
        self.assertEqual(refresh_payment_status(payment), 'pending')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_expired_payment_can_start_a_new_attempt(self):
        payment = self._expired_payment()
        order = payment.order
        response = self.client.get(
            reverse('orders:confirmation', args=[order.id]))
        # A fresh payment session is created; the old one stays expired.
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'expired')
        self.assertEqual(Payment.objects.filter(order=order).count(), 2)
        self.assertRedirects(
            response,
            reverse('payments:pay', args=[
                Payment.objects.filter(order=order).latest('created_at').uuid]))


class CheckStatusLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.product = Product.objects.create(
            category=category, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola')

    def test_eleventh_status_check_is_refused(self):
        payment = _checkout(self.client, self.product)
        url = reverse('payments:check_status', args=[payment.uuid])
        for _ in range(10):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 302)
        response = self.client.post(url, follow=True)
        self.assertContains(response, 'Too many status checks')


class UtrSubmitRateLimitTests(TestCase):
    """Phase 2.2: UTR submission has the same 10/min/IP limit as the
    status check, so the reference form cannot be hammered."""

    def setUp(self):
        cache.clear()
        self.client = Client()
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.product = Product.objects.create(
            category=category, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola')

    def test_eleventh_utr_submission_is_refused(self):
        payment = _checkout(self.client, self.product)
        url = reverse('payments:submit_reference', args=[payment.uuid])
        # Invalid references still count: the limit guards the
        # endpoint, not just successful submissions.
        for _ in range(10):
            response = self.client.post(
                url, {'customer_reference': 'ABC'})
            self.assertEqual(response.status_code, 302)
        response = self.client.post(
            url, {'customer_reference': 'ABC'}, follow=True)
        self.assertContains(response, 'Too many reference submissions')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_eleventh_utr_correction_is_refused(self):
        from payments.services import request_manual_verification
        payment = _checkout(self.client, self.product)
        request_manual_verification(
            payment, '123456789012', actor='guest')
        url = reverse('payments:correct_reference', args=[payment.uuid])
        for _ in range(10):
            response = self.client.post(
                url, {'customer_reference': 'ABC'})
            self.assertEqual(response.status_code, 302)
        response = self.client.post(
            url, {'customer_reference': 'ABC'}, follow=True)
        self.assertContains(response, 'Too many reference submissions')
        payment.refresh_from_db()
        self.assertEqual(payment.customer_reference, '123456789012')


def _make_order(email='buyer@example.com', total=100):
    return Order.objects.create(
        email=email, first_name='T', last_name='B',
        address='Flat 1', city='Ludhiana', state='Punjab',
        postal_code='141001', country='INDIA',
        subtotal=total, total=total, status='awaiting_payment')


def _make_payment(order, ref='THG-EDGE-1', status='pending', **kwargs):
    return Payment.objects.create(
        order=order, amount=order.total,
        provider_order_ref=ref, status=status, **kwargs)


class PaymentOwnershipTests(TestCase):
    def test_other_users_payment_page_redirects_home(self):
        from django.contrib.auth import get_user_model
        owner = get_user_model().objects.create_user(
            username='owner', email='owner@example.com',
            password='OwnerPass123')
        other = get_user_model().objects.create_user(
            username='other', email='other@example.com',
            password='OtherPass123')
        order = _make_order()
        order.user = owner
        order.save()
        payment = _make_payment(order)
        self.client.login(username='other', password='OtherPass123')
        response = self.client.get(
            reverse('payments:pay', args=[payment.uuid]))
        self.assertRedirects(response, reverse('main:home'))

    def test_webhook_always_declines(self):
        # No provider is configured: the placeholder declines every
        # event with 503, the same status webhooks.py returns. The
        # view used to answer 404 for the same situation; the two
        # are now consistent (Phase 4.3 cleanup).
        response = self.client.post(reverse('payments:webhook'), {})
        self.assertEqual(response.status_code, 503)
        self.assertContains(
            response, 'No payment provider is configured.', status_code=503)
        response = self.client.get(reverse('payments:webhook'))
        self.assertEqual(response.status_code, 503)


class OrderDetailOwnershipTests(TestCase):
    def test_other_users_order_redirects_to_history(self):
        from django.contrib.auth import get_user_model
        owner = get_user_model().objects.create_user(
            username='owner', email='owner@example.com',
            password='OwnerPass123')
        other = get_user_model().objects.create_user(
            username='other', email='other@example.com',
            password='OtherPass123')
        order = _make_order()
        order.user = owner
        order.save()
        self.client.login(username='other', password='OtherPass123')
        response = self.client.get(
            reverse('orders:detail', args=[order.id]))
        self.assertRedirects(response, reverse('orders:history'))

    def test_guest_without_session_is_sent_to_login(self):
        order = _make_order()
        response = self.client.get(
            reverse('orders:detail', args=[order.id]))
        self.assertRedirects(
            response,
            reverse('accounts:login') + f'?next=/orders/order/{order.id}/')

    def test_owner_can_view_own_order(self):
        from django.contrib.auth import get_user_model
        owner = get_user_model().objects.create_user(
            username='owner', email='owner@example.com',
            password='OwnerPass123')
        order = _make_order()
        order.user = owner
        order.save()
        self.client.login(username='owner', password='OwnerPass123')
        response = self.client.get(
            reverse('orders:detail', args=[order.id]))
        self.assertEqual(response.status_code, 200)
