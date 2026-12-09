"""Second-audit Phase 1 tests: no Django template syntax or internal
developer comments leak into rendered customer-facing pages.

Django `{# ... #}` comments are single-line only: a multi-line one is
rendered as visible text. Both leaked instances (the product-card
include and the breadcrumbs include) were replaced with
`{% comment %}...{% endcomment %}` blocks, and developer-note HTML
comments were removed. These tests pin that behaviour.
"""

import re

from django.test import TestCase
from django.urls import reverse

from products.models import Category, Product


def make_product(name='Cola', slug='cola', price=50, in_stock=True):
    category, _ = Category.objects.get_or_create(
        name='Soft Drinks', slug='soft-drinks')
    return Product.objects.create(
        category=category, name=name, slug=slug, brand='BrandX',
        price=price, description='A refreshing cola.', in_stock=in_stock)


class TemplateLeakTests(TestCase):
    def assert_no_template_leak(self, response):
        content = response.content.decode()
        self.assertNotIn('{#', content)
        self.assertNotIn('#}', content)
        self.assertNotIn('{%', content)
        self.assertNotIn('%}', content)
        self.assertNotIn('{{', content)
        # `}}` also closes nested JSON-LD objects, which is legitimate,
        # so check it only outside <script> blocks.
        without_scripts = re.sub(
            r'<script[^>]*>.*?</script>', '', content, flags=re.DOTALL)
        self.assertNotIn('}}', without_scripts)
        # The exact leaked developer comments.
        self.assertNotIn('One standard product card', content)
        self.assertNotIn('Breadcrumb trail', content)
        # Removed developer-note HTML comments.
        self.assertNotIn('only claims that are true', content)
        self.assertNotIn('only questions with answers that are true',
                         content)

    def test_home_page_has_no_template_leak(self):
        make_product()
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        self.assert_no_template_leak(response)
        # The cards themselves still render and work.
        content = response.content.decode()
        self.assertIn('product-card', content)
        self.assertIn('Add to Cart', content)

    def test_product_list_has_no_template_leak(self):
        make_product()
        make_product(name='Soda', slug='soda', price=60)
        response = self.client.get(reverse('products:list'))
        self.assertEqual(response.status_code, 200)
        self.assert_no_template_leak(response)
        content = response.content.decode()
        self.assertIn('product-card', content)
        self.assertIn('Cola', content)
        self.assertIn('Soda', content)

    def test_product_detail_has_no_template_leak(self):
        product = make_product()
        response = self.client.get(
            reverse('products:detail', args=[product.slug]))
        self.assertEqual(response.status_code, 200)
        self.assert_no_template_leak(response)
        content = response.content.decode()
        self.assertIn('Cola', content)
        # Breadcrumbs render on the detail page.
        self.assertIn('breadcrumbs', content)


class FaqWordingTests(TestCase):
    """Second audit Phase 3.1: the failed-payment and delivery FAQ
    answers must not promise what the store cannot guarantee."""

    def test_failed_payment_faq_is_accurate(self):
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(
            'What should I do if my payment fails or remains pending?',
            content)
        self.assertIn(
            'do not attempt another payment until the original '
            'transaction has been reconciled', content)
        self.assertNotIn('You are not charged for a failed attempt',
                         content)
        self.assertNotIn('will not charge you twice', content)

    def test_delivery_faq_is_accurate(self):
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(
            'Enter your delivery PIN code to check whether delivery '
            'is available', content)
        self.assertNotIn(
            'no delivery charge is added and the store confirms the '
            'delivery details with you after ordering', content)

    def test_demo_strip_shows_in_demo_mode(self):
        # Second audit Phase 6: the site must clearly identify
        # itself as a demo store on every page while payments are
        # simulated, not only at checkout.
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Demo store', content)
        self.assertIn('no real money is collected', content)


class DynamicCountTests(TestCase):
    """Second audit Phase 8: the catalogue count shown on the site
    must come from the database, never from a hardcoded number."""

    def test_homepage_count_matches_database(self):
        make_product(name='Cola', slug='cola', price=50)
        make_product(name='Lemonade', slug='lemonade', price=60)
        make_product(name='Iced Tea', slug='iced-tea', price=70)
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('3 drinks, one shop', content)
        self.assertIn('3 drinks across five categories', content)
        self.assertIn('3 drinks in one place', content)
        self.assertNotIn('53 drinks', content)

    def test_out_of_stock_product_not_counted(self):
        make_product(name='Cola', slug='cola', price=50)
        make_product(name='Gone', slug='gone', price=60, in_stock=False)
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('1 drink, one shop', content)
        self.assertNotIn('2 drinks', content)
