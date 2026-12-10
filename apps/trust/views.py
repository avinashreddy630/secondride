"""Views for Trust & Safety: reports, private documents, seller reviews, safety tips, and admin dashboard."""

import mimetypes
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.models import User
from apps.chat.models import ConversationReport
from apps.listings.models import Listing
from apps.trust.forms import (
    ListingDocumentUploadForm,
    ReportForm,
    SellerReplyForm,
    SellerReviewForm,
)
from apps.trust.models import ListingDocument, Report, SellerReview
from apps.trust.services import (
    dismiss_reports,
    file_report,
    is_eligible_to_review,
    remove_listings_from_reports,
    save_listing_document,
    suspend_users_from_reports,
)


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restrict access to staff/admin users (403 otherwise)."""

    def test_func(self) -> bool:
        return bool(self.request.user.is_authenticated and self.request.user.is_staff)


class SafetyTipsView(TemplateView):
    """Public safety guide for Indian used bike & car buyers and sellers."""

    template_name = "trust/safety_tips.html"


class ReportListingView(LoginRequiredMixin, View):
    """Allow signed-in users to report a listing once."""

    template_name = "trust/report_form.html"

    def get_listing(self) -> Listing:
        return get_object_or_404(
            Listing.objects.select_related("brand", "model", "seller"),
            pk=self.kwargs["pk"],
        )

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        if listing.seller_id == request.user.id:
            messages.error(request, "You cannot report your own listing.")
            return redirect(listing.get_absolute_url())
        return render(
            request,
            self.template_name,
            {
                "form": ReportForm(),
                "target_type": "listing",
                "listing": listing,
            },
        )

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        listing = self.get_listing()
        form = ReportForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "target_type": "listing",
                    "listing": listing,
                },
            )

        result = file_report(
            reporter=request.user,
            listing=listing,
            reason=form.cleaned_data["reason"],
            note=form.cleaned_data.get("note", ""),
        )
        if not result.ok:
            form.add_error(None, result.message)
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "target_type": "listing",
                    "listing": listing,
                },
            )

        messages.success(request, result.message)
        listing.refresh_from_db(fields=["is_hidden_by_reports"])
        if listing.is_hidden_by_reports:
            return redirect("listings:browse")
        return redirect(listing.get_absolute_url())


class ReportUserView(LoginRequiredMixin, View):
    """Allow signed-in users to report another user once."""

    template_name = "trust/report_form.html"

    def get_target_user(self) -> User:
        return get_object_or_404(User, pk=self.kwargs["user_id"], is_active=True)

    def get(self, request: HttpRequest, user_id: int) -> HttpResponse:
        target = self.get_target_user()
        if target.id == request.user.id:
            messages.error(request, "You cannot report yourself.")
            return redirect("accounts:seller_profile", pk=target.pk)
        return render(
            request,
            self.template_name,
            {
                "form": ReportForm(),
                "target_type": "user",
                "target_user": target,
            },
        )

    def post(self, request: HttpRequest, user_id: int) -> HttpResponse:
        target = self.get_target_user()
        form = ReportForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "target_type": "user",
                    "target_user": target,
                },
            )

        result = file_report(
            reporter=request.user,
            reported_user=target,
            reason=form.cleaned_data["reason"],
            note=form.cleaned_data.get("note", ""),
        )
        if not result.ok:
            form.add_error(None, result.message)
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "target_type": "user",
                    "target_user": target,
                },
            )

        messages.success(request, result.message)
        return redirect("accounts:seller_profile", pk=target.pk)


class ManageListingDocumentsView(LoginRequiredMixin, View):
    """Private RC & Insurance upload view accessible only to the listing owner."""

    template_name = "trust/manage_documents.html"

    def get_listing(self) -> Listing:
        listing = get_object_or_404(
            Listing.objects.select_related("brand", "model").prefetch_related("documents"),
            pk=self.kwargs["listing_id"],
        )
        if listing.seller_id != self.request.user.id:
            raise PermissionDenied("Only the listing owner can upload documents.")
        if listing.status == Listing.Status.REMOVED:
            raise Http404("Listing not found.")
        return listing

    def get(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        listing = self.get_listing()
        return render(
            request,
            self.template_name,
            {
                "listing": listing,
                "form": ListingDocumentUploadForm(),
                "documents": list(listing.documents.all()),
            },
        )

    def post(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        listing = self.get_listing()
        form = ListingDocumentUploadForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "listing": listing,
                    "form": form,
                    "documents": list(listing.documents.all()),
                },
            )

        if form.cleaned_data.get("rc_document"):
            save_listing_document(
                listing,
                ListingDocument.DocType.RC,
                form.cleaned_data["rc_document"],
            )
        if form.cleaned_data.get("insurance_document"):
            save_listing_document(
                listing,
                ListingDocument.DocType.INSURANCE,
                form.cleaned_data["insurance_document"],
            )

        messages.success(
            request,
            "Private document(s) uploaded. An admin will review and verify them soon.",
        )
        return redirect("trust:manage_documents", listing_id=listing.pk)


class ServePrivateDocumentView(LoginRequiredMixin, View):
    """Stream private RC/Insurance documents exclusively to the listing owner or staff."""

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        doc = get_object_or_404(
            ListingDocument.objects.select_related("listing"),
            pk=pk,
        )
        if not (request.user.is_staff or doc.listing.seller_id == request.user.id):
            raise PermissionDenied("You do not have permission to view this document.")

        if not doc.file:
            raise Http404("Document file not found.")

        doc.file.open("rb")
        content_type, _ = mimetypes.guess_type(doc.file.name)
        response = FileResponse(
            doc.file,
            content_type=content_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class VerifyDocumentView(StaffRequiredMixin, View):
    """Staff action to verify a private RC or Insurance document."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        doc = get_object_or_404(ListingDocument, pk=pk)
        doc.is_verified = True
        doc.verified_by = request.user
        doc.verified_at = timezone.now()
        doc.save(update_fields=["is_verified", "verified_by", "verified_at"])
        messages.success(request, f"{doc.get_doc_type_display()} marked as verified.")
        return redirect("trust:admin_dashboard")


