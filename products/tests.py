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


class DemoWineDisplayTests(TestCase):
    """Phase 1: a demo-only (restricted) product is labelled as such
    everywhere it appears, its price is illustrative, and it never
    offers an Add to Cart — while a normal product is untouched."""

    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.cat_wine = Category.objects.create(name='Wines', slug='wines')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola',
            brand='BrandX', price=50, description='Soda',
        )
        self.wine = Product.objects.create(
            category=self.cat_wine, name='Cabernet', slug='cabernet',
            brand='BrandZ', price=500, description='Wine',
            alcohol_percentage=13.5, is_restricted=True,
        )

    def _verify_age(self):
        self.client.post(reverse('main:age_verify'),
                         {'date_of_birth': '2000-01-01'})

    def test_wine_card_shows_demo_only_and_no_add_to_cart(self):
        self._verify_age()
        url = reverse('products:list_by_category',
                      kwargs={'category_slug': 'wines'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Demo Only')
        self.assertContains(response, 'Illustrative price')
        self.assertContains(response, 'View Details')
        self.assertNotContains(response, 'Add to Cart')

    def test_search_results_show_demo_only_for_wine(self):
        # Category-less search used to leak working Add to Cart
        # buttons for wines to unverified visitors.
        url = reverse('products:list') + '?q=Cabernet'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cabernet')
        self.assertContains(response, 'Demo Only')
        self.assertContains(response, 'Illustrative price')
        self.assertNotContains(response, 'Add to Cart')

    def test_wine_detail_has_demo_notice_and_no_add_to_cart(self):
        self._verify_age()
        url = reverse('products:detail', kwargs={'slug': 'cabernet'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cabernet')
        self.assertContains(response, 'Wine')  # description kept
        self.assertContains(response, 'Demo Only')
        self.assertContains(response, 'Illustrative price')
        self.assertContains(response, 'can’t be purchased')
        self.assertNotContains(response, 'Add to Cart')

    def test_non_restricted_card_still_has_add_to_cart(self):
        url = reverse('products:list_by_category',
                      kwargs={'category_slug': 'soft-drinks'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Add to Cart')
        self.assertNotContains(response, 'Demo Only')

    def test_autocomplete_flags_restricted_products(self):
        response = self.client.get(
            reverse('products:autocomplete') + '?q=Cab')
        self.assertEqual(response.status_code, 200)
        suggestions = response.json()['suggestions']
        wine = [s for s in suggestions if s['name'] == 'Cabernet']
        self.assertEqual(len(wine), 1)
        self.assertTrue(wine[0]['is_restricted'])
        response = self.client.get(
            reverse('products:autocomplete') + '?q=Col')
        suggestions = response.json()['suggestions']
        cola = [s for s in suggestions if s['name'] == 'Cola']
        self.assertEqual(len(cola), 1)
        self.assertFalse(cola[0]['is_restricted'])
