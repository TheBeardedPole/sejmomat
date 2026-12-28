// @ts-check
// The reader's constituency (series ux/wybory/sejmomat-okregi-ux.json): found by typing a place (any locality or gmina
// in Poland, a constituency's name or number) or from the reader's location, and kept as "mój okręg" with its MPs among
// "Twoi posłowie" in the header. On every page (templates/base.html): the header's "Twoi posłowie" opens a small window
// with the search; on okregi.html the same search stands above the map ([data-district-finder]); a constituency's page
// has a button to set it ([data-set-district]).
//
// Data, loaded only when needed (sejmomat/districts.py browser_files, dane/okregi/):
//   okregi.json: the constituencies, their sitting MPs, the powiats and gminas (on the first letter typed);
//   m-<letter>.json: the localities starting with that letter (on the first letter typed);
//   ksztalty.json: the constituencies' outlines and the map's projection (only for the location).
// The location never leaves the browser: it is placed on the outlines here.
// Kept in localStorage: "sejmomat-moj-okreg" {num, name}; the district's MPs join "sejmomat-moi-poslowie" (the
// header's list, static/header.js) marked with "d", so changing the constituency replaces only them.
(function () {
  "use strict";
  const me = /** @type {HTMLScriptElement | null} */ (document.currentScript);
  if (!me) return;
  const DATA = me.src.replace(/static\/district\.js(\?.*)?$/, "dane/okregi/");
  const MPS_KEY = "sejmomat-moi-poslowie", DISTRICT_KEY = "sejmomat-moj-okreg";
  const SHOWN = 4;   // faces the header shows (static/header.js); the rest as "+N"
  const LIMIT = 8;   // results listed

  /** @typedef {{ id: number, name: string, club?: string, d?: number }} MyMp */
  /** @typedef {{ d: Record<string, [string, string]>, mps: Record<string, [number, string, string][]>, w: string[], p: [string, number, number][], g: [string, number, number][], letters?: string[] }} Head */
  /** @typedef {{ name: string, sub: string, num: number, rank: number[], place: string }} Hit */

  // ---------- storage ----------
  /** @returns {MyMp[]} */
  const myMps = () => {
    try {
      const list = JSON.parse(localStorage.getItem(MPS_KEY) || "[]");
      return Array.isArray(list) ? list.filter((m) => m && Number.isInteger(m.id) && typeof m.name === "string") : [];
    } catch { return []; }
  };
  /** @returns {{ num: number, name: string } | null} */
  const myDistrict = () => {
    try {
      const d = JSON.parse(localStorage.getItem(DISTRICT_KEY) || "null");
      return d && Number.isInteger(d.num) ? d : null;
    } catch { return null; }
  };
  const changed = () => window.dispatchEvent(new Event("sejmomat-my-mps"));

  /** The constituency's sitting MPs join the reader's MPs (those of an earlier constituency leave). */
  const setDistrict = async (/** @type {number} */ num) => {
    const head = await loadHead();
    const mps = (head.mps[String(num)] || []).map(([id, name, club]) => ({ id, name, club, d: num }));
    const own = myMps().filter((m) => !m.d && !mps.some((x) => x.id === m.id));
    try {
      localStorage.setItem(MPS_KEY, JSON.stringify([...own, ...mps]));
      localStorage.setItem(DISTRICT_KEY, JSON.stringify({ num, name: head.d[String(num)]?.[0] || "" }));
    } catch { /* storage off: nothing kept */ }
    changed();
  };
  const clearDistrict = () => {
    try {
      localStorage.setItem(MPS_KEY, JSON.stringify(myMps().filter((m) => !m.d)));
      localStorage.removeItem(DISTRICT_KEY);
    } catch { /* as above */ }
    changed();
  };

  // ---------- data ----------
  /** @type {Promise<Head> | null} */
  let headP = null;
  /** @type {Map<string, Promise<any[]>>} */
  const letters = new Map();
  /** @returns {Promise<Head>} */
  const loadHead = () => (headP ||= SM.json(DATA + "okregi.json"));
  const loadLetter = (/** @type {string} */ l) => {
    if (!letters.has(l)) letters.set(l, SM.json(`${DATA}m-${l}.json`).catch(() => []));
    return /** @type {Promise<any[]>} */ (letters.get(l));
  };

  /** @type {Record<number, string>} */
  const GMINA_KIND = { 1: gettext("gmina miejska"), 2: gettext("gmina wiejska"), 3: gettext("gmina miejsko-wiejska"),
    4: gettext("gmina miejsko-wiejska"), 5: gettext("gmina miejsko-wiejska"), 8: gettext("dzielnica"), 9: gettext("dzielnica") };
  /** "gm. X, pow. Y" for a gmina's index; a city with powiat rights is its own powiat */
  const where = (/** @type {Head} */ head, /** @type {number} */ gi) => {
    const [gname, kind, pi] = head.g[gi], [pname] = head.p[pi];
    const pow = pname[0] === pname[0].toUpperCase() ? pname : SM.fill(gettext("pow. {name}"), { name: pname });
    if (kind === 8 || kind === 9) return SM.fill(gettext("{place}, {city}"), { place: gname, city: pname });
    return gname === pname ? pow : `${SM.fill(gettext("gm. {name}"), { name: gname })}, ${pow}`;
  };
  const districtLabel = (/** @type {Head} */ head, /** @type {number} */ num) =>
    SM.fill(gettext("okręg nr {n} ({name})"), { n: num, name: head.d[String(num)]?.[0] || "" });

  /**
   * Places matching what was typed, each with its constituency. "Nowa Wieś, Jabłonna": the part after a comma
   * narrows by gmina or powiat. The same name in one constituency is one result.
   * @param {string} text
   * @returns {Promise<{ hits: Hit[], more: number, head: Head }>}
   */
  const search = async (text) => {
    const [q0, q1 = ""] = text.split(",").map((s) => SM.fold(s.trim()));
    const head = await loadHead();
    /** @type {Hit[]} */
    const hits = [];
    const n = Number(q0);
    if (/^\d{1,2}$/.test(q0) && head.d[String(n)]) hits.push({ name: SM.fill(gettext("Okręg nr {n}"), { n }), sub: head.d[String(n)][0], num: n, rank: [0, 0, 0], place: "" });
    if (q0.length < 2) return { hits, more: 0, head };
    for (const [num, [name]] of Object.entries(head.d)) {
      if (SM.fold(name).startsWith(q0)) hits.push({ name: SM.fill(gettext("Okręg nr {n}"), { n: num }), sub: name, num: Number(num), rank: [1, 0, 0], place: "" });
    }
    const narrow = (/** @type {number} */ gi) => !q1 || SM.fold(head.g[gi][0]).startsWith(q1) || SM.fold(head.p[head.g[gi][2]][0]).startsWith(q1);
    /** @type {Map<string, { name: string, num: number, kind: number, places: number[], parent: string }>} */
    const found = new Map();
    const add = (/** @type {string} */ name, /** @type {number} */ kind, /** @type {number} */ gi, parent = "") => {
      const num = head.p[head.g[gi][2]][2];
      const key = `${name}|${num}|${parent}`;
      const f = found.get(key);
      if (f) { if (!f.places.includes(gi)) f.places.push(gi); f.kind = Math.min(f.kind, kind); }
      else found.set(key, { name, num, kind, places: [gi], parent });
    };
    /** @type {[string, number, number, string?][]} */
    const rows = head.letters?.includes(q0[0]) ? await loadLetter(q0[0]) : [];
    for (const [name, kind, gi, parent] of rows) {
      if (SM.fold(name).startsWith(q0) && narrow(gi)) add(name, kind, gi, parent || "");
    }
    head.g.forEach(([name, kind], gi) => {
      // a gmina by its name, unless its main town of that name is already listed
      if (kind !== 4 && kind !== 5 && SM.fold(name).startsWith(q0) && narrow(gi) && !found.has(`${name}|${head.p[head.g[gi][2]][2]}|`)) add(name, 2.5, gi);
    });
    for (const f of found.values()) {
      const first = f.places[0];
      let sub = f.kind === 2.5 ? `${GMINA_KIND[head.g[first][1]] || ""}, ${where(head, first).split(", ").pop()}` : where(head, first);
      if (f.parent) sub = `${SM.fill(gettext("część: {name}"), { name: f.parent })} · ${sub}`;
      if (f.places.length > 1) sub = SM.fill(gettext("{n} miejscowości w okręgu: {where} i inne"), { n: f.places.length, where: where(head, first) });
      hits.push({ name: f.name, sub, num: f.num, rank: [SM.fold(f.name) === q0 ? 2 : 3, f.kind, f.name.length], place: f.name });
    }
    hits.sort((a, b) => a.rank[0] - b.rank[0] || a.rank[1] - b.rank[1] || a.rank[2] - b.rank[2] || a.name.localeCompare(b.name, "pl"));
    return { hits: hits.slice(0, LIMIT), more: Math.max(0, hits.length - LIMIT), head };
  };

  // ---------- the location ----------
  /** PUWG 1992 (EPSG:2180: transverse Mercator on GRS80, 19°E, scale 0.9993) from latitude and longitude */
  const puwg = (/** @type {number} */ lat, /** @type {number} */ lon) => {
    const a = 6378137, f = 1 / 298.257222101, e2 = 2 * f - f * f, ep2 = e2 / (1 - e2), k0 = 0.9993;
    const phi = lat * Math.PI / 180, A = (lon - 19) * Math.PI / 180 * Math.cos(phi);
    const s = Math.sin(phi), N = a / Math.sqrt(1 - e2 * s * s), T = Math.tan(phi) ** 2, C = ep2 * Math.cos(phi) ** 2;
    const e4 = e2 * e2, e6 = e4 * e2;
    const M = a * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * Math.sin(2 * phi)
      + (15 * e4 / 256 + 45 * e6 / 1024) * Math.sin(4 * phi) - (35 * e6 / 3072) * Math.sin(6 * phi));
    const east = 500000 + k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120);
    const north = -5300000 + k0 * (M + N * Math.tan(phi) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24
      + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720));
    return { east, north };
  };
  /** @type {Promise<{ projection: { scale: number, x0: number, y0: number }, paths: [number, Path2D][] }> | null} */
  let shapesP = null;
  const loadShapes = () => (shapesP ||= SM.json(DATA + "ksztalty.json").then((g) => ({
    projection: g.projection,
    paths: Object.entries(g.d).map(([n, d]) => /** @type {[number, Path2D]} */ ([Number(n), new Path2D(String(d))])),
  })));
  /** The constituencies at a point: one, or two near a border (points about 600 m around it disagree), or none. */
  const locate = async (/** @type {number} */ lat, /** @type {number} */ lon) => {
    const { projection: p, paths } = await loadShapes();
    const { east, north } = puwg(lat, lon);
    const x = p.scale * (east - p.x0), y = p.scale * (-north - p.y0);
    const ctx = /** @type {CanvasRenderingContext2D} */ (document.createElement("canvas").getContext("2d"));
    const at = (/** @type {number} */ px, /** @type {number} */ py) => paths.filter(([, path]) => ctx.isPointInPath(path, px, py)).map(([n]) => n);
    const here = at(x, y);
    const near = new Set(here);
    for (const [dx, dy] of [[0.9, 0], [-0.9, 0], [0, 0.9], [0, -0.9]]) for (const n of at(x + dx, y + dy)) near.add(n);
    return here.length ? [...new Set([...here, ...near])] : [...near];
  };

  // ---------- the search box (okregi.html and the header's window) ----------
  const root = () => {
    const link = document.querySelector("[data-my-mps]");
    return link ? (link.getAttribute("href") || "").replace(/poslowie\.html.*$/, "") : "";
  };

  /** What a place resolves to: its constituency, a link and the button to keep it. */
  const answer = (/** @type {Head} */ head, /** @type {number[]} */ nums, /** @type {string} */ lead, /** @type {() => void} */ done) => {
    const mine = myDistrict();
    const isMine = () => SM.el("span", { className: "dfind-mine" }, gettext("To Twój okręg"));
    return SM.el("div", { className: "dfind-answer" },
      SM.el("p", {}, lead),
      nums.map((num) => SM.el("p", { className: "dfind-pick" },
        SM.el("a", { href: `${root()}okreg/${num}.html` }, SM.el("b", {}, districtLabel(head, num))),
        " ", SM.el("span", { className: "muted" }, SM.count((head.mps[String(num)] || []).length, [gettext("{n} poseł"), gettext("{n} posłów"), gettext("{n} posłów")])),
        mine?.num === num ? isMine()
          : SM.el("button", { type: "button", className: "btn2 dfind-set",
            onclick: async (/** @type {Event} */ e) => { await setDistrict(num); /** @type {Element} */ (e.target).replaceWith(isMine()); done(); } },
            gettext("Ustaw jako mój okręg")))));
  };

  /**
   * The search: a field, the location button, the results, the answer.
   * @param {HTMLElement} box
   * @param {() => void} done called once a constituency is set
   */
  const finder = (box, done) => {
    const input = /** @type {HTMLInputElement} */ (box.querySelector("input"));
    const list = /** @type {HTMLElement} */ (box.querySelector(".dfind-list"));
    const status = /** @type {HTMLElement} */ (box.querySelector(".dfind-status"));
    const locBtn = /** @type {HTMLButtonElement | null} */ (box.querySelector("[data-locate]"));
    const say = (/** @type {(Node | string)[]} */ ...nodes) => status.replaceChildren(...nodes);
    let seq = 0, active = -1;
    /** @type {Hit[]} */
    let shown = [];
    const choose = async (/** @type {Hit} */ hit) => {
      const head = await loadHead();
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      say(answer(head, [hit.num], hit.place ? SM.fill(gettext("{place} leży w okręgu:"), { place: hit.place }) : gettext("Okręg:"), done));
    };
    const mark = () => list.querySelectorAll("[role=option]").forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
    input.addEventListener("input", async () => {
      const mine = ++seq, text = input.value.trim();
      if (!text) { list.hidden = true; say(); return; }
      const { hits, more, head } = await search(text);
      if (mine !== seq) return;
      shown = hits;
      active = -1;
      list.replaceChildren(...hits.map((h, i) => SM.el("li", { role: "option", id: `${input.id}-o${i}`, onclick: () => choose(h) },
        SM.el("b", {}, h.name), SM.el("span", { className: "dfind-sub" }, h.sub), SM.el("span", { className: "dfind-d" }, districtLabel(head, h.num)))));
      if (more) list.append(SM.el("li", { className: "dfind-more" }, SM.fill(gettext("i jeszcze {n}: dopisz po przecinku gminę albo powiat"), { n: more })));
      list.hidden = !hits.length;
      input.setAttribute("aria-expanded", String(!!hits.length));
      say(hits.length || text.length < 2 ? "" : gettext("Nie znamy takiej miejscowości. Sprawdź pisownię albo wpisz gminę."));
    });
    input.addEventListener("keydown", (e) => {
      if (list.hidden || !shown.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        active = (active + (e.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
        mark();
        input.setAttribute("aria-activedescendant", `${input.id}-o${active}`);
      } else if (e.key === "Enter") {
        e.preventDefault();
        choose(shown[Math.max(active, 0)]);
      } else if (e.key === "Escape") close();
    });
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); };
    document.addEventListener("click", (e) => { if (!box.contains(/** @type {Node} */ (e.target))) close(); });
    input.addEventListener("focus", () => { if (shown.length && input.value.trim()) { list.hidden = false; input.setAttribute("aria-expanded", "true"); } });
    if (locBtn) {
      if (!("geolocation" in navigator)) locBtn.hidden = true;
      locBtn.addEventListener("click", () => {
        close();
        say(gettext("Sprawdzamy położenie…"));
        navigator.geolocation.getCurrentPosition(async (pos) => {
          try {
            const [nums, head] = await Promise.all([locate(pos.coords.latitude, pos.coords.longitude), loadHead()]);
            if (!nums.length) say(gettext("To miejsce nie leży w żadnym okręgu do Sejmu."));
            else say(answer(head, nums, nums.length > 1 ? gettext("Jesteś blisko granicy okręgów. Wybierz swój:") : gettext("Według położenia Twój okręg to:"), done));
          } catch { say(gettext("Nie udało się sprawdzić położenia.")); }
        }, () => say(gettext("Przeglądarka nie udostępniła położenia. Wpisz miejscowość.")), { timeout: 15000, maximumAge: 600000 });
      });
    }
  };

  document.querySelectorAll("[data-district-finder]").forEach((box) => finder(/** @type {HTMLElement} */ (box), () => {}));

  // ---------- a constituency's own page: "Ustaw jako mój okręg" ----------
  document.querySelectorAll("[data-set-district]").forEach((b) => {
    const btn = /** @type {HTMLButtonElement} */ (b), num = Number(btn.dataset.setDistrict);
    const sync = () => {
      const on = myDistrict()?.num === num;
      btn.textContent = on ? gettext("Twój okręg: usuń") : gettext("Ustaw jako mój okręg");
      btn.setAttribute("aria-pressed", String(on));
    };
    btn.hidden = false;
    sync();
    btn.addEventListener("click", async () => { if (myDistrict()?.num === num) clearDistrict(); else await setDistrict(num); sync(); });
    window.addEventListener("sejmomat-my-mps", sync);
  });

  // ---------- the header: "Twoi posłowie" always there, opening the window ----------
  const mine = /** @type {HTMLAnchorElement | null} */ (document.querySelector("[data-my-mps]"));
  if (!mine) return;
  const more = () => {
    const faces = mine.querySelector(".my-mps-faces");
    if (!faces) return;
    faces.querySelector(".my-mps-more")?.remove();
    const n = myMps().length - SHOWN;
    if (n > 0) faces.append(SM.el("span", { className: "my-mps-more", title: SM.count(n + SHOWN, [gettext("{n} poseł"), gettext("{n} posłów"), gettext("{n} posłów")]) }, `+${n}`));
    mine.hidden = false;
    mine.classList.toggle("empty", !myMps().length);
  };
  more();
  window.addEventListener("sejmomat-my-mps", more);
  mine.setAttribute("aria-haspopup", "dialog");
  mine.setAttribute("aria-expanded", "false");

  /** @type {HTMLElement | null} */
  let pop = null;
  const place = () => {
    if (!pop) return;
    const r = mine.getBoundingClientRect(), w = Math.min(360, window.innerWidth - 16);
    pop.style.width = `${w}px`;
    if (r.left < 260 && r.right < window.innerWidth / 3) {   // the desk layout's rail on the left
      pop.style.left = `${Math.min(r.right + 8, window.innerWidth - w - 8)}px`;
      pop.style.top = `${Math.max(8, Math.min(r.top, window.innerHeight - 420))}px`;
    } else {
      pop.style.left = `${Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8))}px`;
      pop.style.top = `${r.bottom + 8}px`;
    }
  };
  const close = () => {
    pop?.remove();
    pop = null;
    mine.setAttribute("aria-expanded", "false");
  };
  const open = () => {
    const d = myDistrict(), list = myMps(), base = root();
    pop = SM.el("div", { className: "my-pop", role: "dialog", "aria-label": gettext("Twoi posłowie") },
      SM.el("p", { className: "my-pop-h" }, gettext("Twoi posłowie")),
      d && SM.el("p", { className: "my-pop-now" }, SM.fill(gettext("Twój okręg: {district}."), { district: `nr ${d.num} (${d.name})` }), " ",
        SM.el("button", { type: "button", className: "linklike", onclick: () => { clearDistrict(); close(); } }, gettext("Usuń"))),
      list.length ? SM.el("ul", { className: "my-pop-mps" }, list.map((m) => {
        const li = SM.el("li", {}, SM.el("a", { href: `${base}posel/${m.id}.html` }, m.name));
        li.style.setProperty("--kc", /** @type {any} */ (window).SM_CLUBS?.colourVar(m.club || "") || "var(--muted)");
        return li;
      })) : SM.el("p", { className: "muted" }, gettext("Wybierz okręg: jego posłowie będą tu i w nagłówku każdej strony. Zapis zostaje tylko w tej przeglądarce.")),
      SM.el("div", { className: "dfind dfind-compact" },
        SM.el("label", { htmlFor: "my-pop-q", className: "visually-hidden" }, gettext("Miejscowość albo numer okręgu")),
        SM.el("input", { id: "my-pop-q", type: "search", autocomplete: "off", placeholder: d ? gettext("Zmień: wpisz miejscowość albo numer okręgu") : gettext("Wpisz miejscowość albo numer okręgu"),
          role: "combobox", "aria-expanded": "false", "aria-controls": "my-pop-q-list", "aria-autocomplete": "list" }),
        SM.el("button", { type: "button", className: "btn2 dfind-loc", "data-locate": "" }, gettext("Użyj mojej lokalizacji")),
        SM.el("ul", { className: "dfind-list", id: "my-pop-q-list", role: "listbox", hidden: true }),
        SM.el("div", { className: "dfind-status", "aria-live": "polite" })),
      SM.el("p", { className: "my-pop-foot" }, SM.el("a", { href: `${base}okregi.html` }, gettext("Wszystkie okręgi na mapie"))));
    document.body.append(pop);
    finder(/** @type {HTMLElement} */ (pop.querySelector(".dfind")), () => { close(); open(); });
    mine.setAttribute("aria-expanded", "true");
    place();
    /** @type {HTMLInputElement} */ (pop.querySelector("input")).focus();
  };
  mine.addEventListener("click", (e) => {
    if (/** @type {Element} */ (e.target).closest(".my-mp")) return;   // a face goes to its MP
    e.preventDefault();
    if (pop) close(); else open();
  });
  document.addEventListener("click", (e) => {
    if (pop && !pop.contains(/** @type {Node} */ (e.target)) && !mine.contains(/** @type {Node} */ (e.target))) close();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pop) { close(); mine.focus(); } });
  window.addEventListener("resize", place);
  window.addEventListener("scroll", place, { passive: true });
})();
