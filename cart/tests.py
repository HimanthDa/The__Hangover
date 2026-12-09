"""Phase 12 tests: the cart.

Until this phase the cart had no tests at all, even though every
order starts there.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cart.models import CartHistory
from products.models import Category, Product


def make_product(name='Classic Cola', slug='classic-cola', price=50,
                 in_stock=True):
    category, _ = Category.objects.get_or_create(
        name='Soft Drinks', slug='soft-drinks')
    return Product.objects.create(
        name=name, slug=slug, category=category, price=price,
        in_stock=in_stock)


class CartTests(TestCase):
    def setUp(self):
        self.product = make_product()

    def _cart(self):
        return self.client.session.get('cart', {})

    def test_add_product(self):
        response = self.client.post(
            reverse('cart:add', args=[self.product.pk]),
            {'quantity': '1', 'next': '/'})
        self.assertRedirects(response, '/')
        cart = self._cart()
        self.assertEqual(cart[str(self.product.pk)]['quantity'], 1)

    def test_add_with_quantity(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '3'})
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 3)

    def test_add_same_product_twice_accumulates(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '2'})
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '3'})
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 5)

    def test_quantity_is_capped_at_ten(self):
        response = self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '99'},
            follow=True)
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 10)
        self.assertContains(response, 'at most 10')

    def test_garbage_quantity_becomes_one(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': 'abc'})
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 1)

    def test_out_of_stock_product_cannot_be_added(self):
        out = make_product(name='Gone Soda', slug='gone-soda', in_stock=False)
        response = self.client.post(
            reverse('cart:add', args=[out.pk]), {'quantity': '1'},
            follow=True)
        self.assertNotIn(str(out.pk), self._cart())
        self.assertContains(response, 'out of stock')

    def test_adding_unknown_product_is_404(self):
        response = self.client.post(
            reverse('cart:add', args=[99999]), {'quantity': '1'})
        self.assertEqual(response.status_code, 404)

    def test_update_quantity_and_remove_with_zero(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '2'})
        self.client.post(
            reverse('cart:update', args=[self.product.pk]),
            {'quantity': '4'})
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 4)
        self.client.post(
            reverse('cart:update', args=[self.product.pk]),
            {'quantity': '0'})
        self.assertNotIn(str(self.product.pk), self._cart())

    def test_remove_item(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '1'})
        self.client.post(reverse('cart:remove', args=[self.product.pk]))
        self.assertNotIn(str(self.product.pk), self._cart())

    def test_cart_page_shows_subtotal(self):
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '2'})
        response = self.client.get(reverse('cart:cart'))
        self.assertContains(response, 'Classic Cola')
        self.assertContains(response, '100')

    def test_empty_cart_checkout_redirects_to_cart(self):
        response = self.client.get(reverse('orders:checkout'))
        self.assertRedirects(response, reverse('cart:cart'))

    def test_logged_in_add_creates_cart_history(self):
        user = get_user_model().objects.create_user(
            username='buyer', email='buyer@example.com',
            password='BuyerPass123')
        self.client.login(username='buyer', password='BuyerPass123')
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '2'})
        entry = CartHistory.objects.get(user=user, product=self.product)
        self.assertEqual(entry.quantity, 2)
        response = self.client.get(reverse('cart:history'))
        self.assertContains(response, 'Classic Cola')

    def test_cart_history_readd(self):
        user = get_user_model().objects.create_user(
            username='buyer', email='buyer@example.com',
            password='BuyerPass123')
        self.client.login(username='buyer', password='BuyerPass123')
        self.client.post(
            reverse('cart:add', args=[self.product.pk]), {'quantity': '1'})
        entry = CartHistory.objects.get(user=user, product=self.product)
        self.client.post(reverse('cart:remove', args=[self.product.pk]))
        self.assertEqual(self._cart(), {})
        self.client.post(reverse('cart:history_readd', args=[entry.pk]))
        self.assertEqual(self._cart()[str(self.product.pk)]['quantity'], 1)
