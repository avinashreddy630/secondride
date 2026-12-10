"""Views for SecondRide accounts: auth, email/phone verification, and seller profiles."""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views import View
from django.views.generic import DetailView, FormView, TemplateView, UpdateView

from apps.accounts.forms import (
    EmailAuthenticationForm,
    OTPVerificationForm,
    ProfileEditForm,
    SignupForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from apps.accounts.models import OTP, User
from apps.accounts.services import (
    get_resends_used_last_hour,
    issue_phone_otp,
    send_verification_email,
    verify_phone_otp,
)


class SignupView(FormView):
    """Create a new account, send email verification link + phone OTP, and sign in."""

    template_name = "accounts/signup.html"
    form_class = SignupForm
    success_url = reverse_lazy("accounts:verify_phone")

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if request.user.is_authenticated:
            return redirect("accounts:profile")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form: SignupForm) -> HttpResponse:
        user = form.save()
        login(self.request, user)

        send_verification_email(self.request, user)
        otp_result = issue_phone_otp(user, is_resend=False)

        messages.success(
            self.request,
            "Account created! Check your email for the verification link and enter the SMS OTP below.",
        )
        if not otp_result.ok:
            messages.warning(self.request, otp_result.message)
        return super().form_valid(form)


class CustomLoginView(LoginView):
    """Sign in with email and password."""

    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form: EmailAuthenticationForm) -> HttpResponse:
        response = super().form_valid(form)
        messages.success(self.request, f"Welcome back, {self.request.user.full_name}!")
        return response


class CustomLogoutView(LogoutView):
    """Log out via POST and return to the home page."""

    next_page = reverse_lazy("core:home")

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if request.method == "POST" and request.user.is_authenticated:
            messages.info(request, "You have been logged out.")
        return super().dispatch(request, *args, **kwargs)


class VerifyEmailView(View):
    """Validate an email verification token and mark the account's email verified."""

    def get(self, request: HttpRequest, uidb64: str, token: str) -> HttpResponse:
        user = None
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.filter(pk=uid).first()
        except (TypeError, ValueError, OverflowError):
            user = None

        if user is not None and default_token_generator.check_token(user, token):
            if not user.is_email_verified:
                user.is_email_verified = True
                user.save(update_fields=["is_email_verified"])
                messages.success(request, "Your email address is now verified.")
            else:
                messages.info(request, "Your email address is already verified.")
            if request.user.is_authenticated:
                return redirect("accounts:profile")
            return redirect("accounts:login")

        return render(request, "accounts/verify_email_invalid.html", status=400)


