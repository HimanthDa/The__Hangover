"""Phase 12 tests: sign-up, sign-in, sign-out."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class AuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='buyer', email='buyer@example.com',
            password='BuyerPass123')

    def test_login_with_username(self):
        response = self.client.post(reverse('accounts:login'), {
            'username': 'buyer', 'password': 'BuyerPass123'})
        self.assertRedirects(response, reverse('main:home'))
        self.assertIn('_auth_user_id', self.client.session)

    def test_login_with_email(self):
        response = self.client.post(reverse('accounts:login'), {
            'username': 'buyer@example.com', 'password': 'BuyerPass123'})
        self.assertRedirects(response, reverse('main:home'))

    def test_login_with_wrong_password_fails(self):
        response = self.client.post(reverse('accounts:login'), {
            'username': 'buyer', 'password': 'WrongPass123'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(response, 'Invalid')

    def test_logout_signs_out(self):
        self.client.login(username='buyer', password='BuyerPass123')
        response = self.client.get(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('main:home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_signed_in_user_is_redirected_from_login_page(self):
        self.client.login(username='buyer', password='BuyerPass123')
        response = self.client.get(reverse('accounts:login'))
        self.assertRedirects(response, reverse('main:home'))

    def test_signup_creates_user_and_signs_in(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'newbuyer',
            'email': 'new@example.com',
            'date_of_birth': '2000-01-01',
            'password1': 'StrongPass123',
            'password2': 'StrongPass123',
        })
        self.assertRedirects(response, reverse('main:home'))
        user = User.objects.get(username='newbuyer')
        self.assertEqual(user.email, 'new@example.com')
        self.assertIn('_auth_user_id', self.client.session)

    def test_signup_duplicate_username_is_refused(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'buyer',
            'email': 'other@example.com',
            'date_of_birth': '2000-01-01',
            'password1': 'StrongPass123',
            'password2': 'StrongPass123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already taken')
        self.assertEqual(User.objects.filter(username='buyer').count(), 1)

    def test_signup_duplicate_email_is_refused(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'someoneelse',
            'email': 'buyer@example.com',
            'date_of_birth': '2000-01-01',
            'password1': 'StrongPass123',
            'password2': 'StrongPass123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already exists')
        self.assertFalse(User.objects.filter(username='someoneelse').exists())

    def test_signup_mismatched_passwords_is_refused(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'newbuyer',
            'email': 'new@example.com',
            'date_of_birth': '2000-01-01',
            'password1': 'StrongPass123',
            'password2': 'DifferentPass123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='newbuyer').exists())

    def test_signup_weak_password_is_refused(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'newbuyer',
            'email': 'new@example.com',
            'date_of_birth': '2000-01-01',
            'password1': '123456',
            'password2': '123456',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='newbuyer').exists())

    def test_session_lasts_two_weeks(self):
        # The setting is the contract: sessions must not expire after
        # a browser restart, and must not live forever either.
        self.assertEqual(settings.SESSION_COOKIE_AGE, 1209600)
