"""Phase 11 tests: support requests."""

from django.test import TestCase
from django.urls import reverse

from support.models import SupportRequest


class ContactFormTests(TestCase):
    def setUp(self):
        # The per-IP rate limit lives in the cache, which persists
        # across tests in one run. Clear it so each test starts fresh.
        from django.core.cache import cache
        cache.clear()

    def test_valid_message_is_saved(self):
        response = self.client.post(reverse('main:contact'), {
            'name': 'Asha',
            'email': 'asha@example.com',
            'subject': 'order',
            'order_number': '6',
            'message': 'Where is my order?',
            'website': '',
        })
        self.assertRedirects(response, reverse('main:contact'))
        req = SupportRequest.objects.get(email='asha@example.com')
        self.assertEqual(req.status, 'new')
        self.assertEqual(req.order_number, '6')

    def test_honeypot_blocks_bots(self):
        response = self.client.post(reverse('main:contact'), {
            'name': 'Bot',
            'email': 'bot@example.com',
            'subject': 'other',
            'message': 'Buy cheap watches',
            'website': 'http://spam.example.com',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            SupportRequest.objects.filter(email='bot@example.com').exists())

    def test_rate_limit_after_five_messages(self):
        for i in range(5):
            response = self.client.post(reverse('main:contact'), {
                'name': f'User {i}',
                'email': f'user{i}@example.com',
                'subject': 'other',
                'message': 'Hello',
                'website': '',
            })
            self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse('main:contact'), {
            'name': 'User 6',
            'email': 'user6@example.com',
            'subject': 'other',
            'message': 'Hello again',
            'website': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            SupportRequest.objects.filter(email='user6@example.com').exists())

    def test_contact_page_shows_the_form(self):
        response = self.client.get(reverse('main:contact'))
        self.assertContains(response, 'Send Message')
        self.assertContains(response, 'support@thehangover.in')
        self.assertNotContains(response, '555) 123-4567')
        self.assertNotContains(response, 'Beverage Lane')
