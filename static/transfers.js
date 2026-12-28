// @ts-check
// Moves between clubs (templates/_transfers.html, templates/transfers.html, sejmomat/transfers.py; ux series
// sejmomat-przejscia-ux and -ux2):
//  - the bands: a pointer over a band fades the rest and shows its size; a click (or Enter) picks it, a card opens at
//    the band with its MPs and, on the Przejścia page, the list of moves below is filtered to those MPs;
//  - the three views of the bands on that page (tabs), folded away on a phone, where the balance list stands first;
//  - the list of moves by day and direction, filtered by a band, a cell of the matrix or the address (?pas=A,B or ?z=A&do=B);
//  - the hall of two-colour seats: the MPs who moved with the club they began in and the club they are in.
(() => {
  const SM = /** @type {any} */ (window).SM, C = /** @type {any} */ (window).SM_CLUBS;
  if (!SM || !C) return;
  const { el } = SM;
  const NS = "http://www.w3.org/2000/svg";
  const lang = document.documentElement.lang === "en" ? "en-GB" : "pl-PL";
  const day = new Intl.DateTimeFormat(lang, { day: "numeric", month: "long", year: "numeric" });
  /** @param {string} iso */
  const dayText = (iso) => day.format(new Date(`${iso}T12:00`));

  // ---- the list of moves and what filters it (only on the Przejścia page)
  const list = /** @type {HTMLElement | null} */ (document.getElementById("lista-przejsc"));
  const chip = /** @type {HTMLElement | null} */ (document.getElementById("tf-filter"));
  /** Show only the waves with an MP of `ids`, or those of one direction; anything else clears the filter.
   * @param {{ ids?: number[], from?: string, to?: string, text?: string } | null} f */
  const filter = (f) => {
    if (!list) return;
    for (const li of /** @type {NodeListOf<HTMLElement>} */ (list.querySelectorAll(".tf-wave"))) {
      let show = true;
      if (f?.ids) {
        const ids = new Set(f.ids);
        show = [...li.querySelectorAll("a[href*='posel/']")].some((a) => ids.has(Number((a.getAttribute("href") || "").match(/posel\/(\d+)\./)?.[1])));
      } else if (f?.from) show = li.dataset.from === f.from && li.dataset.to === f.to;
      li.hidden = !show;
    }
    for (const g of list.querySelectorAll(".tf-gap")) /** @type {HTMLElement} */ (g).hidden = Boolean(f);
    if (chip) {
      chip.hidden = !f;
      const t = chip.querySelector(".tf-filter-text");
      if (t && f) t.textContent = f.text || "";
    }
  };
  chip?.querySelector(".tf-filter-x")?.addEventListener("click", () => {
    filter(null);
    for (const b of document.querySelectorAll(".tf-mx-n.on")) b.classList.remove("on");
    document.dispatchEvent(new CustomEvent("tf-unpick"));
  });
  /** @param {string} club */
  const name = (club) => (C.isClub(club) ? C.label(club) : (document.documentElement.lang === "en" ? "independents" : "niezrzeszeni"));

  for (const b of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll(".tf-mx-n"))) {
    b.addEventListener("click", () => {
      const on = b.classList.contains("on");
      for (const x of document.querySelectorAll(".tf-mx-n.on")) x.classList.remove("on");
      document.dispatchEvent(new CustomEvent("tf-unpick"));
      if (on) return filter(null);
      b.classList.add("on");
      filter({ from: b.dataset.from, to: b.dataset.to, text: `${name(b.dataset.from || "")} → ${name(b.dataset.to || "")}` });
      list?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
  const q = new URLSearchParams(location.search);
  if (list && q.get("z") && q.get("do")) {
    filter({ from: q.get("z") || "", to: q.get("do") || "", text: `${name(q.get("z") || "")} → ${name(q.get("do") || "")}` });
  }

  // ---- the three views of the bands, as tabs; a phone gets the balance list first and the bands folded
  for (const box of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-tf-views]:not([data-ready])"))) {
    box.dataset.ready = "1";
    const views = /** @type {HTMLElement[]} */ ([...box.querySelectorAll(":scope > .tf-view")]);
    if (views.length < 2) continue;
    box.classList.add("tabbed");
    const tabs = views.map((v, i) => el("button", { type: "button", role: "tab", className: "tf-tab", textContent: v.dataset.title || "", id: `tf-tab-${i}` }));
    const show = (/** @type {number} */ i) => {
      views.forEach((v, j) => { v.hidden = j !== i; tabs[j].setAttribute("aria-selected", String(j === i)); tabs[j].tabIndex = j === i ? 0 : -1; });
      /** @type {any} */ (window).smTrack?.("transfers_view", { feature: views[i].dataset.view });
    };
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => show(i));
      t.addEventListener("keydown", (/** @type {KeyboardEvent} */ e) => {
        const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!d) return;
        e.preventDefault();
        const j = (i + d + tabs.length) % tabs.length;
        show(j);
        tabs[j].focus();
      });
    });
    box.prepend(el("div", { className: "tf-tabs", role: "tablist" }, tabs));
    show(0);
  }
  const fold = /** @type {HTMLDetailsElement | null} */ (document.querySelector(".tf-fold"));
  if (fold && window.matchMedia("(max-width: 40em)").matches) fold.open = false;

  // ---- the bands: hover, pick, the card at the band
  for (const fig of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-tf]:not([data-ready])"))) {
    fig.dataset.ready = "1";
    const data = JSON.parse(fig.querySelector(".tf-data")?.textContent || "{}");
    const L = data.labels, base = data.root || "";
    const svg = /** @type {SVGSVGElement} */ (fig.querySelector("svg"));
    /** @type {SVGGElement | null} */
    let dots = null;
    /** @type {HTMLElement | null} */
    let pop = null;
    const tip = el("div", { className: "tf-tip", hidden: true });
    fig.append(tip);

    const clear = () => {
      fig.classList.remove("picked");
      for (const p of svg.querySelectorAll(".tf-band.on")) p.classList.remove("on");
      dots?.remove();
      dots = null;
      pop?.remove();
      pop = null;
    };
    document.addEventListener("tf-unpick", clear);

    /** @param {any} b */
    const title = (b) => `${name(b.from)} → ${name(b.to)}`;
    /** @param {any} b */
    const counted = (b) => SM.count(b.people.length, L.mps.map((/** @type {string} */ f) => `{n} ${f}`));

    /** @param {SVGPathElement} path @param {{ x: number, y: number } | null} at */
    const pick = (path, at) => {
      const b = data.bands[Number(path.dataset.band)];
      if (!b) return;
      if (path.classList.contains("on")) {
        clear();
        filter(null);
        return;
      }
      clear();
      tip.hidden = true;
      fig.classList.add("picked");
      path.classList.add("on");
      // a figure per MP along the band's middle, in the colour of the club they went to
      const line = /** @type {SVGPathElement} */ (document.createElementNS(NS, "path"));
      line.setAttribute("d", b.line);
      const len = line.getTotalLength();
      dots = /** @type {SVGGElement} */ (document.createElementNS(NS, "g"));
      dots.setAttribute("class", "tf-dots");
      dots.setAttribute("aria-hidden", "true");
      const people = b.people;
      people.forEach((/** @type {any} */ p, /** @type {number} */ i) => {
        const pt = line.getPointAtLength(len * (0.08 + 0.84 * (people.length === 1 ? 0.5 : i / (people.length - 1))));
        const c = document.createElementNS(NS, "circle");
        const to = p.moves.length ? p.moves[p.moves.length - 1][1] : b.to;
        c.setAttribute("cx", pt.x.toFixed(1));
        c.setAttribute("cy", pt.y.toFixed(1));
        c.setAttribute("r", "4");
        c.setAttribute("style", `fill:${C.colourVar(to)}`);
        dots?.append(c);
      });
      svg.append(dots);

      // the card: size, the days, the first names, "show all" and the list
      /** @type {Map<string, any[]>} */
      const byDay = new Map();
      for (const p of people) {
        const last = p.moves[p.moves.length - 1];
        const d = last ? last[2] || "" : "";
        if (!byDay.has(d)) byDay.set(d, []);
        byDay.get(d)?.push(p);
      }
      const days = [...byDay.keys()].sort().reverse();
      const close = el("button", { type: "button", className: "tf-close", ariaLabel: L.close, textContent: "×" });
      close.addEventListener("click", () => { clear(); filter(null); path.focus(); });
      /** @param {any} p */
      const row = (p) => el("li", {},
        el("i", { className: "vfig Y", style: `--kc:${C.colourVar(p.moves.length ? p.moves[p.moves.length - 1][1] : b.to)}`, ariaHidden: "true" }), " ",
        el("a", { href: `${base}posel/${p.id}.html`, textContent: p.name }),
        p.moves.length > 1 ? el("span", { className: "muted" }, ` · ${L.path}: `, [p.moves[0][0], ...p.moves.map((/** @type {any[]} */ m) => m[1])].map(name).join(" → ")) : null);
      const first = people.slice(0, 6);
      const rest = el("div", { className: "tf-pop-all", hidden: true },
        days.map((d) => el("div", { className: "tf-day" },
          el("h3", { textContent: d ? `${dayText(d)} (${byDay.get(d)?.length})` : L.nodate }),
          el("ul", {}, (byDay.get(d) || []).map(row)))));
      const more = el("button", { type: "button", className: "tf-pop-btn", textContent: L.showAll });
      more.addEventListener("click", () => {
        rest.hidden = !rest.hidden;
        short.hidden = !rest.hidden;
        more.textContent = rest.hidden ? L.showAll : L.showLess;
      });
      const short = el("ul", { className: "tf-pop-first" }, first.map(row));
      const onPage = Boolean(list);
      const open = onPage
        ? el("button", { type: "button", className: "tf-pop-btn", textContent: L.toList })
        : el("a", { className: "tf-pop-btn", href: `${base}przejscia.html?pas=${encodeURIComponent(`${b.from},${b.to}`)}#lista`, textContent: L.toList });
      if (onPage) open.addEventListener("click", () => list?.scrollIntoView({ behavior: "smooth", block: "start" }));
      const card = el("div", { className: "tf-pop card", role: "dialog", ariaLabel: title(b) },
        el("div", { className: "tf-detail-head" },
          el("p", {}, el("i", { className: "dot", style: `background:${C.colourVar(b.from)}` }), " ", name(b.from), " → ",
            el("i", { className: "dot", style: `background:${C.colourVar(b.to)}` }), " ", name(b.to)),
          close),
        el("p", { className: "muted" }, b.same ? `${L.returned}: ${people.length}` : counted(b),
          days.length && days[0] ? ` · ${days.slice(0, 2).map((d) => `${dayText(d)}: ${byDay.get(d)?.length}`).join(" · ")}` : ""),
        short, rest,
        el("div", { className: "tf-pop-actions" }, people.length > first.length ? more : null, open));
      pop = card;
      fig.append(card);
      // beside the click (or the band's middle for a key), kept inside the figure; on a phone the card sits below it by CSS
      const fr = fig.getBoundingClientRect();
      const pr = path.getBoundingClientRect();
      const px = at ? at.x - fr.left : pr.left + pr.width / 2 - fr.left, py = at ? at.y - fr.top : pr.top + pr.height / 2 - fr.top;
      const w = card.offsetWidth, h = card.offsetHeight;
      card.style.left = `${Math.max(4, Math.min(px + 14, fr.width - w - 4))}px`;
      card.style.top = `${Math.max(4, Math.min(py - 24, fr.height - h - 4))}px`;
      filter({ ids: people.map((/** @type {any} */ p) => p.id), text: `${title(b)} (${people.length})` });
      /** @type {any} */ (window).smTrack?.("transfers_band", { feature: `${b.from}>${b.to}` });
    };

    for (const path of /** @type {NodeListOf<SVGPathElement>} */ (svg.querySelectorAll(".tf-band[data-band]"))) {
      path.addEventListener("click", (e) => pick(path, { x: e.clientX, y: e.clientY }));
      path.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          pick(path, null);
        } else if (e.key === "Escape") { clear(); filter(null); }
      });
      path.addEventListener("pointerenter", () => {
        if (fig.classList.contains("picked")) return;
        const b = data.bands[Number(path.dataset.band)];
        fig.classList.add("hovering");
        path.classList.add("hov");
        tip.textContent = `${title(b)} · ${counted(b)}`;
        tip.hidden = false;
      });
      path.addEventListener("pointermove", (e) => {
        const fr = fig.getBoundingClientRect();
        tip.style.left = `${Math.min(e.clientX - fr.left + 12, fr.width - tip.offsetWidth - 4)}px`;
        tip.style.top = `${e.clientY - fr.top + 14}px`;
      });
      path.addEventListener("pointerleave", () => {
        fig.classList.remove("hovering");
        path.classList.remove("hov");
        tip.hidden = true;
      });
    }
    // an address from a club's page: ?pas=PiS,RozwojPlus picks that band's MPs in the list
    const pas = q.get("pas");
    if (pas && list && fig.id === "tf-sejm") {
      const [a, b] = pas.split(",");
      const band = data.bands.find((/** @type {any} */ x) => x.from === a && x.to === b);
      if (band?.people.length) filter({ ids: band.people.map((/** @type {any} */ p) => p.id), text: `${name(a)} → ${name(b)} (${band.people.length})` });
    }
  }

  // ---- the hall: the MPs who moved as two-colour seats (outer: the club now, middle: the club they began in)
  for (const box of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-tf-hall]:not([data-ready])"))) {
    box.dataset.ready = "1";
    const Hall = /** @type {any} */ (window).SejmHall;
    const target = /** @type {HTMLElement | null} */ (box.querySelector(".tf-hall-plan"));
    if (!Hall || !target) continue;
    const movers = JSON.parse(box.dataset.movers || "{}");
    const L = JSON.parse(box.dataset.labels || "{}");
    fetch(box.dataset.plan || "").then((r) => r.json()).then((plan) => {
      const { svg, rects, G } = Hall.draw(plan, { className: "tf-hall-svg", label: L.label, rostrumLabel: L.rostrum, size: 13 });
      const tipBox = el("div", { className: "hall-tip", hidden: true });
      for (const r of /** @type {SVGRectElement[]} */ (rects)) {
        const mp = r.dataset.mp;
        if (!mp) continue;
        const m = movers[mp];
        if (!m) { r.classList.add("stay"); continue; }
        r.style.fill = C.colourVar(m[1]);
        r.classList.add("mover");
        const x = Number(r.getAttribute("x")), y = Number(r.getAttribute("y")), w = Number(r.getAttribute("width"));
        const c = document.createElementNS(NS, "circle");
        c.setAttribute("cx", String(x + w / 2));
        c.setAttribute("cy", String(y + w / 2));
        c.setAttribute("r", String(w * 0.21));
        c.setAttribute("class", "tf-core");
        c.setAttribute("style", `fill:${C.colourVar(m[0])}`);
        c.setAttribute("pointer-events", "none");
        r.after(c);
        const show = () => {
          const rr = r.getBoundingClientRect(), br = box.getBoundingClientRect();
          const who = plan.mps[mp] ? plan.mps[mp][0] : "";
          tipBox.replaceChildren(Hall.card(Number(mp), [el("b", { textContent: who }), el("span", { textContent: `${name(m[0])} → ${name(m[1])}` })]));
          tipBox.hidden = false;
          tipBox.style.left = `${Math.max(0, Math.min(rr.left - br.left - 40, br.width - tipBox.offsetWidth))}px`;
          tipBox.style.top = `${rr.bottom - br.top + 8}px`;
        };
        r.addEventListener("pointerenter", show);
        r.addEventListener("focus", show);
        r.addEventListener("pointerleave", () => { tipBox.hidden = true; });
        r.addEventListener("blur", () => { tipBox.hidden = true; });
        r.setAttribute("tabindex", "0");
      }
      void G;
      target.replaceChildren(svg, tipBox);
    }).catch(() => { target.hidden = true; });
  }
})();
