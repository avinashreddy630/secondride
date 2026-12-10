/**
 * SecondRide core UI interactions (vanilla JS only).
 * Handles header location picker, State -> City AJAX cascading, mobile nav, and dismissible messages.
 */
(function () {
  "use strict";

  function initMobileNav() {
    const toggle = document.querySelector("[data-nav-toggle]");
    const nav = document.querySelector("[data-site-nav]");
    if (!toggle || !nav) return;

    toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!expanded));
      nav.classList.toggle("is-open", !expanded);
    });
  }

  function initPopover(triggerSelector, popoverSelector) {
    const trigger = document.querySelector(triggerSelector);
    const popover = document.querySelector(popoverSelector);
    if (!trigger || !popover) return null;

    const closePopover = () => {
      popover.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
    };

    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = popover.hidden;
      document.querySelectorAll("[data-location-popover], [data-account-popover]").forEach((el) => {
        if (el !== popover) el.hidden = true;
      });
      document.querySelectorAll("[data-location-trigger], [data-account-trigger]").forEach((btn) => {
        if (btn !== trigger) btn.setAttribute("aria-expanded", "false");
      });
      popover.hidden = !willOpen;
      trigger.setAttribute("aria-expanded", String(willOpen));
    });

    document.addEventListener("click", (event) => {
      if (!popover.hidden && !popover.contains(event.target) && !trigger.contains(event.target)) {
        closePopover();
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !popover.hidden) {
        closePopover();
        trigger.focus();
      }
    });

    return closePopover;
  }

  function initStateCityCascades() {
    const stateSelects = document.querySelectorAll("[data-state-select]");
    stateSelects.forEach((stateSelect) => {
      const form = stateSelect.closest("form");
      if (!form) return;
      const citySelect = form.querySelector("[data-city-select]");
      const citiesUrl = stateSelect.dataset.citiesUrl;
      if (!citySelect || !citiesUrl) return;

      stateSelect.addEventListener("change", async () => {
        const stateId = stateSelect.value;
        const emptyLabel = citySelect.dataset.emptyLabel || "All cities in state";
        citySelect.innerHTML = "";

        const defaultOption = document.createElement("option");
        defaultOption.value = "";
        defaultOption.textContent = emptyLabel;
        citySelect.appendChild(defaultOption);

        if (!stateId) {
          citySelect.disabled = true;
          return;
        }

        citySelect.disabled = true;
        try {
          const response = await fetch(`${citiesUrl}?state=${encodeURIComponent(stateId)}`, {
            headers: { Accept: "application/json" },
          });
          if (!response.ok) return;
          const data = await response.json();
          (data.cities || []).forEach((city) => {
            const option = document.createElement("option");
            option.value = String(city.id);
            option.textContent = city.name;
            citySelect.appendChild(option);
          });
        } finally {
          citySelect.disabled = false;
        }
      });
    });
  }

  function initDismissibleMessages() {
    document.querySelectorAll("[data-dismiss-message]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = btn.closest("[data-message-item]");
        if (item) item.remove();
      });
    });
  }

  function initNotificationsBadge() {
    if (!document.body.dataset.userAuthenticated) return;
    const unreadUrl = document.body.dataset.unreadUrl;
    const updateBadges = (count) => {
      const n = Number(count) || 0;
      document.querySelectorAll("[data-unread-badge]").forEach((badge) => {
        badge.textContent = String(n);
        badge.hidden = n <= 0;
      });
    };

    const pollUnread = async () => {
      if (!unreadUrl) return;
      try {
        const res = await fetch(unreadUrl, { headers: { Accept: "application/json" } });
        if (!res.ok) return;
        const data = await res.json();
        updateBadges(data.unread_count);
      } catch (_err) {
        // Ignore transient failure.
      }
    };

    if ("WebSocket" in window) {
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      try {
        const ws = new WebSocket(`${scheme}://${window.location.host}/ws/notifications/`);
        ws.addEventListener("message", (event) => {
          try {
            const data = JSON.parse(event.data);
            if (data.type === "unread_update") {
              updateBadges(data.unread_count);
            }
          } catch (_err) {
            // Ignore malformed frame.
          }
        });
        ws.addEventListener("close", () => {
          window.setInterval(pollUnread, 15000);
        });
        return;
      } catch (_err) {
        // Fallback to polling below.
      }
    }
    window.setInterval(pollUnread, 15000);
  }

  document.addEventListener("DOMContentLoaded", () => {
    initMobileNav();
    initPopover("[data-location-trigger]", "[data-location-popover]");
    initPopover("[data-account-trigger]", "[data-account-popover]");
    initStateCityCascades();
    initDismissibleMessages();
    initNotificationsBadge();
  });
})();
