// @ts-check
// The hall of a vote (templates/_votes.html vote_hall, on the vote and sitting pages): each seat its MP's vote as a
// figure in the club's colour (static/hall.js figures). On a vote's page the hall also marks who broke the club's
// line (outlined and named), who left the hall partway through the block (a dash) and who stayed without voting
// (a ring); on both the reader's pinned MPs (localStorage "sejmomat-moi-poslowie", static/header.js) are outlined,
// named and listed under it with their vote. A player steps through the sitting's votes in turn, the hall
// following; on the sitting page the list's lines ([data-hall-list] [data-n]) show their vote in the hall when
// pointed at, and keep it when clicked. The sitting's ballots (dane/glosy/<s>.json) and votes
// (dane/posiedzenia/<s>.json: n, t, s = our short name, d = date, o, l) load on first use.
(() => {
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-vote-hall]"));
  if (!box || !window.SejmHall) return;
  const D = box.dataset;
  const L = JSON.parse(D.labels || "{}");
  const el = SM.el;
  const lang = D.lang || "pl";
  const first = Number(D.first);
  /** @type {{rebels: number[], left: number[], hall: number[]} | null} */
  const marks = D.marks ? JSON.parse(D.marks) : null;
  const plan = /** @type {HTMLElement} */ (box.querySelector("[data-hall-plan]"));
  const caption = /** @type {HTMLElement} */ (box.querySelector("[data-hall-caption]"));
  const player = /** @type {HTMLElement} */ (box.querySelector("[data-hall-player]"));
  const mineBox = /** @type {HTMLElement} */ (box.querySelector("[data-hall-mine]"));
  const legend = box.querySelector("[data-hall-legend]");
  const list = document.querySelector("[data-hall-list]");
  const defaultCaption = caption.textContent;
  // once the regions stack (static/frame.css, under 1000px), the hall goes before the page's tables, not after them all
  const slot = document.querySelector("[data-hall-slot]"), home = box.parentElement;
  if (slot && home) {
    const narrow = matchMedia("(max-width: 62.4375em)");
    const next = box.nextSibling;
    const settle = () => { if (narrow.matches) slot.append(box); else home.insertBefore(box, next); };
    settle();
    narrow.addEventListener("change", settle);
  }

  /** @type {Record<string, Record<string, Record<string, number[]>>>} vote number -> club -> code -> ids */
  const ballots = { [first]: JSON.parse(D.ballots || "{}") };
  /** @type {{n: number, t: string, s?: string, d?: string, o: string, l: string[]}[] | null} */
  let votes = null;
  /** @type {Record<string, string> | null} */
  let names = null;
  /** @type {Promise<void> | null} */
  let loading = null;
  /** @type {{id: number, name: string, club?: string}[]} */
  let mine = [];
  try { mine = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]").filter((/** @type {any} */ m) => m && m.id); } catch { mine = []; }
  const mineIds = new Set(mine.map((m) => Number(m.id)));
  let shown = first, pinned = first;
  /** @type {SVGRectElement[]} */
  let rects = [];
  /** @type {SVGGElement | null} */
  let labels = null;
  /** @type {Map<number, [string, string]>} mp -> [code, club] in the vote shown */
  let seatOf = new Map();
  const rebels = new Set(marks ? marks.rebels : []);
  const left = new Set(marks ? marks.left : []), hall = new Set(marks ? marks.hall : []);

  // the dash for "left the hall": a mask beside hall.js's own (static/style.css .sala-plan.figures rect.v-L)
  const dashMask = () => {
    if (document.getElementById("sm-fig-L")) return;
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", "0"); svg.setAttribute("height", "0"); svg.setAttribute("aria-hidden", "true");
    svg.style.position = "absolute";
    svg.innerHTML = '<defs><mask id="sm-fig-L" maskUnits="objectBoundingBox" maskContentUnits="objectBoundingBox" x="0" y="0" width="1" height="1">'
      + '<rect x=".1" y=".38" width=".8" height=".24" rx=".08" fill="#fff"/></mask></defs>';
    document.body.append(svg);
  };

  const surname = (/** @type {number} */ mp) => {
    const m = mine.find((x) => Number(x.id) === mp);
    const name = m?.name || names?.[mp] || "";
    return name.split(" ").slice(-1)[0];
  };
  const loadNames = () => names ? Promise.resolve(names) : SM.json(D.mps || "").then((n) => (names = n));

  // the sitting's votes and ballots, once
  const loadSitting = () => loading ??= Promise.all([SM.json(D.votes || ""), SM.json(D.allBallots || "")]).then(([vs, bs]) => {
    votes = vs;
    Object.assign(ballots, bs);
    ballots[first] = JSON.parse(D.ballots || "{}");
  }).catch((e) => { loading = null; throw e; });

  const voteUrl = (/** @type {number} */ n) => `${D.root}glosowanie/${D.sitting}-${n}.html`;

  // paint the hall with a vote's ballots
  const paint = (/** @type {number} */ n) => {
    const b = ballots[n];
    if (!b) return;
    seatOf = new Map();
    /** @type {Record<string, number>} */
    const count = { Y: 0, N: 0, A: 0, X: 0 };
    for (const [club, groups] of Object.entries(b)) {
      for (const [code, ids] of Object.entries(groups)) {
        for (const id of ids) seatOf.set(Number(id), [code, club]);
        count[code] = (count[code] || 0) + ids.length;
      }
    }
    const own = n === first && marks;
    for (const r of rects) {
      const mp = Number(r.dataset.mp);
      if (!mp) continue;
      const seat = seatOf.get(mp);
      if (!seat) { r.setAttribute("class", "free"); r.style.removeProperty("--kc"); continue; }
      let code = seat[0];
      if (own && code === "X") code = left.has(mp) ? "L" : hall.has(mp) ? "H" : "X";
      r.setAttribute("class", `v-${code}`);
      r.style.setProperty("--kc", window.SM_CLUBS.colourVar(seat[1]));
    }
    // the legend's counts; "nieobecni" and the two other kinds only on the page's own vote
    if (legend) {
      for (const b of legend.querySelectorAll("[data-n]")) {
        const code = /** @type {HTMLElement} */ (b).dataset.n || "";
        b.textContent = String(code === "X" && own ? count.X - left.size - hall.size : count[code] || 0);
      }
      for (const li of legend.querySelectorAll("[data-mark-only]")) /** @type {HTMLElement} */ (li).hidden = !own;
      const xl = legend.querySelector("[data-x-label]");
      if (xl) xl.textContent = own ? L.away : L.X;
    }
    plan.querySelector("svg.sala-plan")?.setAttribute("aria-label", SM.fill(L.plan, { n, ...count }));
    label(n);
    showMine();
  };

  // marks on the hall: a ring round the reader's MPs and, on the page's own vote, round who broke the line; their
  // surnames beside (who broke the line only while they are 10 or fewer)
  const label = (/** @type {number} */ n) => {
    if (!labels) return;
    const own = n === first && marks;
    const ringed = new Set(mineIds), named = new Set(mineIds);
    if (own) for (const mp of rebels) { ringed.add(mp); if (rebels.size <= 10) named.add(mp); }
    const NS = "http://www.w3.org/2000/svg";
    const draw = () => {
      labels?.replaceChildren();
      // boxes taken by the rings and the names placed so far: a name goes above its seat, else below, else beside
      /** @type {[number, number, number, number][]} */
      const taken = [];
      for (const r of rects) {
        if (!ringed.has(Number(r.dataset.mp)) || !seatOf.has(Number(r.dataset.mp))) continue;
        const s = Number(r.getAttribute("width")) * 1.7, x = Number(r.getAttribute("x")) - s * 0.2, y = Number(r.getAttribute("y")) - s * 0.2;
        taken.push([x, y, x + s, y + s]);
      }
      for (const r of rects) {
        const mp = Number(r.dataset.mp);
        if (!ringed.has(mp) || !seatOf.has(mp)) continue;
        const size = Number(r.getAttribute("width")), cx = Number(r.getAttribute("x")) + size / 2, cy = Number(r.getAttribute("y")) + size / 2;
        const ring = document.createElementNS(NS, "circle");
        ring.setAttribute("cx", String(cx)); ring.setAttribute("cy", String(cy)); ring.setAttribute("r", String(size * 0.85));
        ring.setAttribute("class", mineIds.has(mp) ? "vhall-ring mine" : "vhall-ring");
        labels?.append(ring);
        if (!named.has(mp)) continue;
        const t = document.createElementNS(NS, "text");
        t.setAttribute("class", mineIds.has(mp) ? "vhall-label mine" : "vhall-label");
        const name = surname(mp), w = name.length * 8.4, up = size * 0.85 + 4;
        t.textContent = name;
        const spots = [[cx, cy - up], [cx, cy + up + 11], [cx + up + w / 2, cy + 5], [cx - up - w / 2, cy + 5], [cx, cy - up - 16], [cx, cy + up + 27]]
          .map(([x, y]) => [Math.min(Math.max(x, w / 2 + 2), 998 - w / 2), y]);
        const boxAt = (/** @type {number[]} */ [x, y]) => /** @type {[number, number, number, number]} */ ([x - w / 2, y - 12, x + w / 2, y + 3]);
        const free = spots.find((p) => { const a = boxAt(p); return !taken.some((b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]); }) || spots[0];
        taken.push(boxAt(free));
        t.setAttribute("x", String(free[0]));
        t.setAttribute("y", String(free[1]));
        labels?.append(t);
      }
    };
    draw();
    if ([...named].some((mp) => !mineIds.has(mp)) && !names) loadNames().then(draw, () => {});
  };

  // the reader's MPs and their vote, under the hall
  const showMine = () => {
    if (!mine.length) return;
    mineBox.hidden = false;
    mineBox.replaceChildren(el("p", { className: "vhall-mine-h" }, L.mine), el("ul", {}, mine.map((m) => {
      const seat = seatOf.get(Number(m.id));
      let code = seat ? seat[0] : "";
      if (shown === first && marks && code === "X") code = left.has(Number(m.id)) ? "L" : hall.has(Number(m.id)) ? "H" : "X";
      const fig = el("i", { className: `vfig ${code || "X"}`, role: "img" });
      if (seat) fig.style.setProperty("--kc", window.SM_CLUBS.colourVar(seat[1]));
      fig.setAttribute("aria-hidden", "true");
      return el("li", {}, fig, el("a", { href: `${D.root}posel/${m.id}.html`, textContent: m.name }),
        el("span", { className: "muted", textContent: seat ? L.vote[code] : "—" }));
    })));
  };

  // the caption: which vote the hall shows, a link to it, and the way back on a vote's page
  const describe = (/** @type {number} */ n) => {
    if (n === first && !list) { caption.textContent = defaultCaption; return; }
    const v = votes?.find((x) => x.n === n);
    if (!v) { caption.textContent = defaultCaption; return; }
    const name = lang === "pl" && v.s ? v.s : (v.t ? v.t[0].toUpperCase() + v.t.slice(1) : v.l?.[0] || "");
    const parts = [el("b", {}, `${n}. ${name}`), " · ", el("span", { className: `badge ${v.o}` }, lang === "pl" ? v.l[0] : v.l[1])];
    if (n !== first || list) parts.push(" ", el("a", { href: voteUrl(n), textContent: L.open }));
    caption.replaceChildren(...parts);
    if (n !== first && !list) {
      const back = el("button", { type: "button", className: "link-btn", textContent: L.back });
      back.addEventListener("click", () => show(first, true));
      caption.append(" · ", back);
    }
  };

  // the list's line of the vote shown
  const mark = (/** @type {number} */ n) => {
    if (!list) return;
    list.querySelector(".is-shown")?.classList.remove("is-shown");
    list.querySelector(`[data-n="${n}"]`)?.classList.add("is-shown");
  };

  /** @type {(n: number, pin?: boolean) => void} */
  const show = (n, pin = false) => {
    if (pin) pinned = n;
    const go = () => {
      if (!ballots[n]) return;
      shown = n;
      paint(n);
      describe(n);
      mark(n);
      sync();
    };
    if (ballots[n] && (votes || n === first)) go();
    else loadSitting().then(go, () => { caption.textContent = L.failed; });
  };

  // ---- the player: previous, play, next, and a slider over the sitting's votes with the days marked
  let timer = 0;
  const btn = (/** @type {string} */ cls, /** @type {string} */ title, /** @type {string} */ path) => {
    const b = el("button", { type: "button", className: `vhall-btn ${cls}`, title });
    b.setAttribute("aria-label", title);
    b.innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="${path}"/></svg>`;
    return b;
  };
  const prev = btn("prev", L.prev, "M15 5l-7 7 7 7"), next = btn("next", L.next, "M9 5l7 7-7 7");
  const play = btn("play", L.play, "M8 5v14l11-7z");
  const range = el("input", { type: "range", min: "1", max: String(Number(D.count) || 1), value: String(Number(D.index) || 1), className: "vhall-range" });
  range.setAttribute("aria-label", L.shown);
  const where = el("span", { className: "vhall-where" });
  const ticks = el("span", { className: "vhall-ticks", ariaHidden: "true" });
  player.append(el("div", { className: "vhall-ctl" }, prev, play, next, el("span", { className: "vhall-track" }, range, ticks), where));
  const index = () => votes ? votes.findIndex((v) => v.n === shown) : Number(D.index) - 1;
  const sync = () => {
    const i = index(), m = votes ? votes.length : Number(D.count);
    range.max = String(m);
    range.value = String(i + 1);
    const v = votes?.[i];
    const when = v?.d ? new Date(v.d).toLocaleString(lang === "pl" ? "pl" : "en-GB", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";
    where.replaceChildren(el("b", {}, SM.fill(L.of, { n: i + 1, m })));
    if (when) where.append(el("small", {}, when));
    prev.disabled = i <= 0;
    next.disabled = i >= m - 1;
  };
  const step = (/** @type {number} */ d) => loadSitting().then(() => {
    const i = index() + d;
    if (votes && i >= 0 && i < votes.length) show(votes[i].n, true);
    else stop();
  });
  const stop = () => {
    clearInterval(timer);
    timer = 0;
    play.classList.remove("on");
    play.title = L.play;
    play.setAttribute("aria-label", L.play);
    play.querySelector("path")?.setAttribute("d", "M8 5v14l11-7z");
  };
  prev.addEventListener("click", () => { stop(); step(-1); });
  next.addEventListener("click", () => { stop(); step(1); });
  play.addEventListener("click", () => {
    if (timer) { stop(); return; }
    loadSitting().then(() => {
      if (votes && index() >= votes.length - 1) show(votes[0].n, true);
      play.classList.add("on");
      play.title = L.pause;
      play.setAttribute("aria-label", L.pause);
      play.querySelector("path")?.setAttribute("d", "M7 5h4v14H7zM13 5h4v14h-4z");
      timer = window.setInterval(() => step(1), 1800);
    });
  });
  range.addEventListener("input", () => {
    stop();
    loadSitting().then(() => { const v = votes?.[Number(range.value) - 1]; if (v) show(v.n, true); });
  });
  const drawTicks = () => {
    const all = votes;
    if (!all) return;
    ticks.replaceChildren();
    all.forEach((v, i) => {
      if (i && v.d?.slice(0, 10) !== all[i - 1].d?.slice(0, 10)) {
        const t = el("i");
        t.style.left = `${(i / Math.max(1, all.length - 1)) * 100}%`;
        ticks.append(t);
      }
    });
  };

  // ---- the list's lines (the sitting page): pointed at, the hall shows their vote; clicked, it keeps it
  if (list) {
    const lineOf = (/** @type {EventTarget | null} */ t) => /** @type {HTMLElement | null} */ (t instanceof Element ? t.closest("[data-n]") : null);
    let hover = 0;
    list.addEventListener("pointerover", (e) => {
      const line = lineOf(e.target);
      if (!line || timer) return;
      clearTimeout(hover);
      hover = window.setTimeout(() => show(Number(line.dataset.n)), 60);
    });
    list.addEventListener("pointerleave", () => { clearTimeout(hover); if (!timer) show(pinned); });
    list.addEventListener("click", (e) => {
      const line = lineOf(e.target);
      if (!line || (e.target instanceof Element && e.target.closest("a, button, summary"))) return;
      stop();
      show(Number(line.dataset.n), true);
    });
    list.addEventListener("focusin", (e) => { const line = lineOf(e.target); if (line && !timer) show(Number(line.dataset.n), true); });
  }

  // ---- a seat's MP, vote and club on hover or focus
  const tip = el("div", { className: "vhall-tip", role: "status", hidden: true });
  plan.append(tip);
  const showTip = (/** @type {SVGRectElement} */ r) => {
    const mp = Number(r.dataset.mp), seat = seatOf.get(mp);
    if (!seat) { tip.hidden = true; return; }
    loadNames().then(() => {
      let code = seat[0];
      if (shown === first && marks && code === "X") code = left.has(mp) ? "L" : hall.has(mp) ? "H" : "X";
      tip.replaceChildren(el("b", {}, names?.[mp] || `#${mp}`), el("span", {}, SM.clubName(seat[1], D.root || "", { link: false })),
        el("span", {}, L.vote[code] + (shown === first && rebels.has(mp) ? ` · ${L.rebel}` : "")));
      const box2 = plan.getBoundingClientRect(), rb = r.getBoundingClientRect();
      tip.hidden = false;
      tip.style.left = `${Math.min(Math.max(0, rb.left - box2.left + rb.width / 2 - tip.offsetWidth / 2), box2.width - tip.offsetWidth)}px`;
      tip.style.top = `${rb.top - box2.top - tip.offsetHeight - 6}px`;
    }, () => {});
  };

  // ---- draw
  SM.json(D.plan || "").then((p) => {
    dashMask();
    const drawn = window.SejmHall.draw(p, { label: L.shown, has: () => true, figures: { vote: () => null, colour: () => "" } });
    rects = drawn.rects;
    labels = /** @type {SVGGElement} */ (document.createElementNS("http://www.w3.org/2000/svg", "g"));
    labels.setAttribute("class", "vhall-labels");
    drawn.svg.append(labels);
    plan.prepend(drawn.svg);
    for (const r of rects) if (r.dataset.mp) { r.setAttribute("tabindex", "-1"); }
    drawn.svg.addEventListener("pointerover", (/** @type {PointerEvent} */ e) => { if (e.target instanceof SVGRectElement && e.target.dataset.mp) showTip(e.target); });
    drawn.svg.addEventListener("pointerleave", () => { tip.hidden = true; });
    paint(first);
    player.hidden = false;
    sync();
    // the sitting page fills its list's hall at once; a vote's page waits for the player
    if (list) loadSitting().then(() => { drawTicks(); sync(); describe(shown); mark(shown); }, () => {});
    else play.addEventListener("click", () => loadSitting().then(drawTicks), { once: true });
    range.addEventListener("pointerdown", () => loadSitting().then(drawTicks), { once: true });
    prev.addEventListener("click", () => loadSitting().then(drawTicks), { once: true });
    next.addEventListener("click", () => loadSitting().then(drawTicks), { once: true });
  }).catch(() => {});
})();
