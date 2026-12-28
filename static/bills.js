// @ts-check
// The bills list (templates/bills.html): narrow the rows by stage (the chips, each with its count) and by words in
// a bill's name or title (folded as the site's search: SM.fold). Without the script every row shows.
(() => {
  "use strict";
  const w = /** @type {any} */ (window);
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-bills-filter]"));
  const table = document.querySelector("table.bls");
  if (!box || !table) return;
  box.hidden = false;
  const q = /** @type {HTMLInputElement} */ (box.querySelector("[data-q]"));
  const count = /** @type {HTMLElement} */ (box.querySelector("[data-count]"));
  const chips = /** @type {HTMLButtonElement[]} */ ([...box.querySelectorAll("button[data-stage]")]);
  const rows = /** @type {HTMLTableRowElement[]} */ ([...table.querySelectorAll("tbody tr")]);
  const text = new Map(rows.map((r) => [r, w.SM.fold(r.cells[0].textContent || "")]));
  let stage = "";

  function apply() {
    const words = w.SM.fold(q.value).split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const r of rows) {
      const ok = (!stage || r.dataset.stage === stage) && words.every((/** @type {string} */ x) => (text.get(r) || "").includes(x));
      r.hidden = !ok;
      if (ok) shown++;
    }
    count.textContent = shown === rows.length ? "" : w.SM.fill(w.gettext("Pokazano {n} z {all}"), { n: shown, all: rows.length });
  }
  for (const c of chips) {
    c.addEventListener("click", () => {
      stage = c.dataset.stage || "";
      for (const x of chips) { x.classList.toggle("on", x === c); x.setAttribute("aria-pressed", String(x === c)); }
      apply();
    });
  }
  q.addEventListener("input", apply);
})();
