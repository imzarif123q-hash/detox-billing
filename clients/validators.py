import re

from django.core.exceptions import ValidationError


def digits_only(value):
    return re.sub(r"\D", "", value or "")


def validate_bin(value):
    if len(digits_only(value)) != 13:
        raise ValidationError("BIN must contain exactly 13 digits.", code="invalid_bin")


def validate_tin(value):
    if len(digits_only(value)) != 12:
        raise ValidationError("TIN must contain exactly 12 digits.", code="invalid_tin")
