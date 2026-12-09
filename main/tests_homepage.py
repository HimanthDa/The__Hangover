"""Homepage redesign tests (Dec 2026): hero, section order, Best
Sellers flag, testimonials visibility, newsletter capture, new FAQs.

Honesty is pinned: no invented ratings, testimonials, customers,
scarcity or wine-purchase claims anywhere on the homepage. Best
Sellers are owner-curated picks (is_best_seller), never a sales
ranking — the store has no sales data yet.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from main.models import NewsletterSignup, Testimonial
from products.models import Category, Product

User = get_user_model()

HOME_URL = reverse('main:home')
NEWSLETTER_URL = reverse('main:newsletter_signup')
ADD_URL = reverse('accounts:dashboard_product_add')


def make_product(name, slug, category, price=50, is_best_seller=False,
                 is_restricted=False, in_stock=True, featured=False):
    return Product.objects.create(
        category=category, name=name, slug=slug, brand='BrandX',
        price=price, description=f'{name} description.',
        ingredients='Water, flavour.', history='A drink with a history.',
        is_best_seller=is_best_seller, is_restricted=is_restricted,
        in_stock=in_stock, featured=featured)


class HomepageBase(TestCase):
    """Four flagged picks (one per category) plus an unflagged drink
    and a flagged-but-restricted wine that must never be a Best Seller."""

    def setUp(self):
        self.soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cold = Category.objects.create(
            name='Cold Drinks', slug='cold-drinks')
        self.tea = Category.objects.create(name='Tea', slug='tea')
        self.coffee = Category.objects.create(
            name='Coffee', slug='coffee')
        self.wines = Category.objects.create(name='Wines', slug='wines')
        self.cola = make_product(
            'Classic Cola', 'classic-cola', self.soft, price=45,
            is_best_seller=True, featured=True)
        self.lassi = make_product(
            'Mango Lassi', 'mango-lassi', self.cold, price=90,
            is_best_seller=True)
        self.matcha = make_product(
            'Green Tea Matcha', 'green-tea-matcha', self.tea, price=180,
            is_best_seller=True)
        self.coffee_prod = make_product(
            'Arabica Coffee', 'arabica-coffee', self.coffee, price=550,
            is_best_seller=True)
        self.soda = make_product(
            'Orange Soda', 'orange-soda', self.soft, price=45)
        self.wine = make_product(
            'Tempranillo Reserva', 'tempranillo-reserva', self.wines,
            price=1250, is_best_seller=True, is_restricted=True)

    def home_content(self):
        response = self.client.get(HOME_URL)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def best_sellers_slice(self, content):
        start = content.index('id="best-sellers"')
        end = content.index('id="categories"')
        return content[start:end]


class HeroTests(HomepageBase):
    def test_new_headline_and_ctas(self):
        content = self.home_content()
        self.assertIn('Premium Drinks Curated for Every Taste', content)
        self.assertNotIn('Good drinks, made easy', content)
        self.assertIn('Shop Best Sellers', content)
        self.assertIn('Browse Collections', content)
        self.assertIn('href="#best-sellers"', content)
        self.assertIn('href="#categories"', content)
        self.assertIn('hero-sketches.webp', content)

    def test_hero_trust_lines_are_honest(self):
        content = self.home_content()
        self.assertIn('Secure Checkout', content)
        self.assertIn('Curated Premium Selection', content)
        self.assertIn('Pay securely by UPI', content)
        self.assertIn('Support by email and contact form', content)
        self.assertNotIn('Age-Verified Wine Purchases', content)
        self.assertNotIn('Fast Customer Support', content)

    def test_exactly_one_h1(self):
        content = self.home_content()
        self.assertEqual(content.count('<h1'), 1)

    def test_no_invented_social_proof_anywhere(self):
        content = self.home_content()
        lowered = content.lower()
        self.assertNotIn('500+', content)
        self.assertNotIn('Most ordered', content)
        self.assertNotIn('Limited stock available', content)
        self.assertNotIn('buy wine online', lowered)
        self.assertNotIn('Customer Favorite', content)
        self.assertNotIn('Trending', content)
        self.assertNotIn('\u2605', content)  # no star ratings

    def test_meta_description_has_honest_keywords(self):
        content = self.home_content()
        self.assertIn(
            'Shop premium beverages online at The Hangover', content)
        self.assertIn('specialty tea', content)
        self.assertIn('6 drinks across', content)


class SectionOrderTests(HomepageBase):
    def test_sections_follow_the_buying_journey(self):
        content = self.home_content()
        positions = [
            content.index('Why Shop With The Hangover?'),
            content.index('id="best-sellers"'),
            content.index('id="categories"'),
            content.index('id="featured-drinks"'),
            content.index('id="faq"'),
            content.index('Ready to Discover Your Next Favorite Drink?'),
        ]
        self.assertEqual(positions, sorted(positions))


class BestSellerTests(HomepageBase):
    def test_flagged_products_appear(self):
        content = self.home_content()
        section = self.best_sellers_slice(content)
        for name in ('Classic Cola', 'Mango Lassi', 'Green Tea Matcha',
                     'Arabica Coffee'):
            self.assertIn(name, section)
        self.assertNotIn('Orange Soda', section)

    def test_restricted_product_never_a_best_seller(self):
        content = self.home_content()
        section = self.best_sellers_slice(content)
        self.assertNotIn('Tempranillo Reserva', section)

    def test_section_hidden_when_nothing_flagged(self):
        Product.objects.update(is_best_seller=False)
        content = self.home_content()
        self.assertNotIn('id="best-sellers"', content)

    def test_dashboard_flag_controls_the_section(self):
        staff = User.objects.create_user(
            username='owner', email='owner@example.com',
            password='pass1234', is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(ADD_URL, {
            'name': 'Dashboard Cola',
            'category': self.soft.id,
            'brand': 'BrandX',
            'price': '45.00',
            'description': 'A dashboard cola.',
            'ingredients': 'Water, flavour.',
            'subcategory': '',
            'stock_quantity': '10',
            'is_active': 'on',
            'is_restricted': '',
            'is_best_seller': 'on',
        })
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(name='Dashboard Cola')
        self.assertTrue(product.is_best_seller)
        content = self.home_content()
        self.assertIn('Dashboard Cola',
                      self.best_sellers_slice(content))


class WineDemoPreservedTests(TestCase):
    def test_wine_only_homepage_has_no_add_to_cart(self):
        wines = Category.objects.create(name='Wines', slug='wines')
        make_product('Tempranillo Reserva', 'tempranillo-reserva',
                     wines, price=1250, is_restricted=True, featured=True)
        response = self.client.get(HOME_URL)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Demo Only', content)
        self.assertNotIn('Add to Cart', content)


class TestimonialTests(HomepageBase):
    def test_section_hidden_with_no_testimonials(self):
        content = self.home_content()
        self.assertNotIn('Loved by Beverage Enthusiasts', content)

    def test_approved_testimonial_shows(self):
        Testimonial.objects.create(
            customer_name='Asha', location='Punjab',
            quote='The coffee is excellent and delivery was smooth.',
            is_approved=True)
        content = self.home_content()
        self.assertIn('Loved by Beverage Enthusiasts', content)
        self.assertIn('The coffee is excellent', content)
        self.assertIn('Asha, Punjab', content)

    def test_unapproved_testimonial_stays_hidden(self):
        Testimonial.objects.create(
            customer_name='Ravi',
            quote='This should not appear yet.',
            is_approved=False)
        content = self.home_content()
        self.assertNotIn('Loved by Beverage Enthusiasts', content)
        self.assertNotIn('This should not appear yet.', content)


class CategoryCopyTests(HomepageBase):
    def test_new_category_copy(self):
        content = self.home_content()
        self.assertIn(
            'Refreshing favorites perfect for every occasion.', content)
        self.assertIn(
            'Crafted blends for productive mornings and relaxing '
            'evenings.', content)
        self.assertIn(
            'Curated wines for celebrations, dinners, and special '
            'moments.', content)
        self.assertIn('Demo collection', content)

    def test_counts_still_come_from_the_database(self):
        content = self.home_content()
        self.assertIn('3 drinks', content)  # cola + soda (soft) + lassi


class FaqTests(HomepageBase):
    def test_new_faqs_present(self):
        content = self.home_content()
        for question in (
                'Are all products authentic?',
                'How long does delivery take?',
                'How are wines stored?',
                'What if my order arrives damaged?',
                'Do you offer customer support?'):
            self.assertIn(question, content)

    def test_new_faq_answers_promise_nothing_unverified(self):
        content = self.home_content()
        self.assertIn('Delivery times are not published yet', content)
        self.assertIn(
            'Our wines are a demo-only collection', content)
        self.assertIn('photo of the damage', content)
        self.assertNotIn('guaranteed', content.lower())


class BrandStoryTests(HomepageBase):
    def test_brand_story_states_facts_only(self):
        content = self.home_content()
        self.assertIn('About The Hangover', content)
        self.assertIn('demo-only wine collection', content)
        self.assertIn('Read Our Story', content)


class NewsletterTests(TestCase):
    def setUp(self):
        # The per-IP signup limit lives in the cache, which persists
        # across tests in one process — clear it so each test starts
        # with a fresh allowance.
        from django.core.cache import cache
        cache.clear()

    def test_footer_has_newsletter_form(self):
        response = self.client.get(HOME_URL)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Get New Arrivals', content)
        self.assertIn('newsletter-signup', content)
        self.assertIn('name="email"', content)

    def test_valid_signup_is_saved(self):
        response = self.client.post(
            NEWSLETTER_URL, {'email': 'fan@example.com'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            NewsletterSignup.objects.filter(
                email='fan@example.com').exists())
        self.assertContains(response, 'on the list for new arrivals')

    def test_duplicate_email_keeps_one_row(self):
        self.client.post(NEWSLETTER_URL, {'email': 'fan@example.com'})
        self.client.post(NEWSLETTER_URL, {'email': 'fan@example.com'})
        self.assertEqual(
            NewsletterSignup.objects.filter(
                email='fan@example.com').count(), 1)

    def test_invalid_email_is_rejected(self):
        response = self.client.post(
            NEWSLETTER_URL, {'email': 'not-an-email'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(NewsletterSignup.objects.exists())
        self.assertContains(response, 'valid email address')

    def test_get_is_not_allowed(self):
        response = self.client.get(NEWSLETTER_URL)
        self.assertEqual(response.status_code, 405)

    def test_rate_limit_blocks_a_sixth_signup(self):
        for i in range(5):
            self.client.post(
                NEWSLETTER_URL, {'email': f'fan{i}@example.com'})
        self.assertEqual(NewsletterSignup.objects.count(), 5)
        response = self.client.post(
            NEWSLETTER_URL, {'email': 'fan5@example.com'}, follow=True)
        self.assertEqual(NewsletterSignup.objects.count(), 5)
        self.assertContains(response, 'several times already')
