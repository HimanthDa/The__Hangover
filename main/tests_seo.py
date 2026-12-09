"""Phase 9 tests: SEO head, structured data, breadcrumbs, noindex,
pagination and query optimisation."""

import json

from django.test import TestCase
from django.urls import reverse

from products.models import Category, Product


def make_product(name='Cola', slug='cola', price=50, in_stock=True):
    category, _ = Category.objects.get_or_create(
        name='Soft Drinks', slug='soft-drinks')
    return Product.objects.create(
        category=category, name=name, slug=slug, brand='BrandX',
        price=price, description='A refreshing cola.',
        in_stock=in_stock)


class SeoHeadTests(TestCase):
    def test_home_has_meta_canonical_og_and_organization(self):
        # The catalogue count in the meta description comes from the
        # database, so the test seeds products first.
        make_product(name='Cola', slug='cola', price=50)
        make_product(name='Lemonade', slug='lemonade', price=60)
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('name="description"', content)
        self.assertIn('2 drinks across', content)
        self.assertNotIn('53 soft drinks', content)
        self.assertIn('rel="canonical"', content)
        self.assertIn('https://the-hangover-ne58.vercel.app/', content)
        self.assertIn('og:title', content)
        self.assertIn('og:image', content)
        self.assertIn('hero-sketches.webp', content)
        self.assertIn('"@type": "Organization"', content)
        self.assertIn('SearchAction', content)

    def test_product_detail_has_product_offer_and_breadcrumbs(self):
        product = make_product(price=199)
        response = self.client.get(
            reverse('products:detail', args=[product.slug]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # Parse the JSON-LD and check its contents exactly: the offer
        # carries the real price and stock state, and no review or
        # rating block is invented (the site has no reviews).
        script = content.split(
            '<script type="application/ld+json">')[1].split('</script>')[0]
        data = json.loads(script)
        products = data['@graph'][1]
        self.assertEqual(products['@type'], 'Product')
        self.assertEqual(products['offers']['price'], '199.00')
        self.assertEqual(products['offers']['priceCurrency'], 'INR')
        self.assertEqual(
            products['offers']['availability'],
            'https://schema.org/InStock')
        self.assertNotIn('aggregateRating', products)
        self.assertNotIn('review', products)
        self.assertEqual(data['@graph'][0]['@type'], 'BreadcrumbList')
        self.assertIn('aria-label="Breadcrumb"', content)
        self.assertIn('All Drinks', content)
        self.assertIn('og:type" content="product"', content)

    def test_out_of_stock_product_is_out_of_stock_in_offer(self):
        product = make_product(in_stock=False)
        response = self.client.get(
            reverse('products:detail', args=[product.slug]))
        self.assertIn('OutOfStock', response.content.decode())

    def test_list_canonical_has_no_query_string(self):
        make_product()
        response = self.client.get(
            reverse('products:list') + '?q=cola&min_price=10')
        content = response.content.decode()
        self.assertIn(
            '<link rel="canonical" href="https://the-hangover-ne58.vercel.app/products/">',
            content)

    def test_detail_headings_do_not_skip_levels(self):
        product = make_product()
        product.ingredients = 'Cola, water, sugar.'
        product.history = 'Cola was first sold in the 19th century.'
        product.save()
        response = self.client.get(
            reverse('products:detail', args=[product.slug]))
        content = response.content.decode()
        self.assertIn('<h1>', content)
        self.assertIn('<h2>Ingredients</h2>', content)
        self.assertIn('<h2>History</h2>', content)
        self.assertNotIn('<h3>Ingredients</h3>', content)
        self.assertNotIn('<h3>History</h3>', content)

    def test_robots_txt_disallows_private_paths(self):
        response = self.client.get('/robots.txt')
        content = response.content.decode()
        for path in ['/admin/', '/accounts/', '/cart/', '/orders/',
                     '/payments/']:
            self.assertIn(f'Disallow: {path}', content)
        self.assertIn('Sitemap:', content)


class NoIndexTests(TestCase):
    def test_private_pages_are_noindex(self):
        # Checkout needs a non-empty cart, or it redirects to the cart.
        product = make_product()
        self.client.post(
            reverse('cart:add', args=[product.id]), {'quantity': '1'})
        for url in [
            reverse('cart:cart'),
            reverse('accounts:login'),
            reverse('accounts:signup'),
            reverse('orders:checkout'),
        ]:
            response = self.client.get(url)
            self.assertContains(
                response, 'noindex, nofollow', status_code=200)

    def test_public_pages_are_indexable(self):
        make_product()
        for url in [reverse('main:home'), reverse('products:list')]:
            response = self.client.get(url)
            self.assertContains(
                response, 'index, follow', status_code=200)
            self.assertNotContains(response, 'noindex')


class PaginationTests(TestCase):
    def _make_many(self, n=30):
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        for i in range(n):
            Product.objects.create(
                category=category, name=f'Drink {i:02d}',
                slug=f'drink-{i:02d}', brand='BrandX', price=50,
                description='Soda')

    def test_product_list_paginates_at_24(self):
        self._make_many(30)
        page1 = self.client.get(reverse('products:list'))
        self.assertContains(page1, '30 results')
        self.assertContains(page1, 'Page 1 of 2')
        page2 = self.client.get(reverse('products:list') + '?page=2')
        self.assertContains(page2, 'Page 2 of 2')
        # Page 2 canonicalises to itself, page 1 to the plain list.
        self.assertIn(
            'href="https://the-hangover-ne58.vercel.app/products/?page=2"',
            page2.content.decode())
        self.assertIn(
            'href="https://the-hangover-ne58.vercel.app/products/"',
            page1.content.decode())

    def test_product_list_filter_kept_across_pages(self):
        self._make_many(30)
        response = self.client.get(
            reverse('products:list') + '?q=Drink&page=2')
        self.assertContains(response, 'q=Drink')

    def test_order_history_paginates(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234')
        from orders.models import Order
        for i in range(25):
            Order.objects.create(
                user=user, email='buyer@example.com', first_name='T',
                last_name='B', address='Flat 1', city='Ludhiana',
                state='Punjab', postal_code='141001', country='INDIA',
                subtotal=50, total=50, status='awaiting_payment')
        self.client.login(username='buyer', password='pass1234')
        response = self.client.get(reverse('orders:history'))
        self.assertContains(response, 'Page 1 of 2')


class QueryTests(TestCase):
    def _count_queries(self, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(url)
        return ctx

    def test_cart_query_count_does_not_grow_with_items(self):
        """N+1 check: one product query for the whole cart, however
        many items it holds."""
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        products = [
            Product.objects.create(
                category=category, name=f'Drink {i}', slug=f'drink-{i}',
                brand='BrandX', price=50, description='Soda')
            for i in range(5)
        ]
        self.client.post(
            reverse('cart:add', args=[products[0].id]), {'quantity': '1'})
        one_item = self._count_queries(reverse('cart:cart'))
        for product in products[1:]:
            self.client.post(
                reverse('cart:add', args=[product.id]), {'quantity': '1'})
        five_items = self._count_queries(reverse('cart:cart'))
        self.assertEqual(len(one_item), len(five_items))
        # The catalogue-count query (SELECT COUNT(*) ...) from the
        # context processor is one bounded query per request, not
        # per cart item, so it is excluded from the N+1 count.
        product_queries = [
            q for q in five_items
            if 'products_product' in q['sql']
            and 'COUNT(' not in q['sql']]
        self.assertEqual(len(product_queries), 1)

    def test_product_detail_uses_select_related(self):
        product = make_product()
        ctx = self._count_queries(
            reverse('products:detail', args=[product.slug]))
        # The catalogue-count query (SELECT COUNT(*) ...) from the
        # context processor is one bounded query per request, so it
        # is excluded from the N+1 count.
        product_queries = [
            q for q in ctx
            if 'products_product' in q['sql']
            and 'COUNT(' not in q['sql']]
        # Two product queries, no more: the product itself (with its
        # category JOINed in) and the one related-products query
        # (Phase 5). The related list is a single query, not one per
        # item, so there is still no N+1.
        self.assertEqual(len(product_queries), 2)
        # The category comes back in the same query (JOIN), so the
        # detail page needs no second product/category query.
        self.assertIn('JOIN', product_queries[0]['sql'].upper())


class ImageTests(TestCase):
    def test_product_card_images_are_lazy(self):
        # 'classic-cola' is in the static image map, so the card
        # renders a real <img>; a product with no image shows a
        # "No image" placeholder instead.
        make_product(name='Classic Cola', slug='classic-cola')
        response = self.client.get(reverse('products:list'))
        self.assertContains(response, 'loading="lazy"')

    def test_category_tiles_are_lazy(self):
        response = self.client.get(reverse('main:home'))
        self.assertContains(response, 'loading="lazy"')

    def test_detail_image_has_fetch_priority(self):
        product = make_product(name='Classic Cola', slug='classic-cola')
        response = self.client.get(
            reverse('products:detail', args=[product.slug]))
        self.assertContains(response, 'fetchpriority="high"')
