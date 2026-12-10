"""Homepage redesign tests (Dec 2026): hero, section order, Best
Sellers flag, testimonials visibility, newsletter capture, new FAQs.

Honesty is pinned: no invented ratings, testimonials, customers,
scarcity or wine-purchase claims anywhere on the homepage. Best
Sellers are owner-curated picks (is_best_seller), never a sales
ranking — the store has no sales data yet.
"""

import json
import re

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
        self.assertIn(
            'From Morning-After Brews to Evening Mixers — Curated '
            'Drinks for Every Mood.', content)
        self.assertNotIn('Premium Drinks Curated for Every Taste', content)
        self.assertNotIn('Good drinks, made easy', content)
        self.assertIn(
            'Explore handpicked specialty coffees, artisanal teas, '
            'and refreshing cold drinks delivered across India',
            content)
        self.assertIn('curated cellar wine showcase', content)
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
            content.index('id="best-sellers"'),
            content.index('id="categories"'),
            content.index('id="featured-drinks"'),
            content.index('Why Shop With The Hangover?'),
            content.index('id="faq"'),
            content.index('Ready to Discover Your Next Favorite Drink?'),
        ]
        self.assertEqual(positions, sorted(positions))

    def test_why_shop_is_below_view_all_products(self):
        content = self.home_content()
        self.assertLess(content.index('View All Products'),
                        content.index('Why Shop With The Hangover?'))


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
        # The dashboard is owner-only: this staff user must be the
        # owner account (settings.OWNER_EMAIL) to add a product.
        staff = User.objects.create_user(
            username='owner', email='himanthd06@gmail.com',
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


class FeaturedDedupTests(TestCase):
    """Featured Drinks excludes Best Sellers, so no drink appears
    twice on the homepage."""

    def test_best_seller_appears_once_in_best_sellers_only(self):
        soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        make_product('Classic Cola', 'classic-cola', soft, price=45,
                     is_best_seller=True, featured=True)
        make_product('Orange Soda', 'orange-soda', soft, price=45,
                     featured=True)
        content = self.client.get(HOME_URL).content.decode()
        featured = content[content.index('id="featured-drinks"'):
                           content.index('id="why-shop-with-us"')]
        self.assertIn('Orange Soda', featured)
        self.assertNotIn('Classic Cola', featured)
        section = content[content.index('id="best-sellers"'):
                          content.index('id="categories"')]
        self.assertIn('Classic Cola', section)


class HeroCtaStyleTests(TestCase):
    def test_browse_collections_link_is_not_underlined(self):
        from django.contrib.staticfiles import finders
        path = finders.find('css/style.css')
        self.assertIsNotNone(path, 'style.css not found')
        with open(path, encoding='utf-8') as handle:
            css = handle.read()
        block = re.search(r'\.hero-cta-secondary\s*\{([^}]*)\}', css)
        self.assertIsNotNone(block, '.hero-cta-secondary rule missing')
        self.assertIn('text-decoration: none', block.group(1))


class WineDemoPreservedTests(TestCase):
    """Featured Drinks shows only purchasable products: demo wines
    are filtered out of the loop, while the wine category still
    discloses demo-only."""

    def test_featured_loop_excludes_demo_wines(self):
        wines = Category.objects.create(name='Wines', slug='wines')
        soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        make_product('Tempranillo Reserva', 'tempranillo-reserva',
                     wines, price=1250, is_restricted=True, featured=True)
        make_product('Classic Cola', 'classic-cola', soft, price=45,
                     featured=True)
        content = self.client.get(HOME_URL).content.decode()
        start = content.index('id="featured-drinks"')
        featured = content[start:]
        self.assertIn('Classic Cola', featured)
        self.assertNotIn('Tempranillo Reserva', featured)
        self.assertIn('Add to Cart', featured)
        self.assertIn('Demo collection', content)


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

    def test_new_faq_answers_state_owner_policies(self):
        # Owner-stated policies (Dec 2026, directed twice): delivery
        # times, the Rs. 499 free-delivery threshold and the 15-minute
        # verification promise are his commitments, not verified facts
        # — operations must actually meet them.
        content = self.home_content()
        self.assertIn('Orders are dispatched within 24–48 hours', content)
        self.assertIn('3–5 business days for metro cities', content)
        self.assertIn('free delivery on orders above ₹499', content)
        self.assertIn('₹49 flat fee on orders below ₹499', content)
        self.assertIn(
            'Our wines are a demo-only collection', content)
        self.assertIn('photo of the damage', content)
        self.assertNotIn('guaranteed', content.lower())

    def test_pay_answer_uses_positive_upi_framing(self):
        content = self.home_content()
        self.assertIn('zero gateway fees', content)
        self.assertIn('GPay, PhonePe, Paytm', content)
        self.assertIn('12-digit UPI Ref/UTR number', content)
        self.assertIn('never asks for your UPI PIN or OTP', content)
        # Owner-stated SLA (Dec 2026): the Secure Payments card now
        # promises verification within 15 minutes.
        self.assertIn('confirms your order within 15 minutes', content)


class BrandStoryTests(HomepageBase):
    def test_brand_story_states_owner_copy(self):
        content = self.home_content()
        self.assertIn('About The Hangover', content)
        self.assertIn('private cellar wine showcase', content)
        self.assertIn('full ingredients', content)
        self.assertIn('transparent pricing', content)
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
        self.assertIn(
            'Join beverage lovers getting early access', content)
        self.assertNotIn('₹100 Off', content)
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


class AnnouncementBarTests(HomepageBase):
    """One announcement bar only, in the owner's words, with the
    count from the database. The site-wide demo disclaimer was
    removed at his explicit direction — disclosure now lives on the
    wine surfaces only."""

    def test_single_announcement_bar_with_owner_copy(self):
        content = self.home_content()
        count = Product.objects.filter(
            is_active=True, in_stock=True).count()
        self.assertIn(
            f'{count} Curated Beverages Delivered Across India',
            content)
        self.assertIn('Instant Zero-Fee UPI Checkout', content)
        self.assertIn('Shop all', content)

    def test_site_wide_demo_disclaimer_removed(self):
        content = self.home_content()
        self.assertNotIn('demo-strip', content)
        self.assertNotIn('Wines are demo-only for now', content)
        self.assertNotIn("can't be bought for real yet", content)
        # Wine surfaces still disclose demo-only.
        self.assertIn('Demo collection', content)


class WhySubtitleTests(HomepageBase):
    def test_why_subtitle_uses_owner_copy(self):
        content = self.home_content()
        self.assertIn(
            'curated drinks in one shop — specialty coffees, '
            'artisanal teas, refreshing soft drinks, and our cellar '
            'showcase.', content)
        why = content[content.index('id="why-shop-with-us"'):
                      content.index('id="brand-story"')]
        self.assertNotIn('demo-only wine collection', why)


class PackSizeTests(TestCase):
    def test_pack_size_shown_when_supplied(self):
        soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        make_product('Classic Cola', 'classic-cola', soft, price=45,
                     featured=True)
        cola = Product.objects.get(slug='classic-cola')
        cola.package_size = '750 ml bottle'
        cola.save()
        content = self.client.get(HOME_URL).content.decode()
        self.assertIn('750 ml bottle', content)
        self.assertIn('product-card-pack', content)

    def test_no_pack_line_when_pack_size_missing(self):
        soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        make_product('Classic Cola', 'classic-cola', soft, price=45,
                     featured=True)
        content = self.client.get(HOME_URL).content.decode()
        self.assertNotIn('Pack size not listed', content)
        self.assertNotIn('product-card-pack-empty', content)
        self.assertNotIn('product-card-pack', content)


class BestSellerBadgeTests(HomepageBase):
    def test_badge_only_on_flagged_picks(self):
        content = self.home_content()
        section = self.best_sellers_slice(content)
        self.assertEqual(section.count('best-seller-badge'), 4)
        self.assertEqual(section.count('Best Seller</span>'), 4)

    def test_no_badge_on_restricted_wine(self):
        # Verify age through the real endpoint: writing client.session
        # directly is unreliable with the signed-cookie session backend.
        response = self.client.post(
            reverse('main:age_verify'), {'date_of_birth': '1990-01-01'})
        self.assertEqual(response.status_code, 200)
        url = reverse('products:list_by_category',
                      kwargs={'category_slug': 'wines'})
        content = self.client.get(url).content.decode()
        self.assertIn('Demo Only', content)
        self.assertNotIn('best-seller-badge', content)

    def test_no_rating_row_anywhere(self):
        content = self.home_content()
        self.assertNotIn('\u2605 4.8', content)  # no fabricated star rating
        self.assertNotIn('4.8 \u2022 Authentic Brand', content)


class TitleTests(HomepageBase):
    def test_homepage_title(self):
        content = self.home_content()
        self.assertIn(
            '<title>The Hangover | Buy Specialty Coffee, Artisanal '
            'Tea &amp; Cold Drinks Online in India</title>', content)


class CategoryHeadingTests(HomepageBase):
    def test_category_card_headings_are_h3(self):
        content = self.home_content()
        self.assertEqual(
            content.count('<h3 class="category-card-title">'), 3)
        self.assertNotIn('<h2 class="category-card-title">', content)


class FaqJsonLdTests(HomepageBase):
    def _faq_page(self, content):
        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            content, re.DOTALL)
        self.assertTrue(blocks, 'no JSON-LD block on the homepage')
        parsed = [json.loads(block) for block in blocks]
        faq_pages = [block for block in parsed
                     if isinstance(block, dict)
                     and block.get('@type') == 'FAQPage']
        self.assertEqual(len(faq_pages), 1)
        return faq_pages[0]

    def test_faq_schema_matches_published_faq(self):
        content = self.home_content()
        faq = self._faq_page(content)
        questions = [item['name'] for item in faq['mainEntity']]
        summaries = re.findall(r'<summary>(.*?)</summary>', content)
        self.assertEqual(len(questions), 16)
        self.assertEqual(sorted(questions), sorted(summaries))

    def test_faq_schema_answers_match_the_page(self):
        content = self.home_content()
        faq = self._faq_page(content)
        by_name = {item['name']: item['acceptedAnswer']['text']
                   for item in faq['mainEntity']}
        self.assertIn('zero gateway fees', by_name['How do I pay?'])
        self.assertNotIn('15 minutes', by_name['How do I pay?'])
        # Owner-stated delivery policies (Dec 2026): times and the
        # Rs. 499 / Rs. 49 fee rule are his commitments.
        self.assertIn('24–48 hours',
                      by_name['How long does delivery take?'])
        self.assertIn('3–5 business days for metro cities',
                      by_name['How long does delivery take?'])
        self.assertIn('₹499', by_name['How does delivery work?'])
        self.assertIn('₹49 flat fee', by_name['How does delivery work?'])
        self.assertIn(
            'confirm they are 20 or older before browsing',
            by_name['Do I need to be 20 or older?'])


class FssaiTests(HomepageBase):
    def test_footer_fssai_block(self):
        content = self.home_content()
        self.assertIn('FSSAI Lic. No.: Pending', content)
        self.assertIn('100% Authentic Branded Beverages', content)
        self.assertIn('footer-fssai', content)
