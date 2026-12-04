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
//   opts.info(mp) -> { name, club, extra } for the tooltip; opts.disabled(mp) -> bool
//   opts.onSet(mp, code | null): null = back to the start; opts.labels: { Y, N, A, X, "?", reset, close }
(() => {
  const NS = "http://www.w3.org/2000/svg";
  window.SejmChamber = (box, plan, opts) => {
    const L = opts.labels;
    const voters = new Set((opts.voters || plan.seats.map((s) => s[2]).filter(Boolean)).map(Number));
    const seated = new Set(plan.seats.map((s) => s[2]).filter(Boolean).map(Number));
    const extra = [...voters].filter((mp) => !seated.has(mp)).sort((a, b) => a - b);

    const xs = plan.seats.map((p) => p[0]), ys = plan.seats.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const W = 1000, pad = 16, unit = (W - 2 * pad) / (x1 - x0), size = 13;
    const hallH = (y1 - y0) * unit / plan.aspect + 2 * pad;
    const perRow = 40, extraRows = Math.ceil(extra.length / perRow);
    const H = Math.round(hallH + (extra.length ? 24 + extraRows * 18 : 0));
    const X = (x) => pad + (x - x0) * unit, Y = (y) => pad + (y - y0) * unit / plan.aspect;

    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("class", "sala-plan chamber-sim");
    svg.setAttribute("role", "group");
    const seats = new Map();   // mp -> rect
    const addSeat = (cx, cy, mp) => {
      const r = document.createElementNS(NS, "rect");
      r.setAttribute("x", (cx - size / 2).toFixed(1));
      r.setAttribute("y", (cy - size / 2).toFixed(1));
      r.setAttribute("width", size);
      r.setAttribute("height", size);
      r.setAttribute("rx", 3);
      if (mp && voters.has(mp)) {
        r.dataset.mp = mp;
        r.setAttribute("tabindex", "0");
        seats.set(mp, r);
      } else r.classList.add("free");
      svg.append(r);
    };
    for (const [x, y, mp] of plan.seats) addSeat(X(x), Y(y), mp ? Number(mp) : null);
    extra.forEach((mp, i) => addSeat(pad + 8 + (i % perRow) * 18, hallH + 24 + Math.floor(i / perRow) * 18, mp));
    if (extra.length) {
      const t = document.createElementNS(NS, "text");
      t.setAttribute("x", pad);
      t.setAttribute("y", hallH + 10);
      t.setAttribute("class", "chamber-extra");
      t.textContent = L.extra || "";
      svg.append(t);
    }

    const tip = Object.assign(document.createElement("div"), { className: "chamber-tip", hidden: true });
    const menu = Object.assign(document.createElement("div"), { className: "chamber-menu", hidden: true });
    menu.setAttribute("role", "dialog");
    // the plan's size, small / medium / large, chosen above it and kept for every page that shows it
    const SIZE_KEY = "sejmomat-plan-rozmiar", S = L.sizes || { label: "Plan sali:", S: "mały", M: "średni", L: "duży" };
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
      return [i.name || `#${mp}`, [i.club, i.extra].filter(Boolean).join(" · "), L[code] || ""];
    };
    const place = (el, r) => {
      const b = r.getBoundingClientRect(), bb = box.getBoundingClientRect();
      el.style.left = `${Math.min(bb.width - 10, Math.max(10, b.left - bb.left + b.width / 2))}px`;
      el.style.top = `${b.top - bb.top}px`;
    };
    const showTip = (r) => {
      const [name, sub, vote] = describe(Number(r.dataset.mp));
      tip.replaceChildren(Object.assign(document.createElement("b"), { textContent: name }),
        ...(sub ? [document.createElement("br"), sub] : []), ...(vote ? [document.createElement("br"), vote] : []));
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
