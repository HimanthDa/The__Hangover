"""Phase 10 tests: production security settings, login hardening,
password rules, admin setup and the backup command."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.admin_setup import ensure_admin


class SettingsTests(TestCase):
    def test_allowed_hosts_has_no_wildcard(self):
        self.assertNotIn('*', settings.ALLOWED_HOSTS)

    def test_csrf_trusted_origins_has_no_wildcard_subdomain(self):
        for origin in settings.CSRF_TRUSTED_ORIGINS:
            self.assertNotIn('*', origin)

    def test_secret_key_is_not_the_old_committed_value(self):
        self.assertNotEqual(
            settings.SECRET_KEY,
            'the-hangover-beverage-ecommerce-secret-key-2026-v1-prod')

    def test_csp_header_is_present_and_strict(self):
        response = self.client.get(reverse('main:home'))
        csp = response.headers.get('Content-Security-Policy', '')
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_no_inline_event_handlers_on_receipt(self):
        # The receipt page used onclick="window.print()" — CSP forbids
        # inline handlers, so it must be wired from main.js instead.
        from orders.models import Order
        from payments.models import Payment
        user = get_user_model().objects.create_user(
            username='buyer', email='buyer@example.com', password='pass1234')
        order = Order.objects.create(
            user=user, email='buyer@example.com', first_name='T',
            last_name='B', address='Flat 1', city='Ludhiana',
            state='Punjab', postal_code='141001', country='INDIA',
            subtotal=50, total=50, status='confirmed')
        Payment.objects.create(
            order=order, user=user, amount=50,
            provider_order_ref='THG-TEST-1', status='paid')
        self.client.login(username='buyer', password='pass1234')
        response = self.client.get(
            reverse('orders:receipt', args=[order.id]))
        self.assertNotContains(response, 'onclick=')


class LoginSecurityTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username='buyer', password='CorrectPass123')

    def test_open_redirect_is_rejected(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'buyer', 'password': 'CorrectPass123',
             'next': '//evil.com/steal'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('evil.com', response['Location'])

    def test_local_next_redirect_still_works(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'buyer', 'password': 'CorrectPass123',
             'next': '/products/'})
        self.assertEqual(response['Location'], '/products/')

    def test_login_is_throttled_after_five_failures(self):
        url = reverse('accounts:login')
        for _ in range(5):
            response = self.client.post(
                url, {'username': 'buyer', 'password': 'wrong'})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(
            url, {'username': 'buyer', 'password': 'wrong'})
        self.assertEqual(response.status_code, 429)

    def test_successful_login_clears_the_throttle(self):
        url = reverse('accounts:login')
        for _ in range(4):
            self.client.post(url, {'username': 'buyer', 'password': 'wrong'})
        response = self.client.post(
            url, {'username': 'buyer', 'password': 'CorrectPass123'})
        self.assertEqual(response.status_code, 302)
        # The client is now signed in, so sign out before trying
        # again — the login page redirects signed-in users home.
        self.client.logout()
        # Four more failures after a success: still under the limit.
        for _ in range(4):
            response = self.client.post(
                url, {'username': 'buyer', 'password': 'wrong'})
            self.assertEqual(response.status_code, 200)


class SignupPasswordTests(TestCase):
    def test_weak_passwords_are_rejected(self):
        for weak in ['123456', 'password', '12345678']:
            response = self.client.post(reverse('accounts:signup'), {
                'username': f'user_{weak[:4]}',
                'email': f'{weak[:4]}@example.com',
                'date_of_birth': '2000-01-01',
                'password1': weak,
                'password2': weak,
            })
            self.assertEqual(response.status_code, 200)
            self.assertFalse(
                get_user_model().objects.filter(
                    username__startswith='user_').exists(),
                f'weak password accepted: {weak}')

    def test_strong_password_is_accepted(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'stronguser',
            'email': 'strong@example.com',
            'date_of_birth': '2000-01-01',
            'password1': 'Tr0ub4dor&Blueberry',
            'password2': 'Tr0ub4dor&Blueberry',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            get_user_model().objects.filter(
                username='stronguser').exists())


class AdminSetupTests(TestCase):
    def test_no_password_means_no_admin_created(self):
        self.assertFalse(ensure_admin(None))
        self.assertFalse(ensure_admin(''))
        self.assertFalse(
            get_user_model().objects.filter(username='admin').exists())
        self.assertFalse(
            get_user_model().objects.filter(
                email__iexact=settings.OWNER_EMAIL).exists())

    def test_owner_created_once_and_password_never_reset(self):
        self.assertTrue(ensure_admin('FirstPass123!'))
        owner = get_user_model().objects.get(username='himanth')
        self.assertEqual(owner.email, settings.OWNER_EMAIL)
        self.assertTrue(owner.is_staff)
        self.assertTrue(owner.is_superuser)
        owner.set_password('OwnerChangedPass456!')
        owner.save()
        # A second bootstrap run must not touch the password.
        self.assertFalse(ensure_admin('FirstPass123!'))
        owner.refresh_from_db()
        self.assertTrue(owner.check_password('OwnerChangedPass456!'))
        self.assertFalse(owner.check_password('FirstPass123!'))

    def test_existing_owner_user_is_promoted_without_password_change(self):
        # The owner signed up first with their own password: the
        # bootstrap promotes them and leaves the password alone.
        owner = get_user_model().objects.create_user(
            username='himanth', email=settings.OWNER_EMAIL,
            password='SignupPass123!')
        self.assertFalse(owner.is_staff)
        self.assertFalse(owner.is_superuser)
        self.assertTrue(ensure_admin('BootstrapPass123!'))
        owner.refresh_from_db()
        self.assertTrue(owner.is_staff)
        self.assertTrue(owner.is_superuser)
        self.assertTrue(owner.check_password('SignupPass123!'))
        self.assertFalse(owner.check_password('BootstrapPass123!'))
        # Already promoted: a further run changes nothing.
        self.assertFalse(ensure_admin('BootstrapPass123!'))

    def test_legacy_admin_is_demoted(self):
        legacy = get_user_model().objects.create_user(
            username='admin', email='admin@thehangover.com',
            password='LegacyPass123!')
        legacy.is_staff = True
        legacy.is_superuser = True
        legacy.save()
        self.assertTrue(ensure_admin('FirstPass123!'))
        legacy.refresh_from_db()
        self.assertFalse(legacy.is_staff)
        self.assertFalse(legacy.is_superuser)
        # And the owner account was created alongside.
        owner = get_user_model().objects.get(username='himanth')
        self.assertTrue(owner.is_superuser)


class BackupCommandTests(TestCase):
    def test_backup_refuses_on_vercel(self):
        with override_settings(IS_VERCEL=True):
            with self.assertRaises(CommandError):
                call_command('backup_db')

    def test_backup_writes_a_timestamped_file(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / 'test.sqlite3'
            db_file.write_bytes(b'fake database contents')
            databases = {
                'default': {
                    'ENGINE': 'django.db.backends.sqlite3',
                    'NAME': str(db_file),
                },
            }
            with override_settings(BASE_DIR=Path(tmp),
                                   DATABASES=databases):
                call_command('backup_db')
            backups = list(Path(tmp).glob('backups/db-*.sqlite3'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(
                backups[0].read_bytes(), b'fake database contents')
