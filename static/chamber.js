// The chamber as an editable vote (Co gdyby? in static/gdyby.js, predictions in static/predict.js): every
// seat of the Chancellery's plan (dane/sala.json, as the home page's plan) coloured by its MP's vote,
// a tooltip on hover (name, club, faction, a note), a click opening a small menu (for, against,
// abstained, not voting, back to the start) that becomes a sheet at the bottom on phones, and seats lit
// up as a group (a club or faction picked in a toolbar). MPs who vote but have no seat in today's plan
// (they left the Sejm) are drawn in a row under the chamber.
//
// window.SejmChamber(box, plan, opts) -> { update(), light(ids | null) }
//   opts.state: Map mp -> "Y" | "N" | "A" | "X" | "?" (? = not set yet, predictions)
//   opts.was:   Map mp -> the starting choice (the real vote; marked when changed), optional
//   opts.voters: ids to draw (default: every seat's MP)
//   opts.info(mp) -> { name, club, clubId, extra } for the tooltip (clubId: the logo); opts.disabled(mp) -> bool
//   opts.onSet(mp, code | null): null = back to the start; opts.labels: { Y, N, A, X, "?", reset, close }
(() => {
  const NS = "http://www.w3.org/2000/svg";
  window.SejmChamber = (box, plan, opts) => {
    const L = opts.labels;
    const voters = new Set((opts.voters || plan.seats.map((s) => s[2]).filter(Boolean)).map(Number));
    const seated = new Set(plan.seats.map((s) => s[2]).filter(Boolean).map(Number));
    const extra = [...voters].filter((mp) => !seated.has(mp)).sort((a, b) => a - b);

    // the hall and the rostrum (static/hall.js); MPs with no seat in today's plan in a row under it
    const perRow = 40, extraRows = Math.ceil(extra.length / perRow), size = 13;
    const { svg, rects, G } = SejmHall.draw(plan, { className: "chamber-sim", role: "group", rostrumLabel: L.rostrum,
      has: (mp) => voters.has(mp), below: extra.length ? 24 + extraRows * 18 : 0 });
    const seats = new Map();   // mp -> rect
    for (const r of rects) if (r.dataset.mp) { r.setAttribute("tabindex", "0"); seats.set(Number(r.dataset.mp), r); }
    extra.forEach((mp, i) => {
      const r = document.createElementNS(NS, "rect");
      for (const [k, v] of Object.entries({ x: (16 + 8 + (i % perRow) * 18 - size / 2).toFixed(1),
        y: (G.H + 24 + Math.floor(i / perRow) * 18 - size / 2).toFixed(1), width: size, height: size, rx: 3, tabindex: 0 })) r.setAttribute(k, v);
      r.dataset.mp = mp;
      seats.set(mp, r);
      svg.append(r);
    });
    if (extra.length) {
      const t = document.createElementNS(NS, "text");
      t.setAttribute("x", 16);
      t.setAttribute("y", G.H + 10);
      t.setAttribute("class", "chamber-extra");
      t.textContent = L.extra || "";
      svg.append(t);
    }

    const tip = Object.assign(document.createElement("div"), { className: "chamber-tip", hidden: true });
    const menu = Object.assign(document.createElement("div"), { className: "chamber-menu", hidden: true });
    menu.setAttribute("role", "dialog");
    // the plan's size, small / medium / large, chosen above it and kept for every page that shows it
    const SIZE_KEY = "sejmomat-plan-rozmiar", S = L.sizes;
    let size0 = "M";
    try { size0 = ["S", "M", "L"].includes(localStorage.getItem(SIZE_KEY)) ? localStorage.getItem(SIZE_KEY) : "M"; } catch (e) { /* none */ }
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
    const closeMenu = () => { menu.hidden = true; open?.classList.remove("picked"); open = null; };
    const openMenu = (r) => {
      const mp = Number(r.dataset.mp);
      if (opts.disabled?.(mp)) return;
      closeMenu();
      open = r;
      r.classList.add("picked");
      tip.hidden = true;
      const [name, sub] = describe(mp);
      const btn = (code, label) => {
        const b = Object.assign(document.createElement("button"), { type: "button", textContent: label, className: `v-${code}` });
        if (opts.state.get(mp) === code) b.classList.add("on");
        b.onclick = () => { opts.onSet(mp, code === "reset" ? null : code); closeMenu(); };
        return b;
      };
      const head = Object.assign(document.createElement("p"), { className: "chamber-menu-head" });
      head.append(Object.assign(document.createElement("b"), { textContent: name }), ...(sub ? [document.createElement("br"), sub] : []));
      const close = Object.assign(document.createElement("button"), { type: "button", className: "chamber-close", textContent: "×", title: L.close });
      close.onclick = closeMenu;
      menu.replaceChildren(close, head, Object.assign(document.createElement("div"), { className: "chamber-choices" }));
      menu.lastChild.append(btn("Y", L.Y), btn("N", L.N), btn("A", L.A), btn("X", L.X), btn("reset", L.reset));
      menu.hidden = false;
      place(menu, r);
      menu.querySelector("button.v-Y").focus({ preventScroll: true });
    };
    svg.addEventListener("pointerover", (e) => { const r = e.target.closest("rect[data-mp]"); if (r && !open) showTip(r); });
    svg.addEventListener("pointerout", () => { tip.hidden = true; });
    svg.addEventListener("click", (e) => { const r = e.target.closest("rect[data-mp]"); if (r) openMenu(r); });
    svg.addEventListener("keydown", (e) => {
      const r = e.target.closest("rect[data-mp]");
      if (r && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openMenu(r); }
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
    document.addEventListener("pointerdown", (e) => { if (open && !menu.contains(e.target) && !svg.contains(e.target)) closeMenu(); });

    let lit = null;
    const update = () => {
      for (const [mp, r] of seats) {
        const code = opts.state.get(mp) || "?";
        r.setAttribute("class", `v-${code === "?" ? "U" : code}` + (opts.was && opts.was.get(mp) !== code ? " moved" : "")
          + (opts.disabled?.(mp) ? " off" : "") + (lit ? (lit.has(mp) ? " lit" : " dim") : "") + (r === open ? " picked" : ""));
        r.setAttribute("aria-label", describe(mp).filter(Boolean).join(", "));
      }
    };
    const light = (ids) => { lit = ids && ids.length ? new Set(ids.map(Number)) : null; update(); };
    update();
    return { update, light };
  };
})();
