from django import template
import decimal
from accounts.models import CustomerProfile, get_discount_pct

register = template.Library()


@register.filter
def discounted_price(price, user):
    if not user or not user.is_authenticated:
        return price
    try:
        profile = user.customerprofile
        pct = get_discount_pct(profile.reliability_score)
        if pct <= 0:
            return price
        base = decimal.Decimal(str(price))
        disc = (base * decimal.Decimal(pct) / 100).quantize(decimal.Decimal('0.01'))
        return base - disc
    except CustomerProfile.DoesNotExist:
        return price


@register.filter
def user_discount_pct(user):
    if not user or not user.is_authenticated:
        return 0
    try:
        return get_discount_pct(user.customerprofile.reliability_score)
    except CustomerProfile.DoesNotExist:
        return 0
