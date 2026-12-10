from django import forms

from apps.accounts.forms import StyledFormMixin
from apps.chat.models import ConversationReport


class ConversationReportForm(StyledFormMixin, forms.ModelForm):
    """Form for reporting a conversation for safety/moderation review."""

    class Meta:
        model = ConversationReport
        fields = ("reason", "details")
        widgets = {
            "details": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Optional details to help our safety team review this report.",
                }
            ),
        }
