"""Validation and normalization helpers for Indian mobile phone numbers."""

import re

from django.core.exceptions import ValidationError

INDIAN_MOBILE_REGEX = re.compile(r"^[6-9]\d{9}$")


def normalize_indian_phone(raw_phone: str) -> str:
    """Normalize an Indian mobile number to +91XXXXXXXXXX format.

    Strips spaces, hyphens, parentheses, and optional leading 0, 91, or +91.
    Raises ValidationError if the resulting digits are not a valid 10-digit Indian mobile number.
    """
    if not raw_phone:
        raise ValidationError("Enter a valid 10-digit Indian mobile number.")

    cleaned = re.sub(r"[\s\-()]+", "", raw_phone.strip())
    if cleaned.startswith("+91"):
        digits = cleaned[3:]
    elif cleaned.startswith("91") and len(cleaned) == 12:
        digits = cleaned[2:]
    elif cleaned.startswith("0") and len(cleaned) == 11:
        digits = cleaned[1:]
    else:
        digits = cleaned

    if not INDIAN_MOBILE_REGEX.match(digits):
        raise ValidationError(
            "Enter a valid 10-digit Indian mobile number (starting with 6, 7, 8, or 9)."
        )

    return f"+91{digits}"


def validate_indian_phone(value: str) -> None:
    """Django field validator for Indian mobile numbers."""
    normalize_indian_phone(value)
