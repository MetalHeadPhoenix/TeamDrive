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

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.current-path').forEach((path) => {
    const raw = path.textContent.trim().replace(/^📍\s*/, '');
    if (!raw.startsWith('/public')) return;
    const parts = raw.split('/').filter(Boolean);
    path.textContent = '';
    parts.forEach((part, index) => {
      const slash = document.createTextNode(index ? ' / ' : '/ ');
      path.appendChild(slash);
      const link = document.createElement('a');
      link.textContent = part;
      link.href = index ? `/public?subpath=${encodeURIComponent(parts.slice(1, index + 1).join('/'))}` : '/public';
      path.appendChild(link);
    });
  });
  document.querySelectorAll('.directory-card').forEach((card) => {
    const open = card.querySelector('.private-directory-open, .shared-directory-open') ||
      [...card.querySelectorAll('a.browse-btn')].find((link) => link.textContent.includes('Go Up'));
    if (!open) return;
    card.dataset.openUrl = open.href;
    card.tabIndex = 0;
    open.remove();
    if (!card.querySelector('.shared-directory-actions > *, .private-directory-actions > *')) {
      card.querySelector('.shared-directory-actions, .private-directory-actions')?.remove();
    }
    const navigate = () => { window.location.href = card.dataset.openUrl; };
    card.addEventListener('click', (event) => {
      if (event.target.closest('button, form, a, input')) return;
      navigate();
    });
    card.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); navigate(); }
    });
  });
  document.querySelectorAll('a.shared-file-download[href^="/public/download"]').forEach((download) => {
    if (!/\.(txt|py|js|html|css|json|xml|md|pdf)(?:$|[?&])/i.test(download.href)) return;
    const view = download.cloneNode(true);
    view.classList.add('shared-file-view');
    view.href = download.href.replace('/public/download', /\.pdf(?:$|[?&])/i.test(download.href) ? '/public/pdf' : '/public/view');
    view.textContent = '👁 View';
    download.parentElement.insertBefore(view, download);
  });
  document.querySelectorAll('form[action="/shared/upload"], form[action="/public/upload"]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      const fileInput = form.querySelector('input[type="file"]');
      if (!fileInput?.files.length) return;
      event.preventDefault();
      const file = fileInput.files[0];
      let queue = form.parentElement.parentElement.querySelector('.upload-progress-queue');
      if (!queue) {
        queue = document.createElement('div');
        queue.className = 'upload-progress-queue';
        form.parentElement.insertAdjacentElement('afterend', queue);
      }
      const item = document.createElement('div');
      item.className = 'upload-progress-item';
      item.innerHTML = `<strong></strong><div class="upload-progress-track"><div class="upload-progress-fill"></div></div><span class="upload-progress-status">Preparing upload…</span>`;
      item.querySelector('strong').textContent = file.name;
      queue.appendChild(item);
      const fill = item.querySelector('.upload-progress-fill');
      const status = item.querySelector('.upload-progress-status');
      const request = new XMLHttpRequest();
      request.open('POST', form.action);
      request.upload.addEventListener('progress', (progress) => {
        if (!progress.lengthComputable) return;
        const percent = Math.round(progress.loaded / progress.total * 100);
        fill.style.width = `${percent}%`;
        status.textContent = `Uploading… ${percent}%`;
      });
      request.addEventListener('load', () => {
        if (request.status >= 200 && request.status < 400) {
          fill.style.width = '100%'; status.textContent = 'Upload complete';
          window.setTimeout(() => window.location.reload(), 500);
        } else status.textContent = 'Upload failed. Please try again.';
      });
      request.addEventListener('error', () => { status.textContent = 'Network error. Please try again.'; });
      request.send(new FormData(form));
    });
  });
});
