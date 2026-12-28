// @ts-check
// Interpellations and written questions as rows that open into a card (templates/_questions.html row(): the same
// markup, the same words). window.SM_Q.row draws one for the list of all questions (static/questions-list.js); on an
// MP's page, "Pokaż wszystkie" loads the rest of their questions (dane/pytania/<id>.json) into the same list.
(function () {
  "use strict";
  const el = SM.el;   // static/sm.js

  /**
   * A question as the scripts hold it.
   * @typedef {{ k: string, n: number, d: string | null, rc: string | null, se: string | null, t: string, to: string[],
   *   toShort: string[], f: number[], c: string[], s: string, days: number | null, ld: number, an: string | null,
   *   rp: [string | null, string, number][], w: string }} Question
   * @typedef {Record<string, any>} Labels   the words of templates/_questions.html question_labels()
   */

  /** @param {string} s */
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  /** "minister zdrowia" -> "Zdrowia", as sejmomat/questions.py short_recipient
   * @param {string} name */
  function shortRecipient(name) {
    let s = name.replace(/\s+/g, " ").trim();
    const member = "minister - członek Rady Ministrów";
    if (s.startsWith(member)) s = s.slice(member.length).replace(/^[ ,]+/, "") || "członek Rady Ministrów";
    else if (s.startsWith("minister ds. ")) s = s.slice("minister ds. ".length);
    else if (s.startsWith("minister ")) s = s.slice("minister ".length);
    return cap(s);
  }

  /** days from a to b (ISO days) @param {string} a @param {string} b */
  const daysBetween = (a, b) => Math.round((Date.parse(`${b}T12:00:00Z`) - Date.parse(`${a}T12:00:00Z`)) / 864e5);
  /** @param {string} a @param {number} n */
  const addDays = (a, n) => new Date(Date.parse(`${a}T12:00:00Z`) + n * 864e5).toISOString().slice(0, 10);

  /** @param {Labels} L */
  function dayFormat(L) {
    const fmt = new Intl.DateTimeFormat(L.lang === "en" ? "en-US" : "pl", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
    return (/** @type {string | null} */ d) => d ? fmt.format(new Date(`${d}T12:00:00Z`)) : "";
  }

  /**
   * One question: a <details> row with its deadline bar, the card drawn when it is first opened.
   * @param {Question} q
   * @param {Labels} L
   * @param {{ names?: () => Promise<Record<string, string>> }} [opts] names: the MPs' names, for the card
   */
  function row(q, L, opts = {}) {
    const day = dayFormat(L);
    /** @param {number} n @param {string[]} forms */
    const word = (n, forms) => SM.plural(n, forms);
    const limit = L.deadline * 3;
    const answered = q.s === "ontime" || q.s === "late";
    const waited = q.d ? daysBetween(q.d, L.today) : null;
    const d = answered ? q.days : waited;
    const due = q.d ? addDays(q.d, L.deadline) : null;
    const pos = d === null ? 0 : Math.min(d, limit) / limit * 100;
    /** @param {string} cls @param {string} [css] */
    const mark = (cls, css) => { const i = el("i", { className: cls }); if (css) i.style.cssText = css; return i; };
    const bar = d === null ? null : el("span", { className: `qdl qs-${q.s}`, ariaHidden: "true" },
      mark("qdl-run", `width:${pos.toFixed(1)}%`), mark("qdl-tick"), mark(`qdl-dot${d > limit ? " over" : ""}`, `left:${pos.toFixed(1)}%`));
    let words;
    if (answered && q.days !== null) {
      words = `${L.answerAfter} ${q.days} ${word(q.days, L.dayIn)}` + (q.ld ? `, ${q.ld} ${word(q.ld, L.day)} ${L.late}` : "");
    } else if (q.s === "prolonged") {
      words = L.states.prolonged + (d !== null ? `, ${d} ${word(d, L.day)} ${L.fromSent}` : "");
    } else if (q.s === "overdue" && d !== null) {
      const over = d - L.deadline;
      words = `${L.noAnswer}, ${over} ${word(over, L.day)} ${L.late}`;
    } else {
      words = L.waits + (d !== null ? ` ${d} ${word(d, L.day)}, ${L.due} ${day(due)}` : "");
    }
    const title = q.t.replace("Interpelacja w sprawie ", "W sprawie ").replace("Zapytanie w sprawie ", "W sprawie ");
    const id = `i-${q.k}-${q.n}`;
    const box = el("details", { className: `q-row qs-${q.s}`, id },
      el("summary", {},
        el("span", { className: "q-date", textContent: day(q.d) }),
        el("span", { className: "q-main" },
          el("span", { className: "q-kind", textContent: `${L[q.k]} ${q.n}` }),
          el("span", { className: "q-title", lang: "pl", textContent: title }),
          el("span", { className: "q-to", lang: "pl" }, q.to.map((n, i) => [i ? ", " : "", el("span", { title: cap(n), textContent: q.toShort[i] || shortRecipient(n) })]))),
        el("span", { className: "q-due" }, bar, el("span", { className: "qdl-words", textContent: words }))));
    box.dataset.text = `${q.t} ${q.to.join(" ")} ${q.n}`;
    let drawn = false;
    box.addEventListener("toggle", async () => {
      if (!box.open || drawn) return;
      drawn = true;
      const names = opts.names ? await opts.names().catch(() => ({})) : {};
      box.append(card(q, L, names, due, id));
    });
    return box;
  }

  /**
   * The card a row opens into, as row() in the template.
   * @param {Question} q @param {Labels} L @param {Record<string, string>} names @param {string | null} due @param {string} id
   */
  function card(q, L, names, due, id) {
    const day = dayFormat(L);
    /** @type {SMChild[]} */
    const facts = [];
    /** @param {string} dt @param {SMChild} dd */
    const fact = (dt, dd) => { facts.push(el("dt", { textContent: dt }), el("dd", {}, dd)); };
    const C = /** @type {any} */ (window).SM_CLUBS;
    const who = q.f.map((mp, i) => [i ? ", " : "", el("a", { href: `${L.root}posel/${mp}.html#interpelacje`, textContent: names[mp] || String(mp) })]);
    const clubs = q.c.length ? [" ", el("span", { className: "muted", textContent: `(${q.c.map((c) => c === "niez." ? L.noClub : (C ? C.label(c) : c)).join(", ")})` })] : [];
    fact(q.f.length < 2 ? L.author : L.authors, [who, clubs]);
    fact(L.to, el("span", { lang: "pl", textContent: q.to.map(cap).join(", ") }));
    if (q.rc) fact(L.received, day(q.rc));
    if (q.se) fact(L.sent, day(q.se));
    if (due) fact(L.dueDay, [day(due), " ", el("span", { className: "muted", textContent: `(${L.deadline} ${L.days})` })]);
    for (const [date, from, p] of [...q.rp].sort((a, b) => String(a[0]).localeCompare(String(b[0])))) {
      fact(p ? L.prolongation : L.answer, [day(date), from ? [", ", el("span", { lang: "pl", textContent: from })] : null]);
    }
    fact(L.state, L.states[q.s]);
    const authors = q.f.map((mp) => names[mp] || String(mp)).join(", ");
    const text = `${authors}, ${L[q.k]} ${L.no} ${q.n} ${L.citeTo}: ${q.to.join(", ")}, „${q.t}”`
      + (q.d ? `, ${q.k === "int" ? L.sentF : L.sentN} ${day(q.d)}` : "") + (q.an ? `, ${L.answerOn} ${day(q.an)}` : "")
      + `. Sejm RP, ${L.term}, ${q.w}`;
    const copy = (/** @type {string} */ label) => {
      const b = el("button", { type: "button", className: "pg-copy-btn", textContent: label });
      b.setAttribute("data-copy", "");   // static/actions.js
      return b;
    };
    const cite = el("details", { className: "pg-act" }, el("summary", { textContent: L.cite }),
      el("div", { className: "pg-act-panel" },
        el("p", { className: "pg-copy pg-copy-text" }, el("textarea", { readOnly: true, rows: 3, value: text, ariaLabel: L.note }), copy(L.copy)),
        el("p", { className: "pg-copy" }, el("input", { type: "text", readOnly: true, value: `${L.list}#${id}`, ariaLabel: L.link }), copy(L.copyLink))));
    return el("div", { className: "q-card" }, el("dl", { className: "q-facts" }, facts),
      el("div", { className: "q-card-links" }, el("a", { href: q.w, target: "_blank", rel: "noopener", textContent: `${L.web} →` }), " ", cite));
  }

  /** The MPs' names (dane/poslowie.json), loaded once
   * @param {string} url */
  function namesFrom(url) {
    /** @type {Promise<Record<string, string>> | null} */
    let p = null;
    return () => (p ||= SM.json(url));
  }

  /**
   * A question from an MP's file (dane/pytania/<id>.json: the keys of sejmomat/build.py _write_data_files)
   * @param {Record<string, any>} o
   * @returns {Question}
   */
  const fromMpFile = (o) => ({ k: o.k, n: o.n, d: o.d, rc: o.rc, se: o.se, t: o.t, to: o.to, toShort: o.to.map(shortRecipient),
    f: o.f || [], c: o.c || [], s: o.s, days: o.days, ld: o.ld || 0, an: o.an, rp: o.rp || [], w: o.w });

  /** @type {any} */ (window).SM_Q = { row, shortRecipient, namesFrom };

  // an MP's page: the rest of the questions
  const button = /** @type {HTMLButtonElement | null} */ (document.querySelector(".questions-more"));
  if (!button) return;
  /** @type {Labels} */
  const L = JSON.parse(button.dataset.labels || "{}");
  const names = namesFrom(L.names);
  button.addEventListener("click", async () => {
    button.disabled = true;
    const section = button.closest("section");
    try {
      const all = await SM.json(button.dataset.src || "");
      const list = section?.querySelector("[data-q-list]");
      if (!list) return;
      list.replaceChildren(...all.map((/** @type {Record<string, any>} */ o) => row(fromMpFile(o), L, { names })));
      button.parentElement?.remove();
      // the search box applies to the whole list now
      section?.querySelector("input[data-filter]")?.dispatchEvent(new Event("input"));
    } catch {
      button.disabled = false;
      button.replaceWith(el("span", { className: "muted", textContent: L.failed }));
    }
  });
})();
