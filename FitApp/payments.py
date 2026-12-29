import hashlib
import hmac
import uuid
from datetime import timedelta
from decimal import Decimal

import razorpay
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Payment, SubscriptionPlan, UserSubscription

DEFAULT_PLANS = [
    {
        'code': 'free',
        'name': 'Free',
        'tagline': 'Essential tracking to start your fitness journey.',
        'monthly_price': Decimal('0.00'),
        'yearly_price': Decimal('0.00'),
        'features': '\n'.join([
            'Basic workout logging',
            'Daily nutrition & calorie logging',
            'Body composition calculator (BMI, BMR)',
            'Past workout & meal history',
        ]),
        'is_popular': False,
        'sort_order': 1,
    },
    {
        'code': 'pro',
        'name': 'Pro',
        'tagline': 'For consistent athletes who want analytics & smarter plans.',
        'monthly_price': Decimal('299.00'),
        'yearly_price': Decimal('2999.00'),
        'features': '\n'.join([
            'Everything in Free',
            'Weekly & monthly workout progress charts',
            'Nutrition macro comparison & insights',
            'Custom weight loss & weight gain meal guides',
            'Priority email support',
        ]),
        'is_popular': True,
        'sort_order': 2,
    },
    {
        'code': 'elite',
        'name': 'Elite',
        'tagline': 'Full access with personalized coaching & advanced reports.',
        'monthly_price': Decimal('599.00'),
        'yearly_price': Decimal('5999.00'),
        'features': '\n'.join([
            'Everything in Pro',
            'Personalized workout & diet recommendations',
            'Downloadable monthly fitness reports',
            'Dedicated goal tracking & milestone reviews',
            'Early access to new Fitness Tracker features',
        ]),
        'is_popular': False,
        'sort_order': 3,
    },
]


def is_demo_mode():
    return bool(getattr(settings, 'RAZORPAY_DEMO_MODE', True))


def get_razorpay_client():
    if is_demo_mode():
        return None
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def ensure_default_plans():
    """Ensure the Free, Pro, and Elite plans exist in the database."""
    for data in DEFAULT_PLANS:
        SubscriptionPlan.objects.get_or_create(code=data['code'], defaults=data)


def get_user_subscription(user):
    """Return the user's current subscription, auto-expiring it in real time if past end_date."""
    ensure_default_plans()
    sub = UserSubscription.objects.filter(user=user).select_related('plan').first()
    if sub and sub.status == 'active' and sub.end_date and sub.end_date <= timezone.now():
        sub.status = 'expired'
        sub.save(update_fields=['status', 'updated_at'])
    return sub


def has_active_paid_plan(subscription):
    """Return True if the subscription is an active, unexpired paid plan."""
    return bool(subscription and subscription.is_paid_active)


def generate_demo_signature(order_id, payment_id):
    secret = (settings.RAZORPAY_KEY_SECRET or 'demo_secret').encode('utf-8')
    message = f"{order_id}|{payment_id}".encode('utf-8')
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def create_payment_order(user, plan, billing_cycle):
    """Create a Razorpay order (or safe demo order) and persist a Payment record."""
    if billing_cycle not in ('monthly', 'yearly'):
        raise ValueError('Invalid billing cycle.')

    amount = plan.price_for_cycle(billing_cycle)
    if amount <= 0:
        raise ValueError('Use direct activation for free plans.')

    amount_paise = int(amount * 100)
    currency = getattr(settings, 'RAZORPAY_CURRENCY', 'INR')

    if is_demo_mode():
        order_id = f"order_demo_{uuid.uuid4().hex[:14]}"
        mode = 'demo'
        notes = 'Created in local Demo Mode (placeholder Razorpay keys).'
    else:
        client = get_razorpay_client()
        rzp_order = client.order.create({
            'amount': amount_paise,
            'currency': currency,
            'receipt': f"ft_{user.id}_{uuid.uuid4().hex[:8]}",
            'notes': {
                'user_id': str(user.id),
                'user_email': user.email,
                'plan_code': plan.code,
                'billing_cycle': billing_cycle,
            },
        })
        order_id = rzp_order['id']
        mode = 'razorpay'
        notes = ''

    return Payment.objects.create(
        user=user,
        plan=plan,
        billing_cycle=billing_cycle,
        amount=amount,
        currency=currency,
        razorpay_order_id=order_id,
        status='created',
        payment_mode=mode,
        notes=notes,
    )


def verify_order_signature(payment, razorpay_payment_id, razorpay_signature):
    """Verify payment signature using Razorpay SDK (or HMAC check in demo mode)."""
    if not razorpay_payment_id or not razorpay_signature:
        return False

    if payment.payment_mode == 'demo':
        expected = generate_demo_signature(payment.razorpay_order_id, razorpay_payment_id)
        return hmac.compare_digest(expected, razorpay_signature)

    client = get_razorpay_client()
    if client is None:
        return False
    try:
        client.utility.verify_payment_signature({
            'razorpay_order_id': payment.razorpay_order_id,
            'razorpay_payment_id': razorpay_payment_id,
            'razorpay_signature': razorpay_signature,
        })
        return True
    except razorpay.errors.SignatureVerificationError:
        return False


def verify_webhook_sig(raw_body, signature):
    webhook_secret = getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '')
    if not webhook_secret or not signature:
        return False
    client = get_razorpay_client()
    if client is None:
        return False
    try:
        body_str = raw_body.decode('utf-8') if isinstance(raw_body, bytes) else raw_body
        client.utility.verify_webhook_signature(body_str, signature, webhook_secret)
        return True
    except razorpay.errors.SignatureVerificationError:
        return False


@transaction.atomic
def activate_subscription(payment, razorpay_payment_id, razorpay_signature=''):
    """Idempotently mark payment paid and activate/extend the user's subscription."""
    payment = Payment.objects.select_for_update().select_related('user', 'plan').get(pk=payment.pk)
    if payment.status == 'paid':
        return UserSubscription.objects.filter(user=payment.user).select_related('plan').first()

    now = timezone.now()
    duration_days = 365 if payment.billing_cycle == 'yearly' else 30

    payment.razorpay_payment_id = razorpay_payment_id
    payment.razorpay_signature = razorpay_signature
    payment.status = 'paid'
    payment.paid_at = now
    payment.save(update_fields=['razorpay_payment_id', 'razorpay_signature', 'status', 'paid_at'])

    sub = UserSubscription.objects.filter(user=payment.user).select_related('plan').first()
    if sub and sub.plan_id == payment.plan_id and sub.status == 'active' and sub.end_date and sub.end_date > now:
        start_date = sub.start_date
        end_date = sub.end_date + timedelta(days=duration_days)
    else:
        start_date = now
        end_date = now + timedelta(days=duration_days)

    sub, _ = UserSubscription.objects.update_or_create(
        user=payment.user,
        defaults={
            'plan': payment.plan,
            'billing_cycle': payment.billing_cycle,
            'status': 'active',
            'start_date': start_date,
            'end_date': end_date,
        },
    )
    return sub


def activate_free_plan(user):
    ensure_default_plans()
    free_plan = SubscriptionPlan.objects.get(code='free')
    sub, _ = UserSubscription.objects.update_or_create(
        user=user,
        defaults={
            'plan': free_plan,
            'billing_cycle': 'monthly',
            'status': 'active',
            'start_date': timezone.now(),
            'end_date': None,
        },
    )
    return sub
