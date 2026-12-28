// @ts-check
// Chapters and captions for the recordings of the Sejm's sittings (static/clips.js on a sitting's page,
// static/speeches.js on MP and bill pages). The Sejm gives each statement its start and end time, not a time per
// word, so the captions are the transcript's text laid over the statement's time in pieces of a line or two, each as
// long as it is in characters: approximate by a few seconds, and told so on the page. window.SM_CAPTIONS in the
// browser (deferred in templates, before the page scripts), module.exports under Node (tests/captions.test.js).
//
// A day's file (dane/napisy/<sitting>-<date>.json, from speeches.captions): { "<num>": [start, end, name, MP id, club,
// function, text] }, times in seconds since the epoch. A recording's address carries its own start and stop in
// milliseconds since the epoch (…playlist.m3u8?start=…&stop=…); the video's own time 0 is that start.
(function (root) {
  "use strict";

  /** @typedef {[number, number, string, number, string, string, string]} Statement */
  /** @typedef {{ start: number, end: number, text: string }} Cue */

  const START = 0, END = 1, TEXT = 6;
  const DAYS = /** @type {Map<string, Promise<Record<string, Statement>>>} */ (new Map());

  /**
   * A text in pieces for captions: at most `max` characters each (a line or two), broken after a word, and by
   * preference after the end of a sentence once a piece has some length.
   * @param {string} text
   * @param {number} [max]
   * @returns {string[]}
   */
  function chunks(text, max = 84) {
    /** @type {string[]} */
    const out = [];
    for (const paragraph of text.split(/\n+/)) {
      let line = "";
      for (const word of paragraph.split(/\s+/).filter(Boolean)) {
        if (line && line.length + 1 + word.length > max) {
          out.push(line);
          line = "";
        }
        line = line ? `${line} ${word}` : word;
        if (line.length >= 40 && /[.!?…]["”»)]*$/.test(line)) {
          out.push(line);
          line = "";
        }
      }
      if (line) out.push(line);
    }
    return out;
  }

  /**
   * Captions for these statements on a recording that starts at `origin` (seconds since the epoch): each statement's
   * pieces share its time by their length. A piece wholly before the recording's start is left out.
   * @param {Pick<Statement, 0 | 1 | 6>[]} statements
   * @param {number} origin
   * @returns {Cue[]}
   */
  function cues(statements, origin) {
    /** @type {Cue[]} */
    const out = [];
    for (const st of statements) {
      const pieces = chunks(st[TEXT]);
      const total = pieces.reduce((n, p) => n + p.length, 0);
      const length = Math.max(st[END] - st[START], 1);
      let at = st[START] - origin;
      for (const text of pieces) {
        const end = at + length * text.length / total;
        if (end > 0) out.push({ start: Math.max(at, 0), end, text });
        at = end;
      }
    }
    return out;
  }

  /** @param {number} s seconds */
  const stamp = (s) => {
    const ms = Math.round(s * 1000);
    const part = (/** @type {number} */ n, /** @type {number} */ w) => String(n).padStart(w, "0");
    return `${part(Math.floor(ms / 3600000), 2)}:${part(Math.floor(ms / 60000) % 60, 2)}:${part(Math.floor(ms / 1000) % 60, 2)}.${part(ms % 1000, 3)}`;
  };

  /** WebVTT text of the captions. @param {Cue[]} list */
  function vtt(list) {
    const esc = (/** @type {string} */ t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;");
    return `WEBVTT\n\n${list.map((c) => `${stamp(c.start)} --> ${stamp(Math.max(c.end, c.start + 0.5))}\n${esc(c.text)}\n`).join("\n")}`;
  }

  /**
   * Where a recording starts and stops, in seconds since the epoch, from its address.
   * @param {string} url
   * @returns {{ start: number, stop: number }}
   */
  function span(url) {
    const q = new URLSearchParams(url.split("?")[1] || "");
    return { start: Number(q.get("start")) / 1000, stop: Number(q.get("stop")) / 1000 };
  }

  /** "1:02:05" or "2:05": a time in a recording. @param {number} s */
  function clock(s) {
    const t = Math.max(0, Math.floor(s));
    const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, sec = t % 60;
    return `${h ? `${h}:${String(m).padStart(2, "0")}` : m}:${String(sec).padStart(2, "0")}`;
  }

  /**
   * One sitting day's statements, loaded once.
   * @param {string} base the folder (dane/napisy/)
   * @param {string} key "<sitting>-<date>"
   * @returns {Promise<Record<string, Statement>>}
   */
  function day(base, key) {
    let ready = DAYS.get(key);
    if (!ready) {
      ready = fetch(`${base}${key}.json`).then((r) => {
        if (!r.ok) throw new Error(String(r.status));
        return r.json();
      });
      DAYS.set(key, ready);
      ready.catch(() => DAYS.delete(key));
    }
    return ready;
  }

  /**
   * Adds the captions to a video, off until the viewer turns them on in the player's menu.
   * @param {HTMLVideoElement} video
   * @param {Cue[]} list
   * @param {string} label
   * @param {string} lang
   */
  function attach(video, list, label, lang) {
    if (!list.length) return;
    const track = Object.assign(document.createElement("track"), {
      kind: "captions", label, srclang: lang,
      src: URL.createObjectURL(new Blob([vtt(list)], { type: "text/vtt" })),
    });
    video.append(track);
  }

  const SM_CAPTIONS = { chunks, cues, vtt, span, clock, day, attach };
  if (typeof module !== "undefined" && module.exports) module.exports = SM_CAPTIONS;
  else root.SM_CAPTIONS = SM_CAPTIONS;
})(typeof window !== "undefined" ? window : globalThis);
