import re
from datetime import timedelta

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import OTP, User
from apps.accounts.services import issue_phone_otp, verify_phone_otp
from apps.accounts.validators import normalize_indian_phone
from apps.core.models import State


def test_indian_phone_normalization_and_validation():
    assert normalize_indian_phone("9876543210") == "+919876543210"
    assert normalize_indian_phone("+91 98765 43210") == "+919876543210"
    assert normalize_indian_phone("09876543210") == "+919876543210"
    assert normalize_indian_phone("91-9876543210") == "+919876543210"

    for bad_number in ("1234567890", "98765", "98765432101", "abcdefghij", ""):
        with pytest.raises(ValidationError):
            normalize_indian_phone(bad_number)


@pytest.mark.django_db
def test_verified_seller_rule_follows_phone_verification():
    user = User.objects.create_user(
        email="seller@example.com",
        password="StrongPassword123!",
        full_name="Aarav Mehta",
        phone="9876543210",
    )
    assert user.phone == "+919876543210"
    assert user.is_phone_verified is False
    assert user.is_seller_verified is False

    user.is_phone_verified = True
    user.save(update_fields=["is_phone_verified"])
    user.refresh_from_db()
    assert user.is_seller_verified is True

    user.is_phone_verified = False
    user.save()
    user.refresh_from_db()
    assert user.is_seller_verified is False


@pytest.mark.django_db
def test_signup_sends_email_link_and_phone_otp_and_validates_duplicates(client):
    state = State.objects.order_by("name").first()
    city = state.cities.order_by("name").first()

    response = client.post(
        reverse("accounts:signup"),
        {
            "full_name": "Priya Nair",
            "email": "Priya.Nair@Example.com",
            "phone": "98765 43211",
            "state": state.pk,
            "city": city.pk,
            "password1": "SecondRide!2026",
            "password2": "SecondRide!2026",
        },
        follow=True,
    )
    assert response.status_code == 200
    assert response.redirect_chain[-1][0] == reverse("accounts:verify_phone")

    user = User.objects.get(email="priya.nair@example.com")
    assert user.phone == "+919876543211"
    assert user.is_email_verified is False
    assert user.is_phone_verified is False
    assert user.is_seller_verified is False

    # Email verification link sent
    assert len(mail.outbox) == 1
    email_body = mail.outbox[0].body
    assert "/accounts/verify-email/" in email_body

    # OTP created with ~10 minute expiry
    otp = OTP.objects.get(user=user)
    assert len(otp.code) == 6
    assert otp.code.isdigit()
    delta_seconds = (otp.expires_at - otp.created_at).total_seconds()
    assert 590 <= delta_seconds <= 610

    # Duplicate email and phone rejected with inline errors on a fresh client
    client.logout()
    dup_resp = client.post(
        reverse("accounts:signup"),
        {
            "full_name": "Another User",
            "email": "priya.nair@example.com",
            "phone": "+919876543211",
            "password1": "SecondRide!2026",
            "password2": "SecondRide!2026",
        },
    )
    assert dup_resp.status_code == 200
    html = dup_resp.content.decode("utf-8")
    assert "An account with this email address already exists." in html
    assert "An account with this mobile number already exists." in html


@pytest.mark.django_db
def test_email_verification_link_success_and_invalid_token(client):
    user = User.objects.create_user(
        email="verify@example.com",
        password="StrongPassword123!",
        full_name="Rohan Verma",
        phone="9876543212",
    )
    client.force_login(user)

    resend_resp = client.post(reverse("accounts:resend_verification_email"), follow=True)
    assert resend_resp.status_code == 200
    assert len(mail.outbox) == 1

    match = re.search(r"(/accounts/verify-email/[^/\s]+/[^/\s]+/)", mail.outbox[0].body)
    assert match is not None
    verify_url = match.group(1)

    # Invalid token fails cleanly
    bad_resp = client.get(reverse("accounts:verify_email", args=["invalid", "bad-token"]))
    assert bad_resp.status_code == 400
    user.refresh_from_db()
    assert user.is_email_verified is False

    # Valid link verifies email
    ok_resp = client.get(verify_url, follow=True)
    assert ok_resp.status_code == 200
    user.refresh_from_db()
    assert user.is_email_verified is True


