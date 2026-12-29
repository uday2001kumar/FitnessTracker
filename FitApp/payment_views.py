import json
import uuid

from django.conf import settings
from django.contrib import messages
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import Payment, SubscriptionPlan, UserProfile, UserSubscription
from .payments import (
    activate_free_plan,
    activate_subscription,
    create_payment_order,
    ensure_default_plans,
    generate_demo_signature,
    get_user_subscription,
    has_active_paid_plan,
    is_demo_mode,
    verify_order_signature,
    verify_webhook_sig,
)


def _get_logged_in_user(request):
    email = request.session.get('email')
    if not email:
        return None
    return UserProfile.objects.filter(email=email).first()


def pricing(request):
    """Display plans when user has no active paid plan; otherwise redirect to active plan view."""
    ensure_default_plans()
    user = _get_logged_in_user(request)
    subscription = get_user_subscription(user) if user else None

    if has_active_paid_plan(subscription):
        end_str = subscription.end_date.strftime('%d %b %Y') if subscription.end_date else 'no expiry'
        messages.info(
            request,
            f'You already have an active {subscription.plan.name} ({subscription.get_billing_cycle_display()}) '
            f'plan valid until {end_str}. Cancel it first to choose another plan.',
        )
        return redirect('payment_history')

    plans = list(SubscriptionPlan.objects.filter(is_active=True).order_by('sort_order', 'monthly_price'))
    return render(request, 'payments/pricing.html', {
        'plans': plans,
        'user': user,
        'subscription': subscription,
        'demo_mode': is_demo_mode(),
    })


def payment_checkout(request, plan_code, billing_cycle='monthly'):
    """Create a Razorpay order (or Demo Mode order) if no paid plan is currently active."""
    user = _get_logged_in_user(request)
    if not user:
        messages.error(request, 'Please log in to select a membership plan.')
        return redirect('login')

    ensure_default_plans()
    current_sub = get_user_subscription(user)
    if has_active_paid_plan(current_sub):
        end_str = current_sub.end_date.strftime('%d %b %Y') if current_sub.end_date else 'no expiry'
        messages.warning(
            request,
            f'Active {current_sub.plan.name} plan detected (valid until {end_str}). '
            'You cannot choose another plan until you cancel or it expires.',
        )
        return redirect('payment_history')

    if billing_cycle not in ('monthly', 'yearly'):
        billing_cycle = 'monthly'

    plan = get_object_or_404(SubscriptionPlan, code=plan_code, is_active=True)
    amount = plan.price_for_cycle(billing_cycle)

    # Free plan activates directly without payment gateway
    if amount <= 0:
        activate_free_plan(user)
        messages.success(request, f'You are now on the {plan.name} plan.')
        return redirect('payment_history')

    try:
        # Cancel stale pending orders for this user before creating a fresh one
        Payment.objects.filter(user=user, status='created').exclude(
            plan=plan, billing_cycle=billing_cycle
        ).update(status='failed', notes='Superseded by a newer checkout attempt.')
        existing_pending = Payment.objects.filter(
            user=user,
            plan=plan,
            billing_cycle=billing_cycle,
            status='created',
            payment_mode='demo' if is_demo_mode() else 'razorpay',
        ).first()
        payment = existing_pending or create_payment_order(user, plan, billing_cycle)
    except Exception as exc:
        messages.error(request, f'Could not initiate payment order: {exc}')
        return redirect('pricing')

    demo_payment_id = f"pay_demo_{uuid.uuid4().hex[:14]}" if payment.payment_mode == 'demo' else ''
    demo_signature = (
        generate_demo_signature(payment.razorpay_order_id, demo_payment_id)
        if payment.payment_mode == 'demo'
        else ''
    )

    return render(request, 'payments/checkout.html', {
        'user': user,
        'plan': plan,
        'payment': payment,
        'billing_cycle': billing_cycle,
        'amount_paise': int(payment.amount * 100),
        'razorpay_key_id': settings.RAZORPAY_KEY_ID,
        'demo_mode': payment.payment_mode == 'demo',
        'demo_payment_id': demo_payment_id,
        'demo_signature': demo_signature,
        'verify_url': reverse('payment_verify'),
        'failed_url': reverse('payment_failed'),
        'success_url': reverse('payment_success', kwargs={'payment_id': payment.id}),
    })


