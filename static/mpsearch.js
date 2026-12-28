// @ts-check
// "Jak głosowała posłanka w sprawie…" on an MP's page (templates/mp.html, the ux series sejmomat-posel2-ux "szukaj"):
// a field that looks through the substantive votes (a law as a whole, a veto, the government, a budget law's
// amendments; the build marks and names them, sejmomat/kompas.py substantive_labels) and five filters over all of the MP's votes.
// Reads the files the comparison of two MPs reads (dane/glosowania-indeks.json, dane/glosy-posla/<id>.json,
// sejmomat/profiles.py) and dane/szukaj-posla/<id>.json (the club then and its line, per vote). Nothing is sent
// anywhere and what is typed is kept nowhere. window.SM_MPSEARCH in the browser, module.exports under Node
// (tests/mpsearch.test.js).
(function (root) {
  "use strict";

  /**
   * One row of the MP's votes (only those she was an MP in), newest first.
   * @typedef {{ i: number, s: number, n: number, day: string, name: string, agenda: string, passed: boolean,
   *   key: boolean, label: string, text: string, code: string, club: string, line: string, rebel: boolean }} Row
   */

  const CAST = "YNA";

  /** Folds text for matching: lower case, no diacritics. @param {string} s */
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ł/g, "l");

  /**
   * The MP's votes as rows, newest first.
   * @param {any[][]} index dane/glosowania-indeks.json
   * @param {string} ballots dane/glosy-posla/<id>.json: a letter per vote (Y, N, A, X; "." not an MP then)
   * @param {{ c: string[], k: string, l: string }} extra dane/szukaj-posla/<id>.json
   * @returns {Row[]}
   */
  function rows(index, ballots, extra) {
    /** @type {Row[]} */
    const out = [];
    for (let i = index.length - 1; i >= 0; i--) {
      const code = ballots[i];
      if (!code || code === ".") continue;
      const [s, n, day, name, agenda, passed, key, prints, label] = index[i];
      const line = extra.l[i] || ".";
      out.push({
        i, s, n, day, name, agenda, passed: !!passed, key: !!key, label: label || "",
        text: ` ${fold(`${label || ""} ${name} ${agenda} ${prints || ""}`).replace(/[^\p{L}\p{N}-]+/gu, " ")} `,
        code, club: extra.c[parseInt(extra.k[i], 36)] || "", line,
        rebel: CAST.includes(code) && CAST.includes(line) && code !== line,
      });
    }
    return out;
  }

  /**
   * The start of a word that its other forms share ("podatek", "podatku", "podatków" all hold "podat"): the last letter
   * of a word of 5 or 6 letters is dropped, the last two of a longer one; a numeral or a short word stays whole.
   * @param {string} w a folded word
   */
  const stem = (w) => (w.length >= 7 ? w.slice(0, -2) : w.length >= 5 && !/\d/.test(w) ? w.slice(0, -1) : w);

  /**
   * The substantive votes whose title, agenda or prints hold every word of the query.
   * @param {Row[]} all
   * @param {string} query
   * @returns {Row[]}
   */
  function search(all, query) {
    const words = fold(query).split(/\s+/).filter(Boolean).map(stem);
    if (!words.length) return [];
    // a number (a print) matches whole, or with its letter ("3235" in "3235-A"); a word by its start
    const has = (/** @type {Row} */ r, /** @type {string} */ w) => (/^\d+$/.test(w) ? r.text.includes(` ${w} `) || r.text.includes(` ${w}-`) : r.text.includes(w));
    return all.filter((r) => r.key && words.every((w) => has(r, w)));
  }

  /**
   * The votes a filter picks: "all", "rebel" (against the club's line), "X" (not voted), "N" (against), "A" (abstained).
   * @param {Row[]} all
   * @param {string} kind
   * @returns {Row[]}
   */
  function filter(all, kind) {
    if (kind === "rebel") return all.filter((r) => r.rebel);
    if (kind === "X" || kind === "N" || kind === "A") return all.filter((r) => r.code === kind);
    return all;
  }

  const api = { fold, stem, rows, search, filter };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else {
    /** @type {any} */ (root).SM_MPSEARCH = api;
    root.document && browser(root);
  }

  /** @param {any} win */
  function browser(win) {
    const box = /** @type {HTMLElement | null} */ (win.document.querySelector("[data-mpsearch]"));
    const SM = win.SM, C = win.SM_CLUBS;
    if (!box || !SM) return;
    const { el } = SM;
    const id = box.dataset.id || "", src = box.dataset.src || "", base = box.dataset.root || "";
    const L = JSON.parse(box.dataset.labels || "{}");
    const input = /** @type {HTMLInputElement} */ (box.querySelector("input"));
    const out = /** @type {HTMLElement} */ (box.querySelector(".mp-search-out"));
    const chips = /** @type {HTMLButtonElement[]} */ ([...box.querySelectorAll("[data-filter]")]);
    const lang = win.document.documentElement.lang === "en" ? "en-GB" : "pl-PL";
    const dayFmt = new Intl.DateTimeFormat(lang, { day: "numeric", month: "long", year: "numeric" });
    const PAGE = { search: 20, list: 50 };
    /** @type {Promise<Row[]> | null} */
    let loaded = null;
    let token = 0;

    /** @returns {Promise<Row[]>} */
    const load = () => (loaded ||= Promise.all([SM.json(`${src}glosowania-indeks.json`), SM.json(`${src}glosy-posla/${id}.json`),
      SM.json(`${src}szukaj-posla/${id}.json`)]).then(([index, ballots, extra]) => rows(index, ballots, extra)));

    /** @param {string} code @param {string} club */
    const figure = (code, club) => {
      const i = el("i", { className: `vfig ${code === "s" ? "A" : code}`, role: "img", ariaLabel: L.vote_names[code] || code });
      if (club && C) i.style.setProperty("--kc", C.colourVar(club));
      return i;
    };
    /** @param {Row} r */
    const item = (r) => el("li", {},
      figure(r.code, r.club),
      el("div", {},
        el("a", { href: `${base}glosowanie/${r.s}-${r.n}.html`, textContent: r.label || r.name }),
        el("span", { className: `badge ${r.passed ? "adopted" : "rejected"}`, textContent: r.passed ? L.passed : L.rejected }),
        el("div", { className: "muted" }, dayFmt.format(new Date(`${r.day}T12:00`)), " · ", SM.fill(L.sitting, { n: r.s }),
          r.label && r.name && r.label !== r.name ? ` · ${r.name}` : ""),
        !r.label && r.agenda ? el("div", { className: "muted snippet" }, r.agenda) : null,
        el("div", { className: "muted" },
          `${L.vote}: ${L.vote_names[r.code] || r.code}`,
          CAST.includes(r.line) ? `; ${L.line}: ${L.vote_names[r.line]}` : "",
          r.rebel ? ` (${L.rebel})` : "")));

    /**
     * @param {Row[]} found
     * @param {number} step how many more a click on "more" shows
     * @param {string} none what to say when nothing was found
     * @param {boolean} paged whether "more" shows the rest (a filter's list); a search stops at `step`
     */
    const show = (found, step, none, paged) => {
      if (!found.length) {
        out.replaceChildren(el("p", { className: "muted", textContent: none }));
        return;
      }
      const list = el("ul", { className: "mp-search-list" });
      let shown = 0;
      const count = el("p", { className: "muted small" });
      const more = el("button", { type: "button", className: "btn2" });
      const next = () => {
        list.append(...found.slice(shown, shown + step).map(item));
        shown = Math.min(found.length, shown + step);
        count.textContent = SM.fill(L.shown, { n: shown, all: found.length });
        more.textContent = `${L.more} (${found.length - shown})`;
        more.hidden = !paged || shown >= found.length;
      };
      more.addEventListener("click", next);
      next();
      out.replaceChildren(list, count, more);
    };

    const clearChips = () => chips.forEach((c) => c.setAttribute("aria-pressed", "false"));

    const run = async () => {
      const query = input.value.trim();
      const active = chips.find((c) => c.getAttribute("aria-pressed") === "true");
      const mine = ++token;
      if (!query && !active) {
        out.replaceChildren();
        return;
      }
      out.replaceChildren(el("p", { className: "muted", textContent: L.loading }));
      try {
        const all = await load();
        if (mine !== token) return;
        if (active) show(filter(all, active.dataset.filter || "all"), PAGE.list, L.none_filter, true);
        else if (query.length < 2) out.replaceChildren(el("p", { className: "muted", textContent: L.too_short }));
        else show(search(all, query), PAGE.search, L.none, false);
      } catch {
        if (mine === token) out.replaceChildren(el("p", { className: "muted", textContent: L.failed }));
      }
    };

    input.addEventListener("input", () => {
      if (input.value) clearChips();
      run();
    });
    chips.forEach((chip) => chip.addEventListener("click", () => {
      const on = chip.getAttribute("aria-pressed") !== "true";
      clearChips();
      chip.setAttribute("aria-pressed", String(on));
      if (on) input.value = "";
      run();
    }));
    input.addEventListener("focus", () => { load().catch(() => {}); }, { once: true });
  }
})(typeof window !== "undefined" ? window : globalThis);
