// @ts-check
// The page's action panels (templates/_follow.html: Obserwuj, Cytuj, Osadź): one open at a time, closed by Escape
// or a click outside; a "Kopiuj" button copies the field beside it and says so for a moment.
(function () {
  "use strict";
  if (/** @type {any} */ (window).SM_ACTIONS) return;   // the partial may be included more than once
  /** @type {any} */ (window).SM_ACTIONS = true;
  const gettext = /** @type {(s: string) => string} */ (/** @type {any} */ (window).gettext || ((s) => s));

  /** @returns {HTMLDetailsElement[]} */
  const panels = () => Array.from(document.querySelectorAll("details.pg-act"));

  document.addEventListener("toggle", (e) => {
    const d = /** @type {HTMLDetailsElement} */ (e.target);
    if (!(d instanceof HTMLDetailsElement) || !d.classList.contains("pg-act") || !d.open) return;
    for (const other of panels()) if (other !== d) other.open = false;
  }, true);
  document.addEventListener("click", (e) => {
    const t = /** @type {Element} */ (e.target);
    for (const d of panels()) if (d.open && !d.contains(t)) d.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    for (const d of panels()) if (d.open) { d.open = false; d.querySelector("summary")?.focus(); }
  });

  document.addEventListener("click", async (e) => {
    const btn = /** @type {HTMLButtonElement | null} */ (/** @type {Element} */ (e.target).closest("[data-copy]"));
    if (!btn) return;
    const field = /** @type {HTMLInputElement | HTMLTextAreaElement | null} */ (btn.parentElement?.querySelector("input, textarea"));
    if (!field) return;
    const label = btn.textContent;
    try {
      await navigator.clipboard.writeText(field.value);
      btn.textContent = gettext("Skopiowano");
    } catch {
      field.select();   // the reader copies it by hand
      btn.textContent = gettext("Zaznaczone: skopiuj");
    }
    setTimeout(() => { btn.textContent = label; }, 1800);
  });
})();
