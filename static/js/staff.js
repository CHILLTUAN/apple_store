(() => {
  const sidebar = document.getElementById("staff-sidebar");
  const backdrop = document.getElementById("staff-backdrop");
  const openBtn = document.querySelector("[data-sidebar-open]");
  const closeBtn = document.querySelector("[data-sidebar-close]");

  const setSidebarOpen = (open) => {
    if (!sidebar || !backdrop || !openBtn) return;
    sidebar.classList.toggle("is-open", open);
    backdrop.hidden = !open;
    backdrop.classList.toggle("is-visible", open);
    openBtn.setAttribute("aria-expanded", String(open));
    if (open && closeBtn) {
      closeBtn.focus();
    } else if (!open) {
      openBtn.focus();
    }
  };

  if (openBtn && sidebar && backdrop) {
    openBtn.addEventListener("click", () => setSidebarOpen(true));
    if (closeBtn) {
      closeBtn.addEventListener("click", () => setSidebarOpen(false));
    }
    backdrop.addEventListener("click", () => setSidebarOpen(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
        setSidebarOpen(false);
      }
    });
  }

  // Flash dismiss & auto-hide for success messages only
  document.querySelectorAll("[data-flash]").forEach((flash) => {
    const dismissButton = flash.querySelector("[data-dismiss-flash]");
    const dismiss = () => {
      if (flash.classList.contains("is-dismissing")) return;
      flash.classList.add("is-dismissing");
      window.setTimeout(() => flash.remove(), 280);
    };
    if (dismissButton) {
      dismissButton.addEventListener("click", dismiss);
    }
    if (flash.classList.contains("success")) {
      window.setTimeout(dismiss, 5000);
    }
  });

  // Prevent double-submit while preserving clicked submit button name/value
  document.querySelectorAll("form[data-disable-on-submit]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      // Do not lock controls when the confirmation dialog cancels submission.
      if (event.defaultPrevented) return;
      if (form.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      form.dataset.submitting = "true";
      const submitter = event.submitter;
      if (submitter && submitter.name) {
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.dataset.staffSubmitter = "true";
        hidden.name = submitter.name;
        hidden.value = submitter.value;
        form.appendChild(hidden);
      }
      form.querySelectorAll('button[type="submit"], button:not([type])').forEach((btn) => {
        if (!btn.disabled) {
          btn.dataset.staffSubmitLocked = "true";
          btn.disabled = true;
        }
      });
    });
  });

  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.querySelectorAll("form[data-disable-on-submit]").forEach((form) => {
      delete form.dataset.submitting;
      form.querySelectorAll("[data-staff-submitter]").forEach((input) => input.remove());
      form.querySelectorAll("[data-staff-submit-locked]").forEach((button) => {
        button.disabled = false;
        delete button.dataset.staffSubmitLocked;
      });
    });
  });

  // Client-side quick filtering on already-loaded rows
  document.querySelectorAll("[data-filter-group]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const group = chip.dataset.filterGroup;
      const value = chip.dataset.filterValue;
      const groupButtons = document.querySelectorAll(`[data-filter-group="${group}"]`);
      groupButtons.forEach((btn) => {
        const active = btn === chip;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });

      const rows = document.querySelectorAll(`[data-filter-row="${group}"]`);
      let visibleCount = 0;
      rows.forEach((row) => {
        let match = value === "all";
        if (!match && group === "orders") {
          match = row.dataset.status === value;
        } else if (!match && group === "products") {
          match =
            row.dataset.stockState === value ||
            row.dataset.visibilityState === value;
        }
        row.hidden = !match;
        if (match) visibleCount += 1;
      });

      const panel = chip.closest(".panel");
      const counter = panel ? panel.querySelector("[data-visible-count]") : null;
      if (counter) {
        counter.textContent = String(visibleCount);
      }
      const emptyBanner = document.querySelector(`[data-filter-empty="${group}"]`);
      if (emptyBanner) {
        emptyBanner.hidden = visibleCount > 0;
      }
    });
  });

  // Image preview on upload forms
  document.querySelectorAll("[data-image-input]").forEach((input) => {
    input.addEventListener("change", () => {
      const box = document.getElementById(input.dataset.imageInput);
      const previewImg = box ? box.querySelector("[data-preview-img]") : null;
      const file = input.files && input.files[0];
      if (!box || !previewImg || !file) return;
      if (box.dataset.objectUrl) {
        URL.revokeObjectURL(box.dataset.objectUrl);
      }
      const objectUrl = URL.createObjectURL(file);
      box.dataset.objectUrl = objectUrl;
      previewImg.src = objectUrl;
      box.hidden = false;
    });
  });

  // Quick date range presets on sales reports
  const reportForm = document.getElementById("report-filter-form");
  if (reportForm) {
    const formatIso = (d) => {
      const year = d.getFullYear();
      const month = String(d.getMonth() + 1).padStart(2, "0");
      const day = String(d.getDate()).padStart(2, "0");
      return `${year}-${month}-${day}`;
    };

    document.querySelectorAll("[data-date-preset]").forEach((button) => {
      button.addEventListener("click", () => {
        const now = new Date();
        let start = new Date(now);
        const preset = button.dataset.datePreset;
        if (preset === "7d") {
          start.setDate(now.getDate() - 6);
        } else if (preset === "month") {
          start = new Date(now.getFullYear(), now.getMonth(), 1);
        }
        const fromInput = reportForm.querySelector('input[name="from_date"]');
        const toInput = reportForm.querySelector('input[name="to_date"]');
        if (fromInput && toInput) {
          fromInput.value = formatIso(start);
          toInput.value = formatIso(now);
          reportForm.submit();
        }
      });
    });
  }
})();