@pytest.mark.django_db
def test_otp_verification_success_and_seller_stamp(client):
    state = State.objects.order_by("name").first()
    city = state.cities.order_by("name").first()
    user = User.objects.create_user(
        email="otp@example.com",
        password="StrongPassword123!",
        full_name="Kavita Rao",
        phone="9876543213",
        state=state,
        city=city,
    )
    otp_result = issue_phone_otp(user, is_resend=False)
    assert otp_result.ok is True

    client.force_login(user)
    resp = client.post(
        reverse("accounts:verify_phone"),
        {"code": otp_result.otp.code},
        follow=True,
    )
    assert resp.status_code == 200
    user.refresh_from_db()
    assert user.is_phone_verified is True
    assert user.is_seller_verified is True
    assert "Verified" in resp.content.decode("utf-8")

    # Public seller profile shows Verified Seller stamp, location, and empty listings state
    seller_resp = client.get(reverse("accounts:seller_profile", args=[user.pk]))
    assert seller_resp.status_code == 200
    seller_html = seller_resp.content.decode("utf-8")
    assert "Kavita Rao" in seller_html
    assert f"{city.name}, {state.name}" in seller_html
    assert "Verified" in seller_html
    assert "No active listings yet" in seller_html


@pytest.mark.django_db
def test_otp_wrong_code_attempt_limit_and_expiry(client):
    user = User.objects.create_user(
        email="attempts@example.com",
        password="StrongPassword123!",
        full_name="Vikram Singh",
        phone="9876543214",
    )
    issued = issue_phone_otp(user, is_resend=False)
    otp = issued.otp
    client.force_login(user)

    # 5 wrong attempts lock the OTP
    for i in range(5):
        resp = client.post(reverse("accounts:verify_phone"), {"code": "000000"})
        assert resp.status_code == 200
        otp.refresh_from_db()
        assert otp.attempts == i + 1
        user.refresh_from_db()
        assert user.is_phone_verified is False

    # 6th attempt even with correct code fails due to max attempts
    locked_resp = client.post(reverse("accounts:verify_phone"), {"code": otp.code})
    assert "Maximum 5 attempts reached" in locked_resp.content.decode("utf-8")
    user.refresh_from_db()
    assert user.is_phone_verified is False

    # Expired OTP fails cleanly
    fresh = issue_phone_otp(user, is_resend=True)
    fresh_otp = fresh.otp
    fresh_otp.expires_at = timezone.now() - timedelta(minutes=1)
    fresh_otp.save(update_fields=["expires_at"])

    expired_resp = client.post(reverse("accounts:verify_phone"), {"code": fresh_otp.code})
    assert "expired" in expired_resp.content.decode("utf-8").lower()
    user.refresh_from_db()
    assert user.is_phone_verified is False


@pytest.mark.django_db
def test_otp_resend_limit_five_per_hour(client):
    user = User.objects.create_user(
        email="resend@example.com",
        password="StrongPassword123!",
        full_name="Neha Joshi",
        phone="9876543215",
    )
    issue_phone_otp(user, is_resend=False)
    client.force_login(user)

    # 5 resends within 1 hour succeed
    for _ in range(5):
        resp = client.post(reverse("accounts:resend_otp"), follow=True)
        assert resp.status_code == 200
        assert "has been resent" in resp.content.decode("utf-8")

    # 6th resend within the same hour is blocked
    blocked_resp = client.post(reverse("accounts:resend_otp"), follow=True)
    assert blocked_resp.status_code == 200
    assert "limit of 5 OTP resends per hour" in blocked_resp.content.decode("utf-8")

    # If older resends happened > 1 hour ago, resends are allowed again
    OTP.objects.filter(user=user, is_resend=True).update(
        created_at=timezone.now() - timedelta(hours=2)
    )
    after_wait = verify_phone_otp(user, "000000")
    assert after_wait.ok is False
    allowed_again = issue_phone_otp(user, is_resend=True)
    assert allowed_again.ok is True