@require_POST
def payment_verify(request):
    """Verify Razorpay payment signature (or demo HMAC) and activate subscription."""
    user = _get_logged_in_user(request)
    if not user:
        return JsonResponse({'ok': False, 'error': 'Authentication required.'}, status=401)

    if request.content_type == 'application/json':
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'ok': False, 'error': 'Invalid JSON payload.'}, status=400)
    else:
        payload = request.POST

    order_id = payload.get('razorpay_order_id', '').strip()
    payment_id = payload.get('razorpay_payment_id', '').strip()
    signature = payload.get('razorpay_signature', '').strip()

    payment = Payment.objects.filter(razorpay_order_id=order_id, user=user).select_related('plan').first()
    if not payment:
        return JsonResponse({'ok': False, 'error': 'Payment order not found.'}, status=404)

    if payment.status == 'paid':
        return JsonResponse({
            'ok': True,
            'redirect_url': reverse('payment_success', kwargs={'payment_id': payment.id}),
        })

    if not verify_order_signature(payment, payment_id, signature):
        payment.status = 'failed'
        payment.notes = 'Signature verification failed.'
        payment.save(update_fields=['status', 'notes'])
        return JsonResponse({'ok': False, 'error': 'Payment signature verification failed.'}, status=400)

    activate_subscription(payment, payment_id, signature)
    return JsonResponse({
        'ok': True,
        'redirect_url': reverse('payment_success', kwargs={'payment_id': payment.id}),
    })


@require_POST
def payment_failed(request):
    """Record a failed or cancelled Razorpay checkout attempt."""
    user = _get_logged_in_user(request)
    if not user:
        return JsonResponse({'ok': False, 'error': 'Authentication required.'}, status=401)

    if request.content_type == 'application/json':
        try:
            payload = json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            payload = {}
    else:
        payload = request.POST

    order_id = payload.get('razorpay_order_id', '').strip()
    reason = str(payload.get('reason', 'Payment was cancelled or failed.')).strip()[:300]

    payment = Payment.objects.filter(razorpay_order_id=order_id, user=user).first()
    if payment and payment.status != 'paid':
        payment.status = 'failed'
        payment.notes = reason
        payment.save(update_fields=['status', 'notes'])

    return JsonResponse({'ok': True})


def payment_success(request, payment_id):
    """Display confirmation receipt after a successful payment."""
    user = _get_logged_in_user(request)
    if not user:
        messages.error(request, 'Please log in to view your receipt.')
        return redirect('login')

    payment = get_object_or_404(Payment.objects.select_related('plan'), id=payment_id, user=user)
    subscription = get_user_subscription(user)
    return render(request, 'payments/success.html', {
        'user': user,
        'payment': payment,
        'subscription': subscription,
    })


def payment_history(request):
    """Show the user's active subscription details and payment transaction history."""
    user = _get_logged_in_user(request)
    if not user:
        messages.error(request, 'Please log in to view your membership and payments.')
        return redirect('login')

    subscription = get_user_subscription(user)
    payments = Payment.objects.filter(user=user).select_related('plan').order_by('-created_at')
    total_spent = payments.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
    return render(request, 'payments/history.html', {
        'user': user,
        'subscription': subscription,
        'is_paid_active': has_active_paid_plan(subscription),
        'payments': payments,
        'total_spent': total_spent,
        'demo_mode': is_demo_mode(),
    })


