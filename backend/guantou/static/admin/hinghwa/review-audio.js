(() => {
  "use strict";

  // Native media events do not bubble. Capturing also covers newly added inlines.
  document.addEventListener("play", ({ target }) => {
    if (!(target instanceof HTMLAudioElement)) return;
    for (const audio of document.querySelectorAll("audio")) {
      if (audio !== target && !audio.paused) audio.pause();
    }
  }, true);

  // Never turn the admin's related-object popup or a change form into a queue.
  if (document.body.classList.contains("popup")) return;
  const rowSelector = document.body.matches(".app-guantou.model-recording.change-list")
    ? "#result_list > tbody > tr"
    : "[data-review-audio-row]";
  const container = document.querySelector(rowSelector)?.closest(".station-queue, .results");
  if (!container || !container.querySelector("audio")) return;

  const controls = [
    "input", "textarea", "select", "button", "a", "label", "summary", "audio", "video",
    "[contenteditable]", "[role=button]", "[role=link]", "[role=textbox]",
    "[role=combobox]", "[role=slider]", ".select2-container", ".el-select",
  ].join(",");
  const overlays = [
    "dialog[open]", "[popover]", "[aria-modal=true]", "[role=dialog]", "[role=alertdialog]",
    ".el-dialog__wrapper", ".el-message-box__wrapper", ".el-drawer__wrapper",
    ".el-select-dropdown", ".el-dropdown-menu", ".el-popover", ".select2-dropdown",
  ].join(",");
  const visible = (element) => {
    if (element.closest("[hidden], [inert], [aria-hidden=true]")) return false;
    if (element.checkVisibility) {
      return element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
    }
    return element.getClientRects().length && getComputedStyle(element).visibility === "visible";
  };
  const rows = () => Array.from(document.querySelectorAll(rowSelector)).filter(visible);
  const hint = document.createElement("div");
  hint.className = "review-audio-hint";
  hint.setAttribute("role", "status");
  const shortcuts = "J / K 或 ↓ / ↑ 切行　空格试听或暂停";
  hint.textContent = shortcuts;
  container.before(hint);

  let current;
  function select(row, focus = false) {
    if (!row) return;
    current?.classList.remove("review-audio-current");
    current?.removeAttribute("aria-current");
    current = row;
    current.classList.add("review-audio-current");
    current.setAttribute("aria-current", "true");
    hint.textContent = shortcuts;
    if (focus) {
      current.tabIndex = -1;
      current.focus({ preventScroll: true });
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      current.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reduced ? "auto" : "smooth" });
    }
  }
  select(rows()[0]);
  container.addEventListener("click", ({ target }) => select(target.closest(rowSelector)));
  container.addEventListener("play", ({ target }) => select(target.closest(rowSelector)), true);

  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey ||
        event.altKey || event.shiftKey || document.hidden) return;
    const key = event.key.toLowerCase();
    const delta = { j: 1, k: -1, arrowdown: 1, arrowup: -1 }[key];
    if (!delta && key !== " ") return;
    if (event.target.closest(controls) || document.activeElement?.closest(controls) ||
        Array.from(document.querySelectorAll(overlays)).some(visible)) return;
    const list = rows();
    if (!list.length) return;
    const index = list.indexOf(current);
    if (delta) {
      event.preventDefault();
      const next = index < 0 && delta < 0 ? list.length - 1 : index + delta;
      select(list[Math.min(list.length - 1, Math.max(0, next))], true);
      return;
    }
    if (index < 0) select(list[0]);
    const audio = Array.from(current.querySelectorAll("audio")).find(visible);
    if (!audio) return;
    event.preventDefault();
    if (event.repeat) return;
    if (!audio.paused) {
      audio.pause();
      return;
    }
    audio.play()?.catch((error) => {
      if (error.name !== "AbortError" && current.contains(audio)) {
        hint.textContent = "当前录音暂时无法试听，可切到下一条";
      }
    });
  });
})();
