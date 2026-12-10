from django.contrib import admin

from apps.chat.models import Conversation, ConversationReport, Message, UserBlock


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "buyer", "seller", "last_message_at", "created_at")
    search_fields = (
        "buyer__email",
        "seller__email",
        "listing__brand__name",
        "listing__model__name",
    )
    readonly_fields = ("created_at",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("id", "conversation", "sender", "created_at", "read_at")
    search_fields = ("text", "sender__email")
    readonly_fields = ("created_at",)


@admin.register(UserBlock)
class UserBlockAdmin(admin.ModelAdmin):
    list_display = ("blocker", "blocked", "created_at")


@admin.register(ConversationReport)
class ConversationReportAdmin(admin.ModelAdmin):
    list_display = ("id", "conversation", "reporter", "reason", "status", "created_at")
    list_filter = ("status", "reason")
