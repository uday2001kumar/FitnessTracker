from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from FitApp.models import (
    Add_Nutrition,
    Add_Workout,
    Admin_Nutrition,
    Admin_Workout,
    Payment,
    SubscriptionPlan,
    UserProfile,
    UserSubscription,
)
from FitApp.payments import ensure_default_plans, generate_demo_signature


class Command(BaseCommand):
    help = 'Seed sample users, subscription plans, payments, catalog items, workouts, and nutrition logs.'

    def handle(self, *args, **options):
        now = timezone.now()
        ensure_default_plans()

        free_plan = SubscriptionPlan.objects.get(code='free')
        pro_plan = SubscriptionPlan.objects.get(code='pro')
        elite_plan = SubscriptionPlan.objects.get(code='elite')

        # 1. Django Admin Superuser (/admin/)
        if not User.objects.filter(username='admin').exists():
            User.objects.create_superuser('admin', 'admin@fitnesstracker.com', 'admin123')
            self.stdout.write(self.style.SUCCESS('Created Django superuser: admin / admin123'))

        # 2. Sample User Profiles (passwords <= 10 chars per UserProfile.password max_length)
        users_seed = [
            {
                'email': 'aarav@fitness.com',
                'name': 'Aarav Sharma',
                'age': 27,
                'height': 178.0,
                'weight': 76.0,
                'fitness_level': 'Advanced',
                'gender': 'Male',
                'date_of_birth': date(1999, 5, 14),
                'password': 'pass123',
                'photo': 'profile_photos/udayphoto.jpg',
            },
            {
                'email': 'priya@fitness.com',
                'name': 'Priya Reddy',
                'age': 25,
                'height': 164.0,
                'weight': 58.0,
                'fitness_level': 'Intermediate',
                'gender': 'Female',
                'date_of_birth': date(2001, 8, 22),
                'password': 'pass123',
                'photo': 'profile_photos/photo.jpeg',
            },
            {
                'email': 'rohan@fitness.com',
                'name': 'Rohan Verma',
                'age': 31,
                'height': 172.0,
                'weight': 84.0,
                'fitness_level': 'Beginner',
                'gender': 'Male',
                'date_of_birth': date(1995, 2, 9),
                'password': 'pass123',
                'photo': 'profile_photos/SHIVA.jpg',
            },
            {
                'email': 'sneha@fitness.com',
                'name': 'Sneha Patel',
                'age': 29,
                'height': 167.0,
                'weight': 61.5,
                'fitness_level': 'Advanced',
                'gender': 'Female',
                'date_of_birth': date(1997, 11, 3),
                'password': 'pass123',
                'photo': 'profile_photos/chary_nani.jpg',
            },
            {
                'email': 'vikram@fitness.com',
                'name': 'Vikram Nair',
                'age': 24,
                'height': 181.0,
                'weight': 79.0,
                'fitness_level': 'Intermediate',
                'gender': 'Male',
                'date_of_birth': date(2002, 3, 27),
                'password': 'pass123',
                'photo': 'profile_photos/img2.jpg',
            },
        ]

        user_map = {}
        existing_uday = UserProfile.objects.filter(email='challagiriudaykumar@gmail.com').first()
        if existing_uday:
            user_map['uday'] = existing_uday

        for udata in users_seed:
            email = udata['email']
            obj, _ = UserProfile.objects.get_or_create(email=email, defaults=udata)
            key = email.split('@')[0]
            user_map[key] = obj

        # 3. Admin Nutrition Catalog (using existing images in media/nutrition_images/)
        nutrition_catalog = [
            ('Broccoli Bowl', 'High-fiber steamed broccoli packed with vitamins and antioxidants.', 'Fiber', 55, 3.7, 11.2, 0.6, 'Weight Loss', 'nutrition_images/Broccoli.avif'),
            ('Green Tea', 'Zero-sugar antioxidant beverage that supports metabolism.', 'Mineral', 5, 0.0, 1.0, 0.0, 'Weight Loss', 'nutrition_images/Green_Tea.jpeg'),
            ('Spinach Salad', 'Nutrient-dense leafy greens rich in iron and folate.', 'Fiber', 40, 3.0, 5.0, 0.5, 'Weight Loss', 'nutrition_images/Spinach.webp'),
            ('Cucumber Crunch', 'Hydrating, low-calorie snack ideal between meals.', 'Fiber', 25, 1.0, 5.5, 0.2, 'Weight Loss', 'nutrition_images/Cucumber.avif'),
            ('Grilled Salmon', 'Lean omega-3 rich fish ideal for heart and muscle health.', 'Protein', 240, 26.0, 0.0, 14.0, 'Weight Loss', 'nutrition_images/salmon.jpg'),
            ('Boiled Eggs', 'Complete protein breakfast food with essential amino acids.', 'Protein', 155, 13.0, 1.1, 10.6, 'Weight Loss', 'nutrition_images/eggs.jpg'),
            ('Oats with Milk & Nuts', 'Hearty complex carbs with healthy fats for sustained energy.', 'Mixed', 380, 14.0, 52.0, 12.0, 'Weight Gain', 'nutrition_images/Oats_with_Milk__Nuts.avif'),
            ('Peanut Butter', 'Calorie-dense spread rich in healthy monounsaturated fats.', 'Fat', 190, 8.0, 6.0, 16.0, 'Weight Gain', 'nutrition_images/Peanut_Butter.jpg'),
            ('Banana Shake Base', 'Quick-digesting carbs and potassium for post-workout recovery.', 'Carbohydrate', 120, 1.5, 29.0, 0.4, 'Weight Gain', 'nutrition_images/Banana.avif'),
            ('Roasted Almonds', 'Crunchy calorie-dense nuts loaded with vitamin E and protein.', 'Fat', 170, 6.0, 6.0, 15.0, 'Weight Gain', 'nutrition_images/Almonds.avif'),
            ('Brown Rice', 'Wholesome complex carbohydrate staple for lean bulking.', 'Carbohydrate', 215, 5.0, 45.0, 1.8, 'Weight Gain', 'nutrition_images/Brown_Rice.webp'),
            ('Sweet Potatoes', 'Slow-release carbs packed with beta-carotene and fiber.', 'Carbohydrate', 180, 4.0, 41.0, 0.2, 'Weight Gain', 'nutrition_images/Sweet_Potatoes.webp'),
        ]
        for name, desc, ntype, cals, prot, carbs, fats, goal, img in nutrition_catalog:
            Admin_Nutrition.objects.get_or_create(
                name=name,
                defaults={
                    'description': desc,
                    'nutrition_type': ntype,
                    'calories_per_serving': cals,
                    'protein': prot,
                    'carbs': carbs,
                    'fats': fats,
                    'goal_type': goal,
                    'image': img,
                },
            )

        # 4. Ensure a few more clean Admin_Workout entries exist
        extra_workouts = [
            ('Cycling', 'workout_images/Cycling.jpeg', 'Low-impact cardio endurance ride for steady fat burn.', 'loss', 7.5),
            ('Battle Ropes', 'workout_images/Battle_Ropes.jpeg', 'High-intensity conditioning circuit targeting arms and core.', 'loss', 10.5),
            ('Rowing Machine', 'workout_images/Rowing_Machine.webp', 'Full-body cardiovascular strength session.', 'loss', 8.5),
            ('Barbell Curls', 'workout_images/Barbell_Curls.avif', 'Isolated biceps mass builder with progressive overload.', 'gain', 4.5),
        ]
        for wname, img, desc, cat, met in extra_workouts:
            Admin_Workout.objects.get_or_create(
                workout_name=wname,
                defaults={'image': img, 'description': desc, 'category': cat, 'met_value': met},
            )

        # 5. Subscriptions & Payments
        def seed_payment(user, plan, cycle, order_id, status, days_ago, mode='demo', notes=''):
            amount = plan.price_for_cycle(cycle)
            created_at = now - timedelta(days=days_ago)
            pay_id = f"pay_{order_id.replace('order_', '')}" if status == 'paid' else None
            sig = generate_demo_signature(order_id, pay_id) if (status == 'paid' and mode == 'demo') else None
            paid_at = created_at if status == 'paid' else None
            Payment.objects.get_or_create(
                razorpay_order_id=order_id,
                defaults={
                    'user': user,
                    'plan': plan,
                    'billing_cycle': cycle,
                    'amount': amount,
                    'currency': 'INR',
                    'razorpay_payment_id': pay_id,
                    'razorpay_signature': sig,
                    'status': status,
                    'payment_mode': mode,
                    'notes': notes,
                    'created_at': created_at,
                    'paid_at': paid_at,
                },
            )

        sub_configs = [
            ('uday', pro_plan, 'monthly', 'active', 5, 25),
            ('aarav', elite_plan, 'yearly', 'active', 20, 345),
            ('priya', pro_plan, 'yearly', 'active', 12, 353),
            ('rohan', free_plan, 'monthly', 'active', 10, None),
            ('sneha', elite_plan, 'monthly', 'active', 3, 27),
            ('vikram', pro_plan, 'monthly', 'cancelled', 18, 12),
        ]
        for key, plan, cycle, status, start_ago, end_in in sub_configs:
            u = user_map.get(key)
            if not u:
                continue
            UserSubscription.objects.update_or_create(
                user=u,
                defaults={
                    'plan': plan,
                    'billing_cycle': cycle,
                    'status': status,
                    'start_date': now - timedelta(days=start_ago),
                    'end_date': (now + timedelta(days=end_in)) if end_in is not None else None,
                },
            )

        if 'uday' in user_map:
            seed_payment(user_map['uday'], pro_plan, 'monthly', 'order_seed_uday001', 'paid', 5, 'demo', 'Seeded Pro monthly subscription')
        seed_payment(user_map['aarav'], elite_plan, 'yearly', 'order_seed_aarav01', 'paid', 20, 'razorpay', 'Seeded Elite yearly payment')
        seed_payment(user_map['priya'], pro_plan, 'yearly', 'order_seed_priya01', 'paid', 12, 'razorpay', 'Seeded Pro yearly payment')
        seed_payment(user_map['rohan'], pro_plan, 'monthly', 'order_seed_rohan01', 'failed', 8, 'demo', 'Insufficient balance (simulated)')
        seed_payment(user_map['sneha'], elite_plan, 'monthly', 'order_seed_sneha01', 'paid', 3, 'demo', 'Seeded Elite monthly subscription')
        seed_payment(user_map['vikram'], pro_plan, 'monthly', 'order_seed_vikram1', 'paid', 18, 'razorpay', 'Initial Pro monthly payment')
        seed_payment(user_map['vikram'], elite_plan, 'monthly', 'order_seed_vikram2', 'created', 1, 'demo', 'Pending upgrade order')

        # 6. Sample Workouts (unique workout_name primary keys)
        workout_rows = [
            ('uday', 'Weight Loss', 'Morning Jump Rope', 30, 0, 390.0),
            ('uday', 'Weight Loss', 'Evening Running', 40, 1, 440.0),
            ('uday', 'Weight Gain', 'Bench Press Session', 45, 2, 260.0),
            ('uday', 'Weight Loss', 'Swimming Laps', 35, 3, 355.0),
            ('aarav', 'Weight Gain', 'Heavy Deadlifts', 55, 0, 480.0),
            ('aarav', 'Weight Gain', 'Weighted Squats', 50, 1, 415.0),
            ('aarav', 'Weight Loss', 'Battle Ropes HIIT', 25, 2, 330.0),
            ('priya', 'Weight Loss', 'Cardio Cycling', 45, 0, 325.0),
            ('priya', 'Weight Loss', 'Rowing Cardio', 30, 1, 265.0),
            ('rohan', 'Weight Loss', 'Brisk Jump Rope', 20, 0, 290.0),
            ('sneha', 'Weight Gain', 'Pull-Ups Strength', 40, 0, 285.0),
            ('sneha', 'Weight Gain', 'Barbell Curls Set', 35, 1, 230.0),
            ('vikram', 'Weight Loss', 'Outdoor Running', 35, 2, 375.0),
        ]
        for key, wtype, wname, dur, days_ago, cals in workout_rows:
            u = user_map.get(key)
            if not u:
                continue
            Add_Workout.objects.get_or_create(
                workout_name=wname,
                defaults={
                    'user': u,
                    'workout_type': wtype,
                    'workout_duration': dur,
                    'workout_date': now - timedelta(days=days_ago),
                    'calories_burned': cals,
                },
            )

        # 7. Sample Nutrition Logs (idempotent check by user+food+goal+total_calories)
        nutrition_rows = [
            ('uday', 'Grilled Salmon', 1.5, 0, 'Weight Loss', 360.0),
            ('uday', 'Boiled Eggs', 2.0, 0, 'Weight Loss', 310.0),
            ('uday', 'Broccoli Bowl', 2.0, 1, 'Weight Loss', 110.0),
            ('uday', 'Oats with Milk & Nuts', 1.0, 2, 'Weight Gain', 380.0),
            ('aarav', 'Oats with Milk & Nuts', 1.5, 0, 'Weight Gain', 570.0),
            ('aarav', 'Brown Rice', 2.0, 0, 'Weight Gain', 430.0),
            ('aarav', 'Peanut Butter', 2.0, 1, 'Weight Gain', 380.0),
            ('priya', 'Spinach Salad', 2.0, 0, 'Weight Loss', 80.0),
            ('priya', 'Grilled Salmon', 1.0, 1, 'Weight Loss', 240.0),
            ('rohan', 'Cucumber Crunch', 2.0, 0, 'Weight Loss', 50.0),
            ('sneha', 'Sweet Potatoes', 2.0, 0, 'Weight Gain', 360.0),
            ('sneha', 'Roasted Almonds', 1.5, 1, 'Weight Gain', 255.0),
            ('vikram', 'Banana Shake Base', 2.0, 1, 'Weight Gain', 240.0),
        ]
        for key, food, servings, days_ago, goal, cals in nutrition_rows:
            u = user_map.get(key)
            if not u:
                continue
            Add_Nutrition.objects.get_or_create(
                user=u,
                food_item=food,
                goal_type=goal,
                total_calories=cals,
                defaults={
                    'servings': servings,
                    'date_added': now - timedelta(days=days_ago),
                },
            )

        self.stdout.write(self.style.SUCCESS(
            f'Seed complete! Users: {UserProfile.objects.count()}, '
            f'Plans: {SubscriptionPlan.objects.count()}, '
            f'Subscriptions: {UserSubscription.objects.count()}, '
            f'Payments: {Payment.objects.count()}, '
            f'Admin Workouts: {Admin_Workout.objects.count()}, '
            f'Admin Nutrition: {Admin_Nutrition.objects.count()}, '
            f'Workouts: {Add_Workout.objects.count()}, '
            f'Nutrition Logs: {Add_Nutrition.objects.count()}'
        ))
