"""Tests for owner-only product management in the dashboard.

The owner adds and edits products from /accounts/dashboard/products/
instead of the Django admin. Only the owner's account
(himanthd06@gmail.com) may use these pages — other staff users,
customers and anonymous visitors are refused everywhere, the slug
comes from the name on creation, and a negative price or a
duplicate slug is a form error, not a saved product.
"""

import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from products.models import Category, Product

User = get_user_model()

# A valid 1x1 GIF, for the image-upload test.
GIF_BYTES = (
    b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
    b'\xff\xff\xff\x21\xf9\x04\x01\x00\x00\x00\x00\x2c\x00\x00\x00\x00'
    b'\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b'
)

LIST_URL = reverse('accounts:dashboard_products')
ADD_URL = reverse('accounts:dashboard_product_add')


def product_data(**overrides):
    """Valid add-form data for a new product."""
    data = {
        'name': 'Test Drink',
        'category': None,  # set by the caller
        'brand': 'Test Brand',
        'price': '120.00',
        'description': 'A test drink.',
        'ingredients': 'Water, sugar.',
        'subcategory': '',
        'stock_quantity': '10',
        'is_active': 'on',
        'is_restricted': '',
    }
    data.update(overrides)
    return data


class DashboardProductTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Uploaded test images go to a throwaway directory, never the
        # project's media folder.
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.staff = User.objects.create_user(
            username='owner', email='himanthd06@gmail.com',
            password='pass1234', is_staff=True)
        self.other_staff = User.objects.create_user(
            username='helper', email='helper@example.com',
            password='pass1234', is_staff=True)
        self.customer = User.objects.create_user(
            username='buyer', email='buyer@example.com',
            password='pass1234')
        self.soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.wines = Category.objects.create(
            name='Wines', slug='wines')
        self.cola = Product.objects.create(
            category=self.soft, name='Classic Cola', slug='classic-cola',
            brand='Hangover', price='359.00',
            description='Classic cola.', ingredients='Water, sugar.',
            history='')

    def edit_url(self, product):
        return reverse(
            'accounts:dashboard_product_edit', args=[product.id])

    # --- Access control ---

    def test_non_staff_blocked_from_list_add_edit(self):
        self.client.force_login(self.customer)
        for url in (LIST_URL, ADD_URL, self.edit_url(self.cola)):
            response = self.client.get(url)
            self.assertRedirects(response, reverse('main:home'))

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(LIST_URL)
        self.assertRedirects(
            response, reverse('accounts:login') + '?next=' + LIST_URL)

    def test_owner_can_open_list_add_edit(self):
        self.client.force_login(self.staff)
        for url in (LIST_URL, ADD_URL, self.edit_url(self.cola)):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_other_staff_blocked_from_list_add_edit(self):
        self.client.force_login(self.other_staff)
        for url in (LIST_URL, ADD_URL, self.edit_url(self.cola)):
            response = self.client.get(url)
            self.assertRedirects(response, reverse('main:home'))

    def test_other_staff_post_is_blocked_too(self):
        self.client.force_login(self.other_staff)
        response = self.client.post(
            ADD_URL, product_data(category=self.soft.id))
        self.assertRedirects(response, reverse('main:home'))
        self.assertFalse(Product.objects.filter(name='Test Drink').exists())

    def test_dashboard_link_shown_only_to_owner(self):
        home_url = reverse('main:home')
        self.client.force_login(self.staff)
        self.assertContains(
            self.client.get(home_url), reverse('accounts:dashboard'))
        self.client.force_login(self.other_staff)
        self.assertNotContains(
            self.client.get(home_url), reverse('accounts:dashboard'))

    def test_customer_post_is_blocked_too(self):
        self.client.force_login(self.customer)
        response = self.client.post(
            ADD_URL, product_data(category=self.soft.id))
        self.assertRedirects(response, reverse('main:home'))
        self.assertFalse(Product.objects.filter(name='Test Drink').exists())

    # --- Add ---

    def test_owner_can_add_product_without_image(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            ADD_URL, product_data(category=self.soft.id))
        self.assertRedirects(response, LIST_URL)
        product = Product.objects.get(name='Test Drink')
        self.assertEqual(product.slug, 'test-drink')
        self.assertEqual(str(product.price), '120.00')
        self.assertEqual(product.stock_quantity, 10)
        self.assertFalse(bool(product.image))
        # And it shows up in the list.
        self.assertContains(self.client.get(LIST_URL), 'Test Drink')

    def test_owner_can_add_product_with_image(self):
        self.client.force_login(self.staff)
        image = SimpleUploadedFile(
            'test.gif', GIF_BYTES, content_type='image/gif')
        response = self.client.post(
            ADD_URL,
            product_data(category=self.soft.id, image=image))
        self.assertRedirects(response, LIST_URL)
        product = Product.objects.get(name='Test Drink')
        self.assertTrue(bool(product.image))
        self.assertTrue(product.image.name.startswith('products/'))

    def test_add_rejects_negative_price(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            ADD_URL,
            product_data(category=self.soft.id, price='-5.00'))
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'], 'price',
            'Price cannot be negative.')
        self.assertFalse(Product.objects.filter(name='Test Drink').exists())

    def test_add_rejects_missing_name(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            ADD_URL, product_data(category=self.soft.id, name=''))
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'], 'name', 'This field is required.')
        self.assertFalse(Product.objects.filter(name='').exists())

    def test_add_rejects_duplicate_slug(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            ADD_URL,
            product_data(category=self.soft.id, name='Classic Cola'))
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'], 'name',
            'A product with this name already exists — choose a '
            'different name so the web address stays unique.')
        self.assertEqual(
            Product.objects.filter(slug='classic-cola').count(), 1)

    # --- Edit ---

    def test_owner_can_edit_price_and_stock(self):
        self.client.force_login(self.staff)
        data = product_data(
            category=self.soft.id, name='Classic Cola',
            price='299.00', stock_quantity='4',
            description='Classic cola.', ingredients='Water, sugar.')
        response = self.client.post(self.edit_url(self.cola), data)
        self.assertRedirects(response, LIST_URL)
        self.cola.refresh_from_db()
        self.assertEqual(str(self.cola.price), '299.00')
        self.assertEqual(self.cola.stock_quantity, 4)
        # Editing the name does not move the slug: the public URL stays.
        self.assertEqual(self.cola.slug, 'classic-cola')

    def test_edit_rejects_negative_price(self):
        self.client.force_login(self.staff)
        data = product_data(
            category=self.soft.id, name='Classic Cola',
            price='-1.00', stock_quantity='4')
        response = self.client.post(self.edit_url(self.cola), data)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'], 'price',
            'Price cannot be negative.')
        self.cola.refresh_from_db()
        self.assertEqual(str(self.cola.price), '359.00')

    # --- List search and filter ---

    def test_list_search_by_name_and_brand(self):
        self.client.force_login(self.staff)
        Product.objects.create(
            category=self.wines, name='Tempranillo Reserva',
            slug='tempranillo-reserva', brand='Vina',
            price='2499.00', description='Red wine.',
            ingredients='Grapes.', history='')
        response = self.client.get(LIST_URL, {'q': 'cola'})
        self.assertContains(response, 'Classic Cola')
        self.assertNotContains(response, 'Tempranillo Reserva')
        response = self.client.get(LIST_URL, {'q': 'vina'})
        self.assertContains(response, 'Tempranillo Reserva')
        self.assertNotContains(response, 'Classic Cola')

    def test_list_filter_by_category(self):
        self.client.force_login(self.staff)
        Product.objects.create(
            category=self.wines, name='Tempranillo Reserva',
            slug='tempranillo-reserva', brand='Vina',
            price='2499.00', description='Red wine.',
            ingredients='Grapes.', history='')
        response = self.client.get(LIST_URL, {'category': self.wines.id})
        self.assertContains(response, 'Tempranillo Reserva')
        self.assertNotContains(response, 'Classic Cola')
        response = self.client.get(LIST_URL, {'category': self.soft.id})
        self.assertContains(response, 'Classic Cola')
        self.assertNotContains(response, 'Tempranillo Reserva')

    def test_dashboard_links_to_product_management(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertContains(response, 'Manage Products')
        self.assertContains(response, LIST_URL)
        self.assertContains(response, ADD_URL)
