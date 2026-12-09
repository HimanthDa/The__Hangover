"""Phase 12 tests: regression sweep.

Every product page, every category page, every public page, every
internal link on the home page, and every product image file — hit
once, so a broken route, template, link or image shows up here
before a customer finds it.
"""

import re
from pathlib import Path
from urllib.parse import unquote

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from products.models import Product


class FullCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products')

    def test_catalogue_has_53_unique_products(self):
        self.assertEqual(Product.objects.count(), 53)
        names = list(Product.objects.values_list('name', flat=True))
        self.assertEqual(len(names), len(set(names)))

    def test_every_product_detail_page_loads(self):
        for product in Product.objects.all():
            with self.subTest(product=product.slug):
                response = self.client.get(
                    reverse('products:detail', args=[product.slug]))
                # Restricted (wine) detail pages redirect unverified
                # visitors to the age gate; everything else is 200.
                if product.is_restricted:
                    self.assertEqual(response.status_code, 302)
                else:
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, product.name)

    def test_every_category_page_loads(self):
        for slug in ('cold-drinks', 'soft-drinks', 'tea', 'coffee'):
            with self.subTest(category=slug):
                response = self.client.get(
                    reverse('products:list_by_category', args=[slug]))
                self.assertEqual(response.status_code, 200)
        # Wines are age-gated: unverified visitors are redirected.
        response = self.client.get(
            reverse('products:list_by_category', args=['wines']))
        self.assertEqual(response.status_code, 302)

    def test_wines_list_loads_after_age_verification(self):
        self.client.post(
            reverse('main:age_verify'), {'date_of_birth': '2000-01-01'})
        response = self.client.get(
            reverse('products:list_by_category', args=['wines']))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '15 results')

    def test_every_product_image_file_exists(self):
        static_root = Path(settings.BASE_DIR) / 'static'
        missing = []
        for product in Product.objects.all():
            url = product.image_url
            self.assertTrue(url, f'{product.slug} has no image URL')
            # The URL is percent-encoded ('Berry%20Smoothie'); the
            # file on disk has the real space in its name.
            rel = unquote(url.split('/static/', 1)[-1])
            if not (static_root / rel).exists():
                missing.append(rel)
        self.assertEqual(missing, [])

    def test_category_tiles_and_hero_image_exist(self):
        static_root = Path(settings.BASE_DIR) / 'static'
        for rel in ('images/hero-sketches.webp',
                    'images/cat_craft_sodas.webp',
                    'images/cat_tea_coffee.webp',
                    'images/cat_wine.webp'):
            self.assertTrue((static_root / rel).exists(), rel)


class PublicPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # The home page links to the real categories, so the catalogue
        # must exist or those links 404 in the test database.
        call_command('seed_products')

    def test_all_public_pages_load(self):
        urls = [
            reverse('main:home'),
            reverse('main:about'),
            reverse('main:contact'),
            reverse('main:site_history'),
            reverse('main:drink_history'),
            reverse('main:wine_history'),
            reverse('products:list'),
            reverse('cart:cart'),
            reverse('accounts:login'),
            reverse('accounts:signup'),
            '/policies/shipping-policy/',
            '/policies/privacy-policy/',
            '/sitemap.xml',
            '/robots.txt',
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, url)

    def test_old_history_url_redirects(self):
        response = self.client.get('/drinks-and-wins-history/')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.url, '/brand-story/')

    def test_home_internal_links_all_resolve(self):
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        hrefs = set(re.findall(r'href="(/[^"]*)"', response.content.decode()))
        skip = ('/admin/', '/accounts/logout/')
        for href in sorted(hrefs):
            if href.startswith(skip):
                continue
            with self.subTest(href=href):
                got = self.client.get(href)
                self.assertNotEqual(
                    got.status_code, 404, f'broken link: {href}')

    def test_search_finds_a_drink_and_empty_state(self):
        call_command('seed_products')
        response = self.client.get(reverse('products:list'), {'q': 'cola'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Classic Cola')
        response = self.client.get(
            reverse('products:list'), {'q': 'zzzznothinghere'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No products found')

    def test_list_pagination(self):
        call_command('seed_products')
        response = self.client.get(reverse('products:list'), {'page': 2})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Page 2 of 3')

    def test_sitemap_lists_products(self):
        call_command('seed_products')
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'tempranillo-reserva')

    def test_robots_disallows_payments(self):
        response = self.client.get('/robots.txt')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '/payments/')
