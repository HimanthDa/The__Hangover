from html.parser import HTMLParser

from django.test import TestCase, Client
from django.urls import reverse
from products.models import Category, Product
from orders.models import Order


class CheckoutTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 1, Sunrise Apartments',
            'address_line2': 'MG Road',
            'landmark': 'Near post office',
            'city': 'Ludhiana',
            'state': 'Punjab',
            'postal_code': '141001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }
        # Checkout is blocked for PINs no delivery zone covers.
        from decimal import Decimal
        from delivery.models import DeliveryZone
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana',
            pin_prefixes='141, 142',
            delivery_fee=Decimal('49'),
            free_delivery_threshold=Decimal('500'),
            min_order_amount=Decimal('99'),
        )

    def _fill_cart(self):
        # Fill the cart through the real add-to-cart endpoint: writing
        # to client.session directly does not work with the signed-
        # cookie session backend (the cookie is only set by a response).
        response = self.client.post(
            reverse('cart:add', args=[self.prod.id]), {'quantity': '2'},
        )
        self.assertEqual(response.status_code, 302)

    def _get_checkout_key(self):
        # GET the checkout page first: it issues the idempotency key.
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def test_checkout_creates_order_with_structured_address(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.address, 'Flat 1, Sunrise Apartments')
        self.assertEqual(order.address_line2, 'MG Road')
        self.assertEqual(order.landmark, 'Near post office')
        self.assertEqual(order.status, 'awaiting_payment')

    def test_duplicate_submit_creates_one_order(self):
        self._fill_cart()
        key = self._get_checkout_key()
        data = dict(self.valid, checkout_key=key)
        first = self.client.post(self.url, data)
        self.assertEqual(first.status_code, 302)
        # The cart is now empty, so refill it and replay the same key.
        self._fill_cart()
        second = self.client.post(self.url, data)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(Order.objects.count(), 1)
        # The replay goes to the same payment page, not a new order.
        self.assertEqual(second.url, first.url)

    def test_bad_pin_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, postal_code='123', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_bad_phone_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, phone='12345', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_bad_email_is_rejected(self):
        self._fill_cart()
        data = dict(self.valid, email='not-an-email', checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_save_address_consent_is_respected(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        data.pop('save_address')
        self.client.post(self.url, data)
        self.assertNotIn('last_address', self.client.session)

    def test_save_address_checked_stores_address(self):
        self._fill_cart()
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        self.client.post(self.url, data)
        saved = self.client.session.get('last_address', {})
        self.assertEqual(saved.get('city'), 'Ludhiana')
        self.assertEqual(saved.get('address_line2'), 'MG Road')

    def test_place_order_button_is_inside_post_form_with_saved_address(self):
        # Regression (9 Dec 2026): the "Use a saved address" GET form
        # used to be nested inside the POST checkout form. Browsers
        # close the outer form at the inner </form>, so Place Order
        # ended up outside any form and clicking it did nothing —
        # but only for logged-in customers who already had a saved
        # address, which is why guest checkouts kept working.
        from django.contrib.auth import get_user_model

        from accounts.models import SavedAddress
        user = get_user_model().objects.create_user(
            username='savedaddr', email='saved@example.com',
            password='TestPass1234')
        SavedAddress.objects.create(
            user=user, label='Home', first_name='Test', last_name='Buyer',
            phone='9876543210', address='Flat 1', city='Ludhiana',
            state='Punjab', postal_code='141001', country='INDIA',
            is_default=True)
        self.client.force_login(user)
        self._fill_cart()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        parser = _CheckoutFormStructure()
        parser.feed(response.content.decode())
        self.assertTrue(
            parser.place_order_in_post_form,
            'Place Order button is not inside the POST checkout form')
        self.assertFalse(
            parser.nested_get_form,
            'saved-address form is nested inside the POST form')


class _CheckoutFormStructure(HTMLParser):
    """Walks the checkout page and records whether the Place Order
    button sits inside the POST checkout form, and whether any other
    form is nested inside it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.form_stack = []
        self.in_post_form = False
        self.in_button = False
        self.place_order_in_post_form = False
        self.nested_get_form = False

    def handle_starttag(self, tag, attrs):
        if tag == 'form':
            attrs = dict(attrs)
            self.form_stack.append(attrs)
            if (attrs.get('method', '').lower() == 'post'
                    and '/orders/checkout/' in attrs.get('action', '')):
                self.in_post_form = True
            elif self.in_post_form:
                self.nested_get_form = True
        elif tag == 'button':
            self.in_button = True

    def handle_data(self, data):
        if self.in_button and self.in_post_form and 'Place Order' in data:
            self.place_order_in_post_form = True

    def handle_endtag(self, tag):
        if tag == 'button':
            self.in_button = False
        elif tag == 'form' and self.form_stack:
            attrs = self.form_stack.pop()
            if (attrs.get('method', '').lower() == 'post'
                    and '/orders/checkout/' in attrs.get('action', '')):
                self.in_post_form = False


from decimal import Decimal

from delivery.models import DeliveryZone
from payments.models import Payment


class CheckoutDeliveryTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 1, Sunrise Apartments',
            'address_line2': 'MG Road',
            'landmark': 'Near post office',
            'city': 'Ludhiana',
            'state': 'Punjab',
            'postal_code': '141001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana',
            pin_prefixes='141, 142',
            delivery_fee=Decimal('49'),
            # Free at 500: the cart caps one item at 10 units, so the
            # free-delivery test uses 10 x 50 = 500.
            free_delivery_threshold=Decimal('500'),
            min_order_amount=Decimal('99'),
        )

    def _fill_cart(self, quantity=2):
        response = self.client.post(
            reverse('cart:add', args=[self.prod.id]), {'quantity': str(quantity)},
        )
        self.assertEqual(response.status_code, 302)

    def _get_checkout_key(self):
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def test_covered_pin_adds_delivery_fee(self):
        # 2 x 50 = 100 subtotal, below the 999 free threshold: fee 49.
        self._fill_cart(quantity=2)
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal('100'))
        self.assertEqual(order.delivery_fee, Decimal('49'))
        self.assertEqual(order.delivery_zone, self.zone)
        self.assertEqual(order.total, Decimal('149'))
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.amount, Decimal('149'))

    def test_free_delivery_at_threshold(self):
        # 10 x 50 = 500 subtotal, at the 500 threshold: fee 0.
        self._fill_cart(quantity=10)
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.delivery_fee, Decimal('0'))
        self.assertEqual(order.delivery_zone, self.zone)
        self.assertEqual(order.total, Decimal('500'))

    def test_uncovered_pin_below_threshold_pays_flat_fee(self):
        # Delivery is available all over India: an Indian PIN no
        # active zone covers still places an order, with no zone.
        # All-India fallback (owner-stated policy, Dec 2026): the
        # Rs. 100 subtotal is below the Rs. 499 free threshold, so
        # the Rs. 49 flat fee applies.
        self._fill_cart(quantity=2)
        data = dict(
            self.valid, postal_code='110001', city='New Delhi',
            checkout_key=self._get_checkout_key(),
        )
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal('100'))
        self.assertEqual(order.delivery_fee, Decimal('49'))
        self.assertIsNone(order.delivery_zone)
        self.assertEqual(order.total, Decimal('149'))
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.amount, Decimal('149'))

    def test_uncovered_pin_at_threshold_ships_free(self):
        # 10 x 50 = 500 subtotal, at/above the Rs. 499 free
        # threshold: no delivery charge even with no zone.
        self._fill_cart(quantity=10)
        data = dict(
            self.valid, postal_code='110001', city='New Delhi',
            checkout_key=self._get_checkout_key(),
        )
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal('500'))
        self.assertEqual(order.delivery_fee, Decimal('0'))
        self.assertIsNone(order.delivery_zone)
        self.assertEqual(order.total, Decimal('500'))

    def test_inactive_zone_pin_pays_flat_fee_below_threshold(self):
        # Deactivating the only zone leaves the PIN uncovered, which
        # is still serviceable: the order goes through with no zone,
        # and the Rs. 100 subtotal pays the Rs. 49 all-India flat fee.
        self.zone.is_active = False
        self.zone.save()
        self._fill_cart(quantity=2)
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.delivery_fee, Decimal('49'))
        self.assertIsNone(order.delivery_zone)
        self.assertEqual(order.total, Decimal('149'))

    def test_below_zone_minimum_is_rejected(self):
        # 1 x 50 = 50 subtotal, below the zone minimum of 99.
        self._fill_cart(quantity=1)
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)
        self.assertContains(response, 'minimum order')

    def test_checkout_page_shows_delivery_fee(self):
        # Place one order first: the last-order prefill then carries
        # the PIN, so the next checkout GET shows the zone fee in the
        # summary before anything is submitted.
        from django.contrib.auth.models import User
        user = User.objects.create_user(username='buyer', password='x')
        self.client.force_login(user)
        self._fill_cart(quantity=2)
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self._fill_cart(quantity=2)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Delivery (Ludhiana)')
        self.assertContains(response, '149')


class ConfirmationDeliveryTests(TestCase):
    """Revalidation before a new payment session is created: an
    order whose PIN is no longer covered must not reach payment,
    even through the retry link."""

    def setUp(self):
        self.client = Client()
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        from delivery.models import DeliveryZone
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana', pin_prefixes='141, 142', delivery_fee=49)

    def _checkout(self):
        self.client.post(
            reverse('cart:add', args=[self.prod.id]), {'quantity': '2'})
        self.client.get(reverse('orders:checkout'))
        response = self.client.post(reverse('orders:checkout'), {
            'email': 'buyer@example.com', 'first_name': 'Test',
            'last_name': 'Buyer', 'address': 'Flat 1',
            'city': 'Ludhiana', 'state': 'Punjab',
            'postal_code': '141001', 'country': 'INDIA',
            'phone': '9876543210',
            'date_of_birth': '2000-01-01',
            'checkout_key': self.client.session.get('checkout_key'),
        })
        self.assertEqual(response.status_code, 302)
        return Order.objects.get()

    def test_retry_allowed_when_pin_no_longer_covered(self):
        order = self._checkout()
        from payments.models import Payment
        payment = Payment.objects.get(order=order)
        payment.status = 'failed'
        payment.save(update_fields=['status'])
        # The zone stops covering the PIN after the order was placed.
        # Delivery is available all over India, so the retry still
        # creates a new payment session instead of blocking.
        order.postal_code = '110001'
        order.city = 'New Delhi'
        order.save(update_fields=['postal_code', 'city'])
        response = self.client.get(
            reverse('orders:confirmation', args=[order.id]))
        new_payment = Payment.objects.filter(order=order).latest('created_at')
        self.assertRedirects(
            response, reverse('payments:pay', args=[new_payment.uuid]))
        self.assertEqual(
            Payment.objects.filter(order=order).count(), 2)

    def test_retry_allowed_when_pin_covered(self):
        order = self._checkout()
        from payments.models import Payment
        payment = Payment.objects.get(order=order)
        payment.status = 'failed'
        payment.save(update_fields=['status'])
        response = self.client.get(
            reverse('orders:confirmation', args=[order.id]))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/payments/pay/', response.url)
        self.assertEqual(
            Payment.objects.filter(order=order).count(), 2)


class CheckoutRepricingTests(TestCase):
    """Phase 2.6: checkout must charge the live database price, never
    the price snapshotted in the session cart when the item was
    added. A cart filled before a reprice is charged the new price;
    a forged total/price posted to checkout is ignored."""

    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.prod = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola', brand='BrandX',
            price=50, description='Soda',
        )
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 1, Sunrise Apartments',
            'address_line2': 'MG Road',
            'landmark': 'Near post office',
            'city': 'Ludhiana',
            'state': 'Punjab',
            'postal_code': '141001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana',
            pin_prefixes='141, 142',
            delivery_fee=Decimal('49'),
            free_delivery_threshold=Decimal('500'),
            min_order_amount=Decimal('99'),
        )

    def _fill_cart(self, quantity=2):
        response = self.client.post(
            reverse('cart:add', args=[self.prod.id]),
            {'quantity': str(quantity)},
        )
        self.assertEqual(response.status_code, 302)

    def _get_checkout_key(self):
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def _checkout(self, extra=None):
        data = dict(self.valid, checkout_key=self._get_checkout_key())
        if extra:
            data.update(extra)
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        return Order.objects.get()

    def test_price_rise_after_add_is_charged(self):
        # Cart filled at 50, price then rises to 80: 2 x 80 = 160
        # subtotal, + 49 delivery = 209 charged, not 2 x 50 + 49.
        self._fill_cart(quantity=2)
        self.prod.price = 80
        self.prod.save()
        order = self._checkout()
        self.assertEqual(order.subtotal, Decimal('160'))
        self.assertEqual(order.total, Decimal('209'))
        item = order.items.get()
        self.assertEqual(item.price, Decimal('80'))
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.amount, Decimal('209'))

    def test_price_drop_after_add_is_passed_on(self):
        # Cart filled at 50, price then drops to 45: 3 x 45 = 135
        # subtotal, + 49 delivery = 184 — the customer is not
        # overcharged the old price.
        self._fill_cart(quantity=3)
        self.prod.price = 45
        self.prod.save()
        order = self._checkout()
        self.assertEqual(order.subtotal, Decimal('135'))
        self.assertEqual(order.total, Decimal('184'))
        item = order.items.get()
        self.assertEqual(item.price, Decimal('45'))
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.amount, Decimal('184'))

    def test_forged_posted_total_and_price_are_ignored(self):
        # A checkout POST carrying total/subtotal/price/delivery_fee
        # of 1/0 must change nothing: totals come from the server.
        self._fill_cart(quantity=2)
        order = self._checkout(extra={
            'total': '1', 'subtotal': '1', 'price': '1',
            'delivery_fee': '0',
        })
        self.assertEqual(order.subtotal, Decimal('100'))
        self.assertEqual(order.delivery_fee, Decimal('49'))
        self.assertEqual(order.total, Decimal('149'))
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.amount, Decimal('149'))


class DemoWineCheckoutTests(TestCase):
    """Phase 1: no order and no payment session can ever be created
    from a cart holding a restricted (demo-only) product — wine-only
    or mixed, adult or underage. The customer is sent back to the
    cart and told to remove the wines."""

    def setUp(self):
        self.client = Client()
        self.cat_soft = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        self.cat_wine = Category.objects.create(
            name='Wines', slug='wines')
        self.cola = Product.objects.create(
            category=self.cat_soft, name='Cola', slug='cola',
            brand='BrandX', price=50, description='Soda')
        self.wine = Product.objects.create(
            category=self.cat_wine, name='Cabernet', slug='cabernet',
            brand='BrandZ', price=500, description='Wine',
            alcohol_percentage=13.5, is_restricted=True)
        self.url = reverse('orders:checkout')
        self.valid = {
            'email': 'buyer@example.com',
            'first_name': 'Test',
            'last_name': 'Buyer',
            'address': 'Flat 1, Sunrise Apartments',
            'address_line2': 'MG Road',
            'landmark': 'Near post office',
            'city': 'Ludhiana',
            'state': 'Punjab',
            'postal_code': '141001',
            'country': 'INDIA',
            'phone': '9876543210',
            'save_address': 'on',
        }

    def _seed_cart(self, *products):
        # A cart as it would look if the wine had been added before
        # Phase 1 made wines demo-only (cart_add refuses them now).
        # Sessions here are signed cookies, so saving the session is
        # not enough: the client's cookie must be updated to the new
        # signed session key, or the next request starts from an
        # empty cart.
        from django.conf import settings
        session = self.client.session
        session['cart'] = {str(p.pk): {
            'quantity': 1, 'price': str(p.price),
            'name': p.name, 'image_url': '',
        } for p in products}
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = (
            session.session_key)

    def _get_checkout_key(self):
        self.client.get(self.url)
        return self.client.session.get('checkout_key')

    def _post_checkout(self, dob='2000-01-01'):
        # No checkout key exists for a wine cart: the checkout page
        # redirects to the cart before issuing one. An empty key is
        # fine — the duplicate-submission check skips empty keys.
        data = dict(self.valid,
                    checkout_key=self._get_checkout_key() or '',
                    date_of_birth=dob)
        return self.client.post(self.url, data, follow=True)

    def test_wine_only_cart_is_rejected(self):
        self._seed_cart(self.wine)
        response = self._post_checkout()
        self.assertRedirects(response, reverse('cart:cart'))
        self.assertContains(response, 'demo-only')
        self.assertEqual(Order.objects.count(), 0)
        self.assertFalse(Payment.objects.exists())

    def test_mixed_cart_is_rejected(self):
        self._seed_cart(self.cola, self.wine)
        response = self._post_checkout()
        self.assertRedirects(response, reverse('cart:cart'))
        self.assertContains(response, 'demo-only')
        self.assertEqual(Order.objects.count(), 0)
        self.assertFalse(Payment.objects.exists())

    def test_wine_cart_rejected_even_for_underage_dob(self):
        # The demo gate, not the age gate, refuses it: no order is
        # created whatever date of birth is entered.
        self._seed_cart(self.wine)
        response = self._post_checkout(dob='2010-01-01')
        self.assertRedirects(response, reverse('cart:cart'))
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_page_with_wine_cart_redirects_to_cart(self):
        self._seed_cart(self.wine)
        response = self.client.get(self.url, follow=True)
        self.assertRedirects(response, reverse('cart:cart'))
        self.assertContains(response, 'demo-only')

    def test_reorder_from_old_order_skips_wines(self):
        from django.contrib.auth import get_user_model
        from orders.models import OrderItem
        user = get_user_model().objects.create_user(
            username='buyer', password='<redacted>')
        self.client.force_login(user)
        order = Order.objects.create(
            user=user, first_name='Test', last_name='Buyer',
            email='buyer@example.com', phone='9876543210',
            address='Flat 1', city='Ludhiana', state='Punjab',
            country='INDIA', postal_code='141001',
            subtotal=550, delivery_fee=0, total=550,
            status='confirmed')
        OrderItem.objects.create(
            order=order, product=self.cola, product_name='Cola',
            quantity=1, price=50)
        OrderItem.objects.create(
            order=order, product=self.wine, product_name='Cabernet',
            quantity=1, price=500)
        response = self.client.post(
            reverse('orders:add_to_cart', args=[order.id]), follow=True)
        cart = self.client.session.get('cart', {})
        self.assertIn(str(self.cola.pk), cart)
        self.assertNotIn(str(self.wine.pk), cart)
        self.assertContains(response, 'demo-only')
