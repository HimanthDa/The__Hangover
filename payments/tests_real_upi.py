"""Real UPI payments for non-alcohol orders.

Wines stay demo-only until the store is licensed. An order with no
restricted products shows the owner's real UPI QR, records a real
UPI payment method, and can never be completed by simulation.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from orders.models import Order, OrderItem
from payments.models import Payment
from payments.services import (
    create_payment_for_order,
    real_upi_available_for_order,
)
from products.models import Category, Product

User = get_user_model()


def make_product(name, slug, price, category_slug, restricted=False):
    category, _ = Category.objects.get_or_create(
        name=category_slug, slug=category_slug)
    return Product.objects.create(
        name=name, slug=slug, price=price, category=category,
        is_active=True, in_stock=True, is_restricted=restricted)


def make_order(user, products, total):
    order = Order.objects.create(
        user=user, first_name='Test', last_name='User',
        email='test@example.com', phone='9876543210',
        address='1 Test Street', city='Amritsar', state='Punjab',
        country='India', postal_code='143001',
        subtotal=total, delivery_fee=0, total=total,
        status='awaiting_payment',
    )
    for product in products:
        OrderItem.objects.create(
            order=order, product=product, product_name=product.name,
            quantity=1, price=product.price)
    return order


@override_settings(REAL_UPI_ENABLED=True)
class RealUpiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', password='testpass123',
            email='test@example.com')
        self.client.force_login(self.user)
        self.cola = make_product(
            'Classic Cola', 'classic-cola', 359, 'soft-drinks')
        self.wine = make_product(
            'Merlot Reserve', 'merlot-reserve', 2499, 'wines',
            restricted=True)

    def _pay_page(self, order):
        payment = create_payment_for_order(order, user=self.user)
        return payment, self.client.get(
            reverse('payments:pay', args=[payment.uuid]))

    def test_real_qr_shown_for_non_restricted_order(self):
        order = make_order(self.user, [self.cola], 359)
        payment, response = self._pay_page(order)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('payments/upi-qr.png', content)
        self.assertIn('This is a real payment', content)
        self.assertNotIn('Simulate successful payment', content)
        self.assertNotIn('Demo QR', content)
        self.assertEqual(payment.method, 'upi_qr')
        self.assertEqual(payment.provider, 'upi')

    def test_demo_qr_for_restricted_order(self):
        order = make_order(self.user, [self.wine], 2499)
        payment, response = self._pay_page(order)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn('payments/upi-qr.png', content)
        self.assertIn('Demo QR', content)
        self.assertIn('Simulate successful payment', content)
        self.assertEqual(payment.method, 'demo')

    def test_mixed_cart_is_demo_only(self):
        order = make_order(self.user, [self.cola, self.wine], 2858)
        self.assertFalse(real_upi_available_for_order(order))
        _, response = self._pay_page(order)
        self.assertNotIn(
            'payments/upi-qr.png', response.content.decode())

    def test_simulate_refused_for_real_order(self):
        order = make_order(self.user, [self.cola], 359)
        payment = create_payment_for_order(order, user=self.user)
        response = self.client.post(
            reverse('payments:simulate', args=[payment.uuid]),
            {'outcome': 'success'}, follow=True)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')
        self.assertIn(
            'Simulated payments are disabled for orders payable by real UPI',
            response.content.decode())

    @override_settings(REAL_UPI_QR_STATIC_PATH='payments/no-such-qr.png')
    def test_missing_qr_falls_back_to_demo(self):
        order = make_order(self.user, [self.cola], 359)
        self.assertFalse(real_upi_available_for_order(order))
        _, response = self._pay_page(order)
        self.assertIn('Demo QR', response.content.decode())

    def test_utr_submit_and_verify_real_order(self):
        """The real-money flow end to end: UTR submitted, then the
        admin verifies the amount and the order confirms."""
        order = make_order(self.user, [self.cola], 359)
        payment = create_payment_for_order(order, user=self.user)
        response = self.client.post(
            reverse('payments:submit_reference', args=[payment.uuid]),
            {'customer_reference': '123456789012'}, follow=True)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'submitted')
        from payments.services import mark_payment_paid
        mark_payment_paid(
            payment, verified_reference='123456789012',
            verified_amount=359, actor='admin')
        payment.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        self.assertEqual(payment.verified_by, 'admin')
        self.assertEqual(order.status, 'confirmed')
