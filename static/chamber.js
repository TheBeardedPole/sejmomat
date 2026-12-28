// The chamber as an editable vote (Co gdyby? in static/gdyby.js, predictions in static/predict.js): every
// seat of the Chancellery's plan (dane/sala.json, as the home page's plan) drawn as its MP's vote, a figure in
// the club's colour (static/hall.js figures: a circle "za", a cross "przeciw", a triangle "wstrzymał się", a dot
// "nie głosował"; a dashed ring "not set yet"), a tooltip on hover (name, club, faction, a note), a click opening a
// small menu (for, against, abstained, not voting, back to the start) that becomes a sheet at the bottom on
// phones, a brush (a vote picked first, then dragged across seats) and seats lit up as a group (a club or faction
// picked in a toolbar). A ring marks a changed seat. MPs who vote but have no seat in today's plan (they left the
// Sejm) are drawn in a row under the chamber.
//
// window.SejmChamber(box, plan, opts) -> { update(), light(ids | null), svg }
//   opts.state: Map mp -> "Y" | "N" | "A" | "X" | "?" (? = not set yet, predictions)
//   opts.was:   Map mp -> the starting choice (the real vote; changed seats get a ring), optional
//   opts.voters: ids to draw (default: every seat's MP)
//   opts.colour(mp) -> CSS colour of the MP's club (the figure's colour)
//   opts.info(mp) -> { name, club, clubId, extra } for the tooltip (clubId: the logo); opts.disabled(mp) -> bool
//   opts.onSet(mp, code | null): null = back to the start; opts.labels: { Y, N, A, X, "?", reset, close, sizes }
//   opts.brush() -> the brush's vote ("Y" | "N" | "A" | "X" | "?" | "R" back to the start) or null when it is off
//   opts.onBrush(mps, code): a stroke ended over these seats (each once, in order)
//   opts.readonly: no menu and no brush (the frame for other sites: ?ramka=1), the tooltip only
(() => {
  const NS = "http://www.w3.org/2000/svg";
  window.SejmChamber = (box, plan, opts) => {
    const L = opts.labels;
    const voters = new Set((opts.voters || plan.seats.map((s) => s[2]).filter(Boolean)).map(Number));
    const seated = new Set(plan.seats.map((s) => s[2]).filter(Boolean).map(Number));
    const extra = [...voters].filter((mp) => !seated.has(mp)).sort((a, b) => a - b);

    // the hall and the rostrum (static/hall.js), each seat a figure in its club's colour; MPs with no seat in
    // today's plan in a row under it
    const perRow = 40, extraRows = Math.ceil(extra.length / perRow), size = 13;
    const { svg, rects, G } = SejmHall.draw(plan, { className: "chamber-sim", role: "group", rostrumLabel: L.rostrum,
      has: (mp) => voters.has(mp), below: extra.length ? 24 + extraRows * 18 : 0,
      figures: { vote: (mp) => { const c = opts.state.get(mp) || "?"; return c === "?" ? "U" : c; }, colour: (mp) => opts.colour?.(mp) || "" } });
    const seats = new Map();   // mp -> rect
    for (const r of rects) if (r.dataset.mp) { r.setAttribute("tabindex", "0"); r.setAttribute("role", "button"); seats.set(Number(r.dataset.mp), r); }
    extra.forEach((mp, i) => {
      const r = document.createElementNS(NS, "rect");
      for (const [k, v] of Object.entries({ x: (16 + 8 + (i % perRow) * 18 - size / 2).toFixed(1),
        y: (G.H + 24 + Math.floor(i / perRow) * 18 - size / 2).toFixed(1), width: size, height: size, rx: size / 2, tabindex: 0, role: "button" })) r.setAttribute(k, v);
      r.dataset.mp = String(mp);
      const colour = opts.colour?.(mp);
      if (colour) r.style.setProperty("--kc", colour);
      seats.set(mp, r);
      svg.append(r);
    });
    if (extra.length) {
      const t = document.createElementNS(NS, "text");
      t.setAttribute("x", "16");
      t.setAttribute("y", String(G.H + 10));
      t.setAttribute("class", "chamber-extra");
      t.textContent = L.extra || "";
      svg.append(t);
    }
    // a ring per seat, over the figures (a stroke on a masked figure would be cut off): changed, lit, picked
    const ringLayer = document.createElementNS(NS, "g");
    ringLayer.setAttribute("class", "chamber-rings");
    ringLayer.setAttribute("aria-hidden", "true");
    const rings = new Map();
    for (const [mp, r] of seats) {
      const c = document.createElementNS(NS, "circle");
      c.setAttribute("cx", (Number(r.getAttribute("x")) + size / 2).toFixed(1));
      c.setAttribute("cy", (Number(r.getAttribute("y")) + size / 2).toFixed(1));
      c.setAttribute("r", String(size / 2 + 2.6));
      rings.set(mp, c);
      ringLayer.append(c);
    }
    svg.append(ringLayer);

    const tip = Object.assign(document.createElement("div"), { className: "chamber-tip", hidden: true });
    const menu = Object.assign(document.createElement("div"), { className: "chamber-menu", hidden: true });
    menu.setAttribute("role", "dialog");
    // the plan's size, small / medium / large, chosen above it and kept for every page that shows it
    const SIZE_KEY = "sejmomat-plan-rozmiar", S = L.sizes;
    // on a phone the whole plan fits the screen at first; larger sizes scroll sideways (static/style.css)
    let size0 = window.matchMedia?.("(max-width: 640px)").matches ? "S" : "L";
    try { const k = localStorage.getItem(SIZE_KEY); if (k === "S" || k === "M" || k === "L") size0 = k; } catch (e) { /* none */ }
    const sizes = document.createElement("div");
    sizes.className = "chamber-size";
    sizes.append(S.label);
    const setSize = (k) => {
      box.dataset.size = k;
      for (const b of sizes.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.k === k));
      try { localStorage.setItem(SIZE_KEY, k); } catch (e) { /* private mode */ }
    };
    for (const k of ["S", "M", "L"]) {
      const b = Object.assign(document.createElement("button"), { type: "button", textContent: S[k] });
      b.dataset.k = k;
      b.onclick = () => setSize(k);
      sizes.append(b);
    }
    box.classList.add("chamber-box");
    box.replaceChildren(sizes, svg, tip, menu);
    setSize(size0);

    const describe = (mp) => {
      const i = opts.info(mp) || {};
      const code = opts.state.get(mp);
      // the club with its logo (SM.clubLogo), then anything else the page adds (a faction)
      const sub = i.club || i.extra ? [i.clubId && SM.clubLogo(i.clubId), [i.club, i.extra].filter(Boolean).join(" · ")] : null;
      return [i.name || `#${mp}`, sub, L[code] || ""];
    };
    const place = (el, r) => {
      const b = r.getBoundingClientRect(), bb = box.getBoundingClientRect();
      el.style.left = `${Math.min(bb.width - 10, Math.max(10, b.left - bb.left + b.width / 2))}px`;
      el.style.top = `${b.top - bb.top}px`;
    };
    const showTip = (r) => {
      const mp = Number(r.dataset.mp), [name, sub, vote] = describe(mp);
      const line = (text, cls) => text && SM.el("span", { className: cls }, text);
      tip.replaceChildren(SejmHall.card(mp, [Object.assign(document.createElement("b"), { textContent: name }),
        line(sub, "muted"), line(vote, "chamber-tip-vote")]));
      tip.hidden = false;
      place(tip, r);
    };
    let open = null;
    const closeMenu = () => { const was = open; menu.hidden = true; open = null; if (was) update(); };
    const openMenu = (r) => {
      const mp = Number(r.dataset.mp);
      if (opts.readonly || opts.disabled?.(mp)) return;
      menu.hidden = true;
      open = r;
      tip.hidden = true;
      const [name, sub] = describe(mp);
      const btn = (code, label) => {
        const b = SM.el("button", { type: "button", className: `v-${code}` }, code !== "reset" && SM.el("i", { className: `vfig ${code}` }), label);
        if (opts.state.get(mp) === code) b.classList.add("on");
        b.onclick = () => { opts.onSet(mp, code === "reset" ? null : code); closeMenu(); };
        return b;
      };
      const head = Object.assign(document.createElement("p"), { className: "chamber-menu-head" });
      head.append(Object.assign(document.createElement("b"), { textContent: name }), ...(sub ? [document.createElement("br"), ...sub.filter(Boolean)] : []));
      const close = Object.assign(document.createElement("button"), { type: "button", className: "chamber-close", textContent: "×", title: L.close });
      close.onclick = closeMenu;
      menu.replaceChildren(close, head, Object.assign(document.createElement("div"), { className: "chamber-choices" }));
      menu.lastChild.append(btn("Y", L.Y), btn("N", L.N), btn("A", L.A), btn("X", L.X), btn("reset", L.reset));
      menu.hidden = false;
      place(menu, r);
      update();
      menu.querySelector("button.v-Y").focus({ preventScroll: true });
    };

    // the brush: a stroke from pointer down to up, each seat it passes once; shown at once, handed over at the end
    let stroke = null;   // { code, mps: [], seen: Set }
    const seatAt = (x, y) => { const t = document.elementFromPoint(x, y); return t && t.closest ? t.closest("rect[data-mp]") : null; };
    const paint = (r) => {
      if (!r || !stroke || !svg.contains(r)) return;
      const mp = Number(r.dataset.mp);
      if (stroke.seen.has(mp) || opts.disabled?.(mp)) return;
      stroke.seen.add(mp);
      stroke.mps.push(mp);
      const code = stroke.code === "R" ? (opts.was?.get(mp) || "?") : stroke.code;
      r.setAttribute("class", `v-${code === "?" ? "U" : code}`);
    };
    const endStroke = () => {
      if (!stroke) return;
      const { mps, code } = stroke;
      stroke = null;
      box.classList.remove("painting");
      if (mps.length) opts.onBrush?.(mps, code); else update();
    };
    svg.addEventListener("pointerdown", (e) => {
      const code = !opts.readonly && opts.brush?.();
      if (!code || e.button > 0) return;
      e.preventDefault();
      closeMenu();
      tip.hidden = true;
      stroke = { code, mps: [], seen: new Set() };
      box.classList.add("painting");
      paint(e.target.closest("rect[data-mp]"));
    });
    svg.addEventListener("pointermove", (e) => {
      if (!stroke) return;
      // coalesced points too, so a quick drag does not skip seats
      const pts = e.getCoalescedEvents ? e.getCoalescedEvents() : [];
      for (const p of pts.length ? pts : [e]) paint(seatAt(p.clientX, p.clientY));
    });
    addEventListener("pointerup", endStroke);
    addEventListener("pointercancel", endStroke);

    svg.addEventListener("pointerover", (e) => { const r = e.target.closest("rect[data-mp]"); if (r && !open && !stroke) showTip(r); });
    svg.addEventListener("pointerout", () => { tip.hidden = true; });
    svg.addEventListener("click", (e) => {
      if (opts.brush?.()) return;   // the brush did it on pointer down
      const r = e.target.closest("rect[data-mp]");
      if (r) openMenu(r);
    });
    svg.addEventListener("keydown", (e) => {
      const r = e.target.closest("rect[data-mp]");
      if (!r || (e.key !== "Enter" && e.key !== " ")) return;
      e.preventDefault();
      const code = opts.brush?.(), mp = Number(r.dataset.mp);
      if (code) { if (!opts.disabled?.(mp)) opts.onBrush?.([mp], code); } else openMenu(r);
    });
    // the seat the keyboard is on: ringed (an outline would be cut to the figure by its mask)
    svg.addEventListener("focusin", (e) => {
      const r = e.target.closest("rect[data-mp]");
      if (r && r.matches(":focus-visible")) rings.get(Number(r.dataset.mp))?.setAttribute("class", "picked");
    });
    svg.addEventListener("focusout", () => update());
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && open) closeMenu(); });
    document.addEventListener("pointerdown", (e) => { if (open && !menu.contains(e.target) && !svg.contains(e.target)) closeMenu(); });

    let lit = null;
    const update = () => {
      for (const [mp, r] of seats) {
        const code = opts.state.get(mp) || "?";
        r.setAttribute("class", `v-${code === "?" ? "U" : code}` + (opts.disabled?.(mp) ? " off" : "") + (lit && !lit.has(mp) ? " dim" : ""));
        r.setAttribute("aria-label", describe(mp).filter(Boolean).map((x) => (Array.isArray(x) ? x[1] : x)).join(", "));
        const moved = !!opts.was && opts.was.get(mp) !== code;
        rings.get(mp).setAttribute("class", r === open ? "picked" : lit && lit.has(mp) ? "lit" : moved ? "moved" : "");
      }
    };
    const light = (ids) => { lit = ids && ids.length ? new Set(ids.map(Number)) : null; update(); };
    update();
    return { update, light, svg };
  };
})();
