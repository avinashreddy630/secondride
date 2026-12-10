"""Django Channels WebSocket consumers for live chat threads and header unread badges."""

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from apps.chat.models import Conversation
from apps.chat.services import (
    PHONE_WARNING_TEXT,
    get_total_unread_count,
    mark_conversation_messages_read,
    mark_user_offline,
    mark_user_online,
    persist_message,
)


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """Real-time WebSocket consumer for a single buyer-seller Conversation."""

    async def connect(self) -> None:
        self.user = self.scope.get("user")
        self.conversation_id = int(self.scope["url_route"]["kwargs"]["conversation_id"])
        self.room_group_name = f"chat_{self.conversation_id}"
        self.joined = False

        if not self.user or not self.user.is_authenticated:
            await self.close(code=4401)
            return

        allowed = await self._verify_participant_and_mark_read()
        if not allowed:
            await self.close(code=4403)
            return

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await database_sync_to_async(mark_user_online)(self.user.id)
        self.joined = True
        await self.accept()

    async def disconnect(self, close_code: int) -> None:
        if getattr(self, "joined", False):
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
            await database_sync_to_async(mark_user_offline)(self.user.id)

    async def receive_json(self, content: dict, **kwargs) -> None:
        action = content.get("action") or content.get("type")
        if action == "mark_read":
            unread_count = await self._mark_read_and_get_unread()
            await self.channel_layer.group_send(
                f"user_notify_{self.user.id}",
                {"type": "unread_update", "unread_count": unread_count},
            )
            return

        if "text" not in content:
            return

        thread_url = f"/chat/{self.conversation_id}/"
        result = await self._save_message(content.get("text", ""), thread_url)
        if not result.ok:
            await self.send_json(
                {
                    "type": "error",
                    "error": result.error,
                    "status_code": result.status_code,
                }
            )
            return

        if result.phone_warning:
            await self.send_json(
                {
                    "type": "phone_warning",
                    "warning": PHONE_WARNING_TEXT,
                }
            )

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message": result.payload,
            },
        )
        if result.receiver_id:
            await self.channel_layer.group_send(
                f"user_notify_{result.receiver_id}",
                {
                    "type": "unread_update",
                    "unread_count": result.receiver_unread_count,
                    "conversation_id": self.conversation_id,
                },
            )

    async def chat_message(self, event: dict) -> None:
        payload = event["message"]
        if payload.get("sender_id") != self.user.id:
            unread_count = await self._mark_read_and_get_unread()
            await self.channel_layer.group_send(
                f"user_notify_{self.user.id}",
                {"type": "unread_update", "unread_count": unread_count},
            )
        await self.send_json({"type": "chat_message", "message": payload})

    @database_sync_to_async
    def _verify_participant_and_mark_read(self) -> bool:
        conv = Conversation.objects.filter(pk=self.conversation_id).first()
        if not conv or not conv.is_participant(self.user):
            return False
        mark_conversation_messages_read(conv, self.user)
        return True

    @database_sync_to_async
    def _mark_read_and_get_unread(self) -> int:
        conv = Conversation.objects.filter(pk=self.conversation_id).first()
        if conv and conv.is_participant(self.user):
            mark_conversation_messages_read(conv, self.user)
        return get_total_unread_count(self.user)

    @database_sync_to_async
    def _save_message(self, text: str, thread_url: str):
        conv = Conversation.objects.select_related(
            "listing",
            "listing__brand",
            "listing__model",
            "buyer",
            "seller",
        ).get(pk=self.conversation_id)
        return persist_message(conv, self.user, text, thread_url=thread_url)


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    """Per-user WebSocket consumer pushing live unread badge counts across pages."""

    async def connect(self) -> None:
        self.user = self.scope.get("user")
        self.joined = False
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4401)
            return

        self.group_name = f"user_notify_{self.user.id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await database_sync_to_async(mark_user_online)(self.user.id)
        self.joined = True
        await self.accept()

        unread = await database_sync_to_async(get_total_unread_count)(self.user)
        await self.send_json({"type": "unread_update", "unread_count": unread})

    async def disconnect(self, close_code: int) -> None:
        if getattr(self, "joined", False):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
            await database_sync_to_async(mark_user_offline)(self.user.id)

    async def unread_update(self, event: dict) -> None:
        await self.send_json(
            {
                "type": "unread_update",
                "unread_count": event["unread_count"],
                "conversation_id": event.get("conversation_id"),
            }
        )
