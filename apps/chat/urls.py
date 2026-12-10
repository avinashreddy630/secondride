from django.urls import path

from apps.chat.views import (
    ConversationDetailView,
    InboxView,
    PollMessagesAPIView,
    ReportConversationView,
    SendMessageAPIView,
    StartConversationView,
    ToggleBlockUserView,
    UnreadCountAPIView,
)

app_name = "chat"

urlpatterns = [
    path("", InboxView.as_view(), name="inbox"),
    path("unread-count/", UnreadCountAPIView.as_view(), name="unread_count"),
    path("start/<int:listing_id>/", StartConversationView.as_view(), name="start"),
    path("<int:pk>/", ConversationDetailView.as_view(), name="thread"),
    path("<int:pk>/send/", SendMessageAPIView.as_view(), name="send_message"),
    path("<int:pk>/messages/", PollMessagesAPIView.as_view(), name="poll_messages"),
    path("<int:pk>/block/", ToggleBlockUserView.as_view(), name="toggle_block"),
    path("<int:pk>/report/", ReportConversationView.as_view(), name="report"),
]
