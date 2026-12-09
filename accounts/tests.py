"""Phase 8 tests: customer account dashboard, saved addresses,
account settings, checkout address prefill, and the shared
product-card partial."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import SavedAddress
from orders.models import Order
from payments.models import Payment
from products.models import Category, Product

User = get_user_model()

ADDRESS = {
    'label': 'Home',
    'first_name': 'Test',
    'last_name': 'Buyer',
    'phone': '9876543210',
    'address': 'Flat 1, Sunrise Apartments',
    'address_line2': 'MG Road',
    'landmark': 'Near post office',
    'city': 'Ludhiana',
    'state': 'Punjab',
    'postal_code': '141001',
    'country': 'INDIA',
    'is_default': False,
}


def make_address(user, **overrides):
    data = dict(ADDRESS)
    data.update(overrides)
    return SavedAddress.objects.create(user=user, **data)


class AccountDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234')
        self.other = User.objects.create_user(
            username='other', email='other@example.com', password='pass1234')

    def test_account_requires_login(self):
        response = self.client.get(reverse('accounts:account'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_account_shows_own_orders_payments_and_addresses(self):
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        product = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda')
        order = Order.objects.create(
            user=self.user, email='buyer@example.com', first_name='Test',
            last_name='Buyer', address='Flat 1', city='Ludhiana',
            state='Punjab', postal_code='141001', country='INDIA',
            subtotal=50, total=50, status='awaiting_payment')
        Payment.objects.create(
            order=order, user=self.user, amount=50,
            provider_order_ref='THG-TEST-1')
        make_address(self.user, label='Home')
        make_address(self.other, label='Other Home')
        self.client.login(username='buyer', password='pass1234')
        response = self.client.get(reverse('accounts:account'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('My Account', content)
        self.assertIn('THG-TEST-1', content)
        self.assertIn('Home', content)
        self.assertNotIn('Other Home', content)
        self.assertIn('Account Settings', content)

    def test_account_dropdown_has_my_account_link(self):
        self.client.login(username='buyer', password='pass1234')
        response = self.client.get(reverse('main:home'))
        self.assertContains(response, reverse('accounts:account'))
        self.assertContains(response, 'My Account')


class SavedAddressTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234')
        self.other = User.objects.create_user(
            username='other', email='other@example.com', password='pass1234')
        self.client.login(username='buyer', password='pass1234')

    def test_add_address_first_becomes_default(self):
        response = self.client.post(
            reverse('accounts:add_address'), ADDRESS)
        self.assertEqual(response.status_code, 302)
        address = SavedAddress.objects.get(user=self.user)
        self.assertTrue(address.is_default)
        self.assertEqual(address.city, 'Ludhiana')

    def test_add_duplicate_address_does_not_create_second(self):
        make_address(self.user)
        response = self.client.post(
            reverse('accounts:add_address'), ADDRESS)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            SavedAddress.objects.filter(user=self.user).count(), 1)

    def test_set_default_switches_only_one_default(self):
        first = make_address(self.user, label='Home', is_default=True)
        second = make_address(self.user, label='Office', city='Delhi')
        response = self.client.post(reverse(
            'accounts:set_default_address', args=[second.id]))
        self.assertEqual(response.status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_delete_own_address(self):
        address = make_address(self.user)
        response = self.client.post(reverse(
            'accounts:delete_address', args=[address.id]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            SavedAddress.objects.filter(id=address.id).exists())

    def test_cannot_delete_or_default_another_users_address(self):
        address = make_address(self.other, label='Other Home')
        for url in (
            reverse('accounts:delete_address', args=[address.id]),
            reverse('accounts:set_default_address', args=[address.id]),
        ):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 404)
        self.assertTrue(
            SavedAddress.objects.filter(id=address.id).exists())

    def test_bad_pin_is_rejected(self):
        bad = dict(ADDRESS, postal_code='123')
        response = self.client.post(reverse('accounts:add_address'), bad)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            SavedAddress.objects.filter(user=self.user).count(), 0)


class CheckoutAddressTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234')
        self.other = User.objects.create_user(
            username='other', email='other@example.com', password='pass1234')
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda')
        # Checkout is blocked for PINs no delivery zone covers.
        from delivery.models import DeliveryZone
        DeliveryZone.objects.create(
            name='Amritsar', pin_prefixes='143', delivery_fee=49)
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 9, Other Block',
            'address_line2': 'Other Road',
            'landmark': '',
            'city': 'Amritsar',
            'state': 'Punjab',
            'postal_code': '143001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }

    def _fill_cart(self):
        self.client.post(
            reverse('cart:add', args=[self.prod.id]), {'quantity': '1'})

    def _get_checkout_key(self):
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def test_default_address_prefills_checkout(self):
        make_address(self.user, is_default=True)
        self.client.login(username='buyer', password='pass1234')
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Flat 1, Sunrise Apartments')
        self.assertContains(response, '141001')

    def test_chosen_address_prefills_checkout(self):
        make_address(self.user, label='Home', is_default=True)
        chosen = make_address(
            self.user, label='Office', city='Delhi', postal_code='110001',
            address='Office 5', is_default=False)
        self.client.login(username='buyer', password='pass1234')
        self._fill_cart()
        response = self.client.get(self.url, {'saved_address': chosen.id})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Office 5')
        self.assertContains(response, '110001')

    def test_another_users_address_is_ignored(self):
        other_address = make_address(self.other, is_default=True)
        self.client.login(username='buyer', password='pass1234')
        self._fill_cart()
        response = self.client.get(
            self.url, {'saved_address': other_address.id})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Flat 1, Sunrise Apartments')

    def test_checkout_save_creates_saved_address_once(self):
        self.client.login(username='buyer', password='pass1234')
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Order.objects.count(), 1)
        saved = SavedAddress.objects.filter(user=self.user)
        self.assertEqual(saved.count(), 1)
        self.assertTrue(saved.first().is_default)
        # A second order with the same address does not duplicate it.
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        self.client.post(self.url, data)
        self.assertEqual(
            SavedAddress.objects.filter(user=self.user).count(), 1)

    def test_checkout_picker_shows_saved_addresses(self):
        make_address(self.user, is_default=True)
        self.client.login(username='buyer', password='pass1234')
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertContains(response, 'Use a saved address')
        self.assertContains(response, 'Home')


class SettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234',
            first_name='Test')
        self.other = User.objects.create_user(
            username='other', email='other@example.com', password='pass1234')
        self.client.login(username='buyer', password='pass1234')

    def test_profile_update_changes_name_and_email(self):
        response = self.client.post(reverse('accounts:settings'), {
            'update_profile': '1',
            'first_name': 'Himanth',
            'last_name': 'Kumar',
            'email': 'new@example.com',
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Himanth')
        self.assertEqual(self.user.email, 'new@example.com')

    def test_profile_update_rejects_taken_email(self):
        response = self.client.post(reverse('accounts:settings'), {
            'update_profile': '1',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'email': 'other@example.com',
        })
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'buyer@example.com')

    def test_password_change_keeps_user_signed_in(self):
        response = self.client.post(reverse('accounts:settings'), {
            'change_password': '1',
            'old_password': 'pass1234',
            'new_password1': 'newpass5678',
            'new_password2': 'newpass5678',
        })
        self.assertEqual(response.status_code, 302)
        # Still signed in after the change.
        response = self.client.get(reverse('accounts:account'))
        self.assertEqual(response.status_code, 200)
        # And the new password works.
        self.client.logout()
        self.assertTrue(
            self.client.login(username='buyer', password='newpass5678'))


class ProductCardTests(TestCase):
    def test_home_and_list_share_one_card(self):
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        long_desc = (
            'A very refreshing cola with a long description that goes on '
            'and on well past eighty characters so truncation would show.')
        Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description=long_desc)
        home = self.client.get(reverse('main:home'))
        listing = self.client.get(reverse('products:list'))
        # The full description is in the page on both (the 2-line clamp
        # is CSS, not template truncation — the home page used to cut it
        # at 80 characters with truncatechars).
        self.assertContains(home, long_desc)
        self.assertContains(listing, long_desc)
        # Both render the same card structure.
        self.assertContains(home, 'product-card')
        self.assertContains(listing, 'product-card')
