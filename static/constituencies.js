// @ts-check
// okregi.html: the voivodeship select beside the map's measures (templates/_map.html) narrows the table to its
// constituencies and lights them on the map; "Województwo: wszystkie" shows the 41 again. Without scripts the
// select (inside the map's hidden bar) is not shown.
(() => {
  const select = /** @type {HTMLSelectElement | null} */ (document.querySelector("[data-voiv-select]"));
  if (!select) return;
  const rows = /** @type {HTMLElement[]} */ ([...document.querySelectorAll("table.dlist tbody tr")]);
  const note = /** @type {HTMLElement | null} */ (document.querySelector("[data-voiv-note]"));
  const areas = /** @type {HTMLElement[]} */ ([...document.querySelectorAll(".dmap-area")]);
  const byNum = new Map(rows.filter((r) => r.dataset.num).map((r) => [r.dataset.num || "", r.dataset.voiv || ""]));
  select.addEventListener("change", () => {
    const w = select.value;
    let shown = 0;
    for (const r of rows) {
      r.hidden = !!w && r.dataset.voiv !== w;
      if (!r.hidden && r.dataset.num) shown++;
    }
    for (const a of areas) a.classList.toggle("dim", !!w && byNum.get(a.dataset.num || "") !== w);
    if (note) {
      note.hidden = !w;
      note.textContent = w ? SM.fill(gettext("Województwo {name}: {n}."), { name: w, n: SM.count(shown, [gettext("{n} okręg"), gettext("{n} okręgi"), gettext("{n} okręgów")]) }) : "";
    }
    if (w && window.matchMedia("(max-width: 62.4375em)").matches) document.getElementById("tabela")?.scrollIntoView({ behavior: "smooth" });
  });
})();

// okreg/N.html: the hall beside the page (templates/district.html, block side), the constituency's MPs in their
// clubs' colours and every other seat faded (static/hall.js draws it from dane/sala.json).
(() => {
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-district-hall]"));
  const H = /** @type {any} */ (window).SejmHall, C = /** @type {any} */ (window).SM_CLUBS;
  if (!box || !H) return;
  /** @type {number[]} */
  const mine = JSON.parse(box.dataset.mps || "[]");
  SM.json(box.dataset.plan || "").then((plan) => {
    // plan.mps: {id: [name, club, …]} (sejmomat/interests.py hall)
    const who = new Map(Object.entries(plan.mps || {}).map(([id, m]) => [Number(id), /** @type {any[]} */ (m)]));
    const { svg, rects } = H.draw(plan, { label: box.dataset.label, className: "dhall-plan" });
    for (const r of rects) {
      const mp = Number(r.dataset.mp);
      if (!mine.includes(mp)) continue;
      r.classList.add("here");
      const [name, c] = who.get(mp) || [];
      if (c && C) r.style.setProperty("--kc", C.colourVar(c));
      if (name) {
        const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
        t.textContent = name;
        r.append(t);
      }
    }
    box.append(svg);
  }).catch(() => box.remove());
})();
