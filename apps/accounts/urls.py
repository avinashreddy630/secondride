from django.urls import path

from apps.accounts.views import (
    CustomLoginView,
    CustomLogoutView,
    CustomPasswordChangeView,
    CustomPasswordResetCompleteView,
    CustomPasswordResetConfirmView,
    CustomPasswordResetDoneView,
    CustomPasswordResetView,
    EditProfileView,
    MyProfileView,
    ResendOTPView,
    ResendVerificationEmailView,
    SellerProfileView,
    SignupView,
    VerifyEmailView,
    VerifyPhoneView,
)

app_name = "accounts"

urlpatterns = [
    path("signup/", SignupView.as_view(), name="signup"),
    path("login/", CustomLoginView.as_view(), name="login"),
    path("logout/", CustomLogoutView.as_view(), name="logout"),
    path("verify-email/<uidb64>/<token>/", VerifyEmailView.as_view(), name="verify_email"),
    path(
        "verify-email/resend/",
        ResendVerificationEmailView.as_view(),
        name="resend_verification_email",
    ),
    path("verify-phone/", VerifyPhoneView.as_view(), name="verify_phone"),
    path("verify-phone/resend/", ResendOTPView.as_view(), name="resend_otp"),
    path("profile/", MyProfileView.as_view(), name="profile"),
    path("profile/edit/", EditProfileView.as_view(), name="edit_profile"),
    path("password/change/", CustomPasswordChangeView.as_view(), name="password_change"),
    path("password/reset/", CustomPasswordResetView.as_view(), name="password_reset"),
    path("password/reset/done/", CustomPasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "password/reset/<uidb64>/<token>/",
        CustomPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password/reset/complete/",
        CustomPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("sellers/<int:pk>/", SellerProfileView.as_view(), name="seller_profile"),
]
