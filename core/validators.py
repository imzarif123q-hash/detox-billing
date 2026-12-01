import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

BD_MOBILE_RE = re.compile(r"^(?:\+?88)?01[3-9]\d{8}$")


def _clean_phone(value):
    return re.sub(r"[\s\-()]", "", value or "")


def normalize_bd_phone(value):
    cleaned = _clean_phone(value)
    if BD_MOBILE_RE.match(cleaned):
        return "+88" + cleaned[-11:]
    return cleaned


def validate_bd_phone(value):
    if not BD_MOBILE_RE.match(_clean_phone(value)):
        raise ValidationError(
            "Enter a valid Bangladeshi mobile number, for example +8801712345678.",
            code="invalid_phone",
        )


validate_hex_color = RegexValidator(
    r"^#[0-9A-Fa-f]{6}$", "Enter a 6-digit hex colour such as #059669."
)
