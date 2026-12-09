from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import OTP, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "full_name",
        "phone",
        "state",
        "city",
        "is_email_verified",
        "is_phone_verified",
        "is_seller_verified",
        "is_staff",
    )
    list_filter = (
        "is_email_verified",
        "is_phone_verified",
        "is_seller_verified",
        "is_staff",
        "is_active",
        "state",
    )
    search_fields = ("email", "full_name", "phone")
    ordering = ("-created_at",)
    readonly_fields = ("created_at", "last_login", "is_seller_verified")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Personal info",
            {"fields": ("full_name", "phone", "state", "city", "profile_photo")},
        ),
        (
            "Verification",
            {"fields": ("is_email_verified", "is_phone_verified", "is_seller_verified")},
        ),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login", "created_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "phone", "password1", "password2"),
            },
        ),
    )


@admin.register(OTP)
class OTPAdmin(admin.ModelAdmin):
    list_display = ("user", "code", "attempts", "is_used", "is_resend", "expires_at", "created_at")
    list_filter = ("is_used", "is_resend")
    search_fields = ("user__email", "user__phone")
    readonly_fields = ("created_at",)
