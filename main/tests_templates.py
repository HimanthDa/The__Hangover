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
        # Owner-stated delivery policies (Dec 2026): all-India
        # availability, the Rs. 499 free-delivery threshold and the
        # Rs. 49 flat fee below it.
        self.assertIn(
            'Delivery is available across India', content)
        self.assertIn(
            'free delivery on orders above ₹499', content)
        self.assertIn(
            '₹49 flat fee on orders below ₹499', content)
        self.assertNotIn(
            'no delivery charge is added and the store confirms the '
            'delivery details with you after ordering', content)

    def test_demo_strip_shows_in_demo_mode(self):
        # Owner override (Dec 2026): the site-wide demo disclaimer
        # was removed at his explicit direction. Disclosure now lives
        # on the wine surfaces only — the Wines category card and the
        # /wines category page — while Demo Only badges, View Details
        # and server-side rejection stay in place.
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn('Wines are demo-only for now', content)
        self.assertNotIn("can't be bought for real yet", content)
        self.assertIn('Demo collection', content)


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
        self.assertIn('3 curated drinks in one shop', content)
        self.assertIn('3 drinks across five categories', content)
        self.assertIn('3 Curated Beverages Delivered Across India', content)
        self.assertNotIn('53 drinks', content)

    def test_out_of_stock_product_not_counted(self):
        make_product(name='Cola', slug='cola', price=50)
        make_product(name='Gone', slug='gone', price=60, in_stock=False)
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('1 curated drink in one shop', content)
        self.assertNotIn('2 drinks', content)


class FooterTests(TestCase):
    """Second audit Phase 10: the footer is one Shop column, one
    Customer Care column, one Company column and one Legal and
    Policies column — no duplicated Categories column, no separate
    Support column, and the support email appears once."""

    def _footer(self):
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        start = content.index('<footer')
        end = content.index('</footer>')
        return content[start:end]

    def test_footer_has_no_duplicate_categories_column(self):
        footer = self._footer()
        self.assertNotIn('<h4>Categories</h4>', footer)
        self.assertNotIn('<h4>Support</h4>', footer)
        self.assertEqual(footer.count('All Products'), 1)
        self.assertEqual(footer.count('Soft Drinks &amp; Cold Drinks'), 1)

    def test_footer_has_the_four_groups(self):
        footer = self._footer()
        for heading in ('Shop', 'Customer Care', 'Company',
                        'Legal and Policies'):
            self.assertIn(f'<h4>{heading}</h4>', footer)
        self.assertIn('Contact Us', footer)
        self.assertIn('Our Story', footer)
        self.assertIn('Grievance Redressal', footer)

    def test_support_email_shown_once_in_footer(self):
        footer = self._footer()
        # One mailto link in the brand column (the address appears
        # twice as text because it is both the link target and its
        # label, so the link itself is what is counted).
        self.assertEqual(
            footer.count('mailto:support@thehangover.in'), 1)
