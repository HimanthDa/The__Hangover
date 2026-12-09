"""Second audit Phase 7 tests: public order tracking with a
tracking code.

The order number alone, or the checkout email, must never unlock
an order. Only the unpredictable tracking code shown to the order's
owner does. Guessing is blocked by the per-IP rate limit and a
per-order lockout after repeated failures.
"""

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from orders.models import Order
from products.models import Category, Product


class TrackOrderTests(TestCase):
    def setUp(self):
        self.client = Client()
        cache.clear()
        cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=cat, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )
        self.order = Order.objects.create(
            email='buyer@example.com', first_name='Test',
            last_name='Buyer', address='1 Test Street', city='Ludhiana',
            state='Punjab', postal_code='141001', country='INDIA',
            subtotal=99, total=99, status='confirmed',
        )

    def _track(self, number, code):
        return self.client.post(reverse('orders:track'), {
            'order_number': str(number),
            'tracking_code': code,
        })

    def test_track_page_loads_with_form(self):
        response = self.client.get(reverse('orders:track'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Track Your Order')
        self.assertContains(response, 'Order number')
        self.assertContains(response, 'Tracking code')

    def test_correct_number_and_code_shows_order(self):
        response = self._track(self.order.id, self.order.tracking_token)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'Order #{self.order.id}')
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'Awaiting Payment')

    def test_wrong_code_shows_nothing(self):
        response = self._track(self.order.id, 'wrong-code')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_wrong_number_shows_nothing(self):
        response = self._track(99999, self.order.tracking_token)
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, 'Confirmed')

    def test_email_alone_does_not_unlock_order(self):
        # The old second factor was the checkout email. It must no
        # longer work: emails are guessable, tracking codes are not.
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'buyer@example.com',
        })
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_non_numeric_order_number_rejected(self):
        response = self._track('abc', self.order.tracking_token)
        self.assertContains(response, 'No order matches')

    def test_track_page_is_noindex(self):
        response = self.client.get(reverse('orders:track'))
        self.assertContains(response, 'noindex')

    def test_rate_limit_after_ten_lookups(self):
        for _ in range(10):
            self._track(1, 'x')
        response = self._track(self.order.id, self.order.tracking_token)
        self.assertContains(response, 'Too many lookups')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_order_locks_out_after_five_failed_attempts(self):
        for _ in range(5):
            self._track(self.order.id, 'wrong-code')
        response = self._track(self.order.id, self.order.tracking_token)
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_cancelled_order_shows_cancelled_note(self):
        self.order.status = 'cancelled'
        self.order.save()
        response = self._track(self.order.id, self.order.tracking_token)
        self.assertContains(response, 'was cancelled')

    def test_tokens_are_unique_and_unpredictable(self):
        other = Order.objects.create(
            email='other@example.com', first_name='Other',
            last_name='Buyer', address='2 Test Street', city='Ludhiana',
            state='Punjab', postal_code='141001', country='INDIA',
            subtotal=99, total=99, status='confirmed',
        )
        self.assertNotEqual(other.tracking_token, self.order.tracking_token)
        self.assertGreaterEqual(len(self.order.tracking_token), 32)
        self.assertGreaterEqual(len(other.tracking_token), 32)
