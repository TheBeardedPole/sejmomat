// @ts-check
// The search page (templates/search.html; series sejmomat-szukaj-ux): Pagefind's index read through its own script
// (pagefind/pagefind.js), the best hit first as a card (a vote's or a law's result with the majority's tick, from the
// meta of templates/_index_meta.html), the rest by kind; filters by kind, period (the latest sitting, or months) and
// order (best match or newest; pages without a date are left out of the newest). The words and filters live in the
// address (?q=&rodzaj=&okres=&od=&do=&sort=), so a search can be linked and the back button works.
(() => {
  const box = /** @type {HTMLElement | null} */ (document.getElementById("search"));
  if (!box) return;
  const el = SM.el;   // static/sm.js
  const L = JSON.parse(box.dataset.labels || "{}");
  const form = /** @type {HTMLFormElement} */ (box.querySelector(".srch-form"));
  const input = /** @type {HTMLInputElement} */ (box.querySelector("#srch-q"));
  const bar = /** @type {HTMLElement} */ (box.querySelector(".srch-filters"));
  const out = /** @type {HTMLElement} */ (box.querySelector(".srch-out"));
  const latest = box.dataset.latest || "";
  const KINDS = ["Ustawy", "Głosowania", "Druki", "Posłowie", "Kluby", "Komisje", "Weta"];
  const SHOWN = 5, LOADED = 80;

  /** @type {any} */
  let pagefind = null;
  const load = async () => {
    if (pagefind) return pagefind;
    const url = new URL(box.dataset.pagefind || "", location.href).href;
    pagefind = await import(url);
    await pagefind.options({ baseUrl: new URL(box.dataset.siteRoot || "/", location.href).pathname, excerptLength: 24 });
    await pagefind.init();
    return pagefind;
  };

  // ---- the state, kept in the address
  const params = () => new URLSearchParams(location.search);
  /** @returns {{ q: string, kind: string, period: string, from: string, to: string, sort: string }} */
  const read = () => {
    const p = params();
    return { q: (p.get("q") || "").trim(), kind: p.get("rodzaj") || "", period: p.get("okres") || "", from: p.get("od") || "",
      to: p.get("do") || "", sort: p.get("sort") === "data" ? "data" : "" };
  };
  let state = read();
  /** @param {Partial<typeof state>} change */
  const set = (change) => {
    state = { ...state, ...change };
    const p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.kind) p.set("rodzaj", state.kind);
    if (state.period) p.set("okres", state.period);
    if (state.period === "miesiace") { if (state.from) p.set("od", state.from); if (state.to) p.set("do", state.to); }
    if (state.sort) p.set("sort", state.sort);
    history.pushState(null, "", `${location.pathname}${p.size ? `?${p}` : ""}`);
    run();
  };
  addEventListener("popstate", () => { state = read(); run(); });
  form.addEventListener("submit", (e) => { e.preventDefault(); set({ q: input.value.trim() }); });

  /** @type {string[]} */
  let months = [];
  const monthName = (/** @type {string} */ ym) => `${L.months[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}`;
  /** the filters Pagefind is given, from the state (kind left out when asked) */
  const filtersOf = (withKind = true) => {
    /** @type {Record<string, any>} */
    const f = {};
    if (withKind && state.kind) f.rodzaj = state.kind;
    if (state.period === "ostatnie" && latest) f.posiedzenie = latest;
    if (state.period === "miesiace") {
      const a = state.from || months[0], b = state.to || months[months.length - 1];
      f.miesiac = { any: months.filter((m) => m >= a && m <= b) };
    }
    return f;
  };

  // ---- the filters' row: kinds with counts, the period, the order
  /** @param {Record<string, number>} counts */
  const drawFilters = (counts) => {
    const chip = (/** @type {string} */ value, /** @type {string} */ label, /** @type {number | null} */ n) => {
      const b = el("button", { type: "button", className: "toggle-chip" }, label, n === null ? null : el("span", { className: "srch-n", textContent: String(n) }));
      b.setAttribute("aria-pressed", String(state.kind === value));
      b.addEventListener("click", () => set({ kind: value }));
      return b;
    };
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    const kinds = el("div", { className: "srch-kinds", role: "group", ariaLabel: L.kind },
      chip("", L.all, total), KINDS.filter((k) => counts[k] || state.kind === k).map((k) => chip(k, L.kinds[k] || k, counts[k] || 0)));
    const period = el("select", { ariaLabel: L.period },
      el("option", { value: "", textContent: L.term }),
      latest ? el("option", { value: "ostatnie", textContent: SM.fill(L.latest, { n: latest }) }) : null,
      el("option", { value: "miesiace", textContent: L.range }));
    period.value = state.period;
    period.addEventListener("change", () => set({ period: period.value }));
    const monthSelect = (/** @type {string} */ value, /** @type {string} */ label, /** @type {(v: string) => void} */ on) => {
      const s = el("select", { ariaLabel: label }, months.map((m) => el("option", { value: m, textContent: monthName(m) })));
      s.value = value;
      s.addEventListener("change", () => on(s.value));
      return s;
    };
    const range = state.period === "miesiace" && months.length ? el("span", { className: "srch-range" },
      `${L.from} `, monthSelect(state.from || months[0], L.from, (v) => set({ from: v })),
      ` ${L.to} `, monthSelect(state.to || months[months.length - 1], L.to, (v) => set({ to: v }))) : null;
    const order = el("select", { ariaLabel: L.order },
      el("option", { value: "", textContent: L.best }), el("option", { value: "data", textContent: L.newest }));
    order.value = state.sort;
    order.addEventListener("change", () => set({ sort: order.value }));
    bar.replaceChildren(el("div", { className: "srch-bar" }, kinds, el("div", { className: "srch-more" },
      el("label", {}, el("span", { className: "muted small", textContent: L.period }), period), range,
      el("label", {}, el("span", { className: "muted small", textContent: L.order }), order)),
      state.sort === "data" ? el("p", { className: "muted small", textContent: L.newestNote }) : null));
    bar.hidden = false;
  };

  // ---- a result: Pagefind's excerpt has <mark> around the words found; nothing else of its markup is kept
  const excerpt = (/** @type {string} */ html) => {
    const p = el("p", { className: "srch-excerpt" });
    for (const [i, part] of html.split(/<\/?mark>/).entries()) {
      const text = part.replace(/<[^>]*>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
      p.append(i % 2 ? el("mark", { textContent: text }) : text);
    }
    return p;
  };
  const day = (/** @type {string} */ iso) => new Intl.DateTimeFormat(document.documentElement.lang === "en" ? "en-GB" : "pl",
    { day: "numeric", month: "long", year: "numeric" }).format(new Date(`${iso}T12:00:00`));
  // the result bar of templates/_frame.html result_bar, from a page's meta
  const resultBar = (/** @type {Record<string, string>} */ m) => {
    const n = { Y: Number(m.za), N: Number(m.przeciw), A: Number(m.wstrz), X: Number(m.nieob) || 0 };
    const total = n.Y + n.N + n.A + n.X, need = Number(m.prog) || 0;
    return el("div", { className: "rbar" },
      el("ul", { className: "rbar-nums" }, ["Y", "N", "A", "X"].map((c) => el("li", { className: c }, el("b", { textContent: String(n[c]) }), L.votes[c]))),
      el("div", { className: "rbar-track", ariaHidden: "true" },
        el("div", { className: "rbar-bar" }, ["Y", "N", "A", "X"].filter((c) => n[c]).map((c) => el("i", { className: c, style: `flex:${n[c]}` }))),
        total && need ? el("i", { className: "rbar-tick", style: `left:${((need / total) * 100).toFixed(1)}%` }) : null),
      need ? el("p", { className: "rbar-need", textContent: SM.fill(L.need, { n: need }) }) : null);
  };
  /** @param {any} r @param {boolean} big */
  const item = (r, big) => {
    const m = r.meta || {};
    const head = el("p", { className: "srch-meta muted small" },
      m.rodzaj ? el("span", { className: "badge", textContent: L.kinds[m.rodzaj] || m.rodzaj }) : null,
      m.data ? ` ${day(m.data)}` : null,
      m.wynik ? [" · ", el("span", { className: `srch-out-${m.klasa || ""}`, textContent: m.wynik })] : null);
    return el(big ? "article" : "li", { className: big ? "card srch-top" : "srch-row" },
      big ? el("p", { className: "k", textContent: L.top }) : null,
      head,
      el(big ? "h2" : "h3", { className: "srch-title" }, el("a", { href: r.url, textContent: m.title || r.url })),
      excerpt(r.excerpt || ""),
      big && m.za !== undefined ? resultBar(m) : null);
  };

  /** does a result hold one of the query's words (or another form of it: the same beginning, up to its last 2 letters)
   * @param {string} q @param {any} r */
  const hits = (q, r) => {
    const marked = [...String(r.excerpt || "").matchAll(/<mark>(.*?)<\/mark>/g)].map((m) => m[1]).join(" ");
    const words = SM.fold(`${r.meta?.title || ""} ${marked}`).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    return SM.fold(q).split(/[^\p{L}\p{N}]+/u).filter(Boolean).some((w) => {
      const stem = w.length > 5 ? w.slice(0, -2) : w.length > 3 ? w.slice(0, -1) : w;
      return words.some((x) => x.startsWith(stem));
    });
  };

  const TITLE = document.title;
  let ticket = 0;
  const run = async () => {
    const mine = ++ticket;
    input.value = state.q;
    document.title = state.q ? `${state.q} · ${TITLE}` : TITLE;
    if (!state.q && !state.kind && !state.period) {
      bar.hidden = true;
      out.replaceChildren(el("p", { className: "muted" }, L.start), el("p", { className: "muted small" }, L.palette));
      return;
    }
    out.replaceChildren(el("p", { className: "muted" }, L.loading));
    let pf;
    try {
      pf = await load();
    } catch {
      out.replaceChildren(el("p", { className: "muted" }, L.missing));
      return;
    }
    if (!months.length) months = Object.keys((await pf.filters()).miesiac || {}).sort();
    const sort = state.sort === "data" ? { data: "desc" } : undefined;
    const q = state.q || null;
    // counts per kind without the kind filter, then the results with it
    const all = await pf.search(q, { filters: filtersOf(false), sort });
    const found = state.kind ? await pf.search(q, { filters: filtersOf(true), sort }) : all;
    if (mine !== ticket || !all || !found) return;
    drawFilters(all.totalFilters?.rodzaj || {});
    const n = found.results.length;
    if (!n) {
      out.replaceChildren(el("p", { className: "srch-count muted" }, SM.count(0, L.results)), el("p", {}, L.none));
      return;
    }
    const data = await Promise.all(found.results.slice(0, LOADED).map((/** @type {any} */ r) => r.data()));
    if (mine !== ticket) return;
    // Pagefind falls back on words that only begin like the query: then say so, with no best hit
    const near = q !== null && !data.some((r) => hits(q, r));
    const parts = [near ? el("p", { className: "srch-count" }, SM.fill(L.near, { q })) : el("p", { className: "srch-count muted" }, SM.count(n, L.results))];
    if (near) {
      parts.push(el("ol", { className: "srch-list" }, data.slice(0, SHOWN).map((r) => item(r, false))));
      out.replaceChildren(...parts);
      return;
    }
    if (state.sort === "data") {
      parts.push(el("ol", { className: "srch-list" }, data.map((r) => item(r, false))));
    } else {
      // the best hit, then the rest by kind, each kind's first few with the rest folded
      parts.push(item(data[0], true));
      /** @type {Map<string, any[]>} */
      const groups = new Map();
      for (const r of data.slice(1)) {
        const k = KINDS.includes(r.meta?.rodzaj) ? r.meta.rodzaj : "";
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k)?.push(r);
      }
      for (const k of [...KINDS, ""]) {
        const list = groups.get(k);
        if (!list) continue;
        const ol = el("ol", { className: "srch-list" }, list.slice(0, SHOWN).map((r) => item(r, false)));
        const rest = list.length > SHOWN ? el("button", { type: "button", className: "btn2 srch-all", textContent: SM.fill(L.more, { n: list.length }) }) : null;
        rest?.addEventListener("click", () => { ol.replaceChildren(...list.map((r) => item(r, false))); rest.remove(); });
        parts.push(el("section", { className: "srch-group" }, el("h2", { className: "srch-gh" }, L.kinds[k] || k, el("span", { className: "count", textContent: ` ${list.length}` })), ol, rest));
      }
    }
    if (n > LOADED) parts.push(el("p", { className: "muted small" }, SM.fill(L.truncated, { n: LOADED })));
    out.replaceChildren(...parts);
  };
  run();
})();
