// @ts-check
// The new MP and club pages (templates/mp.html, club.html, clubs.html; templates/_profile.html):
// - the hall beside the page ([data-hall-focus], drawn by static/hall.js from dane/sala.json): every seat in its
//   club's colour, or only one club's (the rest faded), the MP's own seat ringed and named, and a club's ballots in
//   a vote as figures (static/frame.css .sala-plan.figures);
// - "Przypnij": the MP in the reader's own list, localStorage "sejmomat-moi-poslowie" ([{id, name, club, d?}]: club "" for
//   an independent; entries with "d" are a constituency's MPs, added together by static/district.js; no limit, as the
//   home page and the command palette take a list of any length), read by the header, static/header.js, which redraws on the "sejmomat-my-mps" event);
// "Obserwuj", "Cytuj" and "Osadź" are the shared page actions (templates/_follow.html, static/actions.js).
(() => {
  const KEY = "sejmomat-moi-poslowie";
  const C = /** @type {any} */ (window).SM_CLUBS;

  /** @returns {{ id: number, name: string, club?: string, d?: number }[]} */
  const readMine = () => {
    try {
      const list = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(list) ? list.filter((m) => m && Number.isInteger(m.id) && typeof m.name === "string") : [];
    } catch {
      return [];
    }
  };
  /** @param {{ id: number, name: string, club?: string }[]} list */
  const saveMine = (list) => {
    try {
      localStorage.setItem(KEY, JSON.stringify(list));
    } catch {
      return false;
    }
    window.dispatchEvent(new Event("sejmomat-my-mps"));
    return true;
  };

  for (const btn of /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll("[data-pin]"))) {
    const me = JSON.parse(btn.dataset.pin || "{}");
    const label = /** @type {HTMLElement} */ (btn.querySelector("span"));
    const sync = () => {
      const on = readMine().some((m) => m.id === me.id);
      btn.setAttribute("aria-pressed", String(on));
      label.textContent = (on ? btn.dataset.on : btn.dataset.off) || "";
      btn.title = label.textContent;   // the profile's round icon shows it as a tip
    };
    btn.hidden = false;
    sync();
    btn.addEventListener("click", () => {
      const list = readMine();
      const on = list.some((m) => m.id === me.id);
      saveMine(on ? list.filter((m) => m.id !== me.id) : [...list, me]);
      sync();
      /** @type {any} */ (window).smTrack?.("mp_pin", { feature: on ? "unpin" : "pin" });
    });
    window.addEventListener("storage", (e) => { if (e.key === KEY) sync(); });
  }

  // the hall: static/hall.js comes with the frame's side, after the content in the page, so it is drawn once every
  // deferred script has run
  const NS = "http://www.w3.org/2000/svg";
  if (document.readyState === "complete") drawHalls();
  else document.addEventListener("DOMContentLoaded", drawHalls);

  /** Where the surname goes: beside the seat, or, when that would cover a seat of the MP's own club (Konieczny's name lay
   * over Stożek's seat), a little up or down with a line to the ring, if a place there covers none.
   * @param {number} x @param {number} y the seat's middle @param {string} text @param {number[][]} own the club's other seats
   * @param {number} width @param {number} height the drawing's
   * @returns {{x: number, y: number, left: boolean, line: number[] | null}} */
  function labelPlace(x, y, text, own, width, height) {
    const w = text.length * 15.5, left = x > width / 2;
    /** @param {{x: number, y: number, left: boolean, line: number[] | null}} p */
    const clear = (p) => {
      const x0 = p.left ? p.x - w : p.x, x1 = x0 + w, y0 = p.y - 22, y1 = p.y + 6;
      if (x0 < 0 || x1 > width || y0 < 0 || y1 > height) return false;
      return own.every(([a, b]) => {
        if (a > x0 - 8 && a < x1 + 8 && b > y0 - 8 && b < y1 + 8) return false;
        if (!p.line) return true;
        const [ax, ay, bx, by] = p.line, t = Math.max(0, Math.min(1, ((a - ax) * (bx - ax) + (b - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)));
        return Math.hypot(a - ax - t * (bx - ax), b - ay - t * (by - ay)) > 8;
      });
    };
    const beside = { x: left ? x - 18 : x + 18, y: y + 6, left, line: null };
    if (clear(beside)) return beside;
    for (const dx of [28, 48, 68]) for (const dy of [-32, 32, -52, 52]) for (const l of [left, !left]) {
      const s = l ? -1 : 1, d = Math.hypot(dx, dy);
      const p = { x: x + s * (dx + 5), y: y + dy + 8, left: l, line: [x + s * 13 * dx / d, y + 13 * dy / d, x + s * dx, y + dy] };
      if (clear(p)) return p;
    }
    return beside;   // in the middle of a large club: every place covers someone
  }

  function drawHalls() {
  const H = /** @type {any} */ (window).SejmHall;
  const boxes = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-hall-focus]"));
  if (!boxes.length || !H) return;
  fetch(/** @type {string} */ (boxes[0].dataset.plan)).then((r) => r.json()).then((plan) => {
    for (const box of boxes) {
      const club = box.dataset.club || "", me = Number(box.dataset.mp || 0), grey = box.dataset.grey !== undefined;
      /** @type {Record<string, number[]>} */
      const ballots = box.dataset.ballots ? JSON.parse(box.dataset.ballots) : {};
      /** @type {Map<number, string>} */
      const vote = new Map();
      for (const [code, ids] of Object.entries(ballots)) for (const id of ids) vote.set(Number(id), code);
      /** @param {number} mp */
      const clubOf = (mp) => (plan.mps[mp] || [])[1] || "";
      const { svg, rects, G } = H.draw(plan, {
        label: box.dataset.label, className: "hall-focus-svg",
        has: (/** @type {number} */ mp) => mp in plan.mps,
        figures: {
          vote: (/** @type {number} */ mp) => (vote.size && clubOf(mp) === club ? vote.get(mp) || "X" : null),
          colour: (/** @type {number} */ mp) => C.colourVar(clubOf(mp)),
        },
      });
      for (const r of rects) {
        const mp = Number(r.dataset.mp || 0);
        if (!mp) continue;
        const name = (plan.mps[mp] || [])[0] || "";
        const t = document.createElementNS(NS, "title");
        t.textContent = `${name} (${C.isClub(clubOf(mp)) ? C.label(clubOf(mp)) : gettext("niezrzeszeni")})`;
        r.append(t);
        // "grey": the other clubs lose their colours (an MP outside any club: every other seat)
        if (club ? clubOf(mp) !== club : grey && mp !== me) r.classList.add("dim");
        if (me && mp === me) {
          r.classList.add("me");
          // a ring and the surname beside the seat
          const x = Number(r.getAttribute("x")) + Number(r.getAttribute("width")) / 2, y = Number(r.getAttribute("y")) + Number(r.getAttribute("height")) / 2;
          const ring = document.createElementNS(NS, "circle");
          Object.entries({ cx: x, cy: y, r: 13, class: "hall-me-ring" }).forEach(([k, v]) => ring.setAttribute(k, String(v)));
          const label = document.createElementNS(NS, "text");
          label.textContent = name.split(/\s+/).slice(-1)[0];
          const own = club ? rects.filter((/** @type {SVGRectElement} */ o) => o !== r && o.dataset.mp && clubOf(Number(o.dataset.mp)) === club)
            .map((/** @type {SVGRectElement} */ o) => ["x", "y"].map((k) => Number(o.getAttribute(k)) + Number(o.getAttribute("width")) / 2)) : [];
          const at = labelPlace(x, y, label.textContent, own, G.width, G.H);
          Object.entries({ x: at.x, y: at.y, class: "hall-me-label", "text-anchor": at.left ? "end" : "start" })
            .forEach(([k, v]) => label.setAttribute(k, String(v)));
          if (at.line) {
            const line = document.createElementNS(NS, "line");
            ["x1", "y1", "x2", "y2"].forEach((k, i) => line.setAttribute(k, String(at.line?.[i])));
            line.setAttribute("class", "hall-me-line");
            svg.append(line);
          }
          svg.append(ring, label);
        }
        r.addEventListener("click", () => { location.href = `${box.closest("[data-root]")?.getAttribute("data-root") || rootOf()}posel/${mp}.html`; });
      }
      if (grey) svg.classList.add("grey");
      box.append(svg);
    }
  }).catch((e) => console.warn("hall", e));
  }

  // the root pages link from: the header's logo points at it
  function rootOf() {
    const home = /** @type {HTMLAnchorElement | null} */ (document.querySelector(".crumbs a"));
    return home ? (home.getAttribute("href") || "").replace(/index\.html$/, "") : "";
  }
})();
