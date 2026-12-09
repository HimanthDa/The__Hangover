"""Tests for policy pages: all nine drafts render with the banner."""

from django.test import TestCase
from django.urls import reverse

from policies.models import PolicyPage

POLICY_SLUGS = [
    'shipping-policy',
    'return-and-refund-policy',
    'privacy-policy',
    'terms-and-conditions',
    'payment-policy',
    'cancellation-policy',
    'responsible-drinking',
    'contact-us',
    'grievance-redressal',
]


class PolicyPageTests(TestCase):
    def test_all_draft_pages_render_with_banner(self):
        for slug in POLICY_SLUGS:
            response = self.client.get(reverse('policies:detail', args=[slug]))
            self.assertEqual(response.status_code, 200, slug)
            self.assertContains(response, 'DRAFT')
            self.assertContains(response, 'support@thehangover.in')

    def test_unknown_policy_404s(self):
        response = self.client.get(reverse('policies:detail', args=['no-such-policy']))
        self.assertEqual(response.status_code, 404)

    def test_draft_flag_controls_banner(self):
        page = PolicyPage.objects.get(slug='shipping-policy')
        page.is_draft = False
        page.save()
        response = self.client.get(reverse('policies:detail', args=['shipping-policy']))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'DRAFT')

    def test_shipping_policy_states_the_truth(self):
        response = self.client.get(reverse('policies:detail', args=['shipping-policy']))
        self.assertContains(response, 'delivery zone')
        # Wording updated by migration 0003: a zone's delivery charge
        # (if any) is shown before the order is placed and added to
        # the total — the old "no delivery charge is added" no longer
        # matches the policy.
        self.assertContains(
            response,
            'delivery charge (if any) is shown before the order is placed')
