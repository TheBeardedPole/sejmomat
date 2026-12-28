// @ts-check
// The list of every interpellation and written question (templates/questions_list.html): the newest year's file
// first (dane/pytania/rok-YYYY.json, sejmomat/build.py _write_question_files), the older ones after it; filters in a
// column beside the list, each value with the count it would give with the other groups as they are (a group's own
// values are alternatives, groups narrow each other); a search over titles, recipients and numbers. The rows are
// static/questions.js's (SM_Q.row). An address ending #i-<kind>-<number> shows that question first, opened.
(function () {
  "use strict";
  const root = /** @type {HTMLElement | null} */ (document.querySelector("[data-q-all]"));
  const Q = /** @type {any} */ (window).SM_Q;
  if (!root || !Q) return;
  const el = SM.el;
  /** @type {Record<string, any>} */
  const L = JSON.parse(root.dataset.labels || "{}");
  /** @type {Record<string, any>} */
  const U = JSON.parse(root.dataset.ui || "{}");
  const $ = (/** @type {string} */ s) => /** @type {HTMLElement} */ (root.querySelector(s));
  const filtersBox = $("[data-q-filters]"), results = $("[data-q-results]"), countBox = $("[data-q-count]");
  const search = /** @type {HTMLInputElement} */ ($("[data-q-search]"));
  const moreBox = $("[data-q-more-box]"), more = /** @type {HTMLButtonElement} */ ($("[data-q-more]"));
  const pinned = $("[data-q-pinned]"), fcount = $("[data-q-fcount]"), fbox = /** @type {HTMLDetailsElement} */ ($(".ql-fbox"));
  const PAGE = 50;
  const names = Q.namesFrom(L.names);
  const C = /** @type {any} */ (window).SM_CLUBS;

  /** @typedef {{ q: any, year: string, text?: string }} Item */
  /** @type {Item[]} */
  const items = [];
  /** @type {Record<string, any>} */
  let index = {};
  let shown = PAGE;

  // the groups: their values from an item, their labels and their order
  /** @type {{ id: string, label: string, of: (it: Item) => string[], name: (v: string) => string, order?: string[], cut?: number }[]} */
  const groups = [
    { id: "state", label: U.state, of: (it) => [it.q.s], name: (v) => L.states[v] },
    { id: "kind", label: U.kind, of: (it) => [it.q.k], name: (v) => U[v] },
    { id: "year", label: U.year, of: (it) => [it.year], name: (v) => v === "0000" ? "?" : v },
    { id: "to", label: U.to, of: (it) => it.q.to, name: (v) => Q.shortRecipient(v), cut: 8 },
    { id: "club", label: U.club, of: (it) => it.q.c.length ? it.q.c : ["niez."], name: (v) => v === "niez." ? U.noClub : (C ? C.label(v) : v) },
  ];
  /** @type {Record<string, Set<string>>} */
  const picked = Object.fromEntries(groups.map((g) => [g.id, new Set()]));
  /** @type {Record<string, boolean>} */
  const expanded = {};

  /** @param {Item} it @param {string} [except] whether the item passes every group but `except` */
  const passes = (it, except) => groups.every((g) => g.id === except || !picked[g.id].size || g.of(it).some((v) => picked[g.id].has(v)));
  /** @param {Item} it */
  const matches = (it, words = SM.fold(search.value.trim()).split(/\s+/).filter(Boolean)) => {
    if (!words.length) return true;
    it.text ??= SM.fold(`${it.q.t} ${it.q.to.join(" ")} ${it.q.toShort.join(" ")} ${it.q.n}`);
    return words.every((w) => /** @type {string} */ (it.text).includes(w));
  };

  function drawFilters() {
    const words = SM.fold(search.value.trim()).split(/\s+/).filter(Boolean);
    const base = items.filter((it) => matches(it, words));
    const boxes = groups.map((g) => {
      /** @type {Map<string, number>} */
      const counts = new Map();
      for (const it of base) if (passes(it, g.id)) for (const v of g.of(it)) counts.set(v, (counts.get(v) || 0) + 1);
      // every value the data has, even at 0 with these filters
      const all = new Set(items.flatMap((it) => g.of(it)));
      let values = [...all];
      if (g.id === "state") values = L.statesOrder || Object.keys(L.states);
      else if (g.id === "year") values.sort().reverse();
      else if (g.id === "kind") values = ["int", "zap"];
      else values.sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0) || a.localeCompare(b, "pl"));
      const cut = g.cut && !expanded[g.id] ? values.filter((v, i) => i < /** @type {number} */ (g.cut) || picked[g.id].has(v)) : values;
      return el("fieldset", { className: "ql-group" }, el("legend", { textContent: g.label }),
        cut.map((v) => el("label", { className: `ql-opt${picked[g.id].has(v) ? " on" : ""}${g.id === "state" ? ` qs-${v}` : ""}` },
          el("input", { type: "checkbox", checked: picked[g.id].has(v), onchange: () => {
            if (picked[g.id].has(v)) picked[g.id].delete(v); else picked[g.id].add(v);
            shown = PAGE; draw();
          } }),
          g.id === "state" ? el("i", { className: `ql-sw qs-${v}` }) : null,
          el("span", { className: "ql-name", textContent: g.name(v), lang: g.id === "to" ? "pl" : "" }),
          el("span", { className: "ql-n", textContent: String(counts.get(v) || 0) }))),
        g.cut && values.length > g.cut ? el("button", { type: "button", className: "ql-toggle", textContent: expanded[g.id] ? U.fewerTo : U.allTo,
          onclick: () => { expanded[g.id] = !expanded[g.id]; drawFilters(); } }) : null);
    });
    const any = groups.some((g) => picked[g.id].size) || words.length;
    filtersBox.replaceChildren(...boxes);
    if (any) filtersBox.append(el("button", { type: "button", className: "ql-clear", textContent: U.clear, onclick: () => {
      for (const g of groups) picked[g.id].clear();
      search.value = ""; shown = PAGE; draw();
    } }));
    const n = groups.reduce((s, g) => s + picked[g.id].size, 0);
    fcount.textContent = n ? `(${n})` : "";
  }

  function draw() {
    const words = SM.fold(search.value.trim()).split(/\s+/).filter(Boolean);
    const found = items.filter((it) => passes(it) && matches(it, words));
    const num = new Intl.NumberFormat(L.lang === "en" ? "en-US" : "pl");
    countBox.textContent = `${SM.fill(SM.plural(found.length, U.found), { n: num.format(found.length) })} ${U.of} ${num.format(index.count ?? items.length)}`;
    results.replaceChildren(...found.slice(0, shown).map((it) => Q.row(it.q, L, { names })));
    if (!found.length) results.append(el("p", { className: "muted", textContent: U.none }));
    moreBox.hidden = found.length <= shown;
    more.textContent = `${U.more} (${Math.min(PAGE, found.length - shown)})`;
    drawFilters();
  }

  /** @param {Record<string, any>} file @param {string} year */
  function add(file, year) {
    for (const r of file.q) {
      const [k, n, d, rc, se, t, to, f, c, s, days, ld, an, rp] = r;
      const kind = k ? "zap" : "int";
      items.push({ year, q: { k: kind, n, d, rc, se, t, to: to.map((/** @type {number} */ i) => file.to[i]), toShort: to.map((/** @type {number} */ i) => file.short[i]),
        f, c, s: index.states[s], days, ld, an, rp: rp.map((/** @type {[string, number, number]} */ x) => [x[0], file.who[x[1]], x[2]]),
        w: String(index.web).replace("{k}", kind).replace("{n}", String(n)) } });
    }
    items.sort((a, b) => String(b.q.d || "").localeCompare(String(a.q.d || "")) || b.q.n - a.q.n);
  }

  // the question the address names, shown first and opened
  function pin() {
    const m = location.hash.match(/^#i-(int|zap)-(\d+)$/);
    if (!m) { pinned.replaceChildren(); return true; }
    const it = items.find((x) => x.q.k === m[1] && x.q.n === Number(m[2]));
    if (!it) return false;
    const row = Q.row(it.q, L, { names });
    row.removeAttribute("id");
    row.open = true;
    pinned.replaceChildren(el("section", { className: "ql-pinned", id: `i-${m[1]}-${m[2]}` }, el("h2", { textContent: U.pinned }), row,
      el("button", { type: "button", className: "ql-clear", textContent: U.showAll, onclick: () => {
        history.replaceState(null, "", location.pathname + location.search); pinned.replaceChildren();
      } })));
    pinned.scrollIntoView({ block: "start" });
    return true;
  }

  more.addEventListener("click", () => { shown += PAGE; draw(); });
  let timer = 0;
  search.addEventListener("input", () => { clearTimeout(timer); timer = window.setTimeout(() => { shown = PAGE; draw(); }, 150); });
  window.addEventListener("hashchange", () => { if (!pin()) pinned.replaceChildren(el("p", { className: "muted", textContent: U.missing })); });
  // the column of filters folds into a button on a phone
  const narrow = window.matchMedia("(max-width: 47.5em)");
  const fold = () => { fbox.open = !narrow.matches; };
  fold();
  narrow.addEventListener("change", fold);

  results.replaceChildren(el("p", { className: "muted", textContent: U.loading }));
  SM.json(root.dataset.index || "").then(async (ix) => {
    index = ix;
    L.statesOrder = ix.states;
    const base = (root.dataset.index || "").replace(/indeks\.json$/, "");
    const [first, ...rest] = ix.years;
    add(await SM.json(`${base}rok-${first}.json`), first);
    search.disabled = false;
    let found = pin();
    draw();
    if (rest.length) {
      countBox.textContent += ` · ${U.loadingRest}`;
      const files = await Promise.all(rest.map((/** @type {string} */ y) => SM.json(`${base}rok-${y}.json`)));
      files.forEach((f, i) => add(f, rest[i]));
      if (!found) found = pin();
      draw();
    }
    if (!found) pinned.replaceChildren(el("p", { className: "muted", textContent: U.missing }));
  }).catch(() => { results.replaceChildren(el("p", { className: "muted", textContent: U.failed })); });
})();
