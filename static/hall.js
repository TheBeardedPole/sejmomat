// The Sejm's plenary hall, drawn once for every page that shows it: the home page's plan
// (static/home.js), the editable vote of Co gdyby? and Przewiduj (static/chamber.js) and the
// Kompas's seat (static/kompas.js, also its share image). The seats come from dane/sala.json
// (the Chancellery's plan, tools/seating.py); each page colours them and adds its own hover,
// taps and marks. Loaded before those scripts; its <script> tag carries data-term for the
// photos' fallback address.
//
// window.SejmHall:
//   geometry(plan, opts) -> { X, Y, width, H, rostrum: { cx, cy, s } }   seat coordinates -> drawing
//     opts: width (1000), padX (16), padTop (16), padBottom (16), rostrum (true: room for it below)
//   draw(plan, opts) -> { svg, rects, G }   an <svg class="sala-plan …"> with a <rect> per seat, drawn as
//     a circle (data-mp when opts.has(mp), else class "free"), the rostrum and its label
//     opts: as geometry, and size (13), className, label (aria-label), role ("img"), has(mp),
//     rostrumLabel ("Mównica" / "Rostrum"), below (height kept free under the rostrum),
//     figures: { vote(mp) -> "Y"|"N"|"A"|"X"|null, colour(mp) -> CSS colour }: each seat its MP's vote as a
//     figure in the club's colour (static/frame.css .sala-plan.figures: a circle "za", a cross "przeciw",
//     a triangle "wstrzymał się", a dot "nie głosował"); a page can change a seat's vote later with
//     its class "v-<code>", as static/chamber.js does
//   drawRostrum(ctx, G, { colour, font })   the same rostrum on a canvas
//   card(mp, rows) -> <div class="hall-card">: the MP's photo beside rows (nodes or text)
//   photo(mp) -> <img>   the site's copy (static/foto/), else the Sejm's API, else none
//   zoom(svg), closeZoom()   open / close the full view by hand; every hall gets its button by itself (below)
window.SejmHall = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const me = document.currentScript;
  const STATIC = me?.src ? me.src.replace(/hall\.js(\?.*)?$/, "") : "/static/";
  const TERM = me?.dataset.term || "10";
  window.gettext ||= (s) => s;   // pages built before templates/base.html defined it: Polish until the rebuild
  const ROSTRUM = gettext("Mównica");
  const node = (tag, attrs = {}) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };

  const geometry = (plan, { width = 1000, padX = 16, padTop = 16, padBottom = 16, rostrum = true } = {}) => {
    const xs = plan.seats.map((p) => p[0]), ys = plan.seats.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const unit = (width - 2 * padX) / (x1 - x0);
    const X = (x) => padX + (x - x0) * unit, Y = (y) => padTop + (y - y0) * unit / plan.aspect;
    // the rostrum: in front of the front rows' middle; its sizes as drawn 1000 wide, scaled with the drawing
    const s = (width - 2 * padX) / 968;
    const front = Math.max(...plan.seats.filter((p) => Math.abs(p[0] - (x0 + x1) / 2) < (x1 - x0) * 0.08).map((p) => p[1]));
    return { X, Y, width, H: Math.round(Y(y1) + padBottom + (rostrum ? 34 * s : 0)), rostrum: { cx: width / 2, cy: Y(front) + 26 * s, s } };
  };

  // the figures' shapes, once a document: masks in the seat's own box (static/frame.css picks one per vote)
  const FIGURES = {
    N: "M3.93-7.1L7.1-3.93L3.17 0L7.1 3.93L3.93 7.1L0 3.17L-3.93 7.1L-7.1 3.93L-3.17 0L-7.1-3.93L-3.93-7.1L0-3.17Z",
    A: "M0-8L7.36 5.28L-7.36 5.28Z",
    X: "M2.92 0A2.92 2.92 0 1 0-2.92 0A2.92 2.92 0 1 0 2.92 0Z",
  };
  const figureMasks = () => {
    if (document.getElementById("sm-fig-N")) return;
    const box = node("svg", { width: 0, height: 0, "aria-hidden": "true", style: "position:absolute;width:0;height:0;overflow:hidden" });
    const defs = node("defs");
    for (const [code, d] of Object.entries(FIGURES)) {
      const m = node("mask", { id: `sm-fig-${code}`, maskUnits: "objectBoundingBox", maskContentUnits: "objectBoundingBox", x: 0, y: 0, width: 1, height: 1 });
      m.append(node("path", { d, fill: "#fff", transform: "translate(.5 .5) scale(.0625)" }));
      defs.append(m);
    }
    box.append(defs);
    document.body.append(box);
  };

  const draw = (plan, opts = {}) => {
    const G = geometry(plan, opts);
    const size = opts.size || 13, below = opts.below || 0;
    const fig = opts.figures;
    const svg = node("svg", { viewBox: `0 0 ${G.width} ${G.H + below}`, class: `sala-plan${fig ? " figures" : ""} ${opts.className || ""}`.trim(), role: opts.role || "img" });
    if (opts.label) svg.setAttribute("aria-label", opts.label);
    if (fig) figureMasks();
    const rects = plan.seats.map(([x, y, id]) => {
      // seats are circles (the new look's choice, December 2026); a figure other than "za" squares its box (rx: 0 in CSS)
      const r = node("rect", { x: (G.X(x) - size / 2).toFixed(1), y: (G.Y(y) - size / 2).toFixed(1), width: size, height: size, rx: size / 2 });
      const mp = id ? Number(id) : null;
      if (mp && (opts.has ? opts.has(mp) : true)) {
        r.dataset.mp = mp;
        const code = fig?.vote(mp);
        if (code) r.setAttribute("class", `v-${code}`);
        const colour = fig?.colour?.(mp);
        if (colour) r.style.setProperty("--kc", colour);
      } else r.setAttribute("class", "free");
      svg.append(r);
      return r;
    });
    if (opts.rostrum !== false) {
      const { cx, cy, s } = G.rostrum;
      svg.append(node("path", { d: `M ${cx - 70 * s} ${cy + 8 * s} Q ${cx} ${cy - 22 * s} ${cx + 70 * s} ${cy + 8 * s}`, class: "sala-rostrum" }));
      const t = node("text", { x: cx, y: cy + 26 * s, class: "sala-rostrum-label" });
      t.textContent = opts.rostrumLabel || ROSTRUM;
      svg.append(t);
    }
    return { svg, rects, G };
  };

  const drawRostrum = (d, G, { colour, font, label } = {}) => {
    const { cx, cy, s } = G.rostrum;
    d.save();
    d.strokeStyle = colour; d.lineWidth = 3 * s; d.lineCap = "round";
    d.beginPath(); d.moveTo(cx - 70 * s, cy + 8 * s); d.quadraticCurveTo(cx, cy - 22 * s, cx + 70 * s, cy + 8 * s); d.stroke();
    d.fillStyle = colour; d.font = font || `600 ${Math.round(15 * s)}px system-ui, sans-serif`; d.textAlign = "center";
    if ("letterSpacing" in d) d.letterSpacing = `${(0.06 * 15 * s).toFixed(1)}px`;
    d.fillText((label || ROSTRUM).toUpperCase(), cx, cy + 26 * s);
    d.restore();
  };

  const photo = (mp) => {
    const img = Object.assign(document.createElement("img"), { className: "hall-card-photo", src: `${STATIC}foto/${mp}.jpg`, alt: "", width: 55, height: 68 });
    img.addEventListener("error", () => {
      if (!img.dataset.api) { img.dataset.api = "1"; img.src = `https://api.sejm.gov.pl/sejm/term${TERM}/MP/${mp}/photo-mini`; } else img.remove();
    });
    return img;
  };

  const card = (mp, rows) => {
    const text = document.createElement("div");
    text.className = "hall-card-text";
    text.append(...rows.filter((r) => r !== null && r !== undefined && r !== false));
    const box = document.createElement("div");
    box.className = "hall-card";
    box.append(photo(mp), text);
    return box;
  };

  // ---- the full view: every hall drawn above (an <svg class="sala-plan"> with seats) gets a button in its corner
  // that opens it over the whole window, scaled to fit, with the vote's title, its result and a legend; a card per
  // MP on hover (a tap on phones). The page's own svg is moved into the view and back, so what the page does with
  // it (Co gdyby?'s menu and brush, a vote picked on the tape) goes on working there, on the same state. An editable
  // chamber (static/chamber.js) moves with its box and keeps its own card and menu. A hall opts out with the class
  // "no-zoom"; a page can name the result shown with data-hall-result="<selector>" on an ancestor.
  const ZOOM = {
    open: gettext("Powiększ salę"), close: gettext("Zamknij pełny widok sali"), title: gettext("Sala posiedzeń"),
    profile: gettext("Strona posła"), district: gettext("okręg"), independent: gettext("niezrzeszony"),
    other: gettext("inaczej niż większość klubu"),
    votes: { Y: gettext("za"), N: gettext("przeciw"), A: gettext("wstrzymał się"), X: gettext("nie głosował"),
      L: gettext("opuścił salę"), H: gettext("na sali, bez głosu"), U: gettext("bez typu") },
  };
  const LEGEND = ["Y", "N", "A", "X", "L", "H"];   // the last two only where the hall shows them
  const root = () => {
    const a = document.querySelector("a.brand");
    return a ? new URL((a.getAttribute("href") || "").replace(/index\.html$/, ""), location.href).href : STATIC.replace(/static\/$/, "");
  };
  let planP = null;
  const plan = () => (planP ||= fetch(`${STATIC.replace(/static\/$/, "")}dane/sala.json`).then((r) => r.json()).catch(() => null));
  const h = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const voteOf = (r) => ((r.getAttribute("class") || "").match(/\bv-([A-Z])\b/) || [])[1] || null;
  // a seat voting otherwise than most of its club in this hall: clubs told apart by the figure's colour, which is
  // the club's at the vote; only where 3 or more of the club voted
  const others = (svg) => {
    const by = new Map();
    for (const r of svg.querySelectorAll("rect[data-mp]")) {
      const c = voteOf(r), k = r.style.getPropertyValue("--kc");
      if (!k || !"YNA".includes(c || "-")) continue;
      if (!by.has(k)) by.set(k, []);
      by.get(k).push([r, c]);
    }
    const out = new Set();
    for (const seats of by.values()) {
      if (seats.length < 3) continue;
      const n = { Y: 0, N: 0, A: 0 };
      for (const [, c] of seats) n[c]++;
      const top = Object.entries(n).sort((a, b) => b[1] - a[1]);
      if (top[0][1] === top[1][1]) continue;   // no majority: nobody "otherwise"
      for (const [r, c] of seats) if (c !== top[0][0]) out.add(r);
    }
    return out;
  };

  let view = null;   // the open full view: { box, back, unit, place, ... }
  const close = () => {
    if (!view) return;
    const v = view;
    view = null;
    v.mirror?.disconnect();
    if (v.over) {
      v.svg.removeEventListener("pointerover", v.over);
      v.svg.removeEventListener("pointerleave", v.leave);
      v.svg.removeEventListener("focusin", v.focus);
    }
    v.place.replaceWith(v.unit);
    v.box.remove();
    document.documentElement.classList.remove("hall-zoom-open");
    v.back?.focus({ preventScroll: true });
  };
  const titleOf = (svg) => {
    const h1 = document.querySelector("main h1, h1");
    let sub = "";
    for (let el = svg.parentElement; el && el.tagName !== "MAIN" && el !== document.body; el = el.parentElement) {
      const hd = el.querySelector(":scope > h2, :scope > h3, :scope > header h2, :scope > header h3");
      if (hd && hd.textContent.trim() !== (h1?.textContent || "").trim()) { sub = hd.textContent.trim(); break; }
    }
    return [(h1?.textContent || ZOOM.title).trim().replace(/\s+/g, " "), sub.replace(/\s+/g, " ")];
  };
  const resultOf = (svg) => {
    for (let el = svg.parentElement; el && el !== document.body; el = el.parentElement) {
      const named = el.dataset?.hallResult && document.querySelector(el.dataset.hallResult);
      if (named) return named;
      const found = el.querySelector(".tool-result") || el.querySelector(".rbar:not(.mini)");
      if (found && !found.closest(".hall-zoom")) return found;
      if (el.tagName === "MAIN") break;
    }
    return null;
  };
  const open = (svg, back) => {
    if (view) close();
    const unit = svg.closest(".chamber-box") || svg;
    const chamber = unit !== svg;
    const rect = unit.getBoundingClientRect();
    const place = h("div", "hall-zoom-place");
    place.style.height = `${Math.round(rect.height)}px`;
    const [title, sub] = titleOf(svg);
    const box = h("div", "hall-zoom");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    const panel = h("div", "hall-zoom-panel");
    const head = h("div", "hall-zoom-head");
    const hd = h("div", "hall-zoom-title");
    const h2 = h("h2", "", title);
    h2.id = "hall-zoom-h";
    box.setAttribute("aria-labelledby", h2.id);
    hd.append(h2);
    if (sub) hd.append(h("p", "hall-zoom-sub", sub));
    const x = h("button", "hall-zoom-x", "×");
    x.type = "button";
    x.setAttribute("aria-label", ZOOM.close);
    x.title = ZOOM.close;
    x.onclick = close;
    head.append(hd, x);
    const res = h("div", "hall-zoom-result");
    const source = resultOf(svg);
    const copy = () => {
      if (!source) return;
      const c = source.cloneNode(true);
      for (const n of c.querySelectorAll("[id]")) n.removeAttribute("id");
      for (const n of c.querySelectorAll("button, input, select, textarea, a")) n.setAttribute("tabindex", "-1");
      res.replaceChildren(c);
    };
    copy();
    const stage = h("div", "hall-zoom-stage" + (chamber ? " chamber" : ""));
    panel.append(head);
    if (source) panel.append(res);
    panel.append(stage);
    if (svg.classList.contains("figures")) {
      const ul = h("ul", "vfig-legend hall-zoom-legend");
      for (const c of LEGEND.filter((x) => "YNAX".includes(x) || svg.querySelector(`rect.v-${x}`))) { const li = h("li"); const i = h("i", `vfig ${c}`); i.style.setProperty("--kc", "var(--muted)"); li.append(i, ZOOM.votes[c]); ul.append(li); }
      panel.append(ul);
    }
    const pop = h("div", "hall-zoom-pop");
    pop.hidden = true;
    box.append(panel, pop);
    unit.replaceWith(place);
    stage.append(unit);
    document.body.append(box);
    document.documentElement.classList.add("hall-zoom-open");
    // on a narrow screen the hall is drawn wider than the window and scrolls sideways: start from its middle
    requestAnimationFrame(() => {
      for (const s of [stage, stage.querySelector(".chamber-box")]) if (s) s.scrollLeft = (s.scrollWidth - s.clientWidth) / 2;
    });
    view = { box, back, unit, place, svg, mirror: null, over: null, leave: null, focus: null };
    if (source) {
      // the result as it changes (the tools' result follows every changed seat)
      view.mirror = new MutationObserver(copy);
      view.mirror.observe(source, { childList: true, subtree: true, attributes: true, characterData: true });
    }
    const otherwise = svg.classList.contains("figures") ? others(svg) : new Set();

    // the MP's card: the page's own in an editable chamber, else this one
    let shownFor = null;
    const hide = () => { pop.hidden = true; shownFor = null; };
    const show = async (r) => {
      const mp = Number(r.dataset.mp);
      const p = await plan();
      if (!view || view.box !== box) return;
      const m = p?.mps?.[mp] || [];
      const C = window.SM_CLUBS, SM = window.SM;
      const club = m[1];
      const clubLine = club && club !== "niez." && SM ? SM.clubName(club, root(), { label: m[2], link: false }) : h("span", "", ZOOM.independent);
      const meta = h("span", "muted");
      meta.append(clubLine);
      if (m[3]) meta.append(` · ${ZOOM.district} ${m[3]}`);
      const code = voteOf(r);
      const rows = [h("b", "", m[0] || `#${mp}`), meta];
      if (code && ZOOM.votes[code]) {
        const line = h("span", "hall-zoom-vote");
        const i = h("i", `vfig ${"YNAXLH".includes(code) ? code : "X"}`);
        const kc = r.style.getPropertyValue("--kc");
        if (kc) i.style.setProperty("--kc", kc);
        line.append(i, ZOOM.votes[code]);
        if (otherwise.has(r)) line.append(h("span", "hall-zoom-other", ZOOM.other));
        rows.push(line);
      }
      const a = h("a", "hall-zoom-link", ZOOM.profile);
      a.href = `${root()}posel/${mp}.html`;
      rows.push(a);
      pop.replaceChildren(card(mp, rows));
      pop.hidden = false;
      shownFor = r;
      // beside the seat, inside the window
      const b = r.getBoundingClientRect(), w = pop.offsetWidth, ph = pop.offsetHeight, pad = 8;
      let left = b.left + b.width / 2 - w / 2, top = b.top - ph - 10;
      if (top < pad) top = b.bottom + 10;
      left = Math.max(pad, Math.min(innerWidth - w - pad, left));
      top = Math.max(pad, Math.min(innerHeight - ph - pad, top));
      pop.style.left = `${Math.round(left)}px`;
      pop.style.top = `${Math.round(top)}px`;
    };
    if (!chamber) {
      svg.addEventListener("pointerover", view.over = (e) => { if (e.pointerType === "mouse") { const r = e.target.closest?.("rect[data-mp]"); if (r) show(r); } });
      svg.addEventListener("pointerleave", view.leave = (e) => { if (e.pointerType === "mouse" && !pop.matches(":hover")) hide(); });
      pop.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hide(); });
      // a tap shows the card first (it holds the link); the page's own click (go to the MP) only on a mouse
      box.addEventListener("click", (e) => {
        const r = e.target.closest?.("rect[data-mp]");
        if (!r || !svg.contains(r)) return;
        if (e.pointerType === "mouse" || (e.pointerType === undefined && matchMedia("(hover: hover)").matches)) return;
        e.stopPropagation();
        e.preventDefault();
        if (shownFor === r) hide(); else show(r);
      }, true);
      svg.addEventListener("focusin", view.focus = (e) => { const r = e.target.closest?.("rect[data-mp]"); if (r) show(r); });
    }
    // closing: the ×, Escape, a click on the backdrop; Tab stays inside
    box.addEventListener("pointerdown", (e) => { if (e.target === box) close(); });
    box.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        // an open chamber menu closes first (static/chamber.js listens on the document)
        if (chamber && unit.querySelector(".chamber-menu:not([hidden])")) return;
        e.preventDefault();
        if (!pop.hidden) hide(); else close();
      } else if (e.key === "Tab") {
        const f = [...box.querySelectorAll("button, a[href], [tabindex='0'], input, select")].filter((n) => n.offsetParent !== null && n.tabIndex >= 0);
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });
    addEventListener("scroll", hide, { passive: true, once: true });
    x.focus({ preventScroll: true });
  };

  // the button in each hall's corner, kept there as the page resizes
  const PHONE = matchMedia("(max-width: 40em)");
  const ICON = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const sized = new ResizeObserver((items) => { for (const it of items) it.target._zoomPlace?.(); });
  const enhance = (svg) => {
    if (svg._zoom || svg.classList.contains("no-zoom") || !svg.querySelector("rect[data-mp]")) return;
    svg._zoom = true;
    const btn = h("button", "hall-zoom-btn");
    btn.type = "button";
    btn.innerHTML = ICON;
    btn.append(h("span", "hall-zoom-btn-t", ZOOM.open));
    btn.setAttribute("aria-label", ZOOM.open);
    btn.title = ZOOM.open;
    btn.onclick = (e) => { e.stopPropagation(); open(svg, btn); };
    const unitOf = () => svg.closest(".chamber-box") || svg;
    svg._zoomPlace = () => {
      if (svg.closest(".hall-zoom")) { btn.hidden = true; return; }
      const u = unitOf();
      if (btn.parentElement !== u.parentElement || btn.nextSibling !== u) u.before(btn);
      // an svg element has no offsetWidth: its box comes from getBoundingClientRect (0 wide when hidden)
      const wide = svg.getBoundingClientRect().width;
      btn.hidden = !wide;
      btn.classList.toggle("tight", wide < 620);
      if (btn.hidden) return;
      // the svg's top right corner (its box's, when a phone scrolls a wide hall inside it), measured from the button's own offset parent (scrolled or not)
      const a = svg.getBoundingClientRect(), op = btn.offsetParent;
      const p = op ? op.getBoundingClientRect() : { left: -scrollX, top: -scrollY };
      const sl = op ? op.scrollLeft - op.clientLeft : 0, st = op ? op.scrollTop - op.clientTop : 0;
      btn.style.left = `${Math.round(Math.min(a.right, u.getBoundingClientRect().right) - p.left + sl - btn.offsetWidth - 6)}px`;
      btn.style.top = `${Math.round(a.top - p.top + st + 6)}px`;
    };
    unitOf().before(btn);
    sized.observe(svg);
    svg._zoomPlace();
    // on a phone a tap on a plain hall opens the full view (seats are too small to aim at); an editable chamber
    // keeps its taps (the menu, the brush) and opens with the button
    svg.addEventListener("click", (e) => {
      if (!PHONE.matches || svg.closest(".hall-zoom") || svg.closest(".chamber-box")) return;
      e.stopPropagation();
      e.preventDefault();
      open(svg, btn);
    }, true);
  };
  const scan = (n) => {
    if (n.nodeType !== 1) return;
    // a hall is often drawn into an svg already in the page: its seats arrive after the svg itself
    const host = n.closest?.("svg.sala-plan");
    if (host) enhance(host);
    for (const s of n.querySelectorAll?.("svg.sala-plan") || []) enhance(s);
  };
  const watch = () => {
    scan(document.body);
    new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) scan(n); }).observe(document.body, { childList: true, subtree: true });
    addEventListener("resize", () => { for (const s of document.querySelectorAll("svg.sala-plan")) s._zoomPlace?.(); });
  };
  if (document.body) watch(); else document.addEventListener("DOMContentLoaded", watch);

  return { geometry, draw, drawRostrum, card, photo, zoom: (svg) => open(svg, null), closeZoom: close };
})();
