"""Views for SecondRide buyer-seller chat, inbox, polling fallback, blocking, and reporting."""

import json

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, OuterRef, Prefetch, Q, Subquery
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.chat.forms import ConversationReportForm
from apps.chat.models import Conversation, Message, UserBlock
from apps.chat.services import (
    PHONE_WARNING_TEXT,
    SAFETY_TIP_TEXT,
    get_total_unread_count,
    is_blocked_between,
    mark_conversation_messages_read,
    save_and_dispatch_message,
    serialize_message,
)
from apps.listings.models import Listing, ListingImage

BUYER_QUICK_REPLIES = (
    "Is this available?",
    "Can I see it this weekend?",
    "Is the price negotiable?",
)


class ConversationParticipantMixin(LoginRequiredMixin):
    """Fetch a Conversation and verify the current user is buyer or seller (else 403)."""

    def get_conversation(self) -> Conversation:
        conversation = get_object_or_404(
            Conversation.objects.select_related(
                "listing",
                "listing__brand",
                "listing__model",
                "listing__state",
                "listing__city",
                "buyer",
                "seller",
            ).prefetch_related(
                Prefetch(
                    "listing__images",
                    queryset=ListingImage.objects.order_by("position", "id"),
                )
            ),
            pk=self.kwargs["pk"],
        )
        if not conversation.is_participant(self.request.user):
            raise PermissionDenied("Only participants of this conversation can access it.")
        return conversation


class InboxView(LoginRequiredMixin, View):
    """Display user's conversations with All / Buying / Selling filter and unread counts."""

    template_name = "chat/inbox.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        user = request.user
        filter_mode = (request.GET.get("filter") or "all").strip().lower()
        if filter_mode not in {"all", "buying", "selling"}:
            filter_mode = "all"

        last_msg_subquery = (
            Message.objects.filter(conversation=OuterRef("pk"))
            .order_by("-created_at", "-id")
            .values("text")[:1]
        )

        qs = (
            Conversation.objects.select_related(
                "listing",
                "listing__brand",
                "listing__model",
                "listing__city",
                "listing__state",
                "buyer",
                "seller",
            )
            .prefetch_related(
                Prefetch(
                    "listing__images",
                    queryset=ListingImage.objects.order_by("position", "id"),
                )
            )
            .annotate(
                unread_count=Count(
                    "messages",
                    filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender_id=user.id),
                ),
                last_message_text=Subquery(last_msg_subquery),
            )
        )

        if filter_mode == "buying":
            qs = qs.filter(buyer=user)
        elif filter_mode == "selling":
            qs = qs.filter(seller=user)
        else:
            qs = qs.filter(Q(buyer=user) | Q(seller=user))

        conversations = list(qs.order_by("-last_message_at", "-created_at"))
        for conv in conversations:
            conv.other_user = conv.other_participant(user)

        return render(
            request,
            self.template_name,
            {
                "conversations": conversations,
                "filter_mode": filter_mode,
            },
        )


