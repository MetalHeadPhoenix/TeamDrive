(() => {
  const storageKey = "file-manager-theme";
  const root = document.documentElement;
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)");

  function selectedTheme() {
    try {
      return localStorage.getItem(storageKey) || (prefersDark.matches ? "dark" : "light");
    } catch {
      return prefersDark.matches ? "dark" : "light";
    }
  }

  function hasSavedTheme() {
    try {
      return Boolean(localStorage.getItem(storageKey));
    } catch {
      return false;
    }
  }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    const button = document.querySelector(".theme-toggle");
    if (button) {
      const isDark = theme === "dark";
      button.querySelector(".theme-toggle-icon").textContent = isDark ? "☀" : "☾";
      button.querySelector(".theme-toggle-label").textContent = isDark ? "Light mode" : "Dark mode";
      button.setAttribute("aria-pressed", String(isDark));
      button.setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
      button.title = button.getAttribute("aria-label");
    }
  }

  // Apply before the page is painted, preventing a light-theme flash.
  applyTheme(selectedTheme());

  document.addEventListener("DOMContentLoaded", () => {
    const button = document.createElement("button");
    button.className = "theme-toggle";
    button.type = "button";
    button.innerHTML = '<span class="theme-toggle-icon" aria-hidden="true"></span><span class="theme-toggle-label"></span>';
    document.body.appendChild(button);
    applyTheme(selectedTheme());

    button.addEventListener("click", () => {
      const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(storageKey, nextTheme);
      } catch {
        // The theme still works if browser storage is unavailable.
      }
      applyTheme(nextTheme);
    });

    const updateSystemTheme = () => {
      if (!hasSavedTheme()) applyTheme(selectedTheme());
    };
    if (prefersDark.addEventListener) {
      prefersDark.addEventListener("change", updateSystemTheme);
    } else {
      prefersDark.addListener(updateSystemTheme);
    }
  });
})();
