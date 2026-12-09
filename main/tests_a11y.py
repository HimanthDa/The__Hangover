"""Phase 7 tests: accessibility and responsive layout.

Checks the rendered pages (not the stylesheet file): skip link,
landmarks, labels, alt text, heading structure, live regions, and
the payment page no longer carrying an inline grid that broke the
mobile layout. Colour contrast is checked by computing WCAG ratios
for the palette tokens the stylesheet uses.
"""

import re

from django.test import TestCase
from django.urls import reverse

from products.models import Category, Product


def _luminance(hex_color):
    h = hex_color.lstrip('#')
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def channel(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = channel(r), channel(g), channel(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg, bg):
    la, lb = _luminance(fg), _luminance(bg)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class AccessibilityTests(TestCase):
    def test_home_has_skip_link_and_main_landmark(self):
        response = self.client.get(reverse('main:home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="skip-link"')
        self.assertContains(response, 'href="#main-content"')
        self.assertContains(response, 'id="main-content"')

    def test_home_has_one_h1_and_semantic_landmarks(self):
        response = self.client.get(reverse('main:home'))
        content = response.content.decode()
        self.assertEqual(len(re.findall(r'<h1', content)), 1)
        for tag in ('<header', '<nav', '<main', '<footer'):
            self.assertIn(tag, content)

    def test_images_have_alt_text(self):
        category = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        for url in (
            reverse('main:home'),
            reverse('products:list'),
            reverse('products:detail', args=['cola']),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            for img in re.findall(r'<img[^>]*>', response.content.decode()):
                self.assertIn('alt=', img, img)

    def test_form_inputs_have_labels(self):
        # Every non-hidden input with an id must have a <label for>
        # or an aria-label. (Checkboxes wrapped in a label are fine;
        # they have no id.)
        # The checkout page redirects when the cart is empty, so fill
        # it first.
        category = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        product = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.client.post(reverse('cart:add', args=[product.id]), {'quantity': '1'})
        for url in (
            reverse('orders:checkout'),
            reverse('accounts:login'),
            reverse('accounts:signup'),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            content = response.content.decode()
            for match in re.finditer(r'<input[^>]*>', content):
                tag = match.group(0)
                if 'type="hidden"' in tag:
                    continue
                id_match = re.search(r'id="([^"]+)"', tag)
                if not id_match:
                    continue
                input_id = id_match.group(1)
                self.assertTrue(
                    f'<label for="{input_id}"' in content
                    or 'aria-label=' in tag,
                    f'{url}: input #{input_id} has no label: {tag}',
                )

    def test_age_gate_error_is_announced(self):
        response = self.client.get(reverse('main:home'))
        self.assertContains(response, 'id="age-gate-error"')
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'aria-expanded')

    def test_faq_uses_native_disclosure(self):
        response = self.client.get(reverse('main:home'))
        self.assertContains(response, '<details')
        self.assertContains(response, 'faq-category')

    def test_messages_have_alert_role(self):
        # A message is only rendered when one exists; force one by
        # visiting a page that sets a message (bad checkout POST).
        category = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        product = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.client.post(reverse('cart:add', args=[product.id]), {'quantity': '1'})
        self.client.get(reverse('orders:checkout'))
        response = self.client.post(
            reverse('orders:checkout'),
            {'email': 'not-an-email', 'checkout_key': self.client.session.get('checkout_key')},
        )
        self.assertContains(response, 'role="alert"')

    def test_payment_page_has_no_inline_grid(self):
        # The old inline "grid-template-columns: 1fr 340px" overrode
        # the stylesheet's 900px collapse and overflowed on phones.
        # Checkout needs a delivery zone covering the PIN.
        from delivery.models import DeliveryZone
        DeliveryZone.objects.create(
            name='Ludhiana', pin_prefixes='141, 142', delivery_fee=49)
        category = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        product = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.client.post(reverse('cart:add', args=[product.id]), {'quantity': '1'})
        self.client.get(reverse('orders:checkout'))
        data = {
            'email': 'buyer@example.com', 'first_name': 'Test',
            'last_name': 'Buyer', 'address': 'Flat 1',
            'city': 'Ludhiana', 'state': 'Punjab',
            'postal_code': '141001', 'country': 'INDIA',
            'checkout_key': self.client.session.get('checkout_key'),
        }
        response = self.client.post(reverse('orders:checkout'), data)
        self.assertEqual(response.status_code, 302)
        pay_response = self.client.get(response.url)
        self.assertEqual(pay_response.status_code, 200)
        content = pay_response.content.decode()
        self.assertNotIn('grid-template-columns: 1fr 340px', content)
        self.assertIn('checkout-layout', content)


class ContrastTests(TestCase):
    """WCAG 2.2 AA: 4.5:1 for normal text."""

    def test_palette_passes_aa(self):
        pairs = [
            ('body text', '#1f2937', '#ffffff'),
            ('muted text', '#6b7280', '#ffffff'),
            ('red accent', '#a6192e', '#ffffff'),
            ('white on navy', '#ffffff', '#12264a'),
            ('white on red', '#ffffff', '#a6192e'),
            ('success', '#2d6a2d', '#ffffff'),
            ('error', '#a52a2a', '#ffffff'),
            # Footer text on the footer background (was 4.43:1, failed).
            ('footer text', '#565d68', '#f5f5f5'),
        ]
        for name, fg, bg in pairs:
            self.assertGreaterEqual(
                contrast(fg, bg), 4.5,
                f'{name} {fg} on {bg} is {contrast(fg, bg):.2f}:1',
            )