def live_stats(request):
    """Real-time JSON snapshot for the logged-in member's dashboard and plan status."""
    from .models import Add_Nutrition, Add_Workout

    user = _get_logged_in_user(request)
    if not user:
        return JsonResponse({'ok': False, 'error': 'Authentication required.'}, status=401)

    now = timezone.now()
    today = timezone.localdate()
    sub = get_user_subscription(user)
    paid_active = has_active_paid_plan(sub)

    today_workouts = Add_Workout.objects.filter(user=user, workout_date__date=today)
    today_meals = Add_Nutrition.objects.filter(user=user, date_added__date=today)

    burned = round(today_workouts.aggregate(t=Sum('calories_burned'))['t'] or 0)
    consumed = round(today_meals.aggregate(t=Sum('total_calories'))['t'] or 0)
    minutes = today_workouts.aggregate(t=Sum('workout_duration'))['t'] or 0

    daily_burn_goal = 700
    daily_intake_goal = 2500

    return JsonResponse({
        'ok': True,
        'server_time': now.strftime('%H:%M:%S'),
        'calories_burned_today': burned,
        'daily_burn_goal': daily_burn_goal,
        'burn_pct': min(100, round((burned / daily_burn_goal) * 100)),
        'calories_consumed_today': consumed,
        'daily_intake_goal': daily_intake_goal,
        'intake_pct': min(100, round((consumed / daily_intake_goal) * 100)),
        'net_calories_today': consumed - burned,
        'workout_minutes_today': minutes,
        'workouts_today_count': today_workouts.count(),
        'meals_today_count': today_meals.count(),
        'total_workouts': Add_Workout.objects.filter(user=user).count(),
        'subscription': {
            'plan_name': sub.plan.name if sub else 'Free',
            'plan_code': sub.plan.code if sub else 'free',
            'billing_cycle': sub.get_billing_cycle_display() if sub else 'Monthly',
            'status': sub.status if sub else 'active',
            'status_display': sub.get_status_display() if sub else 'Active',
            'is_paid_active': paid_active,
            'end_date': sub.end_date.strftime('%d %b %Y') if (sub and sub.end_date) else None,
            'days_remaining': sub.days_remaining if sub else None,
        },
    })


@require_POST
def cancel_subscription(request):
    """Cancel an active paid subscription."""
    user = _get_logged_in_user(request)
    if not user:
        messages.error(request, 'Please log in first.')
        return redirect('login')

    sub = UserSubscription.objects.filter(user=user).select_related('plan').first()
    if sub and sub.plan.code != 'free' and sub.status == 'active':
        sub.status = 'cancelled'
        sub.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Your {sub.plan.name} subscription has been cancelled.')
    else:
        messages.info(request, 'You do not have an active paid subscription to cancel.')
    return redirect('payment_history')


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Server-to-server Razorpay webhook for payment.captured and payment.failed events."""
    signature = request.headers.get('X-Razorpay-Signature', '')
    if not verify_webhook_sig(request.body, signature):
        return HttpResponse('Invalid webhook signature', status=400)

    try:
        event = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return HttpResponse('Invalid JSON', status=400)

    event_type = event.get('event', '')
    entity = event.get('payload', {}).get('payment', {}).get('entity', {})
    order_id = entity.get('order_id')
    payment_id = entity.get('id')

    if order_id:
        payment = Payment.objects.filter(razorpay_order_id=order_id).first()
        if payment:
            if event_type == 'payment.captured' and payment.status != 'paid':
                activate_subscription(payment, payment_id or '', signature)
            elif event_type == 'payment.failed' and payment.status != 'paid':
                payment.status = 'failed'
                payment.razorpay_payment_id = payment_id or payment.razorpay_payment_id
                payment.notes = entity.get('error_description', 'Payment failed (webhook).')
                payment.save(update_fields=['status', 'razorpay_payment_id', 'notes'])

    return HttpResponse('OK', status=200)


def admin_payments(request):
    """Admin view summarizing revenue, active subscriptions, and all payment records."""
    ensure_default_plans()
    status_filter = request.GET.get('status', '').strip()
    payments_qs = Payment.objects.select_related('user', 'plan').order_by('-created_at')
    if status_filter in ('paid', 'created', 'failed'):
        payments_qs = payments_qs.filter(status=status_filter)

    all_payments = Payment.objects.all()
    total_revenue = all_payments.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
    paid_count = all_payments.filter(status='paid').count()
    failed_count = all_payments.filter(status='failed').count()
    active_paid_subs = UserSubscription.objects.filter(
        status='active',
    ).exclude(plan__code='free').count()

    return render(request, 'admin/admin_payments.html', {
        'payments': payments_qs,
        'status_filter': status_filter,
        'total_revenue': total_revenue,
        'paid_count': paid_count,
        'failed_count': failed_count,
        'active_paid_subs': active_paid_subs,
        'demo_mode': is_demo_mode(),
    })
