"""Chat business logic: message persistence, rate limiting, blocking, WebSocket push, and offline emails."""

import logging
import re
from dataclasses import dataclass
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.chat.models import Conversation, Message, UserBlock

logger = logging.getLogger(__name__)

PHONE_DETECTION_REGEX = re.compile(r"(?<!\d)(?:\+?91[\s.\-]?|0)?[6-9](?:[\s.\-]?\d){9}(?!\d)")
PHONE_WARNING_TEXT = "Share contact details only after you have met and seen the vehicle."
SAFETY_TIP_TEXT = "Never pay in advance. Inspect first, then pay."
EMAIL_BATCH_MINUTES = 15
ONLINE_TTL_SECONDS = 120


@dataclass(frozen=True)
class SendMessageResult:
    ok: bool
    message: Message | None = None
    error: str = ""
    status_code: int = 200
    phone_warning: bool = False
    payload: dict | None = None
    receiver_id: int | None = None
    receiver_unread_count: int = 0


def contains_phone_number(text: str) -> bool:
    """Detect Indian mobile numbers pasted or typed inside chat messages."""
    return bool(PHONE_DETECTION_REGEX.search(text or ""))


def _presence_cache_key(user_id: int) -> str:
    return f"chat:ws_online:{user_id}"


def mark_user_online(user_id: int) -> None:
    key = _presence_cache_key(user_id)
    count = cache.get(key, 0)
    cache.set(key, int(count) + 1, timeout=ONLINE_TTL_SECONDS)


def mark_user_offline(user_id: int) -> None:
    key = _presence_cache_key(user_id)
    count = int(cache.get(key, 0))
    if count <= 1:
        cache.delete(key)
    else:
        cache.set(key, count - 1, timeout=ONLINE_TTL_SECONDS)


def is_user_online(user_id: int) -> bool:
    return int(cache.get(_presence_cache_key(user_id), 0)) > 0


def is_blocked_between(user_a_id: int, user_b_id: int) -> bool:
    return UserBlock.objects.filter(
        Q(blocker_id=user_a_id, blocked_id=user_b_id)
        | Q(blocker_id=user_b_id, blocked_id=user_a_id)
    ).exists()


def get_total_unread_count(user) -> int:
    if not user or not user.is_authenticated:
        return 0
    return (
        Message.objects.filter(
            Q(conversation__buyer_id=user.id) | Q(conversation__seller_id=user.id),
            read_at__isnull=True,
        )
        .exclude(sender_id=user.id)
        .count()
    )


def serialize_message(msg: Message) -> dict:
    local_ts = timezone.localtime(msg.created_at)
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "sender_id": msg.sender_id,
        "sender_name": msg.sender.full_name,
        "text": msg.text,
        "created_at": msg.created_at.isoformat(),
        "created_at_display": local_ts.strftime("%d %b, %I:%M %p"),
        "read_at": msg.read_at.isoformat() if msg.read_at else None,
    }


def mark_conversation_messages_read(conversation: Conversation, viewer) -> int:
    """Mark unread incoming messages in this conversation as read and push badge update."""
    now = timezone.now()
    updated = (
        Message.objects.filter(
            conversation=conversation,
            read_at__isnull=True,
        )
        .exclude(sender_id=viewer.id)
        .update(read_at=now)
    )
    if updated:
        push_unread_count_to_user(viewer)
    return updated


def push_unread_count_to_user(user) -> None:
    """Push updated unread badge count to the user's notification WebSocket group."""
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    try:
        async_to_sync(channel_layer.group_send)(
            f"user_notify_{user.id}",
            {
                "type": "unread_update",
                "unread_count": get_total_unread_count(user),
            },
        )
    except Exception as exc:  # pragma: no cover - defensive fallback if Redis is offline
        logger.warning("Could not push unread count to channel layer: %s", exc)


def _push_message_events(conversation: Conversation, receiver, msg: Message) -> None:
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    payload = serialize_message(msg)
    try:
        async_to_sync(channel_layer.group_send)(
            f"chat_{conversation.pk}",
            {
                "type": "chat_message",
                "message": payload,
            },
        )
        async_to_sync(channel_layer.group_send)(
            f"user_notify_{receiver.id}",
            {
                "type": "unread_update",
                "unread_count": get_total_unread_count(receiver),
                "conversation_id": conversation.pk,
            },
        )
    except Exception as exc:  # pragma: no cover - defensive fallback if Redis is offline
        logger.warning("Could not push chat message to channel layer: %s", exc)


