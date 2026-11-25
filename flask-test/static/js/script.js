(() => {
  "use strict";

  const themeKey = "safeguard-theme";

  function scanUrl(path) {
    if (!path) return null;
    try {
      const url = new URL(path, window.location.href);
      if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol)) return null;
      return url.href;
    } catch {
      return null;
    }
  }

  function isUsableResult(text) {
    // Flask string responses may use text/html even when the body is plain text.
    return text !== "" && !/<!doctype|<\/?[a-z][^>]*>|Traceback \(most recent call last\):/i.test(text);
  }

  async function requestScan(url) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: controller.signal
      });
      if (!response.ok) throw new Error("Unsuccessful response");
      return (await response.text()).trim();
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function readTheme(fallback) {
    try {
      const saved = window.localStorage.getItem(themeKey);
      if (saved === "light" || saved === "dark") return saved;
    } catch {
      // The theme control also works when browser storage is unavailable.
    }
    return fallback;
  }

  function bindSelection(selectId, buttonId) {
    const select = document.getElementById(selectId);
    const button = document.getElementById(buttonId);
    if (!select || !button) return;

    const sync = () => {
      const hasOptions = Array.from(select.options).some(
        option => !option.disabled && option.value.trim() !== ""
      );
      select.disabled = !hasOptions;
      button.disabled = !hasOptions || select.value.trim() === "";
    };

    sync();
    select.addEventListener("change", sync);
    window.addEventListener("pageshow", sync);
  }

  function bindScan(group) {
    const run = group.querySelector("[data-scan-run]");
    const skip = group.querySelector("[data-scan-skip]");
    const status = group.querySelector("[data-scan-status]");
    const output = group.querySelector("[data-scan-output]");
    if ([run, skip, status, output].includes(null)) return;

    const runLabel = run.textContent;

    const showUnchecked = message => {
      status.textContent = "Not checked";
      output.textContent = message;
    };

    const beginCheck = () => {
      run.disabled = true;
      skip.disabled = true;
      run.textContent = "Checking…";
      group.setAttribute("aria-busy", "true");
      status.textContent = "Checking";
      output.textContent = "Waiting for the check response.";
    };

    const endCheck = () => {
      run.disabled = false;
      skip.disabled = false;
      run.textContent = runLabel;
      group.setAttribute("aria-busy", "false");
    };

    async function runCheck(url) {
      beginCheck();
      try {
        const text = await requestScan(url);
        if (!isUsableResult(text)) {
          showUnchecked("The application did not return a usable check result. You can try again.");
          return;
        }

        status.textContent = "Response received";
        output.textContent = text;
      } catch (error) {
        showUnchecked(
          error?.name === "AbortError"
            ? "The check took too long to respond. You can try again."
            : "The check could not be completed. You can try again."
        );
      } finally {
        endCheck();
      }
    }

    skip.addEventListener("click", event => {
      event.preventDefault();
      showUnchecked("You skipped this group. You can still choose to run it.");
    });

    run.addEventListener("click", event => {
      event.preventDefault();
      if (run.disabled) return;
      if (document.body.dataset.preview === "true") {
        showUnchecked("UI preview. Backend connections are not used here.");
        return;
      }
      const url = scanUrl(run.dataset.url);
      if (!url) {
        showUnchecked("This check is not available. Please contact the application administrator.");
        return;
      }
      runCheck(url);
    });
  }

  function bindTheme() {
    const buttons = document.querySelectorAll("[data-theme-toggle]");
    if (!buttons.length) return;

    const applyTheme = theme => {
      document.documentElement.dataset.theme = theme;
      buttons.forEach(button => {
        button.textContent = "Light theme";
        button.setAttribute("aria-pressed", String(theme === "light"));
        button.setAttribute("aria-label", "Light theme");
        button.title = theme === "light" ? "Switch to dark theme" : "Switch to light theme";
      });
    };

    const fallback = document.documentElement.dataset.theme === "light" ? "light" : "dark";
    applyTheme(readTheme(fallback));

    buttons.forEach(button => button.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
      try {
        window.localStorage.setItem(themeKey, next);
      } catch {
        // Keep the selected theme for this page when storage is unavailable.
      }
    }));
  }

  function initialize() {
    bindSelection("category_select", "start-btn");
    bindSelection("category_select2", "resume-btn");
    document.querySelectorAll("[data-scan-group]").forEach(bindScan);
    document.querySelectorAll("[data-print-report]").forEach(button => {
      button.addEventListener("click", () => window.print());
    });
    bindTheme();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize, { once: true });
  } else {
    initialize();
  }
})();
