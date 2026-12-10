/**
 * SecondRide Phase 3 chat client:
 * - WebSocket real-time messaging via Django Channels
 * - Automatic 5-second HTTP polling fallback if WebSocket fails/disconnects
 * - XSS-safe DOM rendering (textContent only)
 * - Live Indian phone number detection warning & quick reply chips
 */
(function () {
  "use strict";

  const PHONE_REGEX = /(?:^|[^\d])(?:\+?91[\s.\-]?|0)?[6-9](?:[\s.\-]?\d){9}(?!\d)/;

  function updateHeaderUnreadBadges(count) {
    document.querySelectorAll("[data-unread-badge]").forEach((badge) => {
      const n = Number(count) || 0;
      badge.textContent = String(n);
      badge.hidden = n <= 0;
    });
  }

  function getCsrfToken(form) {
    const input = form.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  function initChatThread() {
    const box = document.querySelector("[data-chat-thread]");
    if (!box) return;

    const conversationId = box.dataset.conversationId;
    const currentUserId = Number(box.dataset.currentUserId);
    const sendUrl = box.dataset.sendUrl;
    const pollUrl = box.dataset.pollUrl;
    let lastMessageId = Number(box.dataset.lastMessageId) || 0;

    const statusEl = document.querySelector("[data-chat-status]");
    const form = document.querySelector("[data-chat-form]");
    const input = document.querySelector("[data-chat-input]");
    const submitBtn = document.querySelector("[data-chat-submit]");
    const errorEl = document.querySelector("[data-chat-error]");
    const phoneWarningEl = document.querySelector("[data-phone-warning]");

    let ws = null;
    let wsConnected = false;
    let pollTimer = null;

    const scrollToBottom = () => {
      box.scrollTop = box.scrollHeight;
    };
    scrollToBottom();

    const showError = (msg) => {
      if (!errorEl) return;
      errorEl.textContent = msg;
      errorEl.hidden = !msg;
    };

    const togglePhoneWarning = (show) => {
      if (!phoneWarningEl) return;
      phoneWarningEl.hidden = !show;
    };

    const appendMessageBubble = (msg) => {
      if (!msg || !msg.id) return;
      if (box.querySelector(`[data-message-id="${msg.id}"]`)) return;

      const emptyNote = box.querySelector("[data-chat-empty]");
      if (emptyNote) emptyNote.remove();

      const row = document.createElement("div");
      const isMine = Number(msg.sender_id) === currentUserId;
      row.className = `chat-bubble-row ${isMine ? "is-mine" : "is-theirs"}`;
      row.dataset.messageId = String(msg.id);

      const bubble = document.createElement("div");
      bubble.className = "chat-bubble";

      const textEl = document.createElement("div");
      textEl.className = "chat-bubble-text";
      textEl.textContent = msg.text;

      const metaEl = document.createElement("div");
      metaEl.className = "chat-bubble-meta";
      const timeSpan = document.createElement("span");
      timeSpan.textContent = msg.created_at_display || "Just now";
      metaEl.appendChild(timeSpan);

      bubble.appendChild(textEl);
      bubble.appendChild(metaEl);
      row.appendChild(bubble);
      box.appendChild(row);

      if (Number(msg.id) > lastMessageId) {
        lastMessageId = Number(msg.id);
      }
      scrollToBottom();
    };

    const pollMessages = async () => {
      try {
        const res = await fetch(`${pollUrl}?after=${encodeURIComponent(lastMessageId)}`, {
          headers: { Accept: "application/json" },
        });
        if (!res.ok) return;
        const data = await res.json();
        (data.messages || []).forEach(appendMessageBubble);
        if (typeof data.unread_total === "number") {
          updateHeaderUnreadBadges(data.unread_total);
        }
      } catch (_err) {
        // Retry on next 5s tick.
      }
    };

    const startPolling = () => {
      if (statusEl) statusEl.textContent = "Polling (5s)";
      if (!pollTimer) {
        pollTimer = window.setInterval(pollMessages, 5000);
      }
    };

    const stopPolling = () => {
      if (pollTimer) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const connectWebSocket = () => {
      if (!("WebSocket" in window)) {
        startPolling();
        return;
      }
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      const wsUrl = `${scheme}://${window.location.host}/ws/chat/${conversationId}/`;
      try {
        ws = new WebSocket(wsUrl);
      } catch (_err) {
        startPolling();
        return;
      }

      ws.addEventListener("open", () => {
        wsConnected = true;
        stopPolling();
        if (statusEl) statusEl.textContent = "Live";
        pollMessages();
      });

      ws.addEventListener("message", (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === "chat_message" && data.message) {
            appendMessageBubble(data.message);
          } else if (data.type === "phone_warning") {
            togglePhoneWarning(true);
          } else if (data.type === "error") {
            showError(data.error || "Unable to send message.");
          }
        } catch (_err) {
          // Ignore malformed frame.
        }
      });

      ws.addEventListener("close", () => {
        wsConnected = false;
        startPolling();
      });

      ws.addEventListener("error", () => {
        wsConnected = false;
        startPolling();
      });
    };

    connectWebSocket();

    const sendViaHttp = async (text) => {
      if (submitBtn) submitBtn.disabled = true;
      try {
        const res = await fetch(sendUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(form),
            Accept: "application/json",
          },
          body: JSON.stringify({ text }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          showError(data.error || "Unable to send message.");
          return;
        }
        if (data.message) appendMessageBubble(data.message);
        if (data.phone_warning) togglePhoneWarning(true);
        if (input) input.value = "";
      } catch (_err) {
        showError("Network error while sending. Please try again.");
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    };

    const submitText = (text) => {
      const cleaned = (text || "").trim();
      if (!cleaned) return;
      showError("");

      if (wsConnected && ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "message", text: cleaned }));
        if (PHONE_REGEX.test(cleaned)) togglePhoneWarning(true);
        if (input) input.value = "";
      } else {
        sendViaHttp(cleaned);
      }
    };

    if (input) {
      input.addEventListener("input", () => {
        togglePhoneWarning(PHONE_REGEX.test(input.value));
      });
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          submitText(input.value);
        }
      });
    }

    if (form) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        if (input) submitText(input.value);
      });
    }

    document.querySelectorAll("[data-quick-reply]").forEach((btn) => {
      btn.addEventListener("click", () => {
        submitText(btn.dataset.quickReply || "");
      });
    });

    const reportPanel = document.querySelector("[data-report-panel]");
    document.querySelectorAll("[data-report-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (reportPanel) reportPanel.hidden = !reportPanel.hidden;
      });
    });
  }

  document.addEventListener("DOMContentLoaded", initChatThread);
})();
