"""Phase 5 tests: product catalogue fields, search/filters/sorting,
and inventory rules.

Nothing here invents product data: the new fields start empty, and
the tests check that empty means hidden, not made up.
"""

from decimal import Decimal

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from delivery.models import DeliveryZone
from orders.models import Order
from payments.models import Payment
from payments.services import mark_payment_paid
from products.models import Category, Product


def _checkout_data():
    return {
        'email': 'buyer@example.com',
        'first_name': 'Test', 'last_name': 'Buyer',
        'address': '1 Test Street', 'city': 'Ludhiana', 'state': 'Punjab',
        'postal_code': '141001', 'country': 'INDIA',
        'phone': '9876543210', 'date_of_birth': '2000-01-01',
    }


class ProductFieldTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
        )

    def test_sku_auto_generated_from_category_and_id(self):
        self.assertTrue(self.cola.sku.startswith('THG-SOF-'))
        self.assertEqual(
            self.cola.sku, f'THG-SOF-{self.cola.pk:04d}')

    def test_sku_unique_per_product(self):
        other = Product.objects.create(
            category=self.cat, name='Test Cola 2', slug='test-cola-2',
            brand='Test Cola Co', price=99, description='Cola 2',
        )
        self.assertNotEqual(self.cola.sku, other.sku)

    def test_explicit_sku_is_kept(self):
        p = Product.objects.create(
            category=self.cat, name='Branded', slug='branded',
            brand='B', price=10, description='x', sku='CUSTOM-1')
        self.assertEqual(p.sku, 'CUSTOM-1')

    def test_new_fields_start_empty(self):
        self.assertIsNone(self.cola.stock_quantity)
        self.assertEqual(self.cola.subcategory, '')
        self.assertEqual(self.cola.package_size, '')
        self.assertTrue(self.cola.is_active)

    def test_package_display_prefers_package_size(self):
        self.cola.package_size = '750 ml bottle'
        self.cola.net_quantity = Decimal('750')
        self.cola.quantity_unit = 'ml'
        self.assertEqual(self.cola.package_display, '750 ml bottle')

    def test_package_display_falls_back_to_net_quantity(self):
        self.cola.net_quantity = Decimal('500')
        self.cola.quantity_unit = 'ml'
        self.assertEqual(self.cola.package_display, '500 ml')

    def test_package_display_falls_back_to_volume(self):
        self.cola.volume = '1L'
        self.assertEqual(self.cola.package_display, '1L')

    def test_low_stock_and_availability(self):
        self.assertFalse(self.cola.is_low_stock)
        self.assertTrue(self.cola.is_available)
        self.cola.stock_quantity = 3
        self.assertTrue(self.cola.is_low_stock)
        self.assertTrue(self.cola.is_available)
        self.cola.stock_quantity = 0
        self.assertFalse(self.cola.is_low_stock)
        self.assertFalse(self.cola.is_available)
        self.cola.stock_quantity = None
        self.cola.in_stock = False
        self.assertFalse(self.cola.is_available)

    def test_inactive_product_hidden_from_list_and_detail(self):
        self.cola.is_active = False
        self.cola.save()
        response = self.client.get(reverse('products:list'))
        self.assertNotContains(response, 'Test Cola')
        response = self.client.get(
            reverse('products:detail', args=['test-cola']))
        self.assertEqual(response.status_code, 404)


class CataloguePreservationTests(TestCase):
    """The migration must not change the 53 seeded products."""

    def test_seed_still_53_products_at_category_averages(self):
        call_command('seed_products')
        self.assertEqual(Product.objects.count(), 53)
        self.assertEqual(Product.objects.filter(is_active=True).count(), 53)
        cola = Product.objects.get(slug='classic-cola')
        # Prices were repriced to per-category averages on 9 Dec 2026:
        # Classic Cola is a soft drink, so it is now the soft-drink
        # average (Rs.354) instead of the old Rs.359.
        self.assertEqual(cola.price, Decimal('354.00'))
        self.assertIsNone(cola.stock_quantity)
        self.assertEqual(cola.sku, f'THG-SOF-{cola.pk:04d}')


class ProductCardTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
            package_size='500 ml can', stock_quantity=2,
        )

    def test_card_shows_package_size_and_low_stock(self):
        response = self.client.get(reverse('products:list'))
        self.assertContains(response, '500 ml can')
        self.assertContains(response, 'Only 2 left')

    def test_card_hides_add_to_cart_when_out_of_stock(self):
        self.cola.stock_quantity = 0
        self.cola.save()
        response = self.client.get(
            reverse('products:list') + '?availability=all')
        self.assertContains(response, 'Out of stock')
        self.assertNotContains(response, 'Add to Cart')
        self.assertContains(response, 'View Details')


class SearchFilterSortTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat, name='Test Cola', slug='test-cola',
            brand='Alpha', price=99, description='Cola',
            subcategory='Cola', flavour='Classic')
        self.soda = Product.objects.create(
            category=self.cat, name='Test Soda', slug='test-soda',
            brand='Beta', price=199, description='Soda',
            subcategory='Soda', flavour='Orange')
        self.flat = Product.objects.create(
            category=self.cat, name='Flat Drink', slug='flat-drink',
            brand='Alpha', price=49, description='Flat',
            in_stock=False)

    def test_search_finds_subcategory_and_flavour(self):
        response = self.client.get(
            reverse('products:list') + '?q=Orange')
        self.assertContains(response, 'Test Soda')
        self.assertNotContains(response, 'Test Cola')
        response = self.client.get(
            reverse('products:list') + '?q=Cola')
        self.assertContains(response, 'Test Cola')

    def test_brand_filter(self):
        response = self.client.get(
            reverse('products:list') + '?brand=Beta')
        self.assertContains(response, 'Test Soda')
        self.assertNotContains(response, 'Test Cola')

    def test_sort_price_low_to_high_and_high_to_low(self):
        response = self.client.get(
            reverse('products:list') + '?sort=price_asc')
        names = [p.name for p in response.context['products']]
        self.assertEqual(names, ['Test Cola', 'Test Soda'])
        response = self.client.get(
            reverse('products:list') + '?sort=price_desc')
        names = [p.name for p in response.context['products']]
        self.assertEqual(names, ['Test Soda', 'Test Cola'])

    def test_availability_all_shows_out_of_stock(self):
        response = self.client.get(reverse('products:list'))
        self.assertNotContains(response, 'Flat Drink')
        response = self.client.get(
            reverse('products:list') + '?availability=all')
        self.assertContains(response, 'Flat Drink')


class AutocompleteTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        Product.objects.create(
            category=self.cat, name='Classic Cola', slug='classic-cola',
            brand='Cola Co', price=99, description='Cola')
        Product.objects.create(
            category=self.cat, name='Cola Zero', slug='cola-zero',
            brand='Cola Co', price=99, description='Zero cola')

    def test_autocomplete_returns_matches(self):
        response = self.client.get(
            reverse('products:autocomplete') + '?q=Cola')
        self.assertEqual(response.status_code, 200)
        names = [s['name'] for s in response.json()['suggestions']]
        self.assertIn('Classic Cola', names)
        self.assertIn('Cola Zero', names)

    def test_autocomplete_needs_two_characters(self):
        response = self.client.get(
            reverse('products:autocomplete') + '?q=C')
        self.assertEqual(response.json()['suggestions'], [])

    def test_autocomplete_caps_at_eight(self):
        for i in range(10):
            Product.objects.create(
                category=self.cat, name=f'Cola Drink {i}',
                slug=f'cola-drink-{i}', brand='Cola Co', price=10,
                description='x')
        response = self.client.get(
            reverse('products:autocomplete') + '?q=Cola')
        self.assertLessEqual(
            len(response.json()['suggestions']), 8)


class InventoryTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
            stock_quantity=2,
        )
        # Checkout is blocked for PINs no delivery zone covers.
        from decimal import Decimal
        from delivery.models import DeliveryZone
        DeliveryZone.objects.create(
            name='Ludhiana', pin_prefixes='141, 142',
            delivery_fee=Decimal('49'))

    def _add(self, qty):
        return self.client.post(
            reverse('cart:add', args=[self.cola.id]),
            {'quantity': str(qty)})

    def test_cannot_add_more_than_stock(self):
        self._add(5)
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.cola.id)]['quantity'], 2)

    def test_second_add_is_capped_by_remaining_stock(self):
        self._add(1)
        self._add(5)
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.cola.id)]['quantity'], 2)

    def test_zero_stock_cannot_be_added(self):
        self.cola.stock_quantity = 0
        self.cola.save()
        self._add(1)
        cart = self.client.session.get('cart', {})
        self.assertNotIn(str(self.cola.id), cart)

    def test_unknown_stock_is_not_limited(self):
        self.cola.stock_quantity = None
        self.cola.save()
        self._add(10)
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.cola.id)]['quantity'], 10)

    def test_cart_update_clamps_to_stock(self):
        self._add(1)
        self.client.post(
            reverse('cart:update', args=[self.cola.id]),
            {'quantity': '9'})
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.cola.id)]['quantity'], 2)

    def test_checkout_refuses_over_stock_cart(self):
        self._add(2)
        # Stock drops after the item was added to the cart.
        self.cola.stock_quantity = 1
        self.cola.save()
        response = self.client.post(
            reverse('orders:checkout'), _checkout_data())
        self.assertRedirects(response, reverse('cart:cart'))
        self.assertEqual(Order.objects.count(), 0)

    def test_payment_confirmation_decrements_stock_once(self):
        self._add(1)
        response = self.client.post(
            reverse('orders:checkout'), _checkout_data())
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        payment = Payment.objects.get(order=order)
        self.assertTrue(
            mark_payment_paid(payment, 'VERIFIED-REF-1', actor='test'))
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock_quantity, 1)
        # Idempotent: a second call does not decrement again.
        self.assertFalse(
            mark_payment_paid(payment, 'VERIFIED-REF-1', actor='test'))
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock_quantity, 1)


class DetailPageTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cola = Product.objects.create(
            category=self.cat, name='Test Cola', slug='test-cola',
            brand='Test Cola Co', price=99, description='Cola',
            flavour='Classic', packaging_type='Can',
            storage_instructions='Keep cool.',
        )
        self.soda = Product.objects.create(
            category=self.cat, name='Test Soda', slug='test-soda',
            brand='Beta', price=199, description='Soda',
        )
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana', pin_prefixes='141001', delivery_fee=49,
            free_delivery_threshold=999, delivery_time_text='2 days',
            is_active=True)

    def test_detail_shows_specs_only_when_populated(self):
        response = self.client.get(
            reverse('products:detail', args=['test-cola']))
        self.assertContains(response, 'Specifications')
        self.assertContains(response, 'Classic')
        self.assertContains(response, 'Keep cool.')
        response = self.client.get(
            reverse('products:detail', args=['test-soda']))
        self.assertNotContains(response, 'Specifications')

    def test_detail_shows_related_products(self):
        response = self.client.get(
            reverse('products:detail', args=['test-cola']))
        self.assertContains(response, 'You may also like')
        self.assertContains(response, 'Test Soda')

    def test_detail_pin_check_shows_zone(self):
        response = self.client.get(
            reverse('products:detail', args=['test-cola'])
            + '?pin=141001')
        self.assertContains(response, 'Ludhiana')
        self.assertContains(response, '49')

    def test_detail_pin_check_uncovered(self):
        response = self.client.get(
            reverse('products:detail', args=['test-cola'])
            + '?pin=110001')
        self.assertContains(
            response, 'Delivery is currently unavailable for this PIN code')
