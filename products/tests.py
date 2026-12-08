from django.test import TestCase, Client
from django.urls import reverse
from products.models import Category, Product


class CategoryBrowsingTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cat_cold = Category.objects.create(name='Cold Drinks', slug='cold-drinks')
        self.cat_tea = Category.objects.create(name='Tea', slug='tea')
        self.cat_coffee = Category.objects.create(name='Coffee', slug='coffee')
        self.cat_wine = Category.objects.create(name='Wines', slug='wines')

        self.prod_soft = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola', brand='BrandX', price=50, description='Soda'
        )
        self.prod_tea = Product.objects.create(
            category=self.cat_tea, name='Green Tea', slug='green-tea', brand='BrandY', price=80, description='Tea'
        )
        self.prod_wine = Product.objects.create(
            category=self.cat_wine, name='Cabernet', slug='cabernet', brand='BrandZ', price=500, description='Wine', alcohol_percentage=13.5,
            is_restricted=True,
        )

    def test_soft_cold_category_unrestricted(self):
        url = reverse('products:list_by_category', kwargs={'category_slug': 'soft-cold-drinks'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cola')

    def test_tea_coffee_category_unrestricted(self):
        url = reverse('products:list_by_category', kwargs={'category_slug': 'tea-coffee'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Green Tea')

    def test_wines_category_direct_access(self):
        # Unverified visitors are sent back to the age gate.
        url = reverse('products:list_by_category', kwargs={'category_slug': 'wines'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('verify=1', response.url)

    def test_wines_category_after_age_verification(self):
        self.client.post(reverse('main:age_verify'), {'date_of_birth': '2000-01-01'})
        url = reverse('products:list_by_category', kwargs={'category_slug': 'wines'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cabernet')

    def test_wine_detail_direct_access(self):
        # Unverified visitors are sent back to the age gate.
        url = reverse('products:detail', kwargs={'slug': 'cabernet'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('verify=1', response.url)

    def test_wine_detail_after_age_verification(self):
        self.client.post(reverse('main:age_verify'), {'date_of_birth': '2000-01-01'})
        url = reverse('products:detail', kwargs={'slug': 'cabernet'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cabernet')


class RestrictedFlagTests(TestCase):
    """The is_restricted flag — not the category — decides the gate."""

    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cat_wine = Category.objects.create(name='Wines', slug='wines')
        self.restricted_soda = Product.objects.create(
            category=self.cat_soft, name='Restricted Soda', slug='restricted-soda',
            brand='BrandX', price=60, description='Soda', is_restricted=True,
        )
        self.plain_wine = Product.objects.create(
            category=self.cat_wine, name='Plain Wine', slug='plain-wine',
            brand='BrandZ', price=500, description='Wine', alcohol_percentage=12.0,
            is_restricted=False,
        )

    def test_restricted_non_wine_product_is_gated(self):
        url = reverse('products:detail', kwargs={'slug': 'restricted-soda'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('verify=1', response.url)

    def test_restricted_non_wine_product_after_verification(self):
        self.client.post(reverse('main:age_verify'), {'date_of_birth': '2000-01-01'})
        url = reverse('products:detail', kwargs={'slug': 'restricted-soda'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_unrestricted_wine_is_not_gated(self):
        # The flag decides, not the category: an admin can unrestrict
        # a product and it becomes freely browsable.
        url = reverse('products:detail', kwargs={'slug': 'plain-wine'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_category_with_restricted_product_is_gated(self):
        url = reverse('products:list_by_category', kwargs={'category_slug': 'soft-drinks'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('verify=1', response.url)
