"""Anti-spam utilities: honeypot mixin, profanity filter, daily limit, and duplicate detection."""

import re
from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

NEW_ACCOUNT_AGE_DAYS = 7
NEW_ACCOUNT_DAILY_LISTING_LIMIT = 3

PROFANITY_WORDS = (
    "bastard",
    "bitch",
    "bullshit",
    "cunt",
    "dickhead",
    "fuck",
    "fucking",
    "motherfucker",
    "scamming",
    "shithead",
    "slut",
    "whore",
)

PROFANITY_REGEX = re.compile(
    r"\b(?:" + "|".join(re.escape(word) for word in PROFANITY_WORDS) + r")\b",
    re.IGNORECASE,
)


class HoneypotMixin:
    """Adds a hidden honeypot field that automated bots fill out while humans leave blank."""

    website = forms.CharField(
        required=False,
        label="",
        widget=forms.TextInput(
            attrs={
                "tabindex": "-1",
                "autocomplete": "off",
                "aria-hidden": "true",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["website"] = forms.CharField(
            required=False,
            label="",
            widget=forms.TextInput(
                attrs={
                    "tabindex": "-1",
                    "autocomplete": "off",
                    "aria-hidden": "true",
                    "class": "hp-input",
                }
            ),
        )

    def clean_website(self) -> str:
        value = (self.cleaned_data.get("website") or "").strip()
        if value:
            raise ValidationError("Invalid form submission.")
        return value


def contains_profanity(text: str) -> bool:
    """Return True if text contains blocked profane terms."""
    return bool(PROFANITY_REGEX.search(text or ""))


def is_new_account(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    return (timezone.now() - user.created_at) < timedelta(days=NEW_ACCOUNT_AGE_DAYS)


def check_new_account_daily_limit(user) -> tuple[bool, str]:
    """Limit new accounts (< 7 days old) to 3 new listings per 24 hours."""
    from apps.listings.models import Listing

    if not is_new_account(user):
        return True, ""

    since = timezone.now() - timedelta(days=1)
    recent_count = (
        Listing.objects.filter(seller=user, created_at__gte=since)
        .exclude(status=Listing.Status.REMOVED)
        .count()
    )
    if recent_count >= NEW_ACCOUNT_DAILY_LISTING_LIMIT:
        return (
            False,
            f"New accounts can post up to {NEW_ACCOUNT_DAILY_LISTING_LIMIT} listings per day. "
            "Please try again tomorrow.",
        )
    return True, ""


def is_duplicate_listing(
    *,
    seller,
    brand,
    model,
    year: int,
    price: int,
    exclude_pk: int | None = None,
) -> bool:
    """Detect duplicate active/draft/sold/expired listings with identical core attributes."""
    from apps.listings.models import Listing

    qs = Listing.objects.filter(
        seller=seller,
        brand=brand,
        model=model,
        year=year,
        price=price,
    ).exclude(status=Listing.Status.REMOVED)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()
