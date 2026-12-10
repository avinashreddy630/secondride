"""Template context processor exposing unread chat count for the header badge."""

from django.db.utils import OperationalError, ProgrammingError

from apps.chat.services import get_total_unread_count


def unread_messages_context(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"unread_chat_count": 0}
    try:
        count = get_total_unread_count(request.user)
    except (OperationalError, ProgrammingError):
        count = 0
    return {"unread_chat_count": count}
