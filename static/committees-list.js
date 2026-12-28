// @ts-check
// The meetings list of a committee page (templates/committee.html, "Posiedzenia"): the search box, the pills of kinds
// and the pills of years work together. A row stays when it has every word typed, the kind picked and the year picked;
// the heading of a bill or of a year goes when none of its rows stays, and the count says how many of how many.
(function () {
  "use strict";
  const wrap = document.querySelector("[data-km-list]");
  if (!wrap) return;
  const search = /** @type {HTMLInputElement | null} */ (wrap.querySelector("[data-km-search]"));
  const count = wrap.querySelector("[data-km-count]");
  const empty = /** @type {HTMLElement | null} */ (wrap.querySelector("[data-km-empty]"));
  const rows = /** @type {HTMLElement[]} */ ([...wrap.querySelectorAll("details.meeting")]);
  /** @type {WeakMap<HTMLElement, string>} */
  const texts = new WeakMap();
  const state = { words: /** @type {string[]} */ ([]), kind: "", year: "" };

  /** A set of pills picks one value of a field, a second click lets it go (the "all" pill, with an empty value, resets).
   * @param {string} field "kind" or "year" */
  const pills = (field) => /** @type {HTMLButtonElement[]} */ ([...wrap.querySelectorAll(`button[data-${field}]`)]);

  const apply = () => {
    let shown = 0;
    for (const row of rows) {
      let text = texts.get(row);
      if (text === undefined) { text = SM.fold(row.dataset.text || row.textContent || ""); texts.set(row, text); }
      const t = text;
      const keep = state.words.every((w) => t.includes(w))
        && (!state.kind || row.dataset.kind === state.kind)
        && (!state.year || row.dataset.year === state.year);
      row.hidden = !keep;
      if (keep) shown++;
    }
    // a block of rows with none left goes with its heading: a bill's section, a year's rows and its heading
    for (const block of wrap.querySelectorAll(".km-rows, .km-case")) {
      const any = !!block.querySelector("details.meeting:not([hidden])");
      /** @type {HTMLElement} */ (block).hidden = !any;
      const before = block.previousElementSibling;
      if (before && before.classList.contains("km-year")) /** @type {HTMLElement} */ (before).hidden = !any;
    }
    const active = state.words.length > 0 || !!state.kind || !!state.year;
    if (count) count.textContent = active ? `${shown} / ${rows.length}` : "";
    if (empty) empty.hidden = shown > 0;
    for (const b of pills("kind")) b.setAttribute("aria-pressed", String((b.dataset.kind || "") === state.kind));
    for (const b of pills("year")) b.setAttribute("aria-pressed", String(b.dataset.year === state.year));
  };

  search?.addEventListener("input", () => {
    state.words = SM.fold(search.value.trim()).split(/\s+/).filter(Boolean);
    apply();
  });
  wrap.addEventListener("click", (e) => {
    const b = /** @type {HTMLElement} */ (e.target).closest("button[data-kind], button[data-year]");
    if (!(b instanceof HTMLButtonElement)) return;
    if ("kind" in b.dataset) state.kind = state.kind === b.dataset.kind ? "" : b.dataset.kind || "";
    else state.year = state.year === b.dataset.year ? "" : b.dataset.year || "";
    apply();
  });
  // a link to a row that is filtered out (a bill page's address, "#posiedzenie-N") clears the filters so it can open
  const reveal = () => {
    const target = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
    if (target && target.hidden) { state.words = []; state.kind = ""; state.year = ""; if (search) search.value = ""; apply(); }
  };
  window.addEventListener("hashchange", reveal);
  reveal();
})();
