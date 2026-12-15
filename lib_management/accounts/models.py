from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


DISCOUNT_TIERS = [
    (80, 20),   # score >= 80 → 20% discount
    (65, 10),   # score >= 65 → 10% discount
    (50, 5),    # score >= 50 → 5% discount
    (0, 0),     # score < 50  → no discount
]


def get_discount_pct(score):
    for threshold, pct in DISCOUNT_TIERS:
        if score >= threshold:
            return pct
    return 0


class CustomerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    reliability_score = models.FloatField(default=50.0)
    total_rentals = models.PositiveIntegerField(default=0)
    on_time_returns = models.PositiveIntegerField(default=0)
    late_returns = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.user.username

    def discount_pct(self):
        return get_discount_pct(self.reliability_score)

    def tier_label(self):
        score = self.reliability_score
        if score >= 80:
            return "Gold"
        elif score >= 65:
            return "Silver"
        elif score >= 50:
            return "Bronze"
        return "New"

    def recalculate_score(self):
        """Recalculate reliability score from on_time_returns and late_returns."""
        total = self.on_time_returns + self.late_returns
        if total == 0:
            self.reliability_score = 50.0
        else:
            self.reliability_score = round((self.on_time_returns / total) * 100, 1)
        self.save(update_fields=['reliability_score'])


@receiver(post_save, sender=User)
def create_customer_profile(sender, instance, created, **kwargs):
    if created:
        CustomerProfile.objects.create(user=instance)
