"""Chat, user blocking, and conversation report models for SecondRide."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Conversation(models.Model):
    """Private chat thread between a buyer and a seller about a specific listing."""

    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.CASCADE,
        related_name="conversations",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buying_conversations",
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="selling_conversations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)

    # Batching timestamps for offline email notifications (max 1 email / 15 min per conversation)
    last_notified_buyer_at = models.DateTimeField(null=True, blank=True)
    last_notified_seller_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "buyer"],
                name="unique_conversation_per_listing_buyer",
            ),
        ]
        indexes = [
            models.Index(fields=["buyer", "-last_message_at"], name="idx_conv_buyer_last"),
            models.Index(fields=["seller", "-last_message_at"], name="idx_conv_seller_last"),
        ]

    def __str__(self) -> str:
        return f"Chat #{self.pk}: {self.listing} ({self.buyer} -> {self.seller})"

    def get_absolute_url(self) -> str:
        return reverse("chat:thread", kwargs={"pk": self.pk})

    def clean(self) -> None:
        super().clean()
        if self.buyer_id and self.seller_id and self.buyer_id == self.seller_id:
            raise ValidationError("A seller cannot start a chat on their own listing.")

    def is_participant(self, user) -> bool:
        return bool(user and user.is_authenticated and user.id in (self.buyer_id, self.seller_id))

    def other_participant(self, user):
        if user.id == self.buyer_id:
            return self.seller
        return self.buyer


class Message(models.Model):
    """Single text message inside a Conversation."""

    MAX_LENGTH = 2000
    RATE_LIMIT_PER_MINUTE = 30

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_messages",
    )
    text = models.TextField(max_length=MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["conversation", "created_at"], name="idx_msg_conv_created"),
            models.Index(fields=["conversation", "read_at"], name="idx_msg_conv_read"),
        ]

    def __str__(self) -> str:
        return f"Message #{self.pk} by {self.sender_id} in chat #{self.conversation_id}"


class UserBlock(models.Model):
    """Blocks one user from messaging another user across SecondRide."""

    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_given",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_received",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_user_block"),
        ]

    def __str__(self) -> str:
        return f"{self.blocker_id} blocked {self.blocked_id}"

    def clean(self) -> None:
        super().clean()
        if self.blocker_id and self.blocked_id and self.blocker_id == self.blocked_id:
            raise ValidationError("You cannot block yourself.")


class ConversationReport(models.Model):
    """User-submitted report on a chat conversation (reviewed in Phase 4 moderation)."""

    class Reason(models.TextChoices):
        ADVANCE_PAYMENT = "advance_payment", "Asked for advance / token payment"
        ABUSIVE = "abusive", "Abusive or threatening language"
        SPAM = "spam", "Spam or unrelated promotion"
        FAKE_LISTING = "fake_listing", "Suspected fake vehicle or scam"
        OTHER = "other", "Other safety concern"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        REVIEWED = "reviewed", "Reviewed"
        RESOLVED = "resolved", "Resolved"

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="reports",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversation_reports",
    )
    reason = models.CharField(max_length=32, choices=Reason.choices)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Report #{self.pk} on chat #{self.conversation_id} ({self.reason})"