@pytest.mark.django_db
def test_login_logout_account_menu_and_edit_profile(client):
    states = list(State.objects.order_by("name")[:2])
    first_state, second_state = states[0], states[1]
    second_city = second_state.cities.order_by("name").first()

    user = User.objects.create_user(
        email="login@example.com",
        password="OldPassword!123",
        full_name="Arjun Kapoor",
        phone="9876543216",
        state=first_state,
        is_phone_verified=True,
    )

    # Wrong password shows inline error
    bad_login = client.post(
        reverse("accounts:login"),
        {"username": "login@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 200
    assert "Please enter a correct" in bad_login.content.decode("utf-8")

    # Case-insensitive email login succeeds and renders header account menu
    ok_login = client.post(
        reverse("accounts:login"),
        {"username": "LOGIN@EXAMPLE.COM", "password": "OldPassword!123"},
        follow=True,
    )
    assert ok_login.status_code == 200
    html = ok_login.content.decode("utf-8")
    for label in ("My profile", "My listings", "Messages", "Favorites", "Logout"):
        assert label in html

    # Edit profile without changing phone preserves verification
    edit_resp = client.post(
        reverse("accounts:edit_profile"),
        {
            "full_name": "Arjun K.",
            "phone": "9876543216",
            "state": second_state.pk,
            "city": second_city.pk,
        },
        follow=True,
    )
    assert edit_resp.status_code == 200
    user.refresh_from_db()
    assert user.full_name == "Arjun K."
    assert user.city_id == second_city.pk
    assert user.is_phone_verified is True
    assert user.is_seller_verified is True

    # Changing phone resets verification and redirects to OTP verification
    phone_change_resp = client.post(
        reverse("accounts:edit_profile"),
        {
            "full_name": "Arjun K.",
            "phone": "9876543299",
            "state": second_state.pk,
            "city": second_city.pk,
        },
        follow=True,
    )
    assert phone_change_resp.redirect_chain[-1][0] == reverse("accounts:verify_phone")
    user.refresh_from_db()
    assert user.phone == "+919876543299"
    assert user.is_phone_verified is False
    assert user.is_seller_verified is False

    # Logout via POST
    logout_resp = client.post(reverse("accounts:logout"), follow=True)
    assert logout_resp.status_code == 200
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_password_change_and_password_reset(client):
    user = User.objects.create_user(
        email="reset@example.com",
        password="InitialPassword!1",
        full_name="Meera Iyer",
        phone="9876543217",
    )
    client.force_login(user)

    # Password change
    change_resp = client.post(
        reverse("accounts:password_change"),
        {
            "old_password": "InitialPassword!1",
            "new_password1": "ChangedPassword!2",
            "new_password2": "ChangedPassword!2",
        },
        follow=True,
    )
    assert change_resp.status_code == 200
    user.refresh_from_db()
    assert user.check_password("ChangedPassword!2")

    # Password reset by email
    client.logout()
    reset_req = client.post(
        reverse("accounts:password_reset"),
        {"email": "reset@example.com"},
        follow=True,
    )
    assert reset_req.status_code == 200
    assert len(mail.outbox) == 1

    match = re.search(
        r"(/accounts/password/reset/[^/\s]+/[^/\s]+/)",
        mail.outbox[0].body,
    )
    assert match is not None
    reset_confirm_url = match.group(1)

    # Follow Django's redirect to set-password token URL
    confirm_get = client.get(reset_confirm_url, follow=True)
    assert confirm_get.status_code == 200
    post_url = (
        confirm_get.redirect_chain[-1][0] if confirm_get.redirect_chain else reset_confirm_url
    )

    confirm_post = client.post(
        post_url,
        {
            "new_password1": "ResetFinal!3",
            "new_password2": "ResetFinal!3",
        },
        follow=True,
    )
    assert confirm_post.status_code == 200
    user.refresh_from_db()
    assert user.check_password("ResetFinal!3")
