"""Forms for reporting, private document upload, and seller reviews."""

from django import forms
from django.core.exceptions import ValidationError

from apps.accounts.forms import StyledFormMixin
from apps.trust.models import ListingDocument, Report, SellerReview
from apps.trust.services import validate_document_file
from apps.trust.spam import HoneypotMixin, contains_profanity


class ReportForm(HoneypotMixin, StyledFormMixin, forms.Form):
    """Report a listing or user with a reason and optional note."""

    reason = forms.ChoiceField(
        label="Reason",
        choices=Report.Reason.choices,
    )
    note = forms.CharField(
        required=False,
        label="Additional note (optional)",
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Optional details to help our safety team review.",
            }
        ),
    )


class ListingDocumentUploadForm(StyledFormMixin, forms.Form):
    """Upload optional private RC and/or Insurance copies for a listing."""

    rc_document = forms.FileField(
        required=False,
        label="RC copy (PDF or image, max 5 MB)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,image/jpeg,image/png,image/webp"}),
    )
    insurance_document = forms.FileField(
        required=False,
        label="Insurance copy (PDF or image, max 5 MB)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,image/jpeg,image/png,image/webp"}),
    )

    def clean_rc_document(self):
        doc = self.cleaned_data.get("rc_document")
        if doc:
            validate_document_file(doc)
        return doc

    def clean_insurance_document(self):
        doc = self.cleaned_data.get("insurance_document")
        if doc:
            validate_document_file(doc)
        return doc

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("rc_document") and not cleaned.get("insurance_document"):
            raise ValidationError("Select an RC copy or Insurance copy to upload.")
        return cleaned


class SellerReviewForm(HoneypotMixin, StyledFormMixin, forms.ModelForm):
    """Buyer rating (1-5 stars) and short review for a seller after a sold listing chat."""

    rating = forms.ChoiceField(
        label="Rating",
        choices=[(i, f"{i} ★") for i in range(5, 0, -1)],
    )

    class Meta:
        model = SellerReview
        fields = ("rating", "comment")
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "How was the vehicle condition, paperwork, and handover?",
                }
            ),
        }

    def clean_rating(self) -> int:
        return int(self.cleaned_data["rating"])

    def clean_comment(self) -> str:
        comment = (self.cleaned_data.get("comment") or "").strip()
        if contains_profanity(comment):
            raise ValidationError("Please keep your review respectful without profanity.")
        return comment


class SellerReplyForm(StyledFormMixin, forms.Form):
    """One-time seller reply on a buyer review."""

    seller_reply = forms.CharField(
        label="Your reply",
        max_length=600,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Write a brief, polite reply (you can reply once).",
            }
        ),
    )

    def clean_seller_reply(self) -> str:
        reply = (self.cleaned_data.get("seller_reply") or "").strip()
        if not reply:
            raise ValidationError("Please enter a reply.")
        if contains_profanity(reply):
            raise ValidationError("Please keep your reply respectful without profanity.")
        return reply


# Keep ListingDocument referenced cleanly for type checking
_DOC_MODEL = ListingDocument
