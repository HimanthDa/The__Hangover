"""Tests for delivery zones: PIN matching, fees, thresholds, limits."""

from decimal import Decimal

from django.test import TestCase

from delivery.models import DeliveryZone
from delivery.services import delivery_for, find_zone_for_pin


class DeliveryZoneTests(TestCase):
    def setUp(self):
        self.zone = DeliveryZone.objects.create(
            name='Ludhiana',
            pin_prefixes='141, 142',
            delivery_fee=Decimal('49'),
            free_delivery_threshold=Decimal('999'),
            min_order_amount=Decimal('99'),
            max_order_amount=Decimal('9999'),
            delivery_time_text='1-2 business days',
        )

    def test_pin_matches_prefix(self):
        self.assertTrue(self.zone.matches_pin('141001'))
        self.assertTrue(self.zone.matches_pin('142001'))
        self.assertFalse(self.zone.matches_pin('110001'))
        self.assertFalse(self.zone.matches_pin(''))

    def test_find_zone_for_pin(self):
        self.assertEqual(find_zone_for_pin('141001'), self.zone)
        self.assertIsNone(find_zone_for_pin('110001'))
        inactive = DeliveryZone.objects.create(
            name='Off', pin_prefixes='110', delivery_fee=Decimal('10'),
            is_active=False,
        )
        self.assertIsNone(find_zone_for_pin('110001'))
        inactive.is_active = True
        inactive.save()
        self.assertEqual(find_zone_for_pin('110001'), inactive)

    def test_fee_below_threshold(self):
        self.assertEqual(self.zone.fee_for(Decimal('500')), Decimal('49'))

    def test_fee_free_at_threshold(self):
        self.assertEqual(self.zone.fee_for(Decimal('999')), Decimal('0'))
        self.assertEqual(self.zone.fee_for(Decimal('1500')), Decimal('0'))

    def test_limit_errors(self):
        self.assertIn('minimum', self.zone.limit_error(Decimal('50')))
        self.assertIn('above', self.zone.limit_error(Decimal('10000')))
        self.assertIsNone(self.zone.limit_error(Decimal('500')))

    def test_delivery_for_uncovered_pin_is_free_at_threshold(self):
        # All-India fallback (owner-stated policy, Dec 2026): a PIN
        # no zone covers is serviceable; orders of Rs. 499 or more
        # ship free.
        zone, fee, error = delivery_for('110001', 'INDIA', Decimal('500'))
        self.assertIsNone(zone)
        self.assertEqual(fee, Decimal('0'))
        self.assertIsNone(error)
        zone, fee, error = delivery_for('110001', 'INDIA', Decimal('499'))
        self.assertEqual(fee, Decimal('0'))

    def test_delivery_for_uncovered_pin_pays_flat_fee_below_threshold(self):
        zone, fee, error = delivery_for('110001', 'INDIA', Decimal('498'))
        self.assertIsNone(zone)
        self.assertEqual(fee, Decimal('49'))
        self.assertIsNone(error)
        zone, fee, error = delivery_for('110001', 'INDIA', Decimal('100'))
        self.assertEqual(fee, Decimal('49'))

    def test_delivery_for_uncovered_pin_above_threshold_is_free(self):
        zone, fee, error = delivery_for('110001', 'INDIA', Decimal('1500'))
        self.assertIsNone(zone)
        self.assertEqual(fee, Decimal('0'))

    def test_delivery_for_covered_pin(self):
        zone, fee, error = delivery_for('141001', 'INDIA', Decimal('500'))
        self.assertEqual(zone, self.zone)
        self.assertEqual(fee, Decimal('49'))
        self.assertIsNone(error)

    def test_delivery_for_below_minimum(self):
        zone, fee, error = delivery_for('141001', 'INDIA', Decimal('50'))
        self.assertEqual(zone, self.zone)
        self.assertIsNotNone(error)
        self.assertIn('minimum', error)

    def test_delivery_for_non_india(self):
        zone, fee, error = delivery_for('SW1A1AA', 'UNITED KINGDOM', Decimal('500'))
        self.assertIsNone(zone)
        self.assertEqual(fee, Decimal('0'))

class ProductPinCheckFeeTests(TestCase):
    """The product-page PIN check shows the all-India fallback fee
    honestly: a cheap product at an uncovered PIN shows the Rs. 49
    charge, an expensive one shows no charge."""

    def _product(self, price):
        from products.models import Category, Product
        category = Category.objects.create(
            name='Soft Drinks', slug='soft-drinks')
        return Product.objects.create(
            category=category, name='Cola', slug='cola', brand='BrandX',
            price=price, description='Soda', ingredients='Water.',
            is_active=True, in_stock=True)

    def test_uncovered_pin_shows_flat_fee_for_cheap_product(self):
        from django.urls import reverse
        self._product(45)
        response = self.client.get(
            reverse('products:detail', kwargs={'slug': 'cola'}),
            {'pin': '110001'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '₹49 delivery charge')
        self.assertContains(response, 'free on orders above ₹499')

    def test_uncovered_pin_shows_no_charge_for_expensive_product(self):
        from django.urls import reverse
        self._product(550)
        response = self.client.get(
            reverse('products:detail', kwargs={'slug': 'cola'}),
            {'pin': '110001'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'no delivery charge')


class DeliveryZoneValidationTests(TestCase):
    """Second audit Phase 4: impossible zone configuration is
    rejected before it can be saved."""

    def test_negative_fee_rejected(self):
        from django.core.exceptions import ValidationError
        zone = DeliveryZone(
            name='Bad', pin_prefixes='141', delivery_fee=Decimal('-10'))
        with self.assertRaises(ValidationError):
            zone.full_clean()

    def test_min_above_max_rejected(self):
        from django.core.exceptions import ValidationError
        zone = DeliveryZone(
            name='Bad', pin_prefixes='141', delivery_fee=Decimal('10'),
            min_order_amount=Decimal('500'),
            max_order_amount=Decimal('100'))
        with self.assertRaises(ValidationError):
            zone.full_clean()

    def test_valid_zone_passes(self):
        zone = DeliveryZone(
            name='Good', city='Ludhiana', state='Punjab',
            pin_prefixes='141', delivery_fee=Decimal('49'),
            min_order_amount=Decimal('99'),
            max_order_amount=Decimal('9999'))
        zone.full_clean()