def _maybe_send_offline_email(
    conversation: Conversation,
    sender,
    receiver,
    msg: Message,
    thread_url: str,
) -> None:
    if is_user_online(receiver.id):
        return

    now = timezone.now()
    cutoff = now - timedelta(minutes=EMAIL_BATCH_MINUTES)

    if receiver.id == conversation.buyer_id:
        notified_field = "last_notified_buyer_at"
        filter_q = Q(last_notified_buyer_at__isnull=True) | Q(last_notified_buyer_at__lte=cutoff)
    else:
        notified_field = "last_notified_seller_at"
        filter_q = Q(last_notified_seller_at__isnull=True) | Q(last_notified_seller_at__lte=cutoff)

    claimed = (
        Conversation.objects.filter(pk=conversation.pk)
        .filter(filter_q)
        .update(**{notified_field: now})
    )
    if not claimed:
        return

    subject = f"New message from {sender.full_name} about {conversation.listing.title} — SecondRide"
    body = render_to_string(
        "chat/emails/new_message_notification.txt",
        {
            "receiver": receiver,
            "sender": sender,
            "conversation": conversation,
            "message": msg,
            "thread_url": thread_url,
            "safety_tip": SAFETY_TIP_TEXT,
        },
    )
    send_mail(
        subject=subject,
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[receiver.email],
        fail_silently=True,
    )


def persist_message(
    conversation: Conversation,
    sender,
    raw_text: str,
    *,
    thread_url: str = "",
) -> SendMessageResult:
    """Validate and save message to PostgreSQL first, returning channel push metadata."""
    if not conversation.is_participant(sender):
        return SendMessageResult(
            ok=False,
            error="You do not have permission to participate in this conversation.",
            status_code=403,
        )

    receiver = conversation.other_participant(sender)
    if is_blocked_between(sender.id, receiver.id):
        return SendMessageResult(
            ok=False,
            error="You cannot send messages because this conversation is blocked.",
            status_code=403,
        )

    text = (raw_text or "").strip()
    if not text:
        return SendMessageResult(
            ok=False,
            error="Please enter a message before sending.",
            status_code=400,
        )
    if len(text) > Message.MAX_LENGTH:
        return SendMessageResult(
            ok=False,
            error=f"Message cannot exceed {Message.MAX_LENGTH} characters.",
            status_code=400,
        )

    one_minute_ago = timezone.now() - timedelta(minutes=1)
    recent_count = Message.objects.filter(
        sender=sender,
        created_at__gte=one_minute_ago,
    ).count()
    if recent_count >= Message.RATE_LIMIT_PER_MINUTE:
        return SendMessageResult(
            ok=False,
            error=(
                f"Rate limit exceeded: maximum {Message.RATE_LIMIT_PER_MINUTE} messages per minute. "
                "Please wait a moment."
            ),
            status_code=429,
        )

    # Save first
    with transaction.atomic():
        msg = Message.objects.create(
            conversation=conversation,
            sender=sender,
            text=text,
        )
        Conversation.objects.filter(pk=conversation.pk).update(last_message_at=msg.created_at)

    _maybe_send_offline_email(
        conversation,
        sender,
        receiver,
        msg,
        thread_url or conversation.get_absolute_url(),
    )

    return SendMessageResult(
        ok=True,
        message=msg,
        phone_warning=contains_phone_number(text),
        payload=serialize_message(msg),
        receiver_id=receiver.id,
        receiver_unread_count=get_total_unread_count(receiver),
    )


def save_and_dispatch_message(
    conversation: Conversation,
    sender,
    raw_text: str,
    *,
    thread_url: str = "",
) -> SendMessageResult:
    """Persist message first, then push via channel layer (sync HTTP views)."""
    result = persist_message(conversation, sender, raw_text, thread_url=thread_url)
    if not result.ok or result.message is None:
        return result

    receiver = conversation.other_participant(sender)
    _push_message_events(conversation, receiver, result.message)
    return result
