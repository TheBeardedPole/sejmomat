// @ts-check
// The list of amendment votes (poprawki.html, skuteczne-poprawki.html, poprawki/<club>.html): every row comes from
// dane/poprawki.json (sejmomat/amend_list.py writes it; its row keys are described there). The page already holds the
// first rows as HTML, in the markup this script writes too (templates/_amend_list.html); the script draws them again
// from the data, and the rest 50 at a time as the reader nears the end. Filters sit in a column beside the list (a
// sheet from the bottom on a phone), each value with the count it would give with the other groups as they are; sorting
// and grouping (by bill, by sitting, by proposer, clubs in the site's fixed order) work on all rows, not the ones
// drawn. CSV and JSON of what the filters leave are made here, from the same data.
(function () {
  "use strict";
  const root = /** @type {HTMLElement | null} */ (document.querySelector("[data-am]"));
  if (!root) return;
  const el = SM.el;
  const C = /** @type {any} */ (window).SM_CLUBS;
  /** @type {Record<string, any>} */
  const U = JSON.parse(root.dataset.ui || "{}");
  const base = root.dataset.root || "";
  const lockClub = root.dataset.lockClub || "";
  const lockOutcome = root.dataset.lockOutcome || "";
  const PAGE = 50;
  const GROUP_KEY = "sejmomat-poprawki-grupuj";
  const $ = (/** @type {string} */ s) => /** @type {HTMLElement} */ (root.querySelector(s));
  const box = $("[data-am-rows]"), filtersBox = $("[data-am-filters]"), countBox = $("[data-am-count]");
  const search = /** @type {HTMLInputElement} */ ($("[data-am-search]"));
  const sortSel = /** @type {HTMLSelectElement} */ ($("[data-am-sort]"));
  const groupSel = /** @type {HTMLSelectElement} */ ($("[data-am-group]"));
  const moreBox = $("[data-am-end]"), sentinel = $("[data-am-sentinel]"), upBtn = $("[data-am-up]");
  const fcount = $("[data-am-fcount]");

  /** @typedef {{ s: number, n: number, d: string, k: string, c: string[], g: number, p: string, x: string, r?: number, w?: number, o: number,
   *   y: number, no: number, ab: number, nv: number, q: number, mg: number, m?: number, b?: [string, string, string, string][], u?: string,
   *   _i: number, _t?: string }} Row */
  /** @typedef {{ t: string, f: string, p: string, u: number, ai: number }} Bill */
  /** @type {Row[]} */
  let rows = [];
  /** @type {Bill[]} */
  let bills = [];
  const st = {
    q: "", against: false, sort: "newest", group: "",
    /** @type {Record<string, Set<string>>} */
    pick: { o: new Set(), k: new Set(), r: new Set(), c: new Set() },
  };
  try { st.group = localStorage.getItem(GROUP_KEY) || ""; } catch (e) { /* no storage */ }
  if (!["", "bill", "sitting", "proposer"].includes(st.group)) st.group = "";
  groupSel.value = st.group;

  const fill = SM.fill;
  /** @template {Element} T @param {T} node @param {string} name @param {string} value @returns {T} */
  const attr = (node, name, value) => { node.setAttribute(name, value); return node; };
  const num = (/** @type {number} */ n) => n.toLocaleString("pl-PL").replace(/\u202f/g, "\u00a0");
  const fmtDate = (/** @type {string} */ d) => {
    const [y, m, dd] = d.split("-").map(Number);
    return fill(U.dateFmt, { d: dd, m: U.months[m - 1], y });
  };
  /** @param {string} c */
  const clubName = (c) => U.pseudo[c] || (C ? C.label(c) : c);
  /** @param {string} c */
  const logo = (c) => (C && C.isClub(c) ? SM.clubLogo(c) : null);

  // ---------------------------------------------------------------- rows
  /** @param {Row} r */
  function resultEl(r) {
    const total = r.y + r.no + r.ab + r.nv;
    const segs = [["Y", r.y], ["N", r.no], ["A", r.ab], ["X", r.nv]];
    const many = (r.m || 1) > 1;
    const title = fill(r.k === "s" ? U.barTitleSenate : U.barTitle, { y: r.y, n: r.no, a: r.ab, q: r.q });
    const bar = el("div", { className: "rbar mini", title },
      el("div", { className: "rbar-track" },
        el("div", { className: "rbar-bar" }, segs.filter(([, n]) => n).map(([code, n]) => el("i", { className: String(code), style: /** @type {any} */ (`flex:${n}`) }))),
        total && r.q ? el("i", { className: "rbar-tick", style: /** @type {any} */ (`left:${Math.min(r.q / total * 100, 100).toFixed(1)}%`) }) : null));
    bar.querySelector(".rbar-track")?.setAttribute("aria-hidden", "true");
    /** @type {HTMLElement} */
    let sent;
    if (r.k === "s") {
      const what = r.o ? (many ? U.sejmAdoptedMany : U.sejmAdopted) : (many ? U.sejmRejectedMany : U.sejmRejected);
      const why = fill(r.o ? (many ? U.senateAdoptedMany : U.senateAdopted) : (many ? U.senateRejectedMany : U.senateRejected), { y: r.y, q: r.q });
      sent = el("p", { className: `am-sent ${r.o ? "adopted" : "rejected"}` }, el("b", {}, what), `: ${why}.`);
    } else {
      const word = many ? (r.o ? U.wAdoptedMany : U.wRejectedMany) : r.k === "m" ? (r.o ? U.wAdoptedM : U.wRejectedM) : (r.o ? U.wAdopted : U.wRejected);
      sent = el("p", { className: `am-sent ${r.o ? "adopted" : "rejected"}` }, el("b", {}, word), ` ${r.y} : ${r.no}`, r.q ? `, ${fill(U.need, { q: r.q })}` : "", ".");
    }
    return el("div", { className: "am-res" }, bar, sent);
  }

  /** @param {Row} r */
  function briefEl(r) {
    if (!r.b || !r.b.length) return null;
    return el("p", { className: "am-brief" }, el("b", {}, U.inBrief), " ",
      r.b.map(([op, where, old, nw]) => el("span", {}, fill(U[op], { where: where || U.inAct, old, new: nw }))));
  }

  /** @param {Row} r */
  function rowEl(r) {
    const b = bills[r.g];
    const shown = r.c.slice(0, 3);
    const voteUrl = `${base}glosowanie/${r.s}-${r.n}.html`;
    const names = shown.map(clubName).join(" + ") + (r.c.length > 3 ? ` +${r.c.length - 3}` : "");
    const more = el("details", { className: "am-more" },
      attr(el("summary"), "aria-label", U.expand),
      el("div", { className: "am-more-body" },
        briefEl(r),
        r.m ? el("p", { className: "muted" }, fill(U.multiNote, { n: r.m })) : null,
        el("p", { className: "am-full muted", lang: "pl" }, b.f, b.ai ? el("em", {}, ` (${U.aiTitle})`) : null),
        el("p", { className: "am-links" },
          r.u ? el("a", { href: `${base}druk/${r.u.split("#")[0]}.html#${r.u.split("#")[1]}` }, U.openCompare) : null, " ",
          el("a", { href: voteUrl }, fill(U.voting, { n: r.n })), " ",
          b.u ? el("a", { href: `${base}ustawa/${b.p}.html` }, U.billPage) : null)));
    more.dataset.s = String(r.s);
    more.dataset.n = String(r.n);
    return el("article", { className: `am-row ${r.k === "s" ? "senate" : ""} ${r.o ? "adopted" : "rejected"}` },
      el("div", { className: "am-who" }, el("span", { className: "am-logos" }, shown.map(logo)), el("b", { className: "am-whon" }, names)),
      el("div", { className: "am-main" },
        el("h3", { className: "am-bill", title: b.f, lang: "pl" }, el("a", { href: voteUrl }, b.t), r.p ? " " : null, r.p ? el("span", { className: "am-place" }, r.p) : null),
        r.x ? el("p", { className: "am-text", lang: "pl" }, r.x) : null,
        el("p", { className: "am-marks" },
          r.r ? el("span", { className: "am-rec" }, fill(U.committee, { r: r.r === 1 ? U.accept : U.reject })) : null, " ",
          r.w ? el("span", { className: "badge warn" }, U.againstBadge) : null),
        el("p", { className: "am-meta" }, `${fmtDate(r.d)} · ${fill(U.sitting, { n: r.s })}, ${U.votingNo} ${r.n}`)),
      resultEl(r), more);
  }

  // ---------------------------------------------------------------- filtering
  const baseRows = () => rows.filter((r) => (!lockClub || r.c.includes(lockClub)) && (!lockOutcome || r.o === 1));
  /** @type {Record<string, (r: Row) => string[]>} */
  const values = {
    o: (r) => [r.o ? "adopted" : "rejected"],
    k: (r) => [r.k],
    r: (r) => [r.r === 1 ? "accept" : r.r === 2 ? "reject" : "none"],
    c: (r) => r.c,
  };
  /** @param {Row} r @param {string} [except] */
  const passes = (r, except) => {
    for (const g of Object.keys(values)) {
      if (g === except || !st.pick[g].size) continue;
      if (!values[g](r).some((v) => st.pick[g].has(v))) return false;
    }
    if (st.against && !r.w && except !== "w") return false;
    return true;
  };
  /** @param {Row} r */
  const text = (r) => (r._t ??= SM.fold(`${r.x} ${bills[r.g].t} ${bills[r.g].f} ${r.p} ${r.c.map(clubName).join(" ")}`));
  /** @param {Row} r @param {string[]} words */
  const matches = (r, words) => words.every((w) => text(r).includes(w));
  const words = () => SM.fold(st.q.trim()).split(/\s+/).filter(Boolean);

  /** @type {Row[]} */
  let current = [];
  function computeCurrent() {
    const w = words();
    const out = baseRows().filter((r) => passes(r) && matches(r, w));
    /** @type {Record<string, (a: Row, b: Row) => number>} */
    const orders = {
      newest: (a, b) => a._i - b._i,
      margin: (a, b) => a.mg - b.mg || a._i - b._i,
      multi: (a, b) => (b.m || 1) - (a.m || 1) || a._i - b._i,
      against: (a, b) => (b.w || 0) - (a.w || 0) || a._i - b._i,
    };
    const cmp = orders[st.sort] || orders.newest;
    current = out.sort(cmp);
  }

  // ---------------------------------------------------------------- the filter column
  function drawFilters() {
    const w = words();
    const base0 = baseRows().filter((r) => matches(r, w));
    /** @type {{ id: string, label: string, opts: [string, string, Node | null][] }[]} */
    const groups = [];
    if (!lockOutcome) groups.push({ id: "o", label: U.result, opts: [["adopted", U.adopted, null], ["rejected", U.rejected, null]] });
    groups.push({ id: "k", label: U.kind, opts: [["a", U.a, null], ["m", U.m, null], ["s", U.s, null]] });
    groups.push({ id: "r", label: U.rec, opts: [["accept", U.accept, null], ["reject", U.reject, null], ["none", U.none, null]] });
    if (!lockClub) {
      const ids = [...new Set(baseRows().flatMap((r) => r.c))].sort((a, b) => (C ? C.compare(a, b) : a.localeCompare(b)));
      /** @type {[string, string, Node | null][]} */
      const opts = ids.map((c) => [c, clubName(c), logo(c)]);
      groups.push({ id: "c", label: U.proposer, opts });
    }
    let active = st.against ? 1 : 0;
    const sets = groups.map((g) => {
      /** @type {Map<string, number>} */
      const counts = new Map();
      for (const r of base0) if (passes(r, g.id)) for (const v of values[g.id](r)) counts.set(v, (counts.get(v) || 0) + 1);
      active += st.pick[g.id].size;
      const fs = el("fieldset", { className: "am-group" }, el("legend", {}, g.label),
        g.opts.map(([v, label, mark]) => {
          const n = counts.get(v) || 0;
          const input = el("input", { type: "checkbox", checked: st.pick[g.id].has(v), onchange: () => {
            if (input.checked) st.pick[g.id].add(v); else st.pick[g.id].delete(v);
            redraw();
          } });
          return el("label", { className: `am-opt${n ? "" : " zero"}` }, input, mark, el("span", { className: "am-optn" }, label), el("span", { className: "am-optc" }, num(n)));
        }));
      return /** @type {[string, HTMLFieldSetElement]} */ ([g.id, fs]);
    });
    // "only against the committee" sits with the recommendation, counted as the other values are
    const againstCount = base0.filter((r) => passes(r, "w") && r.w).length;
    const ai = el("input", { type: "checkbox", checked: st.against, onchange: () => { st.against = ai.checked; redraw(); } });
    const rec = sets.find(([id]) => id === "r");
    if (rec) rec[1].append(el("label", { className: `am-opt am-opt-against${againstCount ? "" : " zero"}` }, ai, el("span", { className: "am-optn" }, U.against), el("span", { className: "am-optc" }, num(againstCount))));
    filtersBox.replaceChildren(...sets.map(([, fs]) => fs));
    fcount.textContent = active ? `(${active})` : "";
  }

  // ---------------------------------------------------------------- the list, drawn in steps
  /** @typedef {{ key: string, head: HTMLElement, body: HTMLElement, el: HTMLElement }} Drawn */
  /** @type {{ group: string | null, label: () => HTMLElement, row: Row }[]} */
  let seq = [];
  let drawn = 0;
  /** @type {Drawn | null} */
  let lastGroup = null;
  /** @type {Record<string, boolean>} */
  const folded = {};

  /** @param {Row[]} rs */
  const tally = (rs) => `${SM.count(rs.length, U.votes)}, ${SM.count(rs.reduce((a, r) => a + r.o, 0), U.adoptedN)}`;

  function buildSeq() {
    seq = [];
    if (!st.group) { seq = current.map((row) => ({ group: null, label: () => el("span"), row })); return; }
    /** @type {Map<string, { rows: Row[], sort: number | string }>} */
    const groups = new Map();
    for (const r of current) {
      const keys = st.group === "bill" ? [String(r.g)] : st.group === "sitting" ? [String(r.s)] : r.c;
      for (const k of keys) {
        if (!groups.has(k)) groups.set(k, { rows: [], sort: k });
        /** @type {{ rows: Row[] }} */ (groups.get(k)).rows.push(r);
      }
    }
    const ordered = [...groups.entries()];
    if (st.group === "sitting") ordered.sort((a, b) => Number(b[0]) - Number(a[0]));
    else if (st.group === "proposer") ordered.sort((a, b) => (C ? C.compare(a[0], b[0]) : a[0].localeCompare(b[0])));
    for (const [key, g] of ordered) {
      const gid = `${st.group}:${key}`;
      const label = () => {
        if (st.group === "bill") {
          const b = bills[Number(key)];
          return el("span", { className: "am-gt" }, el("b", { lang: "pl", title: b.f }, b.t), b.p ? el("span", { className: "muted" }, ` ${fill(U.print, { p: b.p })}`) : null,
            el("span", { className: "muted" }, ` · ${tally(g.rows)}`));
        }
        if (st.group === "sitting") {
          const day = g.rows.reduce((m, r) => (r.d > m ? r.d : m), "");
          return el("span", { className: "am-gt" }, el("b", {}, fill(U.sitting, { n: Number(key) })), el("span", { className: "muted" }, ` · ${fmtDate(day)} · ${tally(g.rows)}`));
        }
        return el("span", { className: "am-gt" }, logo(key), el("b", {}, clubName(key)), el("span", { className: "muted" }, ` · ${tally(g.rows)}`));
      };
      for (const row of g.rows) seq.push({ group: gid, label, row });
    }
  }

  function updateCount() {
    countBox.textContent = fill(U.shown, { n: num(Math.min(drawn, seq.length)), m: num(seq.length) });
    moreBox.hidden = drawn >= seq.length || "IntersectionObserver" in window;
    sentinel.hidden = drawn >= seq.length;
  }

  function drawMore(n = PAGE) {
    const end = Math.min(drawn + n, seq.length);
    const frag = document.createDocumentFragment();
    for (; drawn < end; drawn++) {
      const item = seq[drawn];
      if (item.group === null) { frag.append(rowEl(item.row)); continue; }
      if (!lastGroup || lastGroup.key !== item.group) {
        const key = item.group;
        const body = el("div", { className: "am-grows" });
        const toggle = attr(el("button", { type: "button", className: "am-gh" }, el("span", { className: "am-fold" }, "▾"), item.label()), "aria-expanded", String(!folded[key]));
        const wrap = el("section", { className: `am-grp${folded[key] ? " closed" : ""}` }, toggle, body);
        toggle.addEventListener("click", () => {
          folded[key] = !folded[key];
          wrap.classList.toggle("closed", folded[key]);
          toggle.setAttribute("aria-expanded", String(!folded[key]));
        });
        lastGroup = { key, head: toggle, body, el: wrap };
        frag.append(wrap);
      }
      lastGroup.body.append(rowEl(item.row));
    }
    // rows of one group are drawn in several steps: append to the right container
    box.append(frag);
    updateCount();
  }

  function redraw() {
    computeCurrent();
    buildSeq();
    drawn = 0;
    lastGroup = null;
    box.replaceChildren();
    if (!seq.length) box.append(el("p", { className: "am-empty muted" }, U.empty));
    else drawMore();
    drawFilters();
    updateCount();
  }

  // ---------------------------------------------------------------- the details of a row: the text, from the vote's own file
  box.addEventListener("toggle", (e) => {
    const d = /** @type {HTMLDetailsElement} */ (e.target);
    if (!d.matches || !d.matches("details.am-more") || !d.open || d.dataset.loaded) return;
    d.dataset.loaded = "1";
    const body = /** @type {HTMLElement} */ (d.querySelector(".am-more-body"));
    const slot = el("p", { className: "am-fulltext muted", lang: "pl" }, U.loadingText);
    body.prepend(slot);
    SM.json(`${base}api/v1/votes/${d.dataset.s}/${d.dataset.n}.json`).then((v) => {
      const t = ((v.amendments && v.amendments[0] && v.amendments[0].text) || "").replace(/\s+/g, " ").trim();
      if (t) { slot.textContent = t.length > 900 ? `${t.slice(0, 900).replace(/\s\S*$/, "")}…` : t; slot.classList.remove("muted"); } else slot.remove();
    }).catch(() => slot.remove());
  }, true);

  // ---------------------------------------------------------------- export
  /** @param {Row} r */
  const kindWord = (r) => U.kindLong[r.k];
  /** @param {Row} r */
  const recWord = (r) => (r.r === 1 ? U.accept : r.r === 2 ? U.reject : "");
  /** @param {string} name @param {string} type @param {string} content */
  function download(name, type, content) {
    const a = el("a", { href: URL.createObjectURL(new Blob([content], { type })), download: name });
    document.body.append(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  /** @param {Row} r */
  const link = (r) => new URL(`${base}glosowanie/${r.s}-${r.n}.html`, location.href).href;
  function exportCsv() {
    /** @param {string | number} v */
    const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [U.csvHead.map(q).join(",")];
    for (const r of current) {
      const b = bills[r.g];
      lines.push([r.s, r.n, r.d, b.t, b.f, r.p, kindWord(r), r.c.map(clubName).join(" + "), recWord(r), r.o ? U.adopted : U.rejected,
        r.y, r.no, r.ab, r.nv, r.q, r.w ? U.yes : U.no, link(r), r.x].map(q).join(","));
    }
    download("poprawki.csv", "text/csv;charset=utf-8", `\ufeff${lines.join("\r\n")}\r\n`);
  }
  function exportJson() {
    const out = current.map((r) => ({
      sitting: r.s, voting: r.n, date: r.d, bill: bills[r.g].t, agenda: bills[r.g].f, place: r.p, kind: r.k, proposers: r.c,
      committee_recommendation: r.r === 1 ? "przyjąć" : r.r === 2 ? "odrzucić" : null, adopted: !!r.o,
      yes: r.y, no: r.no, abstain: r.ab, not_voting: r.nv, required_yes: r.q, against_committee: !!r.w, url: link(r), text: r.x,
    }));
    download("poprawki.json", "application/json", JSON.stringify(out, null, 1));
  }
  $("[data-am-csv]").addEventListener("click", exportCsv);
  $("[data-am-json]").addEventListener("click", exportJson);

  // ---------------------------------------------------------------- controls
  /** @type {number | undefined} */
  let typing;
  search.addEventListener("input", () => {
    clearTimeout(typing);
    typing = window.setTimeout(() => { st.q = search.value; redraw(); }, 120);
  });
  sortSel.addEventListener("change", () => { st.sort = sortSel.value; redraw(); });
  groupSel.addEventListener("change", () => {
    st.group = groupSel.value;
    try { localStorage.setItem(GROUP_KEY, st.group); } catch (e) { /* no storage */ }
    redraw();
  });
  $("[data-am-clear]").addEventListener("click", () => {
    for (const s of Object.values(st.pick)) s.clear();
    st.against = false;
    search.value = "";
    st.q = "";
    redraw();
  });
  const setOpen = (/** @type {boolean} */ on) => {
    root.classList.toggle("open", on);
    $("[data-am-open]").setAttribute("aria-expanded", String(on));
    document.documentElement.classList.toggle("am-locked", on);
  };
  $("[data-am-open]").addEventListener("click", () => setOpen(!root.classList.contains("open")));
  for (const b of root.querySelectorAll("[data-am-close]")) b.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setOpen(false); });
  moreBox.querySelector("button")?.addEventListener("click", () => drawMore());
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting) && drawn < seq.length) drawMore(); }, { rootMargin: "900px 0px" }).observe(sentinel);
  }
  upBtn.addEventListener("click", () => window.scrollTo({ top: root.getBoundingClientRect().top + window.scrollY - 80, behavior: "smooth" }));
  const onScroll = () => { upBtn.hidden = window.scrollY < 1400; };
  window.addEventListener("scroll", onScroll, { passive: true });

  // "#wbrew-komisji" (the summary's tile) turns that filter on
  const fromHash = () => {
    if (location.hash === "#wbrew-komisji") {
      st.against = true;
      redraw();
      root.scrollIntoView({ behavior: "smooth" });
    }
  };
  window.addEventListener("hashchange", fromHash);

  // ---------------------------------------------------------------- start
  SM.json(root.dataset.src || "").then((data) => {
    bills = data.bills;
    rows = data.rows.map((/** @type {Row} */ r, /** @type {number} */ i) => Object.assign(r, { _i: i }));
    sortSel.value = st.sort;
    redraw();
    fromHash();
  }).catch(() => {
    // the rows written into the page stay; say why the filters are not there
    filtersBox.replaceChildren(el("p", { className: "muted" }, U.failed));
  });
})();
