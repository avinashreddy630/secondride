from django import template

from apps.core.formatting import format_inr, format_inr_lakh

register = template.Library()


@register.filter(name="inr")
def inr_filter(value):
    return format_inr(value)


@register.filter(name="inr_lakh")
def inr_lakh_filter(value):
    return format_inr_lakh(value)
