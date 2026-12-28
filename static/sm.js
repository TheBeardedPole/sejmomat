// @ts-check
// Small helpers the page scripts share, so each does not keep its own copy: building elements,
// loading JSON, folding text for search, Polish plurals, filling "{name}" in a label, a club's logo.
// window.SM in the browser (deferred in templates/base.html, before the page scripts),
// module.exports under Node (tests/sm.test.js). Typed with JSDoc, checked by `tsc` (tsconfig.json).
(function (root) {
  "use strict";

  // What `el` accepts as children (SMChild, types/globals.d.ts): nodes and text, nested in arrays (or
  // other lists: a NodeList, a Set) to any depth. null, undefined, false and "" are left out, so `cond && el(…)` and `x || ""` can be
  // passed as they are; 0 is kept.

  /**
   * A new element with these properties (className, textContent, href, on… handlers) or attributes ("aria-label") and children.
   * Children may be passed one by one or in arrays: el("ul", {}, items) and el("ul", {}, ...items) agree.
   * @template {keyof HTMLElementTagNameMap} K
   * @param {K} tag
   * @param {Partial<HTMLElementTagNameMap[K]> & Record<string, any>} [props]
   * @param {...SMChild} children
   * @returns {HTMLElementTagNameMap[K]}
   */
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    // "aria-label", "data-…": attributes; the rest are properties (assigning "aria-label" as one would do nothing)
    for (const [k, v] of Object.entries(props)) {
      if (!k.includes("-")) /** @type {any} */ (node)[k] = v;
      else if (v !== null && v !== undefined) node.setAttribute(k, String(v));
    }
    node.append(...flat(children));
    return node;
  }

  /**
   * @param {SMChild[]} children
   * @returns {(Node | string)[]}
   */
  function flat(children) {
    /** @type {(Node | string)[]} */
    const out = [];
    for (const c of children) {
      // arrays, and lists such as a NodeList or a Set (but not a node: a <select> or <form> can be iterated too)
      if (Array.isArray(c) || (typeof c === "object" && c !== null && !("nodeType" in c) && Symbol.iterator in c)) out.push(...flat([...c]));
      else if (c !== null && c !== undefined && c !== false && c !== "") out.push(typeof c === "number" ? String(c) : c);
    }
    return out;
  }

  /**
   * The JSON at this address; an HTTP error rejects with Error(status), as a failed request does.
   * @param {string} url
   * @returns {Promise<any>}
   */
  const json = (url) => fetch(url).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  });

  /**
   * Text as search compares it: lower case, no diacritics, "ł" as "l" ("Łódź" → "lodz").
   * @param {string} s
   * @returns {string}
   */
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ł/g, "l");

  /**
   * The Polish form for n: plural(n, ["temat", "tematy", "tematów"]); English passes [one, other, other].
   * @param {number} n
   * @param {readonly string[]} forms one, few (2-4, not 12-14), many
   * @returns {string}
   */
  const plural = (n, [one, few, many]) => {
    if (n === 1) return one;
    return n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? few : many;
  };

  /**
   * A label with its {name} places filled: fill("{n} z {m}", { n: 3, m: 10 }) → "3 z 10".
   * Every place of a name is filled; names not given stay as written.
   * @param {string} s
   * @param {Record<string, string | number>} vars
   * @returns {string}
   */
  const fill = (s, vars) => s.replace(/\{(\w+)\}/g, (all, k) => (k in vars ? String(vars[k]) : all));

  /**
   * plural with the number put in its form's {n}: count(3, ["{n} głos", "{n} głosy", "{n} głosów"]) → "3 głosy".
   * @param {number} n
   * @param {readonly string[]} forms
   * @returns {string}
   */
  const count = (n, forms) => fill(plural(n, forms), { n });

  // static/, where this file is: logos are found from here, so a page's language (en/) does not matter
  const me = typeof document !== "undefined" ? /** @type {HTMLScriptElement | null} */ (document.currentScript) : null;
  const STATIC = me?.src ? new URL(".", me.src).href : "";

  /**
   * A club's logo as a small square before its name, as the club_logo macro writes it (templates/_macros.html), or
   * null for a club without one (sejmomat/clubs.py LOGOS, through window.SM_CLUBS).
   * @param {string} club
   * @returns {HTMLImageElement | null}
   */
  function clubLogo(club) {
    const C = /** @type {any} */ (root).SM_CLUBS;
    const src = C?.logo(club);
    if (!src || !STATIC) return null;
    return el("img", { className: C.logoClass(club), src: STATIC + src, alt: "", width: 22, height: 22, loading: "lazy", decoding: "async" });
  }

  /**
   * A club's name with its logo before it, linked to the club's page unless `link` is false or it has none: the
   * club_link macro's markup. Every club name a script shows goes through here, so each carries its logo the same
   * way; text that cannot hold a picture (a title, an <option>, a canvas) uses the name alone.
   * @param {string} club the club's id
   * @param {string} base the root the page links its pages from ("../", "../en/"), for the club's page
   * @param {{ label?: string, link?: boolean, frag?: string, className?: string }} [opts] label: the name to show
   *   (default the club's own, "Rozwój Plus"); frag: an anchor on its page ("#wystapienia")
   * @returns {HTMLElement}
   */
  function clubName(club, base, opts = {}) {
    const C = /** @type {any} */ (root).SM_CLUBS;
    const text = opts.label ?? (C ? C.label(club) : club);
    const linked = opts.link !== false && C && C.isClub(club);
    const cls = ["club-name", opts.className].filter(Boolean).join(" ");
    return linked
      ? el("a", { className: cls, href: `${base}klub/${C.slug(club)}.html${opts.frag || ""}` }, clubLogo(club), text)
      : el("span", { className: cls }, clubLogo(club), text);
  }

  /** @type {typeof globalThis.SM} */
  const SM = { el, json, fold, plural, fill, count, clubLogo, clubName };
  if (typeof module !== "undefined" && module.exports) module.exports = SM;
  else root.SM = SM;
})(typeof window !== "undefined" ? window : globalThis);
