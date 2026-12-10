"""Trust & safety models: reports, private listing documents, and seller reviews."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.trust.storage import private_document_storage


class Report(models.Model):
    """User-submitted report against either a Listing or a User."""

    AUTO_HIDE_THRESHOLD = 3

    class Reason(models.TextChoices):
        FAKE_SCAM = "fake_or_scam", "Fake or scam"
        WRONG_DETAILS = "wrong_details", "Wrong details"
        ALREADY_SOLD = "already_sold", "Already sold"
        ABUSIVE = "abusive", "Abusive"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DISMISSED = "dismissed", "Dismissed"
        ACTIONED = "actioned", "Actioned"

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports_filed",
    )
    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reports",
    )
    reported_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reports_against",
    )
    reason = models.CharField(max_length=32, choices=Reason.choices)
    note = models.TextField(max_length=1000, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports_reviewed",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "listing"],
                condition=Q(listing__isnull=False),
                name="unique_report_per_user_listing",
            ),
            models.UniqueConstraint(
                fields=["reporter", "reported_user"],
                condition=Q(reported_user__isnull=False),
                name="unique_report_per_user_target",
            ),
            models.CheckConstraint(
                condition=Q(listing__isnull=False) | Q(reported_user__isnull=False),
                name="report_has_target",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "-created_at"], name="idx_report_status_created"),
        ]

    def __str__(self) -> str:
        target = self.listing or self.reported_user
        return f"Report #{self.pk} ({self.get_reason_display()}) on {target}"

    def clean(self) -> None:
        super().clean()
        if not self.listing_id and not self.reported_user_id:
            raise ValidationError("A report must target either a listing or a user.")
        if self.listing_id and self.reported_user_id:
            raise ValidationError("A report cannot target both a listing and a user at once.")
        if self.listing_id and self.reporter_id == self.listing.seller_id:
            raise ValidationError("You cannot report your own listing.")
        if self.reported_user_id and self.reporter_id == self.reported_user_id:
            raise ValidationError("You cannot report yourself.")


class ListingDocument(models.Model):
    """Private RC or insurance copy uploaded by a seller for admin verification."""

    MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

    class DocType(models.TextChoices):
        RC = "rc", "RC Copy"
        INSURANCE = "insurance", "Insurance Copy"

    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.CASCADE,
        related_name="documents",
    )
    doc_type = models.CharField(max_length=16, choices=DocType.choices)
    file = models.FileField(
        upload_to="listing_docs/%Y/%m/",
        storage=private_document_storage,
    )
    is_verified = models.BooleanField(default=False, db_index=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_documents",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["doc_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "doc_type"],
                name="unique_doc_type_per_listing",
            ),
        ]

    def __str__(self) -> str:
        state = "Verified" if self.is_verified else "Pending"
        return f"{self.get_doc_type_display()} for listing #{self.listing_id} ({state})"


class SellerReview(models.Model):
    """Buyer rating (1-5 stars) and review for a seller on a sold listing."""

    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_written",
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_received",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(max_length=1000)
    seller_reply = models.TextField(max_length=600, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["buyer", "seller", "listing"],
                name="unique_review_per_buyer_seller_listing",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.rating}★ review by {self.buyer_id} for {self.seller_id}"
