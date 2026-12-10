"""Forms for SecondRide accounts: signup, login, OTP verification, profile, and passwords."""

from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.urls import reverse_lazy

from apps.accounts.models import User
from apps.accounts.validators import normalize_indian_phone
from apps.core.models import City, State
from apps.trust.spam import HoneypotMixin


class StyledFormMixin:
    """Applies SecondRide design-system CSS classes to form widgets."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} form-checkbox".strip()
            else:
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} form-control".strip()


class StateCityMixin:
    """Configures State -> City cascading dropdowns and validates matching pairs."""

    def _configure_location_fields(self) -> None:
        self.fields["state"].queryset = State.objects.order_by("name")
        self.fields["state"].empty_label = "Select state / UT"
        self.fields["state"].widget.attrs.update(
            {
                "data-state-select": "",
                "data-cities-url": reverse_lazy("core:city_list"),
            }
        )

        self.fields["city"].empty_label = "Select city"
        self.fields["city"].widget.attrs.update(
            {
                "data-city-select": "",
                "data-empty-label": "Select city",
            }
        )

        if self.is_bound:
            self.fields["city"].queryset = City.objects.select_related("state").order_by("name")
        elif getattr(self.instance, "state_id", None):
            self.fields["city"].queryset = City.objects.filter(
                state_id=self.instance.state_id
            ).order_by("name")
        else:
            self.fields["city"].queryset = City.objects.none()
            self.fields["city"].widget.attrs["disabled"] = "disabled"

    def _clean_location(self, cleaned_data: dict) -> dict:
        state = cleaned_data.get("state")
        city = cleaned_data.get("city")
        if city and not state:
            cleaned_data["state"] = city.state
        elif city and state and city.state_id != state.id:
            self.add_error("city", "Selected city does not belong to the chosen state.")
        return cleaned_data


class SignupForm(HoneypotMixin, StyledFormMixin, StateCityMixin, UserCreationForm):
    """Registration form with email login, Indian phone, and optional State/City."""

    class Meta:
        model = User
        fields = ("full_name", "email", "phone", "state", "city")
        widgets = {
            "full_name": forms.TextInput(
                attrs={"placeholder": "e.g. Aarav Sharma", "autocomplete": "name"}
            ),
            "email": forms.EmailInput(
                attrs={"placeholder": "you@example.com", "autocomplete": "email"}
            ),
            "phone": forms.TextInput(
                attrs={"placeholder": "9876543210 or +91 98765 43210", "autocomplete": "tel"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._configure_location_fields()
        self.fields["password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password2"].widget.attrs["autocomplete"] = "new-password"

    def clean_email(self) -> str:
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean_phone(self) -> str:
        phone = normalize_indian_phone(self.cleaned_data.get("phone") or "")
        if User.objects.filter(phone=phone).exists():
            raise ValidationError("An account with this mobile number already exists.")
        return phone

    def clean(self):
        cleaned_data = super().clean()
        return self._clean_location(cleaned_data)


class EmailAuthenticationForm(StyledFormMixin, AuthenticationForm):
    """Login form authenticating by case-insensitive email address."""

    username = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "autofocus": True,
                "autocomplete": "email",
                "placeholder": "you@example.com",
            }
        ),
    )

    def clean_username(self) -> str:
        return (self.cleaned_data.get("username") or "").strip().lower()


class OTPVerificationForm(StyledFormMixin, forms.Form):
    """6-digit SMS OTP input form."""

    code = forms.CharField(
        label="6-digit OTP code",
        max_length=6,
        min_length=6,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "placeholder": "Enter 6-digit code",
                "maxlength": "6",
            }
        ),
    )

    def clean_code(self) -> str:
        code = (self.cleaned_data.get("code") or "").strip()
        if not code.isdigit() or len(code) != 6:
            raise ValidationError("Enter the 6-digit numeric OTP sent to your mobile.")
        return code


class ProfileEditForm(StyledFormMixin, StateCityMixin, forms.ModelForm):
    """Allow users to update their name, phone, location, and optional profile photo."""

    class Meta:
        model = User
        fields = ("full_name", "phone", "state", "city", "profile_photo")
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_phone = self.instance.phone
        self._configure_location_fields()

    def clean_phone(self) -> str:
        phone = normalize_indian_phone(self.cleaned_data.get("phone") or "")
        if User.objects.filter(phone=phone).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This mobile number is already linked to another account.")
        return phone

    def clean(self):
        cleaned_data = super().clean()
        return self._clean_location(cleaned_data)

    @property
    def phone_changed(self) -> bool:
        return self.is_valid() and self.cleaned_data.get("phone") != self._original_phone

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        if user.phone != self._original_phone:
            user.is_phone_verified = False
            user.is_seller_verified = False
        if commit:
            user.save()
        return user


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    """Password change form styled with SecondRide CSS classes."""


class StyledPasswordResetForm(StyledFormMixin, PasswordResetForm):
    """Password reset request form styled with SecondRide CSS classes."""


class StyledSetPasswordForm(StyledFormMixin, SetPasswordForm):
    """Password reset confirmation form styled with SecondRide CSS classes."""