class CreateSellerReviewView(LoginRequiredMixin, View):
    """Allow an eligible buyer (who chatted on a sold listing) to review the seller once."""

    template_name = "trust/review_form.html"

    def get_listing(self) -> Listing:
        return get_object_or_404(
            Listing.objects.select_related("seller", "brand", "model"),
            pk=self.kwargs["listing_id"],
        )

    def get(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        listing = self.get_listing()
        if not is_eligible_to_review(request.user, listing):
            raise PermissionDenied(
                "Only buyers who chatted on this sold listing can leave one review."
            )
        return render(
            request,
            self.template_name,
            {"listing": listing, "form": SellerReviewForm()},
        )

    def post(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        listing = self.get_listing()
        if not is_eligible_to_review(request.user, listing):
            raise PermissionDenied(
                "Only buyers who chatted on this sold listing can leave one review."
            )

        form = SellerReviewForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {"listing": listing, "form": form},
            )

        SellerReview.objects.create(
            listing=listing,
            buyer=request.user,
            seller=listing.seller,
            rating=form.cleaned_data["rating"],
            comment=form.cleaned_data["comment"],
        )
        messages.success(request, "Thank you! Your review has been posted.")
        return redirect("accounts:seller_profile", pk=listing.seller_id)


class ReplyToReviewView(LoginRequiredMixin, View):
    """Allow the reviewed seller to reply once to a buyer review."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        review = get_object_or_404(SellerReview, pk=pk)
        if review.seller_id != request.user.id:
            raise PermissionDenied("Only the reviewed seller can reply.")
        if review.replied_at is not None or review.seller_reply:
            raise PermissionDenied("You have already replied to this review.")

        form = SellerReplyForm(request.POST)
        if form.is_valid():
            review.seller_reply = form.cleaned_data["seller_reply"]
            review.replied_at = timezone.now()
            review.save(update_fields=["seller_reply", "replied_at"])
            messages.success(request, "Your reply has been posted.")
        else:
            messages.error(request, "Please enter a valid reply.")

        return redirect(reverse("accounts:seller_profile", kwargs={"pk": review.seller_id}))


class AdminTrustDashboardView(StaffRequiredMixin, TemplateView):
    """Staff dashboard showing pending reports, pending documents, and 7-day activity."""

    template_name = "trust/admin_dashboard.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        seven_days_ago = timezone.now() - timedelta(days=7)

        pending_reports = list(
            Report.objects.filter(status=Report.Status.PENDING)
            .select_related(
                "reporter", "listing", "listing__brand", "listing__model", "reported_user"
            )
            .order_by("-created_at")
        )
        open_chat_reports = list(
            ConversationReport.objects.filter(status=ConversationReport.Status.OPEN)
            .select_related("conversation", "conversation__listing", "reporter")
            .order_by("-created_at")
        )
        pending_documents = list(
            ListingDocument.objects.filter(is_verified=False)
            .select_related("listing", "listing__seller", "listing__brand", "listing__model")
            .order_by("-uploaded_at")
        )
        recent_users = list(
            User.objects.filter(created_at__gte=seven_days_ago)
            .select_related("state", "city")
            .order_by("-created_at")
        )
        recent_listings = list(
            Listing.objects.filter(created_at__gte=seven_days_ago)
            .select_related("seller", "brand", "model", "state", "city")
            .order_by("-created_at")
        )

        context.update(
            {
                "pending_reports": pending_reports,
                "open_chat_reports": open_chat_reports,
                "pending_documents": pending_documents,
                "recent_users": recent_users,
                "recent_listings": recent_listings,
                "counts": {
                    "pending_reports": len(pending_reports),
                    "open_chat_reports": len(open_chat_reports),
                    "pending_documents": len(pending_documents),
                    "recent_users": len(recent_users),
                    "recent_listings": len(recent_listings),
                },
            }
        )
        return context


class DashboardModerateReportView(StaffRequiredMixin, View):
    """Inline staff moderation actions on the Trust Dashboard."""

    def post(self, request: HttpRequest, pk: int, action: str) -> HttpResponse:
        qs = Report.objects.filter(pk=pk)
        if not qs.exists():
            raise Http404("Report not found.")

        if action == "dismiss":
            dismiss_reports(qs, request.user)
            messages.info(request, f"Report #{pk} dismissed.")
        elif action == "remove_listing":
            remove_listings_from_reports(qs, request.user)
            messages.warning(request, f"Reported listing removed (Report #{pk}).")
        elif action == "suspend_user":
            suspend_users_from_reports(qs, request.user)
            messages.warning(request, f"Reported user suspended (Report #{pk}).")
        else:
            raise Http404("Unknown action.")

        return redirect("trust:admin_dashboard")
