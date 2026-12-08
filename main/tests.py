from django.test import TestCase, Client, override_settings
from django.urls import reverse


class AgeVerifyTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.url = reverse('main:age_verify')

    def test_adult_verification_sets_flag_only(self):
        response = self.client.post(self.url, {'date_of_birth': '2000-01-01'})
        self.assertEqual(response.status_code, 200)
        session = self.client.session
        self.assertTrue(session.get('age_verified'))
        # Privacy: the raw date of birth is never kept in the session.
        self.assertNotIn('date_of_birth', session)

    def test_underage_is_refused(self):
        response = self.client.post(self.url, {'date_of_birth': '2010-01-01'})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.client.session.get('age_verified', False))

    def test_future_date_is_refused(self):
        response = self.client.post(self.url, {'date_of_birth': '2999-01-01'})
        self.assertEqual(response.status_code, 400)

    def test_invalid_date_is_refused(self):
        response = self.client.post(self.url, {'date_of_birth': 'not-a-date'})
        self.assertEqual(response.status_code, 400)

    @override_settings(MINIMUM_AGE=18)
    def test_minimum_age_is_configurable(self):
        # A 19-year-old passes when the setting is 18 but not at 20.
        response = self.client.post(self.url, {'date_of_birth': '2007-01-01'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.client.session.get('age_verified'))

    def test_default_minimum_age_is_twenty(self):
        # A 19-year-old is refused under the default 20 rule.
        response = self.client.post(self.url, {'date_of_birth': '2007-01-01'})
        self.assertEqual(response.status_code, 403)
