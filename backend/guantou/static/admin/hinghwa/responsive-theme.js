(() => {
  "use strict";

  const STORAGE_KEY = "xsb_admin_theme";
  const THEME_SEQUENCE = ["auto", "light", "dark"];
  const THEME_LABELS = {
    auto: "主题：跟随系统",
    light: "主题：素笺",
    dark: "主题：玄墨",
  };
  const DESKTOP_MEDIA = "(min-width: 1180px)";
  const DARK_MEDIA = "(prefers-color-scheme: dark)";

  const root = document.documentElement;
  root.dataset.adminJs = "ready";

  /* ------------------------------------------------------------------------
   * 1. 「素笺 · 玄墨」三态主题切换与持久化（auto / light / dark）
   * ------------------------------------------------------------------------ */

  function normalizeTheme(value) {
    return THEME_SEQUENCE.includes(value) ? value : "auto";
  }

  function readStoredTheme() {
    try {
      return normalizeTheme(window.localStorage.getItem(STORAGE_KEY));
    } catch {
      return normalizeTheme(root.dataset.theme);
    }
  }

  function persistTheme(mode) {
    try {
      window.localStorage.setItem(STORAGE_KEY, mode);
    } catch {
      // Ignore storage quota or private-mode restrictions.
    }
  }

  function resolveScheme(mode) {
    if (mode === "light" || mode === "dark") return mode;
    return window.matchMedia && window.matchMedia(DARK_MEDIA).matches ? "dark" : "light";
  }

  function applyTheme(mode, { persist = false } = {}) {
    const normalized = normalizeTheme(mode);
    const resolved = resolveScheme(normalized);
    root.dataset.theme = normalized;
    root.dataset.resolvedTheme = resolved;
    if (persist) persistTheme(normalized);

    const nextMode = THEME_SEQUENCE[(THEME_SEQUENCE.indexOf(normalized) + 1) % THEME_SEQUENCE.length];
    const labelText = THEME_LABELS[normalized];
    const nextText = THEME_LABELS[nextMode];

    for (const button of document.querySelectorAll("[data-admin-theme-toggle]")) {
      button.dataset.themeMode = normalized;
      button.setAttribute("aria-label", "切换后台主题");
      button.setAttribute("title", `${labelText}（点击切换至${nextText.replace("主题：", "")}）`);
      const labelNode = button.querySelector("[data-admin-theme-label]");
      if (labelNode) {
        labelNode.textContent = labelText;
      } else {
        button.textContent = labelText;
      }
    }
  }

  applyTheme(readStoredTheme());

  document.addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-admin-theme-toggle]");
    if (!toggle) return;
    event.preventDefault();
    const current = normalizeTheme(root.dataset.theme);
    const next = THEME_SEQUENCE[(THEME_SEQUENCE.indexOf(current) + 1) % THEME_SEQUENCE.length];
    applyTheme(next, { persist: true });
  });

  if (window.matchMedia) {
    const schemeQuery = window.matchMedia(DARK_MEDIA);
    const onSchemeChange = () => {
      if (normalizeTheme(root.dataset.theme) === "auto") {
        applyTheme("auto");
      }
    };
    if (schemeQuery.addEventListener) {
      schemeQuery.addEventListener("change", onSchemeChange);
    } else if (schemeQuery.addListener) {
      schemeQuery.addListener(onSchemeChange);
    }
  }

  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY) {
      applyTheme(normalizeTheme(event.newValue));
    }
  });

  /* ------------------------------------------------------------------------
   * 2. 折叠屏表单双栏自适应通栏标记（长帮助文本 / 矩阵 / 宽控件）
   * ------------------------------------------------------------------------ */

  function markWideFormRows() {
    const wideSelector = [
      "textarea",
      ".inline-group",
      ".wide",
      "table",
      ".selector",
      ".vLargeTextField",
      ".vXMLLargeTextField",
      "[class*='matrix']",
      "[data-matrix]",
    ].join(",");

    for (const row of document.querySelectorAll(".aligned .form-row")) {
      if (row.matches(".wide") || row.querySelector(wideSelector)) {
        row.classList.add("form-row--wide");
        continue;
      }
      for (const help of row.querySelectorAll(".help")) {
        if ((help.textContent || "").trim().length >= 36) {
          row.classList.add("form-row--wide");
          break;
        }
      }
    }
  }

  /* ------------------------------------------------------------------------
   * 3. 手机端与折叠屏筛选器 (#changelist-filter) / 侧栏 (#nav-sidebar) 抽屉交互
   * ------------------------------------------------------------------------ */

  function initResponsiveDrawers() {
    // Mount outside SimpleUI's Vue-managed forms and clipping containers.
    const drawers = document.querySelector("template[data-station-drawers]");
    for (const panel of Array.from(drawers?.content.children || [])) {
      if (!document.getElementById(panel.id)) document.body.appendChild(panel);
    }
    const filterPanel = document.getElementById("changelist-filter");
    const navSidebar = document.getElementById("nav-sidebar");
    if (!filterPanel && !navSidebar) return;

    let backdrop = document.querySelector("[data-admin-drawer-backdrop]");
    if (!backdrop) {
      backdrop = document.createElement("div");
      backdrop.className = "station-drawer-backdrop";
      backdrop.setAttribute("data-admin-drawer-backdrop", "");
      backdrop.setAttribute("aria-hidden", "true");
      backdrop.hidden = true;
      document.body.appendChild(backdrop);
    }

    let filterToggle = document.querySelector("[data-admin-filter-toggle]");
    let navToggle = document.querySelector("[data-admin-nav-toggle]");
    let lastLauncher = null;

    function countActiveFilters(panel) {
      let count = 0;
      for (const list of panel.querySelectorAll("ul")) {
        const items = Array.from(list.querySelectorAll("li"));
        const selectedIndex = items.findIndex((item) => item.classList.contains("selected"));
        if (selectedIndex > 0) count += 1;
      }
      return count;
    }

    if (filterPanel) {
      if (!filterPanel.querySelector(".station-drawer-header")) {
        const header = document.createElement("div");
        header.className = "station-drawer-header";
        const title = document.createElement("strong");
        title.textContent = "筛选条件";
        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "station-drawer-close";
        closeBtn.setAttribute("data-admin-drawer-close", "filter");
        closeBtn.setAttribute("aria-label", "关闭筛选条件");
        closeBtn.textContent = "关闭";
        header.append(title, closeBtn);
        filterPanel.prepend(header);
      }

      if (!filterToggle) {
        filterToggle = document.createElement("button");
        filterToggle.type = "button";
        filterToggle.className = "station-filter-toggle";
        filterToggle.setAttribute("data-admin-filter-toggle", "");
        filterToggle.setAttribute("aria-controls", "changelist-filter");
        filterToggle.setAttribute("aria-expanded", "false");
        const activeCount = countActiveFilters(filterPanel);
        filterToggle.textContent = activeCount > 0 ? `筛选条件（${activeCount}）` : "筛选条件";

        const host =
          document.querySelector(".station-nav") ||
          document.querySelector("#toolbar #changelist-search .simpleui-form") ||
          document.querySelector("#toolbar #changelist-search > div") ||
          document.querySelector("#toolbar") ||
          document.querySelector("#changelist .actions");
        if (host) {
          host.prepend(filterToggle);
        } else {
          filterPanel.parentElement?.insertBefore(filterToggle, filterPanel);
        }
      }
    }

    if (navSidebar) {
      const nativeToggle = document.getElementById("toggle-nav-sidebar");
      if (nativeToggle) {
        navToggle = nativeToggle;
        navToggle.setAttribute("aria-controls", "nav-sidebar");
        navToggle.setAttribute("aria-expanded", "false");
      } else if (!navToggle) {
        navToggle = document.createElement("button");
        navToggle.type = "button";
        navToggle.className = "station-nav-toggle";
        navToggle.setAttribute("data-admin-nav-toggle", "");
        navToggle.setAttribute("aria-controls", "nav-sidebar");
        navToggle.setAttribute("aria-expanded", "false");
        navToggle.textContent = "模块目录";
        const navBar = document.querySelector(".station-nav");
        if (navBar) {
          navBar.prepend(navToggle);
        }
      }
    }

    const FOCUSABLE_SELECTOR = [
      "button:not([disabled])",
      "[href]",
      "input:not([disabled]):not([type='hidden'])",
      "select:not([disabled])",
      "textarea:not([disabled])",
      "[tabindex]:not([tabindex='-1'])",
    ].join(",");
    const NON_INERT_TAGS = new Set(["SCRIPT", "STYLE", "LINK", "META", "TITLE"]);
    const inertRecords = new Map();

    function getActiveDrawerPanel() {
      if (root.dataset.adminFilterOpen === "true" && filterPanel) return filterPanel;
      if (root.dataset.adminNavOpen === "true" && navSidebar) return navSidebar;
      return null;
    }

    function getFocusableControls(panel) {
      if (!panel) return [];
      return Array.from(panel.querySelectorAll(FOCUSABLE_SELECTOR)).filter(
        (el) => !el.hidden && el.getAttribute("aria-hidden") !== "true" && el.getClientRects().length > 0
      );
    }

    function restoreBackgroundInert() {
      for (const [el, prev] of inertRecords.entries()) {
        el.inert = prev.inert;
        if (prev.ariaHidden === null) {
          el.removeAttribute("aria-hidden");
        } else {
          el.setAttribute("aria-hidden", prev.ariaHidden);
        }
      }
      inertRecords.clear();
    }

    function isolateDrawerBackground(activePanel) {
      restoreBackgroundInert();
      if (!activePanel) return;
      let current = activePanel;
      while (current && current !== document.body && current.parentElement) {
        const parent = current.parentElement;
        for (const sibling of Array.from(parent.children || [])) {
          if (
            sibling === current ||
            sibling === backdrop ||
            NON_INERT_TAGS.has(sibling.tagName)
          ) {
            continue;
          }
          if (!inertRecords.has(sibling)) {
            inertRecords.set(sibling, {
              inert: Boolean(sibling.inert),
              ariaHidden: sibling.getAttribute("aria-hidden"),
            });
          }
          sibling.inert = true;
          sibling.setAttribute("aria-hidden", "true");
        }
        current = parent;
      }
    }

    function syncBackdrop() {
      const activePanel = getActiveDrawerPanel();
      const anyOpen = Boolean(activePanel);
      backdrop.hidden = !anyOpen;
      document.body.classList.toggle("has-admin-drawer-open", anyOpen);
      isolateDrawerBackground(activePanel);
    }

    function setDrawerState(kind, open, { restoreFocus = false } = {}) {
      const isFilter = kind === "filter";
      const panel = isFilter ? filterPanel : navSidebar;
      const toggle = isFilter ? filterToggle : navToggle;
      if (!panel) return;

      const attrName = isFilter ? "adminFilterOpen" : "adminNavOpen";
      if (open) {
        // Close the other drawer first so two drawers never overlap.
        const otherKind = isFilter ? "nav" : "filter";
        if (root.dataset[isFilter ? "adminNavOpen" : "adminFilterOpen"] === "true") {
          setDrawerState(otherKind, false);
        }
        lastLauncher = toggle || document.activeElement;
        root.dataset[attrName] = "true";
        panel.classList.add("is-drawer-open");
        panel.setAttribute("role", "dialog");
        panel.setAttribute("aria-modal", "true");
        if (!panel.hasAttribute("tabindex")) {
          panel.setAttribute("tabindex", "-1");
        }
        toggle?.setAttribute("aria-expanded", "true");
        syncBackdrop();
        const focusables = getFocusableControls(panel);
        const firstTarget = focusables[0] || panel;
        firstTarget?.focus({ preventScroll: true });
      } else {
        delete root.dataset[attrName];
        panel.classList.remove("is-drawer-open");
        panel.removeAttribute("role");
        panel.removeAttribute("aria-modal");
        toggle?.setAttribute("aria-expanded", "false");
        syncBackdrop();
        if (restoreFocus && lastLauncher && typeof lastLauncher.focus === "function") {
          lastLauncher.focus({ preventScroll: true });
          lastLauncher = null;
        }
      }
    }

    function closeAllDrawers(options = {}) {
      if (root.dataset.adminFilterOpen === "true") {
        setDrawerState("filter", false, options);
      }
      if (root.dataset.adminNavOpen === "true") {
        setDrawerState("nav", false, options);
      }
      restoreBackgroundInert();
    }

    filterToggle?.addEventListener("click", (event) => {
      event.preventDefault();
      const willOpen = root.dataset.adminFilterOpen !== "true";
      setDrawerState("filter", willOpen, { restoreFocus: !willOpen });
    });

    navToggle?.addEventListener("click", (event) => {
      if (window.matchMedia && window.matchMedia(DESKTOP_MEDIA).matches) return;
      event.preventDefault();
      const willOpen = root.dataset.adminNavOpen !== "true";
      setDrawerState("nav", willOpen, { restoreFocus: !willOpen });
    });

    backdrop.addEventListener("click", () => {
      closeAllDrawers({ restoreFocus: true });
    });

    document.addEventListener("click", (event) => {
      const closeBtn = event.target.closest("[data-admin-drawer-close]");
      if (!closeBtn) return;
      event.preventDefault();
      closeAllDrawers({ restoreFocus: true });
    });

    document.addEventListener("keydown", (event) => {
      const activePanel = getActiveDrawerPanel();
      if (!activePanel) return;

      if (event.key === "Escape") {
        event.preventDefault();
        closeAllDrawers({ restoreFocus: true });
        return;
      }

      if (event.key === "Tab") {
        const focusables = getFocusableControls(activePanel);
        if (focusables.length === 0) {
          event.preventDefault();
          activePanel.focus({ preventScroll: true });
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const current = document.activeElement;
        const inside = activePanel.contains(current);
        if (event.shiftKey) {
          if (!inside || current === first || current === activePanel) {
            event.preventDefault();
            last.focus({ preventScroll: true });
          }
        } else if (!inside || current === last) {
          event.preventDefault();
          first.focus({ preventScroll: true });
        }
      }
    });

    if (window.matchMedia) {
      const desktopQuery = window.matchMedia(DESKTOP_MEDIA);
      const onDesktopChange = (e) => {
        if (e.matches) closeAllDrawers();
      };
      if (desktopQuery.addEventListener) {
        desktopQuery.addEventListener("change", onDesktopChange);
      } else if (desktopQuery.addListener) {
        desktopQuery.addListener(onDesktopChange);
      }
    }
  }

  markWideFormRows();
  initResponsiveDrawers();
})();
