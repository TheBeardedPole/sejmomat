// @ts-check
// The upcoming sitting's page (templates/upcoming.html):
// - the countdown to the first day of the sitting, counted in Warsaw's calendar days in the browser (the page is
//   built once, so a number written into it would be stale);
// - the hall beside the agenda (static/hall.js on dane/sala.json): the seats in the clubs' colours, the MPs who present
//   points ringed and named;
// - the reader's pinned MPs (localStorage "sejmomat-moi-poslowie", static/header.js): a mark on the points they present
//   and a list under the hall of what each of them does at this sitting;
// - during the sitting, the slot of the Chancellery's timetable that is under way now ("wg harmonogramu").
(() => {
  const el = SM.el;
  const WARSAW = "Europe/Warsaw";

  /** Today's date in Warsaw, "YYYY-MM-DD". */
  const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: WARSAW });
  /** @param {string} a @param {string} b whole days from a to b */
  const daysBetween = (a, b) => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);

  // ---- the countdown
  const cd = /** @type {HTMLElement | null} */ (document.querySelector("[data-up-countdown]"));
  if (cd) {
    const L = JSON.parse(cd.dataset.labels || "{}");
    const n = daysBetween(today(), cd.dataset.start || "");
    const last = daysBetween(today(), cd.dataset.end || "");
    const box = /** @type {HTMLElement | null} */ (cd.querySelector(".up-cd-n"));
    if (box && last >= 0) {
      const num = /** @type {HTMLElement} */ (box.querySelector("b")), text = /** @type {HTMLElement} */ (box.querySelector("span"));
      if (n > 1) { num.textContent = String(n); text.textContent = L.many; }
      else if (n === 1) { text.textContent = L.tomorrow; }
      else if (n === 0) {
        // the first day: "today" until the hour the sitting begins, then it is under way
        const clock = new Date().toLocaleTimeString("sv-SE", { timeZone: WARSAW, hour: "2-digit", minute: "2-digit" });
        text.textContent = cd.dataset.at && clock < cd.dataset.at ? L.today : L.on;
      }
      else { text.textContent = L.on; }
      box.hidden = false;
    }
  }

  // ---- the timetable's slot of the moment (only the sitting's days; the page carries every slot)
  const plan = /** @type {HTMLElement | null} */ (document.querySelector("[data-up-plan-now]"));
  if (plan) {
    const L = JSON.parse(plan.dataset.labels || "{}");
    /** @type {{s: string, e: string, l: string, f: string, t: string}[]} */
    const slots = JSON.parse(plan.dataset.slots || "[]");
    // the slots are in Warsaw time without an offset: compare with Warsaw's clock written the same way
    const now = new Date().toLocaleString("sv-SE", { timeZone: WARSAW }).slice(0, 16).replace(" ", "T");
    const at = slots.find((s) => s.s <= now && now < s.e);
    if (at) {
      plan.replaceChildren(el("b", { textContent: `${L.now}: ` }), `${at.l} (${at.f}–${at.t}). `, el("span", { className: "muted", textContent: L.note }));
      plan.hidden = false;
    }
  }

  // ---- the hall, the presenters, the reader's MPs
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-up-hall]"));
  if (!box) return;
  const L = JSON.parse(box.dataset.labels || "{}");
  /** @type {{id: number, name: string, club: string, points: [number, string][]}[]} */
  const presenters = JSON.parse(box.dataset.presenters || "[]");
  const byId = new Map(presenters.map((p) => [Number(p.id), p]));
  /** @type {{id: number, name: string, club?: string}[]} */
  let mine = [];
  try { mine = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]").filter((/** @type {any} */ m) => m && Number.isInteger(m.id)); } catch { mine = []; }
  const mineIds = new Set(mine.map((m) => Number(m.id)));

  // a mark on the points the reader's MPs present
  for (const li of document.querySelectorAll("li.up-it[data-mps]")) {
    const ids = (li.getAttribute("data-mps") || "").split(" ").filter(Boolean).map(Number);
    if (!ids.some((id) => mineIds.has(id))) continue;
    li.classList.add("up-mine-row");
    const chip = /** @type {HTMLElement | null} */ (li.querySelector(".up-my"));
    if (chip) chip.hidden = false;
  }

  // what each of the reader's MPs does at this sitting
  const mineBox = /** @type {HTMLElement | null} */ (box.querySelector("[data-up-mine]"));
  if (mineBox && mine.length) {
    const rows = mine.map((m) => {
      const p = byId.get(Number(m.id));
      const what = p
        ? [`${L.speaks}: `, ...p.points.flatMap(([n, anchor], i) => [i ? ", " : "", el("a", { href: `#${anchor}`, textContent: `${L.point} ${n}` })])]
        : [L.none];
      return el("li", {}, el("a", { href: `${box.dataset.root}posel/${m.id}.html`, textContent: m.name }), " ", el("span", { className: p ? "" : "muted" }, ...what));
    });
    mineBox.replaceChildren(el("h3", { textContent: L.pin }), el("ul", { className: "up-who" }, ...rows));
    mineBox.hidden = false;
  }

  const H = /** @type {any} */ (window).SejmHall;
  const C = /** @type {any} */ (window).SM_CLUBS;
  const holder = /** @type {HTMLElement | null} */ (box.querySelector("[data-up-plan]"));
  if (!H || !holder) return;
  const NS = "http://www.w3.org/2000/svg";
  const draw = () => fetch(/** @type {string} */ (box.dataset.plan)).then((r) => r.json()).then((plan) => {
    /** @param {number} mp */
    const clubOf = (mp) => (plan.mps[mp] || [])[1] || "";
    const { svg, rects, G } = H.draw(plan, {
      label: L.seat, className: "up-hall-svg",
      has: (/** @type {number} */ mp) => mp in plan.mps,
      figures: { vote: () => null, colour: (/** @type {number} */ mp) => C.colourVar(clubOf(mp)) },
    });
    for (const r of rects) {
      const mp = Number(r.dataset.mp || 0);
      if (!mp) continue;
      const name = (plan.mps[mp] || [])[0] || "";
      const title = document.createElementNS(NS, "title");
      title.textContent = `${name} (${C.isClub(clubOf(mp)) ? C.label(clubOf(mp)) : gettext("niezrzeszeni")})`;
      r.append(title);
      const who = byId.get(mp), me = mineIds.has(mp);
      if (!who && !me) continue;
      const x = Number(r.getAttribute("x")) + Number(r.getAttribute("width")) / 2, y = Number(r.getAttribute("y")) + Number(r.getAttribute("height")) / 2;
      const ring = document.createElementNS(NS, "circle");
      Object.entries({ cx: x, cy: y, r: 13, class: me ? "hall-me-ring up-ring-mine" : "hall-me-ring" }).forEach(([k, v]) => ring.setAttribute(k, String(v)));
      const label = document.createElementNS(NS, "text");
      const left = x > G.width / 2;
      Object.entries({ x: left ? x - 18 : x + 18, y: y + 6, class: "hall-me-label", "text-anchor": left ? "end" : "start" }).forEach(([k, v]) => label.setAttribute(k, String(v)));
      label.textContent = name.split(/\s+/).slice(-1)[0];
      svg.append(ring, label);
    }
    holder.replaceChildren(svg);
  }).catch((e) => console.warn("hall", e));
  if (document.readyState === "complete") draw(); else window.addEventListener("load", draw);
})();
