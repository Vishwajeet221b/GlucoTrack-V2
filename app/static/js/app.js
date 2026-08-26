/* GlucoTrack shared behaviour.
 *
 * Progressive enhancement only: every action on the page also works without
 * JavaScript, so disabling it degrades polish, never function.
 */
(function () {
  "use strict";

  const THEME_COOKIE = "glucotrack_theme";

  /* ------------------------------------------------------------- helpers */
  function readCookie(name) {
    const match = document.cookie.match(new RegExp("(^|; )" + name + "=([^;]*)"));
    return match ? decodeURIComponent(match[2]) : "";
  }

  function writeCookie(name, value, days) {
    const expires = new Date(Date.now() + days * 864e5).toUTCString();
    document.cookie =
      name + "=" + encodeURIComponent(value) + "; expires=" + expires + "; path=/; SameSite=Lax";
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  async function apiGet(url) {
    const response = await fetch(url, {
      headers: { Accept: "application/json", "X-Requested-With": "fetch" },
      credentials: "same-origin",
    });
    const body = await response.json().catch(function () {
      return null;
    });
    if (!response.ok) {
      const message =
        (body && body.error && body.error.message) || "Request failed (" + response.status + ")";
      const error = new Error(message);
      error.payload = body;
      error.status = response.status;
      throw error;
    }
    return body ? body.data : null;
  }

  function debounce(fn, wait) {
    let timer = null;
    return function () {
      const args = arguments;
      clearTimeout(timer);
      timer = setTimeout(function () {
        fn.apply(null, args);
      }, wait);
    };
  }

  function formatNumber(value, digits) {
    if (value === null || value === undefined) return "-";
    const number = Number(value);
    if (!isFinite(number)) return "-";
    if (Math.abs(number - Math.round(number)) < 1e-9) {
      return Math.round(number).toLocaleString();
    }
    return number.toLocaleString(undefined, {
      minimumFractionDigits: digits === undefined ? 1 : digits,
      maximumFractionDigits: digits === undefined ? 1 : digits,
    });
  }

  /* ---------------------------------------------------------- theme toggle */
  function currentTheme() {
    const stamped = document.documentElement.getAttribute("data-theme");
    if (stamped === "light" || stamped === "dark") return stamped;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function initTheme() {
    const stored = readCookie(THEME_COOKIE);
    if (stored === "light" || stored === "dark") {
      document.documentElement.setAttribute("data-theme", stored);
    }
    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      button.addEventListener("click", function () {
        const next = currentTheme() === "dark" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", next);
        writeCookie(THEME_COOKIE, next, 365);
        document.dispatchEvent(new CustomEvent("glucotrack:themechange", { detail: next }));
      });
    });
  }

  /* ------------------------------------------------------ confirm buttons */
  function initConfirms() {
    document.addEventListener("click", function (event) {
      const trigger = event.target.closest("[data-confirm]");
      if (!trigger) return;
      const message = trigger.getAttribute("data-confirm");
      if (message && !window.confirm(message)) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
  }

  /* -------------------------------------------------------------- dialogs */
  function initDialogs() {
    document.addEventListener("click", function (event) {
      const closer = event.target.closest("[data-close-dialog]");
      if (closer) {
        const dialog = closer.closest("dialog");
        if (dialog && typeof dialog.close === "function") dialog.close();
      }
    });
  }

  /* -------------------------------------------------------------- exports */
  window.GlucoTrack = {
    apiGet: apiGet,
    csrfToken: csrfToken,
    debounce: debounce,
    formatNumber: formatNumber,
    currentTheme: currentTheme,
  };

  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initConfirms();
    initDialogs();
    document.documentElement.setAttribute("data-js", "ready");
  });
})();
