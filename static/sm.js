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
   * A new element with these properties (className, textContent, href, on… handlers) and children.
   * Children may be passed one by one or in arrays: el("ul", {}, items) and el("ul", {}, ...items) agree.
   * @template {keyof HTMLElementTagNameMap} K
   * @param {K} tag
   * @param {Partial<HTMLElementTagNameMap[K]> & Record<string, any>} [props]
   * @param {...SMChild} children
   * @returns {HTMLElementTagNameMap[K]}
   */
  function el(tag, props = {}, ...children) {
    const node = Object.assign(document.createElement(tag), props);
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

  /** @type {typeof globalThis.SM} */
  /**
   * A club's logo as a small square before its name, as the club_logo macro writes it (templates/_macros.html), or
   * null for a club without one (sejmomat/clubs.py LOGOS, through window.SM_CLUBS).
   * @param {string} club
   * @param {string} base the site's root as the page has it ("", "../")
   * @returns {HTMLImageElement | null}
   */
  function clubLogo(club, base) {
    const src = /** @type {any} */ (root).SM_CLUBS?.logo(club);
    if (!src) return null;
    return el("img", { className: "club-logo", src: `${base}static/${src}`, alt: "", width: 18, height: 18, loading: "lazy", decoding: "async" });
  }

  const SM = { el, json, fold, plural, fill, count, clubLogo };
  if (typeof module !== "undefined" && module.exports) module.exports = SM;
  else root.SM = SM;
})(typeof window !== "undefined" ? window : globalThis);
