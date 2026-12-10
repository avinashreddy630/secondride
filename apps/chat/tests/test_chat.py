import asyncio
from datetime import timedelta

import pytest
from channels.testing import WebsocketCommunicator
from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.chat.consumers import ChatConsumer, NotificationConsumer
from apps.chat.models import Conversation, ConversationReport, Message, UserBlock
from apps.chat.services import (
    PHONE_WARNING_TEXT,
    contains_phone_number,
    mark_user_offline,
    mark_user_online,
)
from apps.core.models import City, State
from apps.listings.models import Brand, Listing, VehicleModel


def _make_user(email: str, phone: str, full_name: str = "User") -> User:
    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    return User.objects.create_user(
        email=email,
        password="StrongPassword!123",
        full_name=full_name,
        phone=phone,
        state=state,
        city=city,
        is_email_verified=True,
        is_phone_verified=True,
    )


def _make_listing(seller: User) -> Listing:
    state = State.objects.get(code="MH")
    city = City.objects.get(state=state, name="Mumbai")
    brand = Brand.objects.get(name="Maruti Suzuki")
    v_model = VehicleModel.objects.get(brand=brand, vehicle_type="car", name="Swift")
    return Listing.objects.create(
        seller=seller,
        vehicle_type="car",
        brand=brand,
        model=v_model,
        variant="VXi",
        year=2021,
        km_driven=22000,
        owners=1,
        fuel="petrol",
        transmission="manual",
        price=545000,
        state=state,
        city=city,
        description="Clean single-owner Swift.",
        status=Listing.Status.ACTIVE,
    )


def test_phone_number_detection():
    assert contains_phone_number("Call me at 9876543210") is True
    assert contains_phone_number("My number is +91 98765 43210") is True
    assert contains_phone_number("Reach me on 098765-43210") is True
    assert contains_phone_number("Price is 545000 for 2021 model") is False


@pytest.mark.django_db
def test_start_conversation_permissions_and_uniqueness(client):
    seller = _make_user("seller_chat@example.com", "9876510001", "Seller One")
    buyer = _make_user("buyer_chat@example.com", "9876510002", "Buyer One")
    listing = _make_listing(seller)

    # Seller cannot chat with their own listing
    client.force_login(seller)
    own_resp = client.post(reverse("chat:start", args=[listing.pk]))
    assert own_resp.status_code == 403

    # Buyer creates conversation, second click opens same conversation
    client.force_login(buyer)
    first_resp = client.post(reverse("chat:start", args=[listing.pk]))
    assert first_resp.status_code == 302
    assert Conversation.objects.filter(listing=listing, buyer=buyer).count() == 1

    second_resp = client.post(reverse("chat:start", args=[listing.pk]))
    assert second_resp.status_code == 302
    assert first_resp.url == second_resp.url
    assert Conversation.objects.filter(listing=listing, buyer=buyer).count() == 1


@pytest.mark.django_db
def test_only_two_participants_can_access_and_poll_conversation(client):
    seller = _make_user("p_seller@example.com", "9876510003", "Seller P")
    buyer = _make_user("p_buyer@example.com", "9876510004", "Buyer P")
    outsider = _make_user("p_outsider@example.com", "9876510005", "Outsider P")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    client.force_login(outsider)
    assert client.get(reverse("chat:thread", args=[conv.pk])).status_code == 403
    assert client.get(reverse("chat:poll_messages", args=[conv.pk])).status_code == 403
    assert (
        client.post(reverse("chat:send_message", args=[conv.pk]), {"text": "Hi"}).status_code == 403
    )
    assert client.post(reverse("chat:toggle_block", args=[conv.pk])).status_code == 403
    assert (
        client.post(reverse("chat:report", args=[conv.pk]), {"reason": "spam"}).status_code == 403
    )


