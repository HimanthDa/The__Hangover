"""Phase 11 tests: admin hardening and the staff dashboard."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Order
from payments.models import Payment, PaymentAttempt, PaymentEvent, Refund
from products.admin import ProductAdmin
from support.models import SupportRequest


def make_staff(username, superuser=False, email=None):
    user = get_user_model().objects.create_user(
        username=username, email=email or f'{username}@example.com',
        password='StaffPass123')
    user.is_staff = True
    user.is_superuser = superuser
    user.save()
    return user


class PaymentAdminTests(TestCase):
    def setUp(self):
        self.owner = make_staff(
            'owner', superuser=True, email=settings.OWNER_EMAIL)
        self.staff = make_staff('helper', superuser=False)
        self.order = Order.objects.create(
            email='buyer@example.com', first_name='T', last_name='B',
            address='Flat 1', city='Ludhiana', state='Punjab',
            postal_code='141001', country='INDIA',
            subtotal=100, total=100, status='awaiting_payment')
        self.payment = Payment.objects.create(
            order=self.order, amount=100,
            provider_order_ref='THG-TEST-11', status='pending',
            customer_reference='UTR123456')

    def test_payment_status_is_readonly_in_admin(self):
        self.client.login(username='owner', password='StaffPass123')
        url = reverse('admin:payments_payment_change', args=[self.payment.pk])
        response = self.client.post(url, {
            'order': self.order.pk,
            'amount': '100',
            'currency': 'INR',
            'method': 'upi_qr',
            'provider': 'demo',
            'status': 'paid',
            'customer_reference': 'UTR123456',
            # Inline formsets (attempts, events) need their
            # management forms, or the admin form does not validate.
            'attempts-TOTAL_FORMS': '0',
            'attempts-INITIAL_FORMS': '0',
            'attempts-MIN_NUM_FORMS': '0',
            'attempts-MAX_NUM_FORMS': '1000',
            'events-TOTAL_FORMS': '0',
            'events-INITIAL_FORMS': '0',
            'events-MIN_NUM_FORMS': '0',
            'events-MAX_NUM_FORMS': '1000',
        })
        self.assertEqual(response.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'pending')

    def test_staff_cannot_run_payment_actions(self):
        self.client.login(username='helper', password='StaffPass123')
        url = reverse('admin:payments_payment_changelist')
        response = self.client.post(url, {
            'action': 'mark_paid_verified',
            '_selected_action': [self.payment.pk],
        })
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'pending')
        self.assertEqual(PaymentEvent.objects.count(), 0)

    def test_owner_can_mark_paid_through_action(self):
        self.client.login(username='owner', password='StaffPass123')
        url = reverse('admin:payments_payment_changelist')
        self.client.post(url, {
            'action': 'mark_paid_verified',
            '_selected_action': [self.payment.pk],
        })
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'paid')
        self.assertTrue(
            PaymentEvent.objects.filter(
                payment=self.payment, new_status='paid').exists())

    def test_audit_models_are_view_only(self):
        attempt = PaymentAttempt.objects.create(
            payment=self.payment, attempt_no=1, status='pending')
        self.client.login(username='owner', password='StaffPass123')
        # No add page for audit records.
        self.assertEqual(
            self.client.get(
                reverse('admin:payments_paymentattempt_add')).status_code, 403)
        # The change page renders read-only (view permission), but a
        # save attempt is refused: the record cannot be edited.
        change_url = reverse(
            'admin:payments_paymentattempt_change', args=[attempt.pk])
        self.assertEqual(self.client.get(change_url).status_code, 200)
        self.assertEqual(
            self.client.post(change_url, {
                'payment': self.payment.pk,
                'attempt_no': '1',
                'status': 'paid',
            }).status_code, 403)

    def test_refund_status_is_readonly_in_admin(self):
        self.payment.status = 'paid'
        self.payment.save()
        refund = Refund.objects.create(
            payment=self.payment, order=self.order,
            user=None, requested_amount=40, reason='Changed my mind')
        self.client.login(username='owner', password='StaffPass123')
        url = reverse('admin:payments_refund_change', args=[refund.pk])
        response = self.client.post(url, {
            'payment': self.payment.pk,
            'order': self.order.pk,
            'requested_amount': '40',
            'approved_amount': '40',
            'status': 'approved',
            'reason': 'Changed my mind',
        })
        self.assertEqual(response.status_code, 302)
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'requested')

    def test_staff_cannot_approve_refunds(self):
        self.payment.status = 'paid'
        self.payment.save()
        refund = Refund.objects.create(
            payment=self.payment, order=self.order,
            user=None, requested_amount=40, reason='Changed my mind')
        self.client.login(username='helper', password='StaffPass123')
        url = reverse('admin:payments_refund_changelist')
        self.client.post(url, {
            'action': 'approve_refunds',
            '_selected_action': [refund.pk],
        })
        refund.refresh_from_db()
        self.assertEqual(refund.status, 'requested')


class OrderAdminTests(TestCase):
    def test_staff_cannot_delete_orders(self):
        staff = make_staff('helper')
        self.client.login(username='helper', password='StaffPass123')
        order = Order.objects.create(
            email='buyer@example.com', first_name='T', last_name='B',
            address='Flat 1', city='Ludhiana', state='Punjab',
            postal_code='141001', country='INDIA',
            subtotal=50, total=50, status='awaiting_payment')
        response = self.client.post(
            reverse('admin:orders_order_delete', args=[order.pk]),
            {'post': 'yes'})
        # The admin lock refuses a non-owner staff user before any
        # admin view runs: they are redirected to the admin login
        # instead of getting the old 403 from the delete view, and
        # the order is still there.
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('admin:login'), response['Location'])
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())


class ProductAdminTests(TestCase):
    def test_restricted_flag_is_not_list_editable(self):
        self.assertNotIn('is_restricted', ProductAdmin.list_editable)
        self.assertIn('price', ProductAdmin.list_editable)


class DashboardTests(TestCase):
    def test_dashboard_shows_new_sections(self):
        owner = get_user_model().objects.create_user(
            username='owner', email='himanthd06@gmail.com',
            password='StaffPass123')
        owner.is_staff = True
        owner.is_superuser = True
        owner.save()
        SupportRequest.objects.create(
            name='Asha', email='asha@example.com', subject='order',
            message='Where is my order?')
        self.client.login(username='owner', password='StaffPass123')
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertContains(response, 'Revenue (verified payments only)')
        self.assertContains(response, 'Orders by Status')
        self.assertContains(response, 'Recent Support Requests')
        self.assertContains(response, 'Recent Admin Activity')
        self.assertContains(response, 'Asha')

    def test_other_staff_cannot_see_dashboard(self):
        make_staff('helper')
        self.client.login(username='helper', password='StaffPass123')
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertRedirects(response, reverse('main:home'))

    def test_non_staff_cannot_see_dashboard(self):
        get_user_model().objects.create_user(
            username='buyer', password='BuyerPass123')
        self.client.login(username='buyer', password='BuyerPass123')
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertRedirects(response, reverse('main:home'))


class AdminOwnerLockTests(TestCase):
    """Django admin admits only the owner (settings.OWNER_EMAIL).

    Even a superuser with a different email is refused: the login
    form rejects them and every admin page redirects them to the
    admin login.
    """

    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username='owner', email=settings.OWNER_EMAIL,
            password='StaffPass123')
        self.owner.is_staff = True
        self.owner.is_superuser = True
        self.owner.save()
        # A superuser on purpose: the lock must refuse them too.
        self.helper = make_staff('helper', superuser=True)

    def test_owner_can_open_admin_index(self):
        self.client.login(username='owner', password='StaffPass123')
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Site administration')

    def test_owner_can_log_in_via_admin_login(self):
        response = self.client.post(reverse('admin:login'), {
            'username': 'owner', 'password': 'StaffPass123',
            'next': reverse('admin:index')})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('admin:index'))

    def test_non_owner_staff_is_redirected_from_admin_index(self):
        self.client.login(username='helper', password='StaffPass123')
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('admin:login'), response['Location'])

    def test_non_owner_staff_cannot_log_in_via_admin_login(self):
        response = self.client.post(reverse('admin:login'), {
            'username': 'helper', 'password': 'StaffPass123'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, 'This admin area is for the owner only.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_anonymous_is_redirected_to_admin_login(self):
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('admin:login'), response['Location'])
