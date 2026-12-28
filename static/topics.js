// @ts-check
// The topics a reader follows (the "działy" of data/interests.json, sejmomat/interests.py; series
// ux/wybory/sejmomat-tematy-ux.json), beyond the home page:
//  - wydarzenia.html: every bill once, its steps from the last days as stops on a line and the result of its
//    latest vote as a whole under it; filters: the topics followed (each one switched off without changing the
//    saved choice), the kinds of event, and "Tylko rozstrzygnięcia" (votes as a whole and the steps that settle
//    a bill, the rule the home page weighs its highlights by); a link that carries the topics;
//  - poslowie-dla-ciebie.html: the MPs who work on the topics in two views, the hall (darker the more they do,
//    a ring round each club's best) with their names by club under it, and a table of the clubs, largest first,
//    each with up to three MPs and why;
//  - tematy.html, dzial/<id>.html, temat/<slug>.html: "Obserwuj" buttons that add a dział to the choice.
// static/home.js keeps the choice (localStorage "sejmomat-interests": { ids, saved, asked }) and calls feed()
// and mps() on its pages; the rules below are also loaded by Node for the tests (tests/topics.test.js).
(function (root) {
  const KEY = "sejmomat-interests";
  // the steps that settle a bill (sejmomat/interests.py DECISIVE_STAGES, static/home.js IMPORTANT_STAGES)
  const DECISIVE = new Set(["Uchwalono", "Odrzucono", "Prezydent podpisał ustawę", "Wniosek Prezydenta (weto)",
    "Prezydent skierował ustawę do Trybunału Konstytucyjnego", "nie uchwalona ponownie po wecie Prezydenta"]);
  /** the kinds of event, in the filters' order */
  const KINDS = ["vote", "stage", "agenda", "amend"];

  /**
   * @typedef {{ k: string, d: string, t: string, root: string, url: string, bill: boolean, s: string, se?: string,
   *   o: string, m?: Record<string, any>, mine?: Record<string, any>, p?: number, n?: string | number, mo?: string,
   *   c?: number[], a?: number[], x?: number, mv?: number }} Ev
   * @typedef {{ root: string, t: string, url: string, bill: boolean, stops: Ev[], vote: Ev | null, last: string }} Line
   */

  /** A vote on a bill as a whole, or a step that settles it. @param {Ev} e */
  const decisive = (e) => e.k === "vote" || (e.k === "stage" && DECISIVE.has(e.s));

  /** The topics an event is in (of those the reader follows when "mine" is set). @param {Ev} e */
  const topicsOf = (e) => Object.keys(e.mine || e.m || {});

  /**
   * Each bill once, its steps oldest first, newest bills first (sejmomat/interests.py by_bill).
   * @param {Ev[]} events
   * @returns {Line[]}
   */
  const byBill = (events) => {
    /** @type {Map<string, Line>} */
    const bills = new Map();
    for (const e of events) {
      let b = bills.get(e.root);
      if (!b) bills.set(e.root, b = { root: e.root, t: e.t, url: e.url, bill: e.bill, stops: [], vote: null, last: "" });
      b.stops.push(e);
      if (e.k === "vote" || e.k === "stage") b.t = e.t;   // the bill's title, not an agenda item's wording
      if (e.k === "stage") b.url = e.url;
    }
    const out = [...bills.values()];
    for (const b of out) {
      b.stops.sort((x, y) => x.d.localeCompare(y.d) || Number(x.k === "vote") - Number(y.k === "vote"));
      const votes = b.stops.filter((e) => e.k === "vote");
      b.vote = votes.length ? votes[votes.length - 1] : null;
      b.last = b.stops[b.stops.length - 1].d;
      if (b.bill) b.url = `ustawa/${b.root}.html`;
    }
    return out.sort((x, y) => y.last.localeCompare(x.last) || y.root.localeCompare(x.root));
  };

  /**
   * The events the filters leave: in a topic not switched off, of a kind switched on, decisive if asked.
   * @param {Ev[]} events
   * @param {{ hidden?: Iterable<string>, kinds?: Iterable<string> | null, decisiveOnly?: boolean }} [f]
   */
  const filterEvents = (events, { hidden = [], kinds = null, decisiveOnly = false } = {}) => {
    const off = new Set(hidden), on = kinds ? new Set(kinds) : null;
    return events.filter((e) => (!on || on.has(e.k)) && (!decisiveOnly || decisive(e)) && topicsOf(e).some((id) => !off.has(id)));
  };

  /**
   * What each filter would leave, for the numbers beside them: per topic, per kind (in the topics on), decisive.
   * @param {Ev[]} events
   * @param {Iterable<string>} hidden
   */
  const tally = (events, hidden) => {
    /** @type {Record<string, number>} */
    const topics = {};
    for (const e of events) for (const id of topicsOf(e)) topics[id] = (topics[id] || 0) + 1;
    const shown = filterEvents(events, { hidden });
    /** @type {Record<string, number>} */
    const kinds = Object.fromEntries(KINDS.map((k) => [k, 0]));
    for (const e of shown) kinds[e.k] = (kinds[e.k] || 0) + 1;
    return { topics, kinds, decisive: shown.filter(decisive).length, all: shown.length };
  };

  /**
   * The topics a link carries (?tematy=zdrowie,edukacja), those the site knows, in its order; null without any.
   * @param {string} search location.search
   * @param {string[]} known the interests' ids
   */
  const topicsFromUrl = (search, known) => {
    const raw = new URLSearchParams(search).get("tematy");
    if (!raw) return null;
    const asked = new Set(raw.split(",").map((s) => s.trim()));
    const ids = known.filter((id) => asked.has(id));
    return ids.length ? ids : null;
  };
  /** @param {string} page @param {string[]} ids */
  const topicsUrl = (page, ids) => `${page}?tematy=${ids.map(encodeURIComponent).join(",")}`;

  /**
   * Clubs largest first, independents last; the order every club is listed in (never shuffled).
   * @param {Record<string, number>} sizes
   */
  const clubOrder = (sizes) => Object.entries(sizes)
    .sort((a, b) => Number(a[0] === "niez.") - Number(b[0] === "niez.") || b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([c]) => c);

  /** A seat's shade for an MP's score in the topics: 1 (some work) to 4 (much). @param {number} score */
  const shade = (score) => (score >= 10 ? 4 : score >= 7 ? 3 : score >= 5 ? 2 : 1);

  const api = { KEY, KINDS, decisive, byBill, filterEvents, tally, topicsFromUrl, topicsUrl, clubOrder, shade };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    return;
  }
  const doc = /** @type {any} */ (root).document;
  if (!doc) return;
  const el = SM.el;   // static/sm.js
  const W = /** @type {any} */ (root);
  const LANG = doc.documentElement.lang === "en" ? "en" : "pl";

  // ---- the choice in this browser, as static/home.js keeps it
  const read = () => {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) || "null");
      return s && typeof s === "object" ? s : null;
    } catch { return null; }
  };
  /** @param {string[]} ids */
  const write = (ids) => {
    const day = new Date().toISOString().slice(0, 10);
    try { localStorage.setItem(KEY, JSON.stringify({ ids, saved: day, asked: day })); } catch { /* for this page only */ }
  };

  // "Obserwuj" by a dział (tematy.html, dzial/<id>.html, temat/<slug>.html): adds it to the choice or takes it out
  const buttons = /** @type {HTMLButtonElement[]} */ ([...doc.querySelectorAll("[data-follow]")]);
  const order = [...new Set(buttons.map((b) => b.dataset.follow || ""))];
  const sync = () => {
    const ids = new Set(read()?.ids || []);
    for (const b of buttons) {
      const on = ids.has(b.dataset.follow || "");
      b.setAttribute("aria-pressed", String(on));
      b.textContent = (on ? b.dataset.on : b.dataset.off) || "";
      b.hidden = false;
    }
  };
  for (const b of buttons) {
    b.addEventListener("click", () => {
      const id = b.dataset.follow || "";
      const ids = (read()?.ids || []).filter((/** @type {string} */ x) => x !== id);
      if (b.getAttribute("aria-pressed") !== "true") ids.push(id);
      // in the site's order of the działy where the page lists them all, else as added
      write(order.length > 1 ? [...order.filter((x) => ids.includes(x)), ...ids.filter((/** @type {string} */ x) => !order.includes(x))] : ids);
      sync();
    });
  }
  if (buttons.length) sync();

  /**
   * The small result bar of the frame (templates/_frame.html result_bar mini): za, przeciw, wstrzymało się, nie
   * głosowało, and a tick at the votes "za" the vote needed.
   * @param {Ev} e
   */
  const miniBar = (e) => {
    const [y, n, a] = e.c || [0, 0, 0], x = e.x || 0, total = y + n + a + x;
    const bar = el("div", { className: "rbar-bar" }, [["Y", y], ["N", n], ["A", a], ["X", x]]
      .filter(([, k]) => k).map(([c, k]) => {
        const i = el("i", { className: String(c) });
        i.style.flex = String(k);
        return i;
      }));
    const track = el("div", { className: "rbar-track", ariaHidden: "true" }, bar);
    if (total && e.mv) {
      const tick = el("i", { className: "rbar-tick" });
      tick.style.left = `${((e.mv / total) * 100).toFixed(1)}%`;
      track.append(tick);
    }
    return el("div", { className: "rbar mini" }, track);
  };

  /**
   * wydarzenia.html: the filters (in the page's axis, #tematy-filtry) and the bills, each once, on its line.
   * @param {any} o { home, data, events (the reader's, with "mine"), ids, L, ROOT, href, when, sittingN, nameOf,
   *   linked (the topics came from a link) }
   */
  const feed = (o) => {
    const { home, data, events, ids, L } = o;
    /** @type {Set<string>} */
    const hidden = new Set();
    /** @type {Set<string>} */
    const kinds = new Set(KINDS);
    let decisiveOnly = false;
    const step = 12;
    let shown = step;
    const box = doc.getElementById("tematy-filtry") || home;
    const filters = el("div", { className: "tfilters-body" });
    box.append(filters);
    const summary = el("p", { className: "muted tfeed-sum", ariaLive: "polite" });
    const list = el("ol", { className: "tlines" });
    const more = el("button", { type: "button", className: "btn2 feed-more", textContent: L.more });
    more.addEventListener("click", () => { shown += step; draw(); });

    /** @param {string} label @param {number} n @param {boolean} on @param {() => void} flip */
    const toggle = (label, n, on, flip) => {
      const b = el("button", { type: "button", className: "tchip" }, el("span", { textContent: label }), el("b", { textContent: String(n) }));
      b.setAttribute("aria-pressed", String(on));
      b.addEventListener("click", () => { flip(); shown = step; draw(); });
      return b;
    };
    /** @param {Ev} e */
    const stopLabel = (e) => {
      if (e.k === "vote") return L.motions[e.mo || ""] || L.kinds.vote;
      if (e.k === "amend") {
        const [n, k] = e.a || [0, 0];
        return `${L.kinds.amend}: ${SM.count(n, [L.votesOne, L.votesFew, L.votesMany])}, ${L.adopted.replace("{k}", String(k))}`;
      }
      if (e.k === "agenda") return e.n ? `${L.kinds.agenda}: ${L.agendaItem.replace("{n}", String(e.n))}` : L.kinds.agenda;
      return (LANG === "en" ? e.se : e.s) || L.kinds.stage;
    };
    /** @param {Line} b */
    const line = (b) => {
      const url = o.href(b.url);
      const topics = [...new Set(b.stops.flatMap(topicsOf))];
      const stops = b.stops.map((e, i) => el("li", {
        className: `tstop k-${e.k}${i === b.stops.length - 1 ? " last" : ""}${decisive(e) ? " dec" : ""}`,
      }, el("span", { className: "tstop-d", textContent: [o.when(e.d), e.p ? o.sittingN(e.p) : null].filter(Boolean).join(" · ") }),
      el("span", { className: "tstop-s", textContent: stopLabel(e) })));
      const out = el("li", { className: "tline" },
        el("h3", { className: "tline-t", lang: "pl" }, el("a", { href: url, textContent: b.t })),
        el("span", { className: "tags" }, topics.map((id) => el("span", { className: "tag on", textContent: o.nameOf(id) }))),
        el("ol", { className: "tline-stops" }, stops));
      const v = b.vote;
      if (v) {
        const [y, n, a] = v.c || [0, 0, 0];
        const counts = el("span", { className: "counts" }, el("span", { className: "y", textContent: String(y) }), " / ",
          el("span", { className: "n", textContent: String(n) }), " / ", el("span", { className: "a", textContent: String(a) }));
        counts.setAttribute("aria-label", `${y} ${L.yes}, ${n} ${L.no}, ${a} ${L.abstain}`);
        out.append(el("p", { className: "tline-res" },
          el("span", { className: `badge ${v.o === "adopted" ? "adopted" : v.o === "rejected" ? "rejected" : "neutral"}`,
            textContent: (LANG === "en" ? v.se : v.s) || "" }),
          miniBar(v), counts, el("a", { href: o.href(v.url), textContent: L.voteDetails })));
      }
      return out;
    };
    const draw = () => {
      const t = tally(events, hidden);
      const kept = filterEvents(events, { hidden, kinds, decisiveOnly });
      const bills = byBill(kept);
      filters.replaceChildren(
        el("h3", { className: "tf-h", textContent: L.fTopics }),
        el("div", { className: "tf-row" }, ids.map((/** @type {string} */ id) => toggle(o.nameOf(id), t.topics[id] || 0, !hidden.has(id), () => {
          if (hidden.has(id)) hidden.delete(id);
          else hidden.add(id);
        }))),
        el("h3", { className: "tf-h", textContent: L.fKinds }),
        el("div", { className: "tf-row" }, KINDS.map((k) => toggle(L.fKind[k], t.kinds[k] || 0, kinds.has(k), () => {
          if (kinds.has(k)) kinds.delete(k);
          else kinds.add(k);
        }))),
        el("div", { className: "tf-row" }, toggle(L.fDecisive, t.decisive, decisiveOnly, () => { decisiveOnly = !decisiveOnly; })),
        el("p", { className: "muted small", textContent: L.fDecisiveNote.replace("{n}", String(t.decisive)).replace("{m}", String(t.all)) }));
      summary.textContent = bills.length
        ? `${SM.count(bills.length, L.fBills)} · ${SM.count(kept.length, L.fEvents)} · ${L.fWindow.replace("{n}", String(data.days))}`
        : L.fNone;
      list.replaceChildren(...bills.slice(0, shown).map(line));
      more.hidden = shown >= bills.length;
    };
    home.append(summary, list, more);
    draw();
    // the side: the followed działy first and marked, and the link that carries them
    const subs = doc.getElementById("tematy-subs");
    if (subs) {
      const rows = /** @type {HTMLElement[]} */ ([...subs.querySelectorAll("[data-dzial]")]);
      for (const r of rows) r.classList.toggle("on", ids.includes(r.dataset.dzial || ""));
      rows.filter((r) => r.classList.contains("on")).reverse().forEach((r) => subs.prepend(r));
    }
    const share = doc.getElementById("tematy-link");
    if (share) {
      const url = new URL(topicsUrl("wydarzenia.html", ids), location.href).href;
      const field = el("input", { type: "text", readOnly: true, value: url, className: "tlink-field" });
      field.setAttribute("aria-label", L.linkLabel);
      const copy = el("button", { type: "button", className: "btn2", textContent: L.linkCopy });
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(url); copy.textContent = L.linkCopied; } catch { field.select(); }
      });
      share.replaceChildren(el("p", { className: "muted small", textContent: L.linkText }), field, copy);
      share.hidden = false;
    }
  };

  /**
   * poslowie-dla-ciebie.html: the hall and the table of clubs, two views of the same MPs.
   * @param {any} o { home, data, ids, L, ROOT, nameOf, pools (every club's best three), sala (a promise of dane/sala.json) }
   */
  const mps = async (o) => {
    const { home, data, ids, L, ROOT } = o;
    const VIEW_KEY = "sejmomat-dla-ciebie-widok";
    let view = "sala";
    try { if (localStorage.getItem(VIEW_KEY) === "tabela") view = "tabela"; } catch { /* the hall first */ }
    const plan = await o.sala;
    const pools = /** @type {Record<string, any[]>} */ (o.pools);
    const best = new Set(Object.values(pools).flat().map((r) => String(r.id)));
    // every MP in office who works on the topics, their scores added up (dane/sala.json "active")
    /** @type {Record<string, number>} */
    const score = {};
    for (const id of ids) for (const [mp, s] of Object.entries(plan?.active?.[id] || {})) score[mp] = (score[mp] || 0) + Number(s);
    /** @type {Record<string, number>} */
    const sizes = {};
    for (const m of Object.values(plan?.mps || {})) sizes[/** @type {any} */ (m)[1]] = (sizes[/** @type {any} */ (m)[1]] || 0) + 1;
    const clubs = plan ? clubOrder(sizes) : Object.keys(pools);
    const clubLabel = (/** @type {string} */ c) => (c === "niez." || !c ? el("span", { textContent: L.independents })
      : SM.clubName(c, ROOT, { label: Object.values(plan?.mps || {}).find((m) => /** @type {any} */ (m)[1] === c)?.[2] || c }));
    const working = Object.keys(score);

    const tabs = el("div", { className: "tviews", role: "tablist" });
    tabs.setAttribute("aria-label", L.viewsLabel);
    const panel = el("div", { className: "tview" });

    /** why an MP is here, in up to three short lines (as the home page's cards) @param {any} r */
    const reasons = (r) => {
      const out = [];
      const c = r.why.filter((/** @type {any} */ w) => w.k === "committee")
        .sort((/** @type {any} */ x, /** @type {any} */ y) => Number(!/przewodnicz/.test(x.fn || "")) - Number(!/przewodnicz/.test(y.fn || "")))[0];
      if (c) out.push(`${c.fn ? `${c.fn}, ` : ""}${data.committees[c.code] || c.code}`);
      const q = r.why.filter((/** @type {any} */ w) => w.k === "questions").sort((/** @type {any} */ x, /** @type {any} */ y) => y.n - x.n)[0];
      if (q) out.push(SM.count(q.n, L.questionsShort));
      const b = r.why.filter((/** @type {any} */ w) => w.k === "bills").sort((/** @type {any} */ x, /** @type {any} */ y) => y.n - x.n)[0];
      if (b) out.push(`${SM.count(b.n, L.billsShort)} · ${o.nameOf(b.topic)}`);
      return out;
    };
    const profile = (/** @type {any} */ r) => `${ROOT}posel/${r.id}.html?tematy=${ids.filter((/** @type {string} */ id) => r.topics.includes(id)).join(",")}#w-twoich-tematach`;

    const table = () => el("div", { className: "tclubs", role: "table", ariaLabel: L.tableLabel },
      el("div", { className: "tclubs-r hd", role: "row" }, el("span", { role: "columnheader", textContent: L.club }),
        el("span", { role: "columnheader", textContent: L.tableMps })),
      clubs.filter((c) => pools[c]?.length).map((c) => el("div", { className: "tclubs-r", role: "row" },
        el("span", { className: "tclubs-c", role: "rowheader" }, clubLabel(c)),
        el("ul", { className: "tclubs-mps", role: "cell" }, pools[c].map((r) => el("li", {},
          el("a", { className: "tclubs-name", href: profile(r), textContent: data.mps[r.id]?.name || `#${r.id}` }),
          el("span", { className: "muted small", textContent: reasons(r).join(" · ") })))))),
      clubs.some((c) => pools[c]?.length) ? null : el("p", { textContent: L.mpsNone }));

    const hall = () => {
      if (!plan || !W.SejmHall) return el("p", { className: "muted", textContent: L.mpsNone });
      const { svg, rects } = W.SejmHall.draw(plan, { label: L.salaLabel, rostrumLabel: L.rostrum, has: (/** @type {string} */ mp) => Boolean(plan.mps[mp]) });
      for (const r of /** @type {SVGRectElement[]} */ (rects)) {
        const mp = r.dataset.mp;
        if (!mp) { r.setAttribute("class", "free"); continue; }
        const s = score[mp];
        r.setAttribute("class", s ? `on t${shade(s)}${best.has(mp) ? " best" : ""}` : "");
        const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
        title.textContent = `${plan.mps[mp][0]} (${plan.mps[mp][2] || L.independents})${s ? ` · ${L.salaWorks}` : ""}`;
        r.append(title);
        r.addEventListener("click", () => { location.href = `${ROOT}posel/${mp}.html`; });
      }
      // the strongest of a club by name (the two darker shades and the most active), the rest behind "i jeszcze N"
      const namesList = (/** @type {string[]} */ here) => {
        const link = (/** @type {string} */ mp) => el("a", { href: `${ROOT}posel/${mp}.html`, className: best.has(mp) ? "best" : "", textContent: plan.mps[mp][0] });
        const join = (/** @type {string[]} */ ids, first = true) => ids.map((mp, i) => [i || !first ? ", " : "", link(mp)]);
        const top = here.filter((mp) => best.has(mp) || shade(score[mp]) >= 3);
        const shown = top.length ? top : here.slice(0, 3);
        const rest = here.filter((mp) => !shown.includes(mp));
        const box = el("span", { className: "tnames-l" }, join(shown));
        if (rest.length) {
          const more = el("button", { type: "button", className: "lnk tnames-more", textContent: L.namesMore.replace("{n}", String(rest.length)) });
          more.addEventListener("click", () => { more.replaceWith(...join(rest, false).flat()); });
          box.append(" ", more);
        }
        return box;
      };
      const names = clubs.map((c) => {
        const here = working.filter((mp) => plan.mps[mp]?.[1] === c).sort((a, b) => score[b] - score[a]);
        return here.length ? el("li", {}, el("span", { className: "tnames-c" }, clubLabel(c), el("b", { textContent: ` ${here.length}` })),
          namesList(here)) : null;
      });
      const sw = (/** @type {string} */ cls) => el("span", { className: `sala-sw ${cls}` });
      return el("div", { className: "sala tsala" },
        el("p", { className: "sala-count", textContent: working.length ? SM.count(working.length, L.salaCount) : L.salaNone }),
        el("div", { className: "sala-wrap" }, svg),
        el("div", { className: "sala-legend muted small" },
          el("span", { className: "sala-key" }, L.salaLess, sw("ts1"), sw("ts2"), sw("ts3"), sw("ts4"), L.salaMore),
          el("span", { className: "sala-key" }, sw("ts-best"), L.salaBest),
          el("span", { className: "sala-src", textContent: L.salaSource })),
        el("h3", { textContent: L.namesTitle }),
        el("ul", { className: "tnames" }, names));
    };
    const VIEWS = [["sala", L.viewHall, hall], ["tabela", L.viewTable, table]];
    const show = (/** @type {string} */ v) => {
      view = v;
      try { localStorage.setItem(VIEW_KEY, v); } catch { /* for this page */ }
      tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === v)));
      const make = /** @type {() => HTMLElement} */ ((VIEWS.find((x) => x[0] === v) || VIEWS[0])[2]);
      panel.replaceChildren(make());
    };
    for (const [id, label] of VIEWS) {
      const b = el("button", { type: "button", role: "tab", className: "tview-tab", textContent: String(label) });
      b.dataset.view = String(id);
      b.addEventListener("click", () => show(String(id)));
      tabs.append(b);
    }
    home.append(el("p", { className: "muted", textContent: L.mpsViewsText }), tabs, panel);
    show(view);
  };

  W.SM_TOPICS = { ...api, feed, mps };
})(typeof window !== "undefined" ? window : globalThis);
