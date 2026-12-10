/**
 * SecondRide Phase 2 vanilla JS:
 * - Dependent vehicle_type -> brand -> model dropdowns
 * - Multi-photo preview, drag-to-reorder, remove, cover badge
 * - Listing detail gallery & share button
 * - Browse page fetch() filtering, sorting, pagination & URL sync
 */
(function () {
  "use strict";

  function initBrandModelCascades() {
    const form = document.querySelector("[data-listing-form]");
    if (!form) return;

    const typeSelect = form.querySelector("[data-vehicle-type-select]");
    const brandSelect = form.querySelector("[data-brand-select]");
    const modelSelect = form.querySelector("[data-model-select]");
    if (!brandSelect || !modelSelect) return;

    const resetModels = () => {
      modelSelect.innerHTML = "";
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = modelSelect.dataset.emptyLabel || "Select model";
      modelSelect.appendChild(opt);
      modelSelect.disabled = true;
    };

    const loadModels = async () => {
      const brandId = brandSelect.value;
      const modelsUrl = brandSelect.dataset.modelsUrl;
      resetModels();
      if (!brandId || !modelsUrl) return;

      const params = new URLSearchParams({ brand: brandId });
      if (typeSelect && typeSelect.value) {
        params.set("vehicle_type", typeSelect.value);
      }
      try {
        const res = await fetch(`${modelsUrl}?${params.toString()}`, {
          headers: { Accept: "application/json" },
        });
        if (!res.ok) return;
        const data = await res.json();
        (data.models || []).forEach((item) => {
          const opt = document.createElement("option");
          opt.value = String(item.id);
          opt.textContent = item.name;
          modelSelect.appendChild(opt);
        });
      } finally {
        modelSelect.disabled = false;
      }
    };

    if (typeSelect) {
      typeSelect.addEventListener("change", async () => {
        const brandsUrl = typeSelect.dataset.brandsUrl;
        resetModels();
        if (!brandsUrl) return;

        const params = new URLSearchParams();
        if (typeSelect.value) params.set("vehicle_type", typeSelect.value);

        try {
          const res = await fetch(`${brandsUrl}?${params.toString()}`, {
            headers: { Accept: "application/json" },
          });
          if (!res.ok) return;
          const data = await res.json();
          brandSelect.innerHTML = "";
          const def = document.createElement("option");
          def.value = "";
          def.textContent = "Select brand";
          brandSelect.appendChild(def);
          (data.brands || []).forEach((brand) => {
            const opt = document.createElement("option");
            opt.value = String(brand.id);
            opt.textContent = brand.name;
            brandSelect.appendChild(opt);
          });
        } catch (_err) {
          // Keep existing options if request fails.
        }
      });
    }

    brandSelect.addEventListener("change", loadModels);
  }

  function initSortableGrid(grid, onReorder) {
    if (!grid) return;
    let draggedEl = null;

    grid.addEventListener("dragstart", (event) => {
      const card = event.target.closest(".photo-preview-card");
      if (!card) return;
      draggedEl = card;
      card.classList.add("is-dragging");
      event.dataTransfer.effectAllowed = "move";
    });

    grid.addEventListener("dragend", () => {
      if (draggedEl) draggedEl.classList.remove("is-dragging");
      draggedEl = null;
    });

    grid.addEventListener("dragover", (event) => {
      event.preventDefault();
      const target = event.target.closest(".photo-preview-card");
      if (!target || !draggedEl || target === draggedEl) return;
      const rect = target.getBoundingClientRect();
      const after = event.clientX - rect.left > rect.width / 2;
      if (after) {
        target.after(draggedEl);
      } else {
        target.before(draggedEl);
      }
    });

    grid.addEventListener("drop", (event) => {
      event.preventDefault();
      if (onReorder) onReorder();
    });
  }

  function initPhotoManager() {
    const existingGrid = document.querySelector("[data-existing-photo-grid]");
    const existingOrderInput = document.querySelector("[data-existing-order]");

    const syncExistingOrder = () => {
      if (!existingGrid || !existingOrderInput) return;
      const cards = Array.from(existingGrid.querySelectorAll("[data-existing-id]"));
      existingOrderInput.value = cards.map((c) => c.dataset.existingId).join(",");
      cards.forEach((card, idx) => {
        const badge = card.querySelector("[data-cover-badge]");
        if (badge) badge.textContent = idx === 0 ? "Cover" : `#${idx + 1}`;
      });
    };

    if (existingGrid) {
      syncExistingOrder();
      initSortableGrid(existingGrid, syncExistingOrder);
    }

    const input = document.querySelector("[data-photo-input]");
    const previewGrid = document.querySelector("[data-photo-preview-grid]");
    if (!input || !previewGrid) return;

    let selectedFiles = [];

    const syncInputFiles = () => {
      if (typeof DataTransfer === "undefined") return;
      const dt = new DataTransfer();
      selectedFiles.forEach((file) => dt.items.add(file));
      input.files = dt.files;
    };

    const renderPreviews = () => {
      previewGrid.innerHTML = "";
      const hasExisting = Boolean(
        existingGrid && existingGrid.querySelector("[data-existing-id]")
      );

      selectedFiles.forEach((file, idx) => {
        const card = document.createElement("div");
        card.className = "photo-preview-card";
        card.draggable = true;
        card.dataset.fileIndex = String(idx);

        const img = document.createElement("img");
        img.alt = file.name;
        img.src = URL.createObjectURL(file);
        img.addEventListener("load", () => URL.revokeObjectURL(img.src), { once: true });

        const badge = document.createElement("span");
        badge.className = "photo-badge";
        badge.textContent = !hasExisting && idx === 0 ? "Cover" : `#${idx + 1}`;

        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "photo-remove-btn";
        removeBtn.textContent = "Remove";
        removeBtn.addEventListener("click", () => {
          selectedFiles.splice(idx, 1);
          syncInputFiles();
          renderPreviews();
        });

        card.appendChild(img);
        card.appendChild(badge);
        card.appendChild(removeBtn);
        previewGrid.appendChild(card);
      });
    };

    input.addEventListener("change", () => {
      const incoming = Array.from(input.files || []);
      selectedFiles = selectedFiles.concat(incoming).slice(0, 10);
      syncInputFiles();
      renderPreviews();
    });

    initSortableGrid(previewGrid, () => {
      const reordered = [];
      previewGrid.querySelectorAll("[data-file-index]").forEach((card) => {
        const idx = Number(card.dataset.fileIndex);
        if (!Number.isNaN(idx) && selectedFiles[idx]) {
          reordered.push(selectedFiles[idx]);
        }
      });
      selectedFiles = reordered;
      syncInputFiles();
      renderPreviews();
    });
  }

  function initListingDetailGallery() {
    const gallery = document.querySelector("[data-gallery]");
    if (!gallery) return;

    const mainImg = gallery.querySelector("[data-gallery-main]");
    const thumbs = Array.from(gallery.querySelectorAll("[data-gallery-thumb]"));
    const prevBtn = gallery.querySelector("[data-gallery-prev]");
    const nextBtn = gallery.querySelector("[data-gallery-next]");
    if (!mainImg || thumbs.length === 0) return;

    let currentIdx = 0;

    const showIndex = (idx) => {
      currentIdx = (idx + thumbs.length) % thumbs.length;
      const target = thumbs[currentIdx];
      mainImg.src = target.dataset.fullSrc;
      thumbs.forEach((btn, i) => btn.classList.toggle("is-active", i === currentIdx));
    };

    thumbs.forEach((btn, idx) => {
      btn.addEventListener("click", () => showIndex(idx));
    });

    if (prevBtn) prevBtn.addEventListener("click", () => showIndex(currentIdx - 1));
    if (nextBtn) nextBtn.addEventListener("click", () => showIndex(currentIdx + 1));
  }

  function initShareButton() {
    const shareBtn = document.querySelector("[data-share-listing]");
    const feedback = document.querySelector("[data-share-feedback]");
    if (!shareBtn) return;

    shareBtn.addEventListener("click", async () => {
      const title = shareBtn.dataset.shareTitle || document.title;
      const url = shareBtn.dataset.shareUrl || window.location.href;
      try {
        if (navigator.share) {
          await navigator.share({ title, url });
          return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(url);
        }
        if (feedback) {
          feedback.hidden = false;
          setTimeout(() => {
            feedback.hidden = true;
          }, 2500);
        }
      } catch (_err) {
        // Ignore user-cancelled native share dialog.
      }
    });
  }

  function initBrowseAjax() {
    const form = document.querySelector("[data-browse-form]");
    const resultsContainer = document.querySelector("[data-browse-results]");
    if (!form || !resultsContainer) return;

    const sortHidden = form.querySelector("[data-sort-hidden]");
    let activeController = null;
    let debounceTimer = null;

    const buildQueryUrl = (page) => {
      const params = new URLSearchParams();
      const formData = new FormData(form);
      for (const [key, value] of formData.entries()) {
        const trimmed = String(value).trim();
        if (trimmed) {
          if (key === "sort" && trimmed === "newest") continue;
          params.set(key, trimmed);
        }
      }
      if (page && Number(page) > 1) {
        params.set("page", String(page));
      }
      const qs = params.toString();
      const baseAction = form.getAttribute("action") || window.location.pathname;
      return qs ? `${baseAction}?${qs}` : baseAction;
    };

    const fetchResults = async (targetUrl, { pushHistory = true } = {}) => {
      if (activeController) activeController.abort();
      activeController = new AbortController();

      resultsContainer.classList.add("is-loading");
      try {
        const res = await fetch(targetUrl, {
          headers: { "X-Requested-With": "fetch", Accept: "application/json" },
          signal: activeController.signal,
        });
        if (!res.ok) {
          window.location.assign(targetUrl);
          return;
        }
        const data = await res.json();
        resultsContainer.innerHTML = data.html;
        if (pushHistory) {
          window.history.pushState({}, "", targetUrl);
        }
      } catch (err) {
        if (err.name !== "AbortError") {
          window.location.assign(targetUrl);
        }
      } finally {
        resultsContainer.classList.remove("is-loading");
      }
    };

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      fetchResults(buildQueryUrl(1));
    });

    form.querySelectorAll("select").forEach((selectEl) => {
      selectEl.addEventListener("change", () => {
        fetchResults(buildQueryUrl(1));
      });
    });

    form.querySelectorAll('input[type="search"], input[type="number"]').forEach((inputEl) => {
      inputEl.addEventListener("input", () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => {
          fetchResults(buildQueryUrl(1));
        }, 320);
      });
    });

    resultsContainer.addEventListener("change", (event) => {
      const sortSelect = event.target.closest("[data-browse-sort]");
      if (!sortSelect) return;
      if (sortHidden) sortHidden.value = sortSelect.value;
      fetchResults(buildQueryUrl(1));
    });

    resultsContainer.addEventListener("click", (event) => {
      const pageLink = event.target.closest("[data-page-link]");
      if (!pageLink) return;
      event.preventDefault();
      fetchResults(buildQueryUrl(pageLink.dataset.pageLink));
      resultsContainer.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    window.addEventListener("popstate", () => {
      fetchResults(window.location.href, { pushHistory: false });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initBrandModelCascades();
    initPhotoManager();
    initListingDetailGallery();
    initShareButton();
    initBrowseAjax();
  });
})();