class ResendVerificationEmailView(LoginRequiredMixin, View):
    """Send a fresh email verification link to the signed-in user."""

    def post(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_email_verified:
            messages.info(request, "Your email address is already verified.")
            return redirect("accounts:profile")

        send_verification_email(request, request.user)
        messages.success(
            request,
            f"Verification link sent to {request.user.email}.",
        )
        return redirect("accounts:profile")


class VerifyPhoneView(LoginRequiredMixin, View):
    """Verify the signed-in user's Indian mobile number with a 6-digit OTP."""

    template_name = "accounts/verify_phone.html"

    def _build_context(self, request: HttpRequest, form: OTPVerificationForm) -> dict:
        active_otp = (
            OTP.objects.filter(user=request.user, is_used=False).order_by("-created_at").first()
        )
        resends_used = get_resends_used_last_hour(request.user)
        return {
            "form": form,
            "active_otp": active_otp,
            "resends_used": resends_used,
            "resends_remaining": max(0, OTP.MAX_RESENDS_PER_HOUR - resends_used),
            "max_resends_per_hour": OTP.MAX_RESENDS_PER_HOUR,
        }

    def get(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_phone_verified:
            messages.info(request, "Your mobile number is already verified.")
            return redirect("accounts:profile")

        if not OTP.objects.filter(user=request.user).exists():
            otp_result = issue_phone_otp(request.user, is_resend=False)
            if otp_result.ok:
                messages.info(request, otp_result.message)

        form = OTPVerificationForm()
        return render(request, self.template_name, self._build_context(request, form))

    def post(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_phone_verified:
            messages.info(request, "Your mobile number is already verified.")
            return redirect("accounts:profile")

        form = OTPVerificationForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self._build_context(request, form))

        result = verify_phone_otp(request.user, form.cleaned_data["code"])
        if result.ok:
            messages.success(request, result.message)
            return redirect("accounts:profile")

        form.add_error("code", result.message)
        return render(request, self.template_name, self._build_context(request, form))


class ResendOTPView(LoginRequiredMixin, View):
    """Issue a new phone OTP while enforcing the 5 resends per hour rate limit."""

    def post(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_phone_verified:
            messages.info(request, "Your mobile number is already verified.")
            return redirect("accounts:profile")

        result = issue_phone_otp(request.user, is_resend=True)
        if result.ok:
            messages.success(request, result.message)
        else:
            messages.error(request, result.message)
        return redirect("accounts:verify_phone")


class MyProfileView(LoginRequiredMixin, TemplateView):
    """Signed-in user's account dashboard and verification status."""

    template_name = "accounts/profile.html"


class EditProfileView(LoginRequiredMixin, UpdateView):
    """Edit account details, location, and optional profile photo."""

    model = User
    form_class = ProfileEditForm
    template_name = "accounts/edit_profile.html"
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None) -> User:
        return self.request.user

    def form_valid(self, form: ProfileEditForm) -> HttpResponse:
        phone_changed = form.phone_changed
        response = super().form_valid(form)
        if phone_changed:
            otp_result = issue_phone_otp(self.object, is_resend=False)
            messages.warning(
                self.request,
                "Profile saved. Because your mobile number changed, please verify your new number.",
            )
            if otp_result.ok:
                messages.info(self.request, otp_result.message)
            return redirect("accounts:verify_phone")

        messages.success(self.request, "Profile updated.")
        return response


class SellerProfileView(DetailView):
    """Public seller profile page showing identity, location, verified stamp, and active listings."""

    model = User
    template_name = "accounts/seller_profile.html"
    context_object_name = "seller"

    def get_object(self, queryset=None) -> User:
        return get_object_or_404(
            User.objects.select_related("state", "city"),
            pk=self.kwargs["pk"],
            is_active=True,
        )

    def get_context_data(self, **kwargs) -> dict:
        from django.db.models import Avg, Count

        from apps.listings.filters import get_base_listings_queryset
        from apps.trust.forms import SellerReplyForm
        from apps.trust.models import SellerReview

        context = super().get_context_data(**kwargs)
        context["active_listings"] = list(get_base_listings_queryset().filter(seller=self.object))
        reviews_qs = SellerReview.objects.filter(seller=self.object).select_related(
            "buyer",
            "listing",
            "listing__brand",
            "listing__model",
        )
        stats = reviews_qs.aggregate(avg_rating=Avg("rating"), total_reviews=Count("id"))
        context["reviews"] = list(reviews_qs)
        context["avg_rating"] = stats["avg_rating"]
        context["review_count"] = stats["total_reviews"] or 0
        context["reply_form"] = SellerReplyForm()
        return context


class CustomPasswordChangeView(PasswordChangeView):
    """Change password while signed in."""

    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form: StyledPasswordChangeForm) -> HttpResponse:
        messages.success(self.request, "Your password has been updated.")
        return super().form_valid(form)


class CustomPasswordResetView(PasswordResetView):
    """Request a password reset email."""

    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/emails/password_reset_email.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")


class CustomPasswordResetDoneView(PasswordResetDoneView):
    """Confirmation page after requesting a password reset email."""

    template_name = "accounts/password_reset_done.html"


class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    """Choose a new password from a password reset link."""

    template_name = "accounts/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")


class CustomPasswordResetCompleteView(PasswordResetCompleteView):
    """Confirmation page after password reset succeeds."""

    template_name = "accounts/password_reset_complete.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context["login_url"] = reverse("accounts:login")
        return context