class StartConversationView(LoginRequiredMixin, View):
    """Open or create a conversation between buyer and listing seller."""

    def _open_or_create(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        listing = get_object_or_404(
            Listing.objects.select_related("seller", "brand", "model"),
            pk=listing_id,
        )
        if listing.seller_id == request.user.id:
            raise PermissionDenied("You cannot chat on your own listing.")

        if is_blocked_between(request.user.id, listing.seller_id):
            raise PermissionDenied("Messaging is blocked between you and this seller.")

        existing = Conversation.objects.filter(listing=listing, buyer=request.user).first()
        if existing:
            return redirect(existing.get_absolute_url())

        if listing.status != Listing.Status.ACTIVE:
            messages.error(request, "This listing is no longer active for new inquiries.")
            return redirect(listing.get_absolute_url())

        conversation = Conversation.objects.create(
            listing=listing,
            buyer=request.user,
            seller=listing.seller,
        )
        return redirect(conversation.get_absolute_url())

    def get(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        return self._open_or_create(request, listing_id)

    def post(self, request: HttpRequest, listing_id: int) -> HttpResponse:
        return self._open_or_create(request, listing_id)


class ConversationDetailView(ConversationParticipantMixin, View):
    """Render a conversation thread, mark incoming messages read, and handle form fallback."""

    template_name = "chat/thread.html"

    def _render_thread(
        self,
        request: HttpRequest,
        conversation: Conversation,
        *,
        report_form: ConversationReportForm | None = None,
    ) -> HttpResponse:
        other_user = conversation.other_participant(request.user)
        i_blocked_them = UserBlock.objects.filter(
            blocker=request.user,
            blocked=other_user,
        ).exists()
        they_blocked_me = UserBlock.objects.filter(
            blocker=other_user,
            blocked=request.user,
        ).exists()
        is_blocked = i_blocked_them or they_blocked_me

        chat_messages = list(
            conversation.messages.select_related("sender").order_by("created_at", "id")
        )
        last_message_id = chat_messages[-1].id if chat_messages else 0

        return render(
            request,
            self.template_name,
            {
                "conversation": conversation,
                "other_user": other_user,
                "chat_messages": chat_messages,
                "last_message_id": last_message_id,
                "i_blocked_them": i_blocked_them,
                "they_blocked_me": they_blocked_me,
                "is_blocked": is_blocked,
                "is_buyer": request.user.id == conversation.buyer_id,
                "quick_replies": BUYER_QUICK_REPLIES,
                "safety_tip": SAFETY_TIP_TEXT,
                "phone_warning_text": PHONE_WARNING_TEXT,
                "report_form": report_form or ConversationReportForm(),
            },
        )

    def get(self, request: HttpRequest, pk: int) -> HttpResponse:
        conversation = self.get_conversation()
        mark_conversation_messages_read(conversation, request.user)
        return self._render_thread(request, conversation)

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        # Graceful non-JS fallback for sending messages.
        conversation = self.get_conversation()
        result = save_and_dispatch_message(
            conversation,
            request.user,
            request.POST.get("text", ""),
            thread_url=request.build_absolute_uri(conversation.get_absolute_url()),
        )
        if not result.ok:
            messages.error(request, result.error)
        elif result.phone_warning:
            messages.warning(request, PHONE_WARNING_TEXT)
        return redirect(conversation.get_absolute_url())


class SendMessageAPIView(ConversationParticipantMixin, View):
    """AJAX / polling fallback endpoint for sending a message."""

    def post(self, request: HttpRequest, pk: int) -> JsonResponse:
        conversation = self.get_conversation()
        if request.content_type and "application/json" in request.content_type:
            try:
                body = json.loads(request.body.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                body = {}
            raw_text = body.get("text", "")
        else:
            raw_text = request.POST.get("text", "")

        result = save_and_dispatch_message(
            conversation,
            request.user,
            raw_text,
            thread_url=request.build_absolute_uri(conversation.get_absolute_url()),
        )
        if not result.ok:
            return JsonResponse({"ok": False, "error": result.error}, status=result.status_code)

        return JsonResponse(
            {
                "ok": True,
                "message": result.payload,
                "phone_warning": result.phone_warning,
                "warning_text": PHONE_WARNING_TEXT if result.phone_warning else "",
            }
        )


class PollMessagesAPIView(ConversationParticipantMixin, View):
    """5-second polling fallback endpoint returning messages newer than `after` ID."""

    def get(self, request: HttpRequest, pk: int) -> JsonResponse:
        conversation = self.get_conversation()
        after_raw = (request.GET.get("after") or "0").strip()
        after_id = int(after_raw) if after_raw.isdigit() else 0

        new_messages = list(
            conversation.messages.select_related("sender")
            .filter(id__gt=after_id)
            .order_by("created_at", "id")
        )
        mark_conversation_messages_read(conversation, request.user)

        return JsonResponse(
            {
                "messages": [serialize_message(msg) for msg in new_messages],
                "unread_total": get_total_unread_count(request.user),
                "is_blocked": is_blocked_between(conversation.buyer_id, conversation.seller_id),
            }
        )


class UnreadCountAPIView(LoginRequiredMixin, View):
    """Return total unread message count for header badge fallback polling."""

    def get(self, request: HttpRequest) -> JsonResponse:
        return JsonResponse({"unread_count": get_total_unread_count(request.user)})


class ToggleBlockUserView(ConversationParticipantMixin, View):
    """Block or unblock the other participant in a conversation."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        conversation = self.get_conversation()
        other_user = conversation.other_participant(request.user)
        existing = UserBlock.objects.filter(blocker=request.user, blocked=other_user)
        if existing.exists():
            existing.delete()
            messages.info(request, f"Unblocked {other_user.full_name}.")
        else:
            UserBlock.objects.create(blocker=request.user, blocked=other_user)
            messages.warning(
                request,
                f"Blocked {other_user.full_name}. Neither of you can send messages until unblocked.",
            )
        return redirect(conversation.get_absolute_url())


class ReportConversationView(ConversationParticipantMixin, View):
    """Store a conversation safety report (wired to Phase 4 moderation)."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        conversation = self.get_conversation()
        form = ConversationReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.conversation = conversation
            report.reporter = request.user
            report.save()
            messages.success(
                request,
                "Report submitted. Our safety team will review this conversation.",
            )
        else:
            messages.error(request, "Please select a valid reason for your report.")
        return redirect(conversation.get_absolute_url())
