from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from apps.trust.models import ListingDocument, Report, SellerReview
from apps.trust.services import (
    dismiss_reports,
    remove_listings_from_reports,
    suspend_users_from_reports,
)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "reason",
        "listing",
        "reported_user",
        "reporter",
        "status",
        "created_at",
    )
    list_filter = ("status", "reason", "created_at")
    search_fields = (
        "note",
        "reporter__email",
        "reported_user__email",
        "listing__brand__name",
        "listing__model__name",
    )
    readonly_fields = ("created_at", "reviewed_by", "reviewed_at")
    actions = ["action_dismiss", "action_remove_listing", "action_suspend_user"]

    @admin.action(description="Dismiss selected reports")
    def action_dismiss(self, request, queryset):
        count = dismiss_reports(queryset, request.user)
        self.message_user(request, f"Dismissed {count} report(s).")

    @admin.action(description="Remove reported listing(s)")
    def action_remove_listing(self, request, queryset):
        count = remove_listings_from_reports(queryset, request.user)
        self.message_user(request, f"Removed listing(s) for {count} report(s).")

    @admin.action(description="Suspend reported user(s)")
    def action_suspend_user(self, request, queryset):
        count = suspend_users_from_reports(queryset, request.user)
        self.message_user(request, f"Suspended user(s) for {count} report(s).")


@admin.register(ListingDocument)
class ListingDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "listing",
        "doc_type",
        "is_verified",
        "uploaded_at",
        "verified_by",
        "private_file_link",
    )
    list_filter = ("is_verified", "doc_type", "uploaded_at")
    search_fields = ("listing__brand__name", "listing__model__name", "listing__seller__email")
    readonly_fields = ("uploaded_at", "verified_by", "verified_at", "private_file_link")
    actions = ["action_mark_verified", "action_mark_unverified"]

    @admin.display(description="Document file")
    def private_file_link(self, obj: ListingDocument):
        if not obj.pk or not obj.file:
            return "-"
        url = reverse("trust:serve_document", kwargs={"pk": obj.pk})
        return format_html('<a href="{}" target="_blank" rel="noopener">Open private file</a>', url)

    @admin.action(description="Mark selected documents as verified")
    def action_mark_verified(self, request, queryset):
        now = timezone.now()
        updated = queryset.update(is_verified=True, verified_by=request.user, verified_at=now)
        self.message_user(request, f"Marked {updated} document(s) as verified.")

    @admin.action(description="Mark selected documents as unverified")
    def action_mark_unverified(self, request, queryset):
        updated = queryset.update(is_verified=False, verified_by=None, verified_at=None)
        self.message_user(request, f"Marked {updated} document(s) as unverified.")


@admin.register(SellerReview)
class SellerReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "buyer", "seller", "rating", "created_at", "replied_at")
    list_filter = ("rating", "created_at")
    search_fields = ("comment", "seller_reply", "buyer__email", "seller__email")
    readonly_fields = ("created_at", "replied_at")
