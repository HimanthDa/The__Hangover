from django.test import TestCase, Client
from django.urls import reverse
from products.models import Category, Product
from orders.models import Order


class CheckoutTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 1, Sunrise Apartments',
            'address_line2': 'MG Road',
            'landmark': 'Near post office',
            'city': 'Ludhiana',
            'state': 'Punjab',
            'postal_code': '141001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }

    def _fill_cart(self):
        # Fill the cart through the real add-to-cart endpoint: writing
        # to client.session directly does not work with the signed-
        # cookie session backend (the cookie is only set by a response).
        response = self.client.post(
            reverse('cart:add', args=[self.prod.id]), {'quantity': '2'},
        )
        self.assertEqual(response.status_code, 302)

    def _get_checkout_key(self):
        # GET the checkout page first: it issues the idempotency key.
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def test_checkout_creates_order_with_structured_address(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.address, 'Flat 1, Sunrise Apartments')
        self.assertEqual(order.address_line2, 'MG Road')
        self.assertEqual(order.landmark, 'Near post office')
        self.assertEqual(order.status, 'awaiting_payment')

    def test_duplicate_submit_creates_one_order(self):
        self._fill_cart()
        key = self._get_checkout_key()
        data = dict(self.valid, checkout_key=key)
        first = self.client.post(self.url, data)
        self.assertEqual(first.status_code, 302)
        # The cart is now empty, so refill it and replay the same key.
        self._fill_cart()
        second = self.client.post(self.url, data)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(Order.objects.count(), 1)
        # The replay goes to the same payment page, not a new order.
        self.assertEqual(second.url, first.url)

    def test_bad_pin_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, postal_code='123', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_bad_phone_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, phone='12345', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_bad_email_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, email='not-an-email', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_save_address_consent_is_respected(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        data.pop('save_address')
        self.client.post(self.url, data)
        self.assertNotIn('last_address', self.client.session)

    def test_save_address_checked_stores_address(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        self.client.post(self.url, data)
        saved = self.client.session.get('last_address', {})
        self.assertEqual(saved.get('city'), 'Ludhiana')
        self.assertEqual(saved.get('address_line2'), 'MG Road')