@pytest.mark.django_db
def test_polling_fallback_unread_counts_inbox_filters_xss_and_phone_warning(client):
    cache.clear()
    seller = _make_user("i_seller@example.com", "9876510006", "Seller I")
    buyer = _make_user("i_buyer@example.com", "9876510007", "Buyer I")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    # Buyer sends XSS-attempt message + phone number message via HTTP polling fallback endpoint
    client.force_login(buyer)
    thread_resp = client.get(reverse("chat:thread", args=[conv.pk]))
    assert thread_resp.status_code == 200
    thread_html = thread_resp.content.decode("utf-8")
    assert "Is this available?" in thread_html
    assert "Can I see it this weekend?" in thread_html
    assert "Is the price negotiable?" in thread_html
    assert "Never pay in advance. Inspect first, then pay." in thread_html

    send_resp = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "<script>alert('xss')</script> Call 9876543210"},
    )
    assert send_resp.status_code == 200
    payload = send_resp.json()
    assert payload["ok"] is True
    assert payload["phone_warning"] is True
    assert payload["warning_text"] == PHONE_WARNING_TEXT

    # Seller sees unread count in inbox + header, Selling filter includes it, Buying excludes it
    client.force_login(seller)
    unread_api = client.get(reverse("chat:unread_count")).json()
    assert unread_api["unread_count"] == 1

    selling_inbox = client.get(reverse("chat:inbox"), {"filter": "selling"})
    assert "Buyer I" in selling_inbox.content.decode("utf-8")
    buying_inbox = client.get(reverse("chat:inbox"), {"filter": "buying"})
    assert "Buyer I" not in buying_inbox.content.decode("utf-8")

    # Polling messages endpoint returns new message and marks it read; HTML escapes <script>
    poll_resp = client.get(reverse("chat:poll_messages", args=[conv.pk]), {"after": 0})
    assert poll_resp.status_code == 200
    poll_data = poll_resp.json()
    assert len(poll_data["messages"]) == 1
    assert poll_data["unread_total"] == 0

    seller_thread = client.get(reverse("chat:thread", args=[conv.pk]))
    html = seller_thread.content.decode("utf-8")
    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html


@pytest.mark.django_db
def test_block_user_and_report_conversation(client):
    seller = _make_user("b_seller@example.com", "9876510008", "Seller B")
    buyer = _make_user("b_buyer@example.com", "9876510009", "Buyer B")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    # Seller blocks buyer
    client.force_login(seller)
    block_resp = client.post(reverse("chat:toggle_block", args=[conv.pk]), follow=True)
    assert block_resp.status_code == 200
    assert UserBlock.objects.filter(blocker=seller, blocked=buyer).exists()

    # Neither buyer nor seller can send messages while blocked
    blocked_seller_send = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "Blocked test"},
    )
    assert blocked_seller_send.status_code == 403

    client.force_login(buyer)
    blocked_buyer_send = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "Hello?"},
    )
    assert blocked_buyer_send.status_code == 403
    assert client.post(reverse("chat:start", args=[listing.pk])).status_code == 403

    # Buyer reports conversation
    report_resp = client.post(
        reverse("chat:report", args=[conv.pk]),
        {"reason": "advance_payment", "details": "Asked for UPI advance."},
        follow=True,
    )
    assert report_resp.status_code == 200
    report = ConversationReport.objects.get(conversation=conv, reporter=buyer)
    assert report.reason == ConversationReport.Reason.ADVANCE_PAYMENT
    assert report.status == ConversationReport.Status.OPEN

    # Unblocking restores messaging
    client.force_login(seller)
    client.post(reverse("chat:toggle_block", args=[conv.pk]))
    assert not UserBlock.objects.filter(blocker=seller, blocked=buyer).exists()
    resumed = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "Unblocked now."},
    )
    assert resumed.status_code == 200


@pytest.mark.django_db
def test_rate_limit_30_messages_per_minute_and_length_limit(client):
    seller = _make_user("r_seller@example.com", "9876510010", "Seller R")
    buyer = _make_user("r_buyer@example.com", "9876510011", "Buyer R")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    client.force_login(buyer)

    # Length > 2000 rejected
    too_long = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "x" * 2001},
    )
    assert too_long.status_code == 400

    # Bulk-create 30 messages within the last minute
    Message.objects.bulk_create(
        [Message(conversation=conv, sender=buyer, text=f"Msg {i}") for i in range(30)]
    )

    # 31st message within 60 seconds hits 429 rate limit
    limited = client.post(
        reverse("chat:send_message", args=[conv.pk]),
        {"text": "One too many"},
    )
    assert limited.status_code == 429
    assert "30 messages per minute" in limited.json()["error"]


