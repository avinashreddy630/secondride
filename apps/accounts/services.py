"""Account verification services: email verification links and OTP issuance/verification."""

import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.models import OTP, User
from apps.accounts.sms import get_sms_provider


@dataclass(frozen=True)
class OTPResult:
    ok: bool
    message: str
    otp: OTP | None = None


def send_verification_email(request: HttpRequest, user: User) -> None:
    """Send an email verification link to the user using Django's token generator."""
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    verify_path = reverse(
        "accounts:verify_email",
        kwargs={"uidb64": uidb64, "token": token},
    )
    verify_url = request.build_absolute_uri(verify_path)

    subject = "Verify your email address — SecondRide"
    body = render_to_string(
        "accounts/emails/verify_email.txt",
        {"user": user, "verify_url": verify_url},
    )
    send_mail(
        subject=subject,
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def generate_otp_code() -> str:
    """Return a cryptographically random 6-digit OTP string."""
    return f"{secrets.randbelow(1_000_000):06d}"


def get_resends_used_last_hour(user: User) -> int:
    """Count resend OTPs issued for this user within the last 60 minutes."""
    one_hour_ago = timezone.now() - timedelta(hours=1)
    return OTP.objects.filter(
        user=user,
        is_resend=True,
        created_at__gte=one_hour_ago,
    ).count()


def issue_phone_otp(user: User, *, is_resend: bool = False) -> OTPResult:
    """Create and send a fresh 10-minute OTP, enforcing the 5 resends/hour limit."""
    if is_resend and get_resends_used_last_hour(user) >= OTP.MAX_RESENDS_PER_HOUR:
        return OTPResult(
            ok=False,
            message=(
                f"You have reached the limit of {OTP.MAX_RESENDS_PER_HOUR} OTP resends per hour. "
                "Please wait before requesting a new code."
            ),
        )

    # Invalidate any prior unused OTPs so only the newest code can be used.
    OTP.objects.filter(user=user, is_used=False).update(is_used=True)

    code = generate_otp_code()
    expires_at = timezone.now() + timedelta(minutes=OTP.EXPIRY_MINUTES)
    otp = OTP.objects.create(
        user=user,
        code=code,
        expires_at=expires_at,
        is_resend=is_resend,
    )

    provider = get_sms_provider()
    provider.send_otp(user.phone, code)

    action_word = "resent" if is_resend else "sent"
    return OTPResult(
        ok=True,
        message=f"A 6-digit verification code has been {action_word} to {user.phone}.",
        otp=otp,
    )


def verify_phone_otp(user: User, submitted_code: str) -> OTPResult:
    """Validate the latest active OTP for the user, enforcing expiry and 5-attempt limit."""
    otp = OTP.objects.filter(user=user, is_used=False).order_by("-created_at").first()
    if not otp:
        return OTPResult(
            ok=False,
            message="No active OTP found. Please request a new verification code.",
        )

    if otp.is_expired:
        return OTPResult(
            ok=False,
            message="This OTP has expired (codes are valid for 10 minutes). Please request a new code.",
            otp=otp,
        )

    if otp.attempts >= OTP.MAX_ATTEMPTS:
        return OTPResult(
            ok=False,
            message=(
                f"Maximum {OTP.MAX_ATTEMPTS} attempts reached for this OTP. "
                "Please request a new verification code."
            ),
            otp=otp,
        )

    cleaned_code = (submitted_code or "").strip()
    if not secrets.compare_digest(cleaned_code, otp.code):
        otp.attempts += 1
        otp.save(update_fields=["attempts"])
        if otp.attempts >= OTP.MAX_ATTEMPTS:
            return OTPResult(
                ok=False,
                message=(
                    f"Incorrect OTP. Maximum {OTP.MAX_ATTEMPTS} attempts reached; "
                    "please request a new code."
                ),
                otp=otp,
            )
        remaining = otp.attempts_remaining
        noun = "attempt" if remaining == 1 else "attempts"
        return OTPResult(
            ok=False,
            message=f"Incorrect OTP code. {remaining} {noun} remaining.",
            otp=otp,
        )

    otp.is_used = True
    otp.save(update_fields=["is_used"])

    user.is_phone_verified = True
    user.save(update_fields=["is_phone_verified"])

    return OTPResult(
        ok=True,
        message="Phone verified! Your Verified Seller badge is now active.",
        otp=otp,
    )
