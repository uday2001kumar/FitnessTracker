from django.db import models
from django.utils import timezone 

class UserProfile(models.Model):
    GENDER_CHOICES = [
        ('Male', 'Male'),
        ('Female', 'Female'),
        ('Other', 'Other'),
    ]
    name = models.CharField(max_length=100)
    age = models.IntegerField()
    height = models.FloatField(help_text="Enter height in centimeters")
    weight = models.FloatField(help_text="Enter weight in kilograms")
    fitness_level = models.CharField(max_length=100, blank=True)
    email = models.EmailField()
    photo = models.ImageField(upload_to='profile_photos/', blank=True, null=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default='Other')
    date_of_birth = models.DateField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)
    password=models.CharField(max_length=10)
    def __str__(self):
        return self.name

class Add_Workout(models.Model):
    user=models.ForeignKey(UserProfile,on_delete=models.CASCADE)
    WORKOUT_TYPES = [
    ('Weight Loss', 'Weight Loss'),
    ('Weight Gain', 'Weight Gain'),
    ]
    workout_type=models.CharField(max_length=100,choices=WORKOUT_TYPES)
    workout_name=models.CharField(max_length=100,primary_key=True)
    workout_duration=models.IntegerField()
    workout_date=models.DateTimeField(default=timezone.now)
    calories_burned = models.FloatField(null=True, blank=True)
    def __str__(self):
        return self.user.username

from django.db import models
from django.utils import timezone

class Add_Nutrition(models.Model):
    GOAL_CHOICES = [
        ('Weight Loss', 'Weight Loss'),
        ('Weight Gain', 'Weight Gain'),
        ('General Fitness', 'General Fitness'),
    ]
    
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    food_item = models.CharField(max_length=100)
    servings = models.FloatField(default=1.0, help_text="Number of servings")
    date_added = models.DateTimeField(default=timezone.now)
    goal_type = models.CharField(max_length=50, choices=GOAL_CHOICES, default='General Fitness')
    total_calories = models.FloatField(default=0.0)


    def __str__(self):
        return f"{self.user.username} - {self.food_item} ({self.goal_type})"

    
# Admin
class Admin_Workout(models.Model):
    CATEGORY_CHOICES = (
        ('Weight Loss', ' Loss'),
        ('Weight Gain', 'Weight Gain'),
    )

    workout_name = models.CharField(max_length=100)
    image = models.ImageField(upload_to='workout_images/')
    description = models.TextField()
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    met_value = models.FloatField(default=4.0) 

    def __str__(self):
        return f"{self.workout_name} ({self.get_category_display()})"
    
from django.db import models

class Admin_Nutrition(models.Model):
    NUTRITION_TYPE_CHOICES = [
        ('Protein', 'Protein'),
        ('Carbohydrate', 'Carbohydrate'),
        ('Fat', 'Fat'),
        ('Fiber', 'Fiber'),
        ('Vitamin', 'Vitamin'),
        ('Mineral', 'Mineral'),
        ('Mixed', 'Mixed'),  # For whole foods
    ]

    GOAL_CHOICES = [
        ('Weight Loss', 'Weight Loss'),
        ('Weight Gain', 'Weight Gain')
    ]

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    nutrition_type = models.CharField(max_length=20, choices=NUTRITION_TYPE_CHOICES)
    calories_per_serving = models.FloatField(help_text="Calories per serving")
    protein = models.FloatField(default=0.0, help_text="Protein (g)")
    carbs = models.FloatField(default=0.0, help_text="Carbohydrates (g)")
    fats = models.FloatField(default=0.0, help_text="Fats (g)")
    goal_type = models.CharField(max_length=50, choices=GOAL_CHOICES)
    image = models.ImageField(upload_to='nutrition_images/', blank=True, null=True)

    def __str__(self):
        return self.name


# =====================================================================
# Subscriptions & Razorpay Payments
# =====================================================================

class SubscriptionPlan(models.Model):
    code = models.CharField(max_length=30, unique=True)  # 'free', 'pro', 'elite'
    name = models.CharField(max_length=50)
    tagline = models.CharField(max_length=150, blank=True)
    monthly_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    yearly_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    features = models.TextField(help_text="One feature per line")
    is_popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'monthly_price']

    def __str__(self):
        return f"{self.name} (₹{self.monthly_price}/mo)"

    def feature_list(self):
        return [line.strip() for line in self.features.splitlines() if line.strip()]

    def price_for_cycle(self, billing_cycle):
        if billing_cycle == 'yearly':
            return self.yearly_price
        return self.monthly_price


class UserSubscription(models.Model):
    BILLING_CHOICES = [
        ('monthly', 'Monthly'),
        ('yearly', 'Yearly'),
    ]
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.OneToOneField(UserProfile, on_delete=models.CASCADE, related_name='subscription')
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT)
    billing_cycle = models.CharField(max_length=10, choices=BILLING_CHOICES, default='monthly')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='active')
    start_date = models.DateTimeField(default=timezone.now)
    end_date = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.name} - {self.plan.name} ({self.status})"

    @property
    def is_paid_active(self):
        if self.status != 'active' or self.plan.code == 'free':
            return False
        if self.end_date and self.end_date < timezone.now():
            return False
        return True

    @property
    def days_remaining(self):
        if not self.end_date or self.status != 'active':
            return None
        delta = self.end_date - timezone.now()
        if delta.total_seconds() <= 0:
            return 0
        return max(1, delta.days + (1 if delta.seconds > 0 else 0))


class Payment(models.Model):
    BILLING_CHOICES = [
        ('monthly', 'Monthly'),
        ('yearly', 'Yearly'),
    ]
    STATUS_CHOICES = [
        ('created', 'Created'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
    ]
    MODE_CHOICES = [
        ('razorpay', 'Razorpay'),
        ('demo', 'Demo'),
    ]

    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='payments')
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.SET_NULL, null=True)
    billing_cycle = models.CharField(max_length=10, choices=BILLING_CHOICES, default='monthly')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=10, default='INR')
    razorpay_order_id = models.CharField(max_length=100, unique=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='created')
    payment_mode = models.CharField(max_length=15, choices=MODE_CHOICES, default='razorpay')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.razorpay_order_id} - {self.user.name} - ₹{self.amount} ({self.status})"
