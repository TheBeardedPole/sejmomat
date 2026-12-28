// @ts-check
// The MP list (templates/mps.html; ux series sejmomat-posel-ux "sala jako wybierak"):
// - the hall picks an MP: every seat in its club's colour (dane/sala.json, static/hall.js); a seat opens the MP's
//   card beside the plan and marks the row in the table; the list's filters and search (static/app.js hides rows)
//   leave in colour only the seats of the MPs they keep;
// - "Twoi posłowie" (#twoi, where the header's pinned MPs link): the reader's own list from localStorage
//   "sejmomat-moi-poslowie" (static/profile.js pins them), each with a button to unpin.
(() => {
  const SM = /** @type {any} */ (window).SM, C = /** @type {any} */ (window).SM_CLUBS, H = /** @type {any} */ (window).SejmHall;
  if (!SM) return;
  const { el } = SM;

  // ---- the reader's own MPs
  const mineBox = /** @type {HTMLElement | null} */ (document.getElementById("twoi"));
  const KEY = "sejmomat-moi-poslowie";
  const readMine = () => {
    try {
      const list = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(list) ? list.filter((m) => m && Number.isInteger(m.id) && typeof m.name === "string") : [];
    } catch {
      return [];
    }
  };
  const drawMine = () => {
    if (!mineBox) return;
    const list = readMine(), base = mineBox.dataset.root || "";
    const labels = JSON.parse(mineBox.dataset.labels || "{}");
    const ul = /** @type {HTMLElement} */ (mineBox.querySelector("ul"));
    ul.replaceChildren(...list.map((m) => {
      const unpin = el("button", { type: "button", className: "btn2 small", textContent: labels.unpin });
      unpin.addEventListener("click", () => {
        try { localStorage.setItem(KEY, JSON.stringify(readMine().filter((x) => x.id !== m.id))); } catch { return; }
        window.dispatchEvent(new Event("sejmomat-my-mps"));
        drawMine();
      });
      const li = el("li", {}, el("a", { href: `${base}posel/${m.id}.html`, textContent: m.name }), " ",
        C && m.club ? SM.clubName(m.club, base, { label: C.isClub(m.club) ? C.label(m.club) : gettext("niezrzeszeni") }) : null, " ", unpin);
      if (C && m.club) li.style.setProperty("--kc", C.colourVar(m.club));
      return li;
    }));
    mineBox.hidden = !list.length;
  };
  drawMine();
  window.addEventListener("storage", (e) => { if (e.key === KEY) drawMine(); });

  // ---- the hall as a picker
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-mp-picker]"));
  const table = /** @type {HTMLTableElement | null} */ (document.getElementById("mp-table"));
  if (!box || !H || !C) return;
  const L = JSON.parse(box.dataset.labels || "{}");
  const base = box.dataset.root || "";
  const card = /** @type {HTMLElement} */ (box.parentElement?.querySelector(".mp-picker-card"));
  const fmt = new Intl.NumberFormat(document.documentElement.lang === "en" ? "en-GB" : "pl-PL", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });
  /** @type {Map<number, HTMLTableRowElement>} */
  const rowOf = new Map();
  for (const tr of table ? table.tBodies[0].rows : []) rowOf.set(Number(tr.dataset.id), tr);

  fetch(/** @type {string} */ (box.dataset.plan)).then((r) => r.json()).then((plan) => {
    /** @param {number} mp */
    const info = (mp) => plan.mps[mp] || [];
    const { svg, rects } = H.draw(plan, {
      label: box.dataset.label, className: "mp-picker-svg",
      has: (/** @type {number} */ mp) => mp in plan.mps,
      figures: { vote: () => null, colour: (/** @type {number} */ mp) => C.colourVar(info(mp)[1] || "") },
    });
    /** @type {SVGRectElement | null} */
    let current = null;
    /** @param {SVGRectElement} r */
    const choose = (r) => {
      const mp = Number(r.dataset.mp);
      const [name, club, , district, turnout, , questions, rebels] = info(mp);
      current?.classList.remove("picked");
      r.classList.add("picked");
      current = r;
      for (const tr of rowOf.values()) tr.classList.remove("picked");
      rowOf.get(mp)?.classList.add("picked");
      const facts = el("dl", { className: "mp-picker-facts" },
        el("div", {}, el("dt", { textContent: L.turnout }), el("dd", { textContent: fmt.format(turnout || 0) })),
        el("div", {}, el("dt", { textContent: L.rebels }), el("dd", { textContent: String(rebels || 0) })),
        el("div", {}, el("dt", { textContent: L.questions }), el("dd", { textContent: String(questions || 0) })));
      card.replaceChildren(H.card(mp, [
        el("b", { className: "mp-picker-name", textContent: name }),
        el("span", {}, C.isClub(club) ? SM.clubName(club, base) : L.independent, district ? ` · ${L.district} ${district}` : ""),
        facts,
        el("a", { className: "btn", href: `${base}posel/${mp}.html`, textContent: L.open }),
      ]));
      card.style.setProperty("--kc", C.colourVar(club || ""));
    };
    for (const r of rects) {
      const mp = Number(r.dataset.mp || 0);
      if (!mp) continue;
      const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
      t.textContent = info(mp)[0] || "";
      r.append(t);
      // a pointer picks a seat; the table below is the same list for the keyboard and screen readers
      r.addEventListener("click", () => choose(r));
    }
    box.append(svg);
    // the card opens on the reader's first own MP, if they have one
    const first = readMine().find((m) => m.id in plan.mps);
    const seat = first && rects.find((/** @type {SVGRectElement} */ r) => Number(r.dataset.mp) === first.id);
    if (seat) choose(seat);
    // the filters: the seats of the rows the table still shows stay in colour
    const sync = () => {
      const shown = new Set([...rowOf].filter(([, tr]) => !tr.hidden).map(([mp]) => mp));
      const all = shown.size === rowOf.size;
      svg.classList.toggle("filtered", !all);
      for (const r of rects) if (r.dataset.mp) r.classList.toggle("off", !all && !shown.has(Number(r.dataset.mp)));
    };
    if (table) {
      let queued = false;
      new MutationObserver(() => {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; sync(); });
      }).observe(table.tBodies[0], { attributes: true, attributeFilter: ["hidden"], subtree: true });
      sync();
    }
  }).catch(() => {});
})();
