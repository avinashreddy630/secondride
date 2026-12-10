"""Trust & safety services: reporting, auto-hide, moderation actions, document checks, and reviews."""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from apps.chat.models import Conversation
from apps.listings.models import Listing
from apps.trust.models import ListingDocument, Report, SellerReview

ALLOWED_DOC_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


@dataclass(frozen=True)
class ReportResult:
    ok: bool
    message: str
    report: Report | None = None


def file_report(
    *,
    reporter,
    reason: str,
    note: str = "",
    listing: Listing | None = None,
    reported_user=None,
) -> ReportResult:
    """Create a Report (one per user per target) and auto-hide listings at 3 unique reports."""
    if listing is None and reported_user is None:
        return ReportResult(ok=False, message="No report target specified.")

    if listing is not None and listing.seller_id == reporter.id:
        return ReportResult(ok=False, message="You cannot report your own listing.")
    if reported_user is not None and reported_user.id == reporter.id:
        return ReportResult(ok=False, message="You cannot report yourself.")

    if listing is not None and Report.objects.filter(reporter=reporter, listing=listing).exists():
        return ReportResult(ok=False, message="You have already reported this listing.")
    if (
        reported_user is not None
        and Report.objects.filter(reporter=reporter, reported_user=reported_user).exists()
    ):
        return ReportResult(ok=False, message="You have already reported this user.")

    report = Report(
        reporter=reporter,
        listing=listing,
        reported_user=reported_user,
        reason=reason,
        note=(note or "").strip(),
    )
    try:
        report.full_clean()
        with transaction.atomic():
            report.save()
            if listing is not None:
                unique_pending = (
                    Report.objects.filter(listing=listing, status=Report.Status.PENDING)
                    .values("reporter_id")
                    .distinct()
                    .count()
                )
                if (
                    unique_pending >= Report.AUTO_HIDE_THRESHOLD
                    and not listing.is_hidden_by_reports
                ):
                    listing.is_hidden_by_reports = True
                    listing.save(update_fields=["is_hidden_by_reports"])
    except IntegrityError:
        return ReportResult(ok=False, message="You have already reported this.")
    except ValidationError as exc:
        return ReportResult(ok=False, message="; ".join(exc.messages))

    return ReportResult(
        ok=True,
        message="Thank you. Your report has been submitted for safety review.",
        report=report,
    )


def dismiss_reports(queryset, reviewer) -> int:
    """Dismiss pending reports and un-hide listings that drop below the auto-hide threshold."""
    now = timezone.now()
    listing_ids = set(queryset.filter(listing__isnull=False).values_list("listing_id", flat=True))
    updated = queryset.update(
        status=Report.Status.DISMISSED,
        reviewed_by=reviewer,
        reviewed_at=now,
    )
    for listing_id in listing_ids:
        pending_count = (
            Report.objects.filter(listing_id=listing_id, status=Report.Status.PENDING)
            .values("reporter_id")
            .distinct()
            .count()
        )
        if pending_count < Report.AUTO_HIDE_THRESHOLD:
            Listing.objects.filter(pk=listing_id, is_hidden_by_reports=True).update(
                is_hidden_by_reports=False
            )
    return updated


def remove_listings_from_reports(queryset, reviewer) -> int:
    """Remove reported listings and mark their reports actioned."""
    now = timezone.now()
    listing_ids = list(
        queryset.filter(listing__isnull=False).values_list("listing_id", flat=True).distinct()
    )
    if listing_ids:
        Listing.objects.filter(pk__in=listing_ids).update(
            status=Listing.Status.REMOVED,
            is_hidden_by_reports=True,
        )
    return queryset.update(
        status=Report.Status.ACTIONED,
        reviewed_by=reviewer,
        reviewed_at=now,
    )


def suspend_users_from_reports(queryset, reviewer) -> int:
    """Deactivate reported users (or sellers of reported listings) and hide their listings."""
    from apps.accounts.models import User

    now = timezone.now()
    reports = list(queryset.select_related("listing", "reported_user"))
    user_ids = set()
    for rep in reports:
        if rep.reported_user_id:
            user_ids.add(rep.reported_user_id)
        elif rep.listing_id:
            user_ids.add(rep.listing.seller_id)

    if user_ids:
        User.objects.filter(pk__in=user_ids, is_superuser=False).update(is_active=False)
        Listing.objects.filter(seller_id__in=user_ids).exclude(
            status=Listing.Status.REMOVED
        ).update(is_hidden_by_reports=True)

    return queryset.update(
        status=Report.Status.ACTIONED,
        reviewed_by=reviewer,
        reviewed_at=now,
    )


def validate_document_file(uploaded_file) -> None:
    """Validate private seller document upload (JPEG/PNG/WEBP image or PDF, <= 5 MB)."""
    if uploaded_file.size > ListingDocument.MAX_FILE_SIZE_BYTES:
        size_mb = uploaded_file.size / (1024 * 1024)
        raise ValidationError(
            f"'{uploaded_file.name}' is {size_mb:.1f} MB. Maximum allowed document size is 5 MB."
        )

    uploaded_file.seek(0)
    header = uploaded_file.read(5)
    uploaded_file.seek(0)
    filename_lower = (uploaded_file.name or "").lower()

    if header == b"%PDF-" and filename_lower.endswith(".pdf"):
        return

    try:
        with Image.open(uploaded_file) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError(
            "Upload a valid PDF, JPEG, PNG, or WebP document (max 5 MB)."
        ) from exc
    finally:
        uploaded_file.seek(0)

    if fmt not in ALLOWED_DOC_IMAGE_FORMATS:
        raise ValidationError("Upload a valid PDF, JPEG, PNG, or WebP document (max 5 MB).")


def save_listing_document(listing: Listing, doc_type: str, uploaded_file) -> ListingDocument:
    """Create or replace a private RC or Insurance document, resetting verification."""
    validate_document_file(uploaded_file)
    doc, _ = ListingDocument.objects.update_or_create(
        listing=listing,
        doc_type=doc_type,
        defaults={
            "file": uploaded_file,
            "is_verified": False,
            "verified_by": None,
            "verified_at": None,
        },
    )
    return doc


def is_eligible_to_review(user, listing: Listing) -> bool:
    """Buyer can review once on a SOLD listing after conversing with the seller."""
    if not user or not user.is_authenticated:
        return False
    if listing.status != Listing.Status.SOLD:
        return False
    if user.id == listing.seller_id:
        return False
    has_conversation = Conversation.objects.filter(
        listing=listing,
        buyer=user,
        seller_id=listing.seller_id,
    ).exists()
    if not has_conversation:
        return False
    already_reviewed = SellerReview.objects.filter(
        listing=listing,
        buyer=user,
        seller_id=listing.seller_id,
    ).exists()
    return not already_reviewed