@pytest.mark.django_db
def test_offline_email_notification_batched_15_minutes(client):
    cache.clear()
    seller = _make_user("e_seller@example.com", "9876510012", "Seller E")
    buyer = _make_user("e_buyer@example.com", "9876510013", "Buyer E")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    client.force_login(buyer)

    # 1st message while seller is offline sends 1 email
    client.post(reverse("chat:send_message", args=[conv.pk]), {"text": "First message"})
    assert len(mail.outbox) == 1

    # 2nd message within 15 minutes is batched (no new email)
    client.post(reverse("chat:send_message", args=[conv.pk]), {"text": "Second message"})
    assert len(mail.outbox) == 1

    # After 15 minutes, a new message sends another email
    Conversation.objects.filter(pk=conv.pk).update(
        last_notified_seller_at=timezone.now() - timedelta(minutes=16)
    )
    client.post(reverse("chat:send_message", args=[conv.pk]), {"text": "Follow-up"})
    assert len(mail.outbox) == 2

    # When seller is online, no email is sent even after 15 minutes
    Conversation.objects.filter(pk=conv.pk).update(
        last_notified_seller_at=timezone.now() - timedelta(minutes=20)
    )
    mark_user_online(seller.id)
    try:
        client.post(reverse("chat:send_message", args=[conv.pk]), {"text": "While online"})
        assert len(mail.outbox) == 2
    finally:
        mark_user_offline(seller.id)


@pytest.mark.django_db(transaction=True)
def test_websocket_live_chat_and_unread_notifications(settings):
    settings.CHANNEL_LAYERS = {
        "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"},
    }
    cache.clear()

    seller = _make_user("ws_seller@example.com", "9876510014", "WS Seller")
    buyer = _make_user("ws_buyer@example.com", "9876510015", "WS Buyer")
    outsider = _make_user("ws_outsider@example.com", "9876510016", "WS Outsider")
    listing = _make_listing(seller)
    conv = Conversation.objects.create(listing=listing, buyer=buyer, seller=seller)

    async def run_ws_flow():
        # Non-participant rejected
        outsider_comm = WebsocketCommunicator(
            ChatConsumer.as_asgi(),
            f"/ws/chat/{conv.pk}/",
        )
        outsider_comm.scope["user"] = outsider
        outsider_comm.scope["url_route"] = {"kwargs": {"conversation_id": str(conv.pk)}}
        connected, _ = await outsider_comm.connect()
        assert connected is False

        # Connect buyer & seller to chat + seller notification consumer
        buyer_comm = WebsocketCommunicator(ChatConsumer.as_asgi(), f"/ws/chat/{conv.pk}/")
        buyer_comm.scope["user"] = buyer
        buyer_comm.scope["url_route"] = {"kwargs": {"conversation_id": str(conv.pk)}}
        assert (await buyer_comm.connect())[0] is True

        seller_notify = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notifications/",
        )
        seller_notify.scope["user"] = seller
        assert (await seller_notify.connect())[0] is True
        initial_badge = await seller_notify.receive_json_from()
        assert initial_badge["unread_count"] == 0

        # Buyer sends message over WebSocket -> saved in DB and pushed to seller
        await buyer_comm.send_json_to({"type": "message", "text": "Live WS hello!"})
        buyer_echo = await buyer_comm.receive_json_from()
        assert buyer_echo["type"] == "chat_message"
        assert buyer_echo["message"]["text"] == "Live WS hello!"

        notify_event = await seller_notify.receive_json_from()
        assert notify_event["type"] == "unread_update"
        assert notify_event["unread_count"] == 1

        await buyer_comm.disconnect()
        await seller_notify.disconnect()

    asyncio.run(run_ws_flow())
    assert Message.objects.filter(conversation=conv, text="Live WS hello!").exists()
