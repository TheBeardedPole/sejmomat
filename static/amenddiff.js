// @ts-check
// How an amendment's change is drawn in the viewer's views (static/amend.js, templates/_amend.html), as html text
// and without the page, so Node can test it (tests/amenddiff.test.js). window.SM_AMEND in the browser.
//
// A change is {w: where, a: article, r: rows, u: lines above, d: lines below}, a row [depth, state, html]; the html
// of a "changed" row carries <del> and <ins> exactly as the server made them (sejmomat/changes.word_diff_html), so
// every view agrees with the page's own words. The html is the server's, already escaped: nothing here takes text a
// reader typed.
(function (root) {
  "use strict";

  /** @typedef {{ t: "eq" | "del" | "ins", h: string }} Seg */
  /** @typedef {{ eq: string } | { old: string, put: string }} Piece an unchanged stretch, or one change: the words taken out and put in */
  /** @typedef {[number, string, string]} Row */
  /** @typedef {{ w: string, a: string, r: Row[], u: [number, string][], d: [number, string][] }} Change */

  const WORD = /[\p{L}\p{N}_]+/gu;

  /** @param {string} h */
  const esc = (h) => h.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  /**
   * The text of html: tags left out, entities as the characters they stand for.
   * @param {string} h
   */
  const plain = (h) => h.replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#0?39;|&#x27;/g, "'").replace(/&amp;/g, "&");

  /**
   * The words of html text: tags and entities left out.
   * @param {string} h
   * @returns {number}
   */
  const words = (h) => (h.replace(/<[^>]+>/g, " ").replace(/&[#\w]+;/g, " ").match(WORD) || []).length;

  /**
   * The html split at its <del> and <ins>.
   * @param {string} html
   * @returns {Seg[]}
   */
  function segments(html) {
    /** @type {Seg[]} */
    const out = [];
    let at = 0;
    for (const m of html.matchAll(/<(del|ins)>([\s\S]*?)<\/\1>/g)) {
      if (m.index > at) out.push({ t: "eq", h: html.slice(at, m.index) });
      out.push({ t: /** @type {"del" | "ins"} */ (m[1]), h: m[2] });
      at = m.index + m[0].length;
    }
    if (at < html.length) out.push({ t: "eq", h: html.slice(at) });
    return out;
  }

  /**
   * Segments as pieces: a run of <del> and <ins> (a space between them does not break it) is one change.
   * @param {Seg[]} segs
   * @returns {Piece[]}
   */
  function pieces(segs) {
    /** @type {Piece[]} */
    const out = [];
    /** @type {{ old: string, put: string } | null} */
    let cur = null;
    for (let i = 0; i < segs.length; i++) {
      const s = segs[i];
      if (s.t === "eq") {
        // only a space between a <del> and the <ins> after it: the same change
        if (cur && !s.h.trim() && segs[i + 1] && segs[i + 1].t === "ins" && !cur.put) continue;
        cur = null;
        out.push({ eq: s.h });
      } else {
        if (!cur) { cur = { old: "", put: "" }; out.push(cur); }
        if (s.t === "del") cur.old += s.h; else cur.put += s.h;
      }
    }
    return out;
  }

  /**
   * Changes close together made one: those with at most `gap` words between them become a single before and after.
   * @param {Piece[]} ps
   * @param {number} [gap]
   * @returns {Piece[]}
   */
  function phrases(ps, gap = 2) {
    /** @type {Piece[]} */
    const out = [];
    for (let i = 0; i < ps.length; i++) {
      const p = ps[i], prev = out[out.length - 1], next = ps[i + 1];
      if ("eq" in p && prev && "old" in prev && next && "old" in next && words(p.eq) <= gap) {
        prev.old += p.eq + next.old;
        prev.put += p.eq + next.put;
        i++;
      } else {
        out.push("eq" in p ? { eq: p.eq } : { old: p.old, put: p.put });
      }
    }
    // the unchanged stretches that now touch
    return out.reduce((/** @type {Piece[]} */ acc, p) => {
      const last = acc[acc.length - 1];
      if (last && "eq" in last && "eq" in p) last.eq += p.eq; else acc.push(p);
      return acc;
    }, []);
  }

  /**
   * A changed row's pieces, by words (as the page makes them) or by phrases.
   * @param {string} html
   * @param {"slowa" | "frazy"} mode
   * @returns {Piece[]}
   */
  function rowPieces(html, mode) {
    const ps = pieces(segments(html));
    return mode === "frazy" ? phrases(ps) : ps;
  }

  /** The row with its changes marked, as the page marks them. @param {Piece[]} ps */
  const marked = (ps) => ps.map((p) => ("eq" in p ? p.eq : (p.old ? `<del>${p.old}</del>` : "") + (p.put ? `<ins>${p.put}</ins>` : ""))).join("");
  /** The row before the amendment, its words taken out marked. @param {Piece[]} ps */
  const before = (ps) => ps.map((p) => ("eq" in p ? p.eq : p.old ? `<del>${p.old}</del>` : "")).join("");
  /** The row after the amendment, its words put in marked. @param {Piece[]} ps */
  const after = (ps) => ps.map((p) => ("eq" in p ? p.eq : p.put ? `<ins>${p.put}</ins>` : "")).join("");
  /** The row's text before and after, unmarked. @param {Piece[]} ps */
  const oldText = (ps) => ps.map((p) => ("eq" in p ? p.eq : p.old)).join("");
  /** @param {Piece[]} ps */
  const newText = (ps) => ps.map((p) => ("eq" in p ? p.eq : p.put)).join("");

  /**
   * One row as the server writes it (acts.rows_html): the classes and --d the page's styles read.
   * @param {number} depth
   * @param {string} state
   * @param {string} html
   * @param {string} [extra]
   */
  const row = (depth, state, html, extra = "") => `<div class="r r-${state}" style="--d:${depth}">${html}${extra}</div>`;

  /** @param {Row} r @param {"slowa" | "frazy"} mode */
  function textRow(r, mode) {
    return row(r[0], r[1], r[1] === "changed" ? marked(rowPieces(r[2], mode)) : r[2]);
  }

  /**
   * The lines kept beyond a change's rows, shown when the reader unfolds them.
   * @param {[number, string][]} lines
   * @param {boolean} pair
   */
  const farRows = (lines, pair) => lines.map(([d, h]) => pair
    ? `<div class="av-pair st-far" style="--d:${d}"><div class="av-cell">${esc(h)}</div><div class="av-cell">${esc(h)}</div></div>`
    : `<div class="r r-far" style="--d:${d}">${esc(h)}</div>`).join("");

  /**
   * One change in the view `view` ("tekst", "obok", "po" or "lista"), as html. `gettext` translates the labels.
   * @param {Change} ch
   * @param {"tekst" | "obok" | "po" | "lista"} view
   * @param {"slowa" | "frazy"} mode
   * @param {(s: string) => string} gettext
   * @returns {string}
   */
  function render(ch, view, mode, gettext) {
    const rows = ch.r;
    // the labels are looked up here, not inside the templates below: the catalog's extraction reads only these
    const L = {
      before: gettext("Przed"), after: gettext("Po poprawce"), was: gettext("poprzednio"), struck: gettext("skreślono"),
      out: gettext("usunięto"), put: gettext("dodano"), added: gettext("nowy przepis"), repealed: gettext("skreślony przepis"),
      none: gettext("Brak zmian do wypisania."),
    };
    if (view === "obok") {
      const body = rows.map((r) => {
        const [d, state, h] = r;
        if (state === "gap") return `<div class="av-pair st-gap" style="--d:${d}"><div class="av-cell wide">${h}</div></div>`;
        if (state === "changed") {
          const ps = rowPieces(h, mode);
          return `<div class="av-pair st-changed" style="--d:${d}"><div class="av-cell" data-l="${esc(L.before)}">${before(ps)}</div><div class="av-cell" data-l="${esc(L.after)}">${after(ps)}</div></div>`;
        }
        if (state === "added") return `<div class="av-pair st-added" style="--d:${d}"><div class="av-cell xe" aria-hidden="true"></div><div class="av-cell" data-l="${esc(L.after)}">${h}</div></div>`;
        if (state === "removed") return `<div class="av-pair st-removed" style="--d:${d}"><div class="av-cell" data-l="${esc(L.before)}">${h}</div><div class="av-cell xe" aria-hidden="true"></div></div>`;
        return `<div class="av-pair st-${state}" style="--d:${d}"><div class="av-cell">${h}</div><div class="av-cell">${h}</div></div>`;
      }).join("");
      return `<div class="av-sides" lang="pl"><div class="av-sh"><p class="df-h">${esc(L.before)}</p><p class="df-h">${esc(L.after)}</p></div><div class="av-pairs">${body}</div></div>`;
    }
    if (view === "po") {
      const body = rows.map((r) => {
        const [d, state, h] = r;
        if (state === "changed") {
          const ps = rowPieces(h, mode);
          return row(d, "changed", after(ps), `<span class="av-was"><span class="av-was-l">${esc(L.was)}:</span> ${before(ps)}</span>`);
        }
        if (state === "removed") return row(d, "removed", h, `<span class="av-was"><span class="av-was-l">${esc(L.struck)}</span></span>`);
        return row(d, state, h);
      }).join("");
      return `<div class="diff law-change av-after" lang="pl"><div class="rows">${body}</div></div>`;
    }
    if (view === "lista") {
      const items = [];
      for (const r of rows) {
        const [, state, h] = r;
        const label = (h.replace(/<[^>]+>/g, "").trim().match(/^\S+/) || [""])[0];
        if (state === "changed") {
          const ps = rowPieces(h, mode).filter((p) => "old" in p);
          for (const p of /** @type {{ old: string, put: string }[]} */ (ps)) {
            const what = p.old && p.put ? `<del>${p.old}</del> → <ins>${p.put}</ins>` : p.old ? `${esc(L.out)} <del>${p.old}</del>` : `${esc(L.put)} <ins>${p.put}</ins>`;
            items.push(`<li class="av-li st-changed"><span class="av-sg" aria-hidden="true">±</span><b>${esc(label)}</b> ${what}</li>`);
          }
        } else if (state === "added") {
          items.push(`<li class="av-li st-added"><span class="av-sg" aria-hidden="true">+</span>${esc(L.added)}: <ins>${h}</ins></li>`);
        } else if (state === "removed") {
          items.push(`<li class="av-li st-removed"><span class="av-sg" aria-hidden="true">−</span>${esc(L.repealed)}: <del>${h}</del></li>`);
        }
      }
      return `<ol class="av-list" lang="pl">${items.join("") || `<li class="muted">${esc(L.none)}</li>`}</ol>`;
    }
    return `<div class="diff law-change" lang="pl"><div class="rows">${rows.map((r) => textRow(r, mode)).join("")}</div></div>`;
  }

  /**
   * An article of the act, the changed lines replaced by the change's rows: for "Cały artykuł". A line is matched to
   * a changed or removed row by its words before the amendment; rows added follow the line before them.
   * @param {[number, string][]} lines the article's lines, [depth, text]
   * @param {Change} ch
   * @param {"slowa" | "frazy"} mode
   * @returns {string}
   */
  function article(lines, ch, mode) {
    /** @param {string} s */
    const norm = (s) => s.replace(/\s+/g, " ").trim();
    /** @type {Map<string, number>} */
    const at = new Map();
    ch.r.forEach((r, i) => {
      if (r[1] === "changed") at.set(norm(plain(oldText(rowPieces(r[2], "slowa")))), i);
      else if (r[1] === "removed") at.set(norm(plain(r[2])), i);
    });
    const used = new Set();
    /** @type {string[]} */
    const out = [];
    /** @param {number} i */
    const addedAfter = (i) => {
      for (let j = i + 1; j < ch.r.length && ch.r[j][1] === "added"; j++) { out.push(textRow(ch.r[j], mode)); used.add(j); }
    };
    for (const [d, text] of lines) {
      const i = at.get(norm(text));
      if (i === undefined) { out.push(`<div class="r r-same" style="--d:${d}">${esc(text)}</div>`); continue; }
      out.push(textRow([d, ch.r[i][1], ch.r[i][2]], mode));
      used.add(i);
      addedAfter(i);
    }
    ch.r.forEach((r, i) => { if (!used.has(i) && (r[1] === "added" || r[1] === "changed" || r[1] === "removed")) out.push(textRow(r, mode)); });
    return `<div class="diff law-change" lang="pl"><div class="rows">${out.join("")}</div></div>`;
  }

  const api = { plain, words, segments, pieces, phrases, rowPieces, marked, before, after, oldText, newText, render, article, farRows, esc };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else /** @type {any} */ (root).SM_AMEND = api;
})(typeof window !== "undefined" ? window : globalThis);
