import json
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Payment, SubscriptionPlan, UserProfile, UserSubscription
from .payments import ensure_default_plans, generate_demo_signature


class PaymentGatewayFlowTests(TestCase):
    def setUp(self):
        ensure_default_plans()
        self.user = UserProfile.objects.create(
            name='Test Athlete',
            age=26,
            height=175.0,
            weight=72.0,
            fitness_level='Intermediate',
            email='athlete@example.com',
            gender='Male',
            password='secret',
        )
        self.other_user = UserProfile.objects.create(
            name='Other User',
            age=30,
            height=168.0,
            weight=64.0,
            fitness_level='Beginner',
            email='other@example.com',
            gender='Female',
            password='secret',
        )

    def _login(self, user=None):
        user = user or self.user
        session = self.client.session
        session['email'] = user.email
        session.save()

    def test_pricing_page_renders_three_plans(self):
        response = self.client.get(reverse('pricing'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Free')
        self.assertContains(response, 'Pro')
        self.assertContains(response, 'Elite')
        self.assertEqual(SubscriptionPlan.objects.count(), 3)

    def test_checkout_requires_login(self):
        url = reverse('payment_checkout', kwargs={'plan_code': 'pro', 'billing_cycle': 'monthly'})
        response = self.client.get(url)
        self.assertRedirects(response, reverse('login'))

    def test_free_plan_activates_directly(self):
        self._login()
        url = reverse('payment_checkout', kwargs={'plan_code': 'free', 'billing_cycle': 'monthly'})
        response = self.client.get(url)
        self.assertRedirects(response, reverse('payment_history'))
        sub = UserSubscription.objects.get(user=self.user)
        self.assertEqual(sub.plan.code, 'free')
        self.assertEqual(sub.status, 'active')
        self.assertEqual(Payment.objects.count(), 0)

    def test_paid_checkout_verify_idempotent_and_receipt(self):
        self._login()
        checkout_url = reverse('payment_checkout', kwargs={'plan_code': 'pro', 'billing_cycle': 'monthly'})
        res = self.client.get(checkout_url)
        self.assertEqual(res.status_code, 200)

        payment = Payment.objects.get(user=self.user)
        self.assertEqual(payment.status, 'created')
        self.assertEqual(payment.amount, Decimal('299.00'))
        self.assertEqual(payment.payment_mode, 'demo')

        # Invalid signature should fail
        bad_res = self.client.post(
            reverse('payment_verify'),
            data=json.dumps({
                'razorpay_order_id': payment.razorpay_order_id,
                'razorpay_payment_id': 'pay_demo_invalid',
                'razorpay_signature': 'bad_sig',
            }),
            content_type='application/json',
        )
        self.assertEqual(bad_res.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'failed')

        # Reset to created for valid signature test
        payment.status = 'created'
        payment.save(update_fields=['status'])

        pay_id = 'pay_demo_valid123'
        valid_sig = generate_demo_signature(payment.razorpay_order_id, pay_id)
        ok_res = self.client.post(
            reverse('payment_verify'),
            data=json.dumps({
                'razorpay_order_id': payment.razorpay_order_id,
                'razorpay_payment_id': pay_id,
                'razorpay_signature': valid_sig,
            }),
            content_type='application/json',
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertTrue(ok_res.json()['ok'])

        payment.refresh_from_db()
        self.assertEqual(payment.status, 'paid')
        sub = UserSubscription.objects.get(user=self.user)
        self.assertEqual(sub.plan.code, 'pro')
        self.assertTrue(sub.is_paid_active)
        first_end_date = sub.end_date

        # Re-posting verify is idempotent and does not extend end_date
        dup_res = self.client.post(
            reverse('payment_verify'),
            data=json.dumps({
                'razorpay_order_id': payment.razorpay_order_id,
                'razorpay_payment_id': pay_id,
                'razorpay_signature': valid_sig,
            }),
            content_type='application/json',
        )
        self.assertEqual(dup_res.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, first_end_date)

        # Receipt loads for owning user, 404 for another user
        receipt_url = reverse('payment_success', kwargs={'payment_id': payment.id})
        self.assertEqual(self.client.get(receipt_url).status_code, 200)

        self._login(self.other_user)
        self.assertEqual(self.client.get(receipt_url).status_code, 404)

    def test_payment_failed_and_cancel_subscription(self):
        self._login()
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'elite', 'billing_cycle': 'yearly'}))
        payment = Payment.objects.get(user=self.user)
        self.assertEqual(payment.amount, Decimal('5999.00'))

        fail_res = self.client.post(
            reverse('payment_failed'),
            data=json.dumps({'razorpay_order_id': payment.razorpay_order_id, 'reason': 'Cancelled'}),
            content_type='application/json',
        )
        self.assertEqual(fail_res.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'failed')

        # Activate then cancel
        pay_id = 'pay_demo_elite1'
        payment.status = 'created'
        payment.save(update_fields=['status'])
        self.client.post(
            reverse('payment_verify'),
            data=json.dumps({
                'razorpay_order_id': payment.razorpay_order_id,
                'razorpay_payment_id': pay_id,
                'razorpay_signature': generate_demo_signature(payment.razorpay_order_id, pay_id),
            }),
            content_type='application/json',
        )
        cancel_res = self.client.post(reverse('cancel_subscription'))
        self.assertRedirects(cancel_res, reverse('payment_history'))
        sub = UserSubscription.objects.get(user=self.user)
        self.assertEqual(sub.status, 'cancelled')

    def test_connected_pages_render(self):
        # Public pages
        self.assertEqual(self.client.get(reverse('index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('pricing')).status_code, 200)

        # Authenticated pages
        self._login()
        for name in ('home', 'profileview', 'profile', 'payment_history'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, f"Failed for {name}")

        # Admin pages
        for name in ('admin_dashboard', 'admin_payments'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, f"Failed for {name}")
        self.assertEqual(self.client.get(reverse('admin_view_user', kwargs={'pk': self.user.id})).status_code, 200)

    def test_active_paid_plan_locks_switching_and_live_stats(self):
        from datetime import timedelta
        from django.utils import timezone

        # Anonymous live-stats requires login
        self.assertEqual(self.client.get(reverse('live_stats')).status_code, 401)

        # Free user can access pricing
        self._login()
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'free', 'billing_cycle': 'monthly'}))
        self.assertEqual(self.client.get(reverse('pricing')).status_code, 200)

        # Activate Pro Monthly
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'pro', 'billing_cycle': 'monthly'}))
        p = Payment.objects.get(user=self.user)
        pay_id = 'pay_demo_lock01'
        self.client.post(
            reverse('payment_verify'),
            data=json.dumps({
                'razorpay_order_id': p.razorpay_order_id,
                'razorpay_payment_id': pay_id,
                'razorpay_signature': generate_demo_signature(p.razorpay_order_id, pay_id),
            }),
            content_type='application/json',
        )

        # Both /pricing/ and /payments/checkout/ must redirect to /payments/history/
        self.assertRedirects(self.client.get(reverse('pricing')), reverse('payment_history'))
        self.assertRedirects(
            self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'elite', 'billing_cycle': 'yearly'})),
            reverse('payment_history'),
        )

        # History page hides Choose/Upgrade CTA while active
        hist = self.client.get(reverse('payment_history'))
        self.assertContains(hist, 'Plan switching is locked')
        self.assertNotContains(hist, 'Choose a Plan')

        # Live stats JSON returns accurate real-time subscription snapshot
        stats_res = self.client.get(reverse('live_stats'))
        self.assertEqual(stats_res.status_code, 200)
        stats = stats_res.json()
        self.assertTrue(stats['ok'])
        self.assertTrue(stats['subscription']['is_paid_active'])
        self.assertEqual(stats['subscription']['plan_code'], 'pro')
        self.assertGreaterEqual(stats['subscription']['days_remaining'], 29)

        # Real-time auto-expiry unlocks pricing again
        sub = UserSubscription.objects.get(user=self.user)
        sub.end_date = timezone.now() - timedelta(minutes=5)
        sub.save(update_fields=['end_date'])
        self.assertEqual(self.client.get(reverse('pricing')).status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, 'expired')

        # Re-check pending order reuse when initiating checkout twice
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'pro', 'billing_cycle': 'monthly'}))
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'pro', 'billing_cycle': 'monthly'}))
        self.assertEqual(Payment.objects.filter(user=self.user, status='created').count(), 1)

        # Switching checkout intent supersedes prior pending order
        self.client.get(reverse('payment_checkout', kwargs={'plan_code': 'elite', 'billing_cycle': 'yearly'}))
        self.assertEqual(Payment.objects.filter(user=self.user, status='created').count(), 1)
        self.assertEqual(Payment.objects.get(user=self.user, status='created').plan.code, 'elite')
