"""Custom User and OTP models for SecondRide accounts."""

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.accounts.validators import normalize_indian_phone, validate_indian_phone


class UserManager(BaseUserManager):
    """Manager for SecondRide's email-authenticated custom User model."""

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")

        email = self.normalize_email(email).strip().lower()
        phone = extra_fields.get("phone")
        if phone:
            extra_fields["phone"] = normalize_indian_phone(phone)

        extra_fields.setdefault("is_active", True)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email=email, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user account with email login, Indian phone, location, and seller verification."""

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=120)
    phone = models.CharField(
        max_length=16,
        unique=True,
        validators=[validate_indian_phone],
    )
    state = models.ForeignKey(
        "core.State",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    city = models.ForeignKey(
        "core.City",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    profile_photo = models.ImageField(upload_to="profiles/", blank=True, null=True)

    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    is_seller_verified = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "phone"]

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.full_name or self.email

    def clean(self) -> None:
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
        if self.phone:
            self.phone = normalize_indian_phone(self.phone)
        if self.city and not self.state:
            self.state = self.city.state
        elif self.city and self.state and self.city.state_id != self.state_id:
            raise ValidationError({"city": "Selected city does not belong to the chosen state."})

    def save(self, *args, **kwargs) -> None:
        if self.email:
            self.email = self.email.strip().lower()
        if self.phone:
            try:
                self.phone = normalize_indian_phone(self.phone)
            except ValidationError:
                pass
        # Rule: seller verification follows phone verification status.
        self.is_seller_verified = bool(self.is_phone_verified)

        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            fields = set(update_fields)
            if "is_phone_verified" in fields:
                fields.add("is_seller_verified")
                kwargs["update_fields"] = list(fields)

        super().save(*args, **kwargs)

    def has_verified_seller_badge(self) -> bool:
        """Single source of truth for displaying the round Verified Seller stamp."""
        return bool(self.is_phone_verified and self.is_seller_verified)

    @property
    def location_display(self) -> str:
        if self.city and self.state:
            return f"{self.city.name}, {self.state.name}"
        if self.state:
            return self.state.name
        return "India"

    @property
    def initials(self) -> str:
        parts = [part for part in (self.full_name or "").strip().split() if part]
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[1][0]}".upper()
        if parts:
            return parts[0][0].upper()
        return self.email[:1].upper()


class OTP(models.Model):
    """One-time password for Indian mobile phone verification."""

    EXPIRY_MINUTES = 10
    MAX_ATTEMPTS = 5
    MAX_RESENDS_PER_HOUR = 5

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="otps",
    )
    code = models.CharField(max_length=6)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)
    is_resend = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"OTP for {self.user.email} (expires {self.expires_at:%Y-%m-%d %H:%M})"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def attempts_remaining(self) -> int:
        return max(0, self.MAX_ATTEMPTS - self.attempts)
