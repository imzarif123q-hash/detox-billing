from datetime import datetime

from django import template
from django.utils import dateformat, timezone

from core.utils import (
    format_bdt,
    format_lakh,
    taka_to_words,
    to_bangla_digits,
)

register = template.Library()


@register.filter
def lakh(value, decimals=2):
    return format_lakh(value, int(decimals))


@register.filter
def bdt(value, decimals=2):
    return format_bdt(value, int(decimals))


@register.filter
def bdt_lang(value, lang="en"):
    text = format_bdt(value)
    return to_bangla_digits(text) if lang == "bn" else text


@register.filter
def taka_words(value, lang="en"):
    return taka_to_words(value, lang)


@register.filter
def bn_digits(value):
    return to_bangla_digits(value)


@register.filter
def localize_digits(value, lang="en"):
    return to_bangla_digits(value) if lang == "bn" else str(value)


@register.filter
def bdate(value, fmt="d/m/Y"):
    if not value:
        return ""
    if isinstance(value, datetime) and timezone.is_aware(value):
        value = timezone.localtime(value)
    return dateformat.format(value, fmt)
