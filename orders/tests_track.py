"""Phase 13 (step 17) tests: public order tracking.

Anyone with the order number and the checkout email can see the
order's status; the number alone, or a wrong email, shows nothing.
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

    def test_track_page_loads_with_form(self):
        response = self.client.get(reverse('orders:track'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Track Your Order')
        self.assertContains(response, 'Order number')

    def test_correct_number_and_email_shows_order(self):
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'buyer@example.com',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'Order #{self.order.id}')
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'Awaiting Payment')

    def test_wrong_email_shows_nothing(self):
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'someone-else@example.com',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_wrong_number_shows_nothing(self):
        response = self.client.post(reverse('orders:track'), {
            'order_number': '99999',
            'email': 'buyer@example.com',
        })
        self.assertContains(response, 'No order matches')
        self.assertNotContains(response, 'Confirmed')

    def test_non_numeric_order_number_rejected(self):
        response = self.client.post(reverse('orders:track'), {
            'order_number': 'abc',
            'email': 'buyer@example.com',
        })
        self.assertContains(response, 'No order matches')

    def test_email_match_is_case_insensitive(self):
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'BUYER@EXAMPLE.COM',
        })
        self.assertContains(response, f'Order #{self.order.id}')

    def test_track_page_is_noindex(self):
        response = self.client.get(reverse('orders:track'))
        self.assertContains(response, 'noindex')

    def test_rate_limit_after_ten_lookups(self):
        for _ in range(10):
            self.client.post(reverse('orders:track'), {
                'order_number': '1', 'email': 'x@example.com',
            })
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'buyer@example.com',
        })
        self.assertContains(response, 'Too many lookups')
        self.assertNotContains(response, f'Order #{self.order.id}')

    def test_cancelled_order_shows_cancelled_note(self):
        self.order.status = 'cancelled'
        self.order.save()
        response = self.client.post(reverse('orders:track'), {
            'order_number': str(self.order.id),
            'email': 'buyer@example.com',
        })
        self.assertContains(response, 'was cancelled')
