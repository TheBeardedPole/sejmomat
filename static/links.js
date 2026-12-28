// @ts-check
// The site's share links, read and written in one place, so their form can be tested (tests/links.test.js) and kept:
// a link shared once must open for good, also after the pages that make it change. window.SM_LINKS in the browser
// (deferred in templates/base.html, before the page scripts), module.exports under Node.
//   Kompas (static/kompas.js)        #k=<set length><one letter a question>, lower case = important
//   tier list (static/tierlist.js)   #t=<base64url of the list as JSON>
//   Przewiduj (static/predict.js)    #p=<sitting>:<root print>.<votes in MP id order, run-length coded>
//   two votes (static/compare.js)    ?a=<sitting>-<vote>&b=<sitting>-<vote>, &fa= / &fb= 1 or 0 for a flip set by hand
//   Co gdyby? (static/gdyby.js)      #<sitting>-<vote>, then optionally .<votes of that vote's MPs in id order, run-length
//                                    coded as Przewiduj's> for votes changed by hand (December 2026; the plain form stays)
//   Sejmplayer (static/sejmplayer.js) sejmplayer/<sitting>-<date>.html?p=<agenda item>|n=<statement>&t=<seconds into the
//                                    item's recording> (December 2026)
(function (root) {
  "use strict";

  const kompas = {
    // what the page accepts: a set's length (1-9 the sets, 10 and up a sitting's) and a letter per question
    HASH: /^#k=([1-9]\d*[YNASyna-]*)$/,
    /**
     * The link's text for these answers: the set's length, then per question its answer, "-" if none, in lower
     * case when marked important.
     * @param {number} len
     * @param {(string | number | null)[]} ids the set's places in order: a question, or null for an empty place (written "-")
     * @param {Record<string, string>} answers
     * @param {Record<string, number>} imp
     */
    encode(len, ids, answers, imp) {
      return len + ids.map((id) => {
        if (id === null) return "-";
        const a = answers[id] || "-";
        return imp[id] && a !== "-" ? a.toLowerCase() : a;
      }).join("");
    },
    /**
     * The answers in a link's text, or null for a set this page does not have. Letters past the set's end are
     * ignored, as are unknown ones (the question stays unanswered).
     * @param {string} s
     * @param {(len: number) => (string | number | null)[] | null} idsFor the places of a set length (null for an empty
     *   place, whose letter is ignored), null if no such set
     * @returns {{ len: number, answers: Record<string, string>, imp: Record<string, number> } | null}
     */
    decode(s, idsFor) {
      const lead = s.match(/^\d+/);
      if (!lead) return null;
      const len = Number(lead[0]);
      const ids = idsFor(len);
      if (!ids) return null;
      /** @type {Record<string, string>} */ const answers = {};
      /** @type {Record<string, number>} */ const imp = {};
      ids.forEach((id, k) => {
        const c = s[k + lead[0].length];
        if (id === null || !c || !"YNASyna".includes(c)) return;
        answers[id] = c.toUpperCase();
        if (c !== c.toUpperCase()) imp[id] = 1;
      });
      return { len, answers, imp };
    },
  };

  /** JSON as base64url (no padding), UTF-8 so Polish letters survive. */
  const b64 = {
    /** @param {unknown} obj */
    enc: (obj) => btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(obj))))
      .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""),
    /** @param {string} s */
    dec: (s) => JSON.parse(new TextDecoder().decode(
      Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0)))),
  };

  const tierlist = {
    /**
     * The link's text for a list: its title, sign and theme when set, its tiers as [label, colour, MP ids].
     * @param {{ title: string, sign?: string, theme?: string, tiers: [string, string, number[]][] }} list
     */
    encode: (list) => b64.enc({ title: list.title, sign: list.sign || undefined, theme: list.theme || undefined, tiers: list.tiers }),
    /** The list in a link's text, as written; the page checks each part before using it. @param {string} s */
    decode: (s) => b64.dec(s),
  };

  const predict = {
    HASH: /^#p=([^.]+)\.(.+)$/,
    /** A bill's key: the sitting and its root print. @param {{ sitting: number | string, root: number | string }} item */
    key: (item) => `${item.sitting}:${item.root}`,
    /**
     * The votes as text, one character per MP in id order (Y, N, A, X, ? not set), run-length coded: "Y155N147?158".
     * @param {string[]} codes
     */
    encode: (codes) => codes.join("").replace(/(.)\1*/g, (m, c) => c + (m.length > 1 ? m.length : "")),
    /**
     * The votes in a link's text, or null when they are not one per MP (the link is for another set of MPs).
     * @param {string} txt
     * @param {number} n how many MPs
     * @returns {string[] | null}
     */
    decode(txt, n) {
      // a run is at most 3 digits (the longest real one is the whole chamber, 460) and the total is checked before
      // each run is written out, so a made-up link ("Y99999999999") cannot make the page build a huge list
      if (!Number.isInteger(n) || n < 0 || /\d{4}/.test(txt)) return null;
      /** @type {string[]} */ const seq = [];
      for (const [, c, k] of txt.matchAll(/([YNAX?])(\d{0,3})/g)) {
        const run = k ? Number(k) : 1;
        if (seq.length + run > n) return null;
        for (let i = 0; i < run; i++) seq.push(c);
      }
      return seq.length === n ? seq : null;
    },
  };

  const gdyby = {
    HASH: /^#(\d+)-(\d+)(?:\.([YNAX\d]+))?$/,
    /**
     * The link's text for a vote and, when any differ from the real ones, the votes as the reader set them.
     * @param {number | string} sitting
     * @param {number | string} vote
     * @param {string[] | null} codes one per MP who could vote, in id order; null or the real ones: the vote alone
     */
    encode: (sitting, vote, codes) => `${sitting}-${vote}${codes ? `.${predict.encode(codes)}` : ""}`,
    /**
     * The vote and the votes set (null when there are none, or they are not one per MP) in a link's hash.
     * @param {string} hash
     * @param {(sitting: number, vote: number) => number} count how many MPs that vote has
     * @returns {{ sitting: number, vote: number, codes: string[] | null } | null}
     */
    decode(hash, count) {
      const m = hash.match(gdyby.HASH);
      if (!m) return null;
      const sitting = Number(m[1]), vote = Number(m[2]);
      // the votes only once it is known how many MPs the vote has (a count below 0: not known yet, nothing decoded)
      const n = m[3] ? count(sitting, vote) : -1;
      const codes = m[3] && Number.isInteger(n) && n >= 0 ? predict.decode(m[3], n) : null;
      return { sitting, vote, codes };
    },
  };

  /** @typedef {{ a?: number[], b?: number[], fa: boolean | null, fb: boolean | null }} ComparePick */
  const compare = {
    /**
     * The two votes and the flips set by hand in an address's query ("?a=67-48&b=67-50&fa=1").
     * @param {string} search
     * @returns {ComparePick}
     */
    parse(search) {
      const q = new URLSearchParams(search);
      /** @param {string | null} x */
      const vote = (x) => (x || "").match(/^(\d+)-(\d+)$/)?.slice(1).map(Number);
      /** @param {string} k */
      const flip = (k) => (q.has(k) ? q.get(k) === "1" : null);
      return { a: vote(q.get("a")), b: vote(q.get("b")), fa: flip("fa"), fb: flip("fb") };
    },
    /**
     * The query for a pick, without "?"; a side with no vote and a flip not set by hand are left out.
     * @param {ComparePick} pick
     */
    query(pick) {
      const q = new URLSearchParams();
      if (pick.a) q.set("a", pick.a.join("-"));
      if (pick.b) q.set("b", pick.b.join("-"));
      if (pick.fa !== null) q.set("fa", pick.fa ? "1" : "0");
      if (pick.fb !== null) q.set("fb", pick.fb ? "1" : "0");
      return q.toString();
    },
  };

  /** @typedef {{ p: string | null, n: number | null, t: number | null }} PlayerPick */
  const player = {
    /**
     * Where a Sejmplayer page starts, from its address's query: the agenda item ("12", "6a"), or a statement by its
     * number in the day's transcript, and a moment in seconds from the recording's start; anything else is null.
     * @param {string} search
     * @returns {PlayerPick}
     */
    parse(search) {
      const q = new URLSearchParams(search);
      const p = q.get("p"), n = q.get("n"), t = q.get("t");
      return {
        p: p && /^\d+[a-z]?$/.test(p) ? p : null,
        n: n && /^\d+$/.test(n) ? Number(n) : null,
        t: t && /^\d+$/.test(t) ? Number(t) : null,
      };
    },
    /**
     * The query for a pick, without "?": the item, else the statement, then the moment (whole seconds).
     * @param {PlayerPick} pick
     */
    query(pick) {
      const q = new URLSearchParams();
      if (pick.p) q.set("p", pick.p);
      else if (pick.n !== null) q.set("n", String(pick.n));
      if (pick.t !== null) q.set("t", String(Math.max(0, Math.floor(pick.t))));
      return q.toString();
    },
  };

  /** @type {typeof globalThis.SM_LINKS} */
  const SM_LINKS = { kompas, b64, tierlist, predict, compare, gdyby, player };
  if (typeof module !== "undefined" && module.exports) module.exports = SM_LINKS;
  else root.SM_LINKS = SM_LINKS;
})(typeof window !== "undefined" ? window : globalThis);
