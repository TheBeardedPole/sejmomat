// @ts-check
// What the reader said, understood: pure functions over the text a browser's speech recognition returns
// (static/voice.js listens; static/kompas.js and static/palette.js act). A command is a whole utterance, never a
// word found inside a longer one ("nie wstrzymuję się" is not "nie"): what is not understood is asked again, never
// guessed. Names are matched in their inflected forms ("pokaż Kukiza"). window.SM_WORDS in the browser (deferred in
// templates/base.html), module.exports under Node (tests/voice-words.test.js).
(function (root) {
  "use strict";

  /** @typedef {{ text: string, confidence?: number }} Alt what recognition offers, the likeliest first */
  /** @typedef {{ cmd: string | null, sure: boolean, text: string }} Heard */

  /** lower case, no diacritics or punctuation ("/" kept between numbers) @param {string} s @returns {string} */
  const norm = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l")
    .replace(/(\d)\s*\/\s*(\d)/g, "$1/$2").replace(/[^a-z0-9/ ]+/g, " ").replace(/\s+/g, " ").trim();
  const words = (/** @type {string} */ s) => norm(s).split(" ").filter(Boolean);

  // ---- commands ----
  // Y, N, A, S as the Kompas keeps its answers; the rest are what the page does
  /** @type {Record<string, [string, RegExp][]>} */
  const COMMANDS = {
    pl: [
      ["Y", /^(tak|na tak|(jestem )?(zdecydowanie|oczywiscie)( ze)? tak|oczywiscie|jestem za|popieram|zgadzam sie)$/],
      ["N", /^(nie|na nie|(jestem )?zdecydowanie nie|oczywiscie ze nie|jestem przeciw(ny|na|ko)?|nie popieram|nie zgadzam sie)$/],
      ["A", /^(wstrzym(uje|am|ac|alabym|albym|ywuje)( sie)?( od (glosu|glosowania))?|wstrzymanie( sie)?( od glosu)?)$/],
      ["S", /^(pomin(ac)?|pomijam|pominmy|omin)( (to )?pytanie| to)?$/],
      ["next", /^((idz|idziemy|przejdz|lecimy|jedziemy) )?(dalej|naprzod)$|^((nastepn|kolejn)(e|y|a))( pytanie)?$/],
      ["back", /^(wstecz|wroc|wracam|wracamy|cofnij|cofnij sie|do tylu|poprzednie( pytanie)?|wroc do (odpowiedzi|pytan|poprzedniego( pytania)?))$/],
      ["repeat", /^(powtorz|powtorzyc|powtorka|jeszcze raz|nie (u)?slyszalem|nie (u)?slyszalam|przeczytaj jeszcze raz)( (to )?pytanie)?$|^powtorz (prosze )?jeszcze raz$/],
      ["stop", /^(stop|koniec|zakoncz|przestan|wystarczy|zamknij|wyjdz|(wylacz|zatrzymaj)( sie| glos| mikrofon)?)$/],
      ["change", /^(zmien|zmieniam|zmienic|popraw|poprawiam)( odpowiedz| to)?$/],
      ["keep", /^(zostaw|zostawiam|bez zmian|nie zmieniaj|zostaje)$/],
      ["explain", /^(wyjasnij|wyjasnienie|wytlumacz|o co chodzi)( (to )?pytanie| pytania)?$/],
      ["clubs", /^(kluby|glosy klubow|jak (za)?glosowaly kluby)$/],
      ["result", /^((zobacz|pokaz|podaj|moj) )?wynik$/],
      ["star", /^(wazne( dla mnie)?|oznacz jako wazne)$/],
      ["help", /^(pomoc|pomocy|co (moge|mam) (powiedziec|mowic))$/],
      ["len1", /^(krotk(i|a|ie)|wersja krotka)$/],
      ["len2", /^(sredni(a|e)?|wersja srednia)$/],
      ["len3", /^(peln(y|a|e)|dlug(i|a|ie)|wersja pelna)$/],
      ["pick1", /^(numer )?(pierwsz(y|a|e|ego)|jeden|1)$/],
      ["pick2", /^(numer )?(drug(i|a|ie|iego)|dwa|2)$/],
      ["pick3", /^(numer )?(trzec(i|ia|ie|iego)|trzy|3)$/],
      ["open", /^(tak )?(otworz|otwieraj|pokaz)( to| ja| go)?$/],
      ["other", /^(nie to|(cos|kogos) inn(ego|e)|szukaj dalej|zaden|zadna|zadne)$/],
    ],
    en: [
      ["Y", /^(yes|yeah|yep|definitely yes|i agree|i support (it|this)|in favou?r)$/],
      ["N", /^(no|nope|definitely no|i disagree|i do not agree|i don t agree|against)$/],
      ["A", /^((i )?abstain|abstention|i would abstain)$/],
      ["S", /^(skip|pass)( (it|this|this question|the question))?$/],
      ["next", /^(next|go on|continue|move on|next question)$/],
      ["back", /^(back|go back|previous|previous question|resume)$/],
      ["repeat", /^(repeat|again|say (it|that) again|repeat (it|that|the question)|pardon)$/],
      ["stop", /^(stop|end|quit|exit|close|enough|turn off|stop listening)$/],
      ["change", /^(change|change (it|my answer))$/],
      ["keep", /^(keep|keep it|leave it|no change)$/],
      ["explain", /^(explain|explanation|explain (it|the question))$/],
      ["clubs", /^(clubs|the clubs|how did the clubs vote)$/],
      ["result", /^((show )?(my |the )?result(s)?)$/],
      ["star", /^(important|important to me)$/],
      ["help", /^(help|what can i say)$/],
      ["len1", /^short$/], ["len2", /^medium$/], ["len3", /^(full|long)$/],
      ["pick1", /^(number )?(first|the first( one)?|one|1)$/], ["pick2", /^(number )?(second|the second( one)?|two|2)$/],
      ["pick3", /^(number )?(third|the third( one)?|three|3)$/],
      ["open", /^(yes )?(open|open it|show it|show me)$/],
      ["other", /^(something else|none|none of (them|these)|not (that|this))$/],
    ],
  };
  // said around a command without changing it; "chyba" and "raczej" are not here: a hesitant answer is asked again
  const FILLERS = new Set(["no", "to", "a", "i", "yyy", "eee", "hmm", "prosze", "poprosze", "odpowiadam", "odpowiedz", "moja", "glosuje", "please", "uh", "um", "well", "my", "answer", "is"]);

  /** the command this whole utterance is, or null @param {string} text @param {string} [lang] @returns {string | null} */
  function command(text, lang = "pl") {
    const list = COMMANDS[lang] || COMMANDS.pl;
    const find = (/** @type {string[]} */ ws) => list.find(([, re]) => re.test(ws.join(" ")))?.[0] ?? null;
    let ws = words(text);
    let got = find(ws);
    // the same word twice ("tak, tak")
    if (!got && ws.length > 1 && ws.every((w) => w === ws[0])) { ws = [ws[0]]; got = find(ws); }
    // fillers off the front, then the end, trying again after each ("no" is a filler in Polish, an answer in English)
    const filler = (/** @type {string} */ w) => FILLERS.has(w) && !(lang === "en" && w === "no");
    while (!got && ws.length > 1 && filler(ws[0])) { ws = ws.slice(1); got = find(ws); }
    while (!got && ws.length > 1 && filler(ws[ws.length - 1])) { ws = ws.slice(0, -1); got = find(ws); }
    return got;
  }

  const LOW = 0.45;   // below this the browser itself doubts what it heard (0 or none: it gives no figure)
  /**
   * What was said, and whether it is sure: the likeliest reading is a command, the browser does not doubt it, and no
   * other reading is a different command ("tak" / "nie").
   * @param {Alt[]} alts @param {string} [lang] @returns {Heard}
   */
  function hear(alts, lang = "pl") {
    const cmds = alts.map((a) => command(a.text, lang));
    const cmd = cmds[0] ?? cmds.find((c) => c) ?? null;
    const c = alts[0]?.confidence || 0;
    return { cmd, sure: !!cmds[0] && cmds.every((x) => !x || x === cmds[0]) && !(c > 0 && c < LOW), text: alts[0]?.text || "" };
  }

  // ---- the Kompas: what to do with what was heard ----
  /** @typedef {{ mode: "open" | "done" | "change", answer?: string | null, pending?: string | null }} KompasState
   *  open: the question waits for an answer; done: answered; change: another answer was said and waits for "zmień" */
  /**
   * An answer is saved only from a sure reading. An answered question is changed only after "zmień", so that a "tak"
   * meant as "yes, go on" cannot overwrite it.
   * @param {KompasState} s @param {Heard} heard @returns {{ act: string, value?: string }}
   */
  function kompasStep(s, heard) {
    const { cmd, sure } = heard;
    if (!cmd) return { act: "unknown" };
    if (cmd === "stop") return { act: "stop" };   // the safe side: obeyed even when unsure
    if (!sure) return { act: "unsure" };
    const isAnswer = cmd === "Y" || cmd === "N" || cmd === "A";
    if (s.mode === "change") {
      if (cmd === "change" || (cmd === s.pending)) return { act: "answer", value: s.pending || "" };
      if (cmd === "keep") return { act: "keep" };
      if (isAnswer) return { act: "unsure-change" };
    }
    if (isAnswer) {
      if (s.mode === "open") return { act: "answer", value: cmd };
      return cmd === s.answer ? { act: "keep" } : { act: "ask-change", value: cmd };
    }
    if (cmd === "S") return s.mode === "open" ? { act: "skip" } : { act: "next" };   // answered: going on keeps the answer
    if (cmd === "next") return s.mode === "open" ? { act: "answer-first" } : { act: "next" };
    if (cmd === "change") return s.mode === "open" ? { act: "answer-first" } : { act: "reopen" };
    if (cmd === "clubs") return s.mode === "open" && !s.answer ? { act: "clubs-later" } : { act: "clubs" };
    if (["back", "repeat", "explain", "result", "star", "help", "keep"].includes(cmd)) return { act: cmd };
    return { act: "unknown" };
  }

  // ---- searching ----
  // the words a request opens with, dropped from the front ("pokaż mi posła …"), never the last word
  /** @type {Record<string, Set<string>>} */
  const LEAD = {
    pl: new Set(("pokaz pokazac mi otworz znajdz szukaj szukam wyszukaj przejdz idz wejdz do na chce chcialbym chcialabym zobaczyc zobacz prosze " +
      "strone posla poslanke posel poslanka poslem poslanki pana pania pan pani klub klubu").split(" ")),
    en: new Set("show me open find search for go to look up please the a page of mp i want see".split(" ")),
  };
  const LAW = /^(ustaw(a|e|y|ie)|projekt(u|em)?|bill|law|act)$/;

  /**
   * The request without its opening words; `law`: it names a law ("ustawę o cudzoziemcach").
   * @param {string} text @param {string} [lang] @returns {{ rest: string, law: boolean }}
   */
  function request(text, lang = "pl") {
    let ws = text.replace(/[.,?!„”"]/g, " ").trim().split(/\s+/).filter(Boolean);
    const lead = LEAD[lang] || LEAD.pl;
    while (ws.length > 1 && lead.has(norm(ws[0]))) ws = ws.slice(1);
    let law = false;
    while (ws.length > 1 && LAW.test(norm(ws[0]))) { law = true; ws = ws.slice(1); }
    if (law && ws.length > 1 && /^(o|w sprawie|ustawy|on)$/.test(norm(ws[0]))) ws = ws.slice(1);
    return { rest: ws.join(" "), law };
  }

  /**
   * A vote, a print or a sitting named by its number, as the palette's field takes it ("72/13", "druk 3444",
   * "posiedzenie 72"), or null.
   * @param {string} text @returns {string | null}
   */
  function numbered(text) {
    const t = norm(text).replace(/\b(numer|nr|number|no)\b ?/g, "");
    let m = t.match(/\b(?:glosowani[ea]|vote) (\d{1,4}) (?:na |z |at |of |in )?(?:the )?(?:posiedzeni[aeu] |sitting )?(\d{1,3})(?: posiedzeni[aeu]| sitting)?$/);
    // "głosowanie 13 na 72 posiedzeniu"; two bare numbers after "głosowanie" are the sitting, then the vote
    if (m && /\b(na|z|at|of|in|posiedzeni[aeu]|sitting)\b/.test(m[0])) return `${m[2]}/${m[1]}`;
    if (m) return `${m[1]}/${m[2]}`;
    m = t.match(/(?:^|\s)(\d{1,3})(?:\/| (?:przez|lamane(?: przez)?|ukosnik|kreska|slash) )(\d{1,4})$/);
    if (m) return `${m[1]}/${m[2]}`;
    m = t.match(/\b(?:druk(?:u|iem)?|print) (\d{1,2} \d{3}|\d{1,5})$/);
    if (m) return `druk ${m[1].replace(" ", "")}`;
    m = t.match(/\b(?:posiedzeni[aeu]|sitting) (\d{1,3})$/) || t.match(/(?:^|\s)(\d{1,3}) (?:posiedzeni[aeu]|sitting)$/);
    return m ? `posiedzenie ${m[1]}` : null;
  }

  /**
   * A name's word in the forms it takes in a sentence (genitive, accusative, dative, instrumental, locative),
   * without diacritics: "kukiz" → "kukiza", "kukizowi"…; "nowacka" → "nowackiej"; "czarnek" → "czarnka".
   * @param {string} word one word, as norm() gives it @returns {Set<string>}
   */
  function forms(word) {
    const out = new Set([word]);
    const add = (/** @type {string} */ stem, /** @type {string} */ ends) => { for (const e of ends.split(" ")) out.add(stem + e); };
    if (word.length < 3) return out;
    if (/(sk|ck|dzk)i$/.test(word)) add(word, "ego emu m");
    else if (/(sk|ck|dzk)a$/.test(word)) add(word.slice(0, -1), "a iej");
    else if (/[iy]$/.test(word)) add(word, "ego emu m") , add(word.slice(0, -1), "ego emu");
    else if (/[aoe]$/.test(word)) {
      const stem = word.slice(0, -1);
      add(stem, "a e y i o ie owi");
      if (/i$/.test(stem)) add(stem, "i");
      if (/n$/.test(stem)) add(stem, "ej");
      // the dative and locative change the consonant: Budka → Budce, Duda → Dudzie, Ziobro → Ziobrze, Hartwicha → Hartwisze
      for (const [from, to] of [["k", "ce"], ["g", "dze"], ["d", "dzie"], ["r", "rze"], ["t", "cie"], ["ch", "sze"]]) if (stem.endsWith(from)) out.add(stem.slice(0, -from.length) + to);
    } else {
      add(word, "a owi em iem ie u e ia iowi iu");
      if (/r$/.test(word)) out.add(`${word}ze`);
      if (/d$/.test(word)) out.add(`${word}zie`);
      if (/t$/.test(word)) out.add(`${word.slice(0, -1)}cie`);
      if (/x$/.test(word)) add(word.slice(0, -1), "ksa ksowi ksem");
      // the "e" that drops out: Czarnek → Czarnka, Paweł → Pawła, Fogiel → Fogla, Kupiec → Kupca
      const m = word.match(/^(.{2,}?)(i?)e([^aeiouy]{1,2})$/);
      if (m) { add(m[1] + m[3], "a owi em iem u"); if (m[2]) add(m[1] + m[2] + m[3], "a owi em"); }
    }
    return out;
  }

  /** letters to change, add, drop or swap to turn one into the other, up to 3 @param {string} a @param {string} b */
  function distance(a, b) {
    if (Math.abs(a.length - b.length) > 2) return 3;
    let before = /** @type {number[]} */ ([]), prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const row = [i];
      for (let j = 1; j <= b.length; j++) {
        row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], before[j - 2] + 1);
      }
      before = prev; prev = row;
    }
    return Math.min(3, prev[b.length]);
  }

  /** @type {Map<string, Set<string>>} */
  const known = new Map();
  const formsOf = (/** @type {string} */ w) => { let f = known.get(w); if (!f) known.set(w, f = forms(w)); return f; };
  /** 1: a form of this word; 0.6: nearly one; 0: another word @param {string} said @param {string} word */
  const likeness = (said, word) => {
    const f = formsOf(word);
    if (f.has(said)) return 1;
    return said.length >= 5 && [...f].some((x) => x[0] === said[0] && distance(said, x) <= (said.length >= 9 ? 2 : 1)) ? 0.6 : 0;
  };

  /**
   * The people a request may mean, the likeliest first. `score` 1: every word said is a form of the name's own, the
   * surname among them; less: misheard. A first name alone, or a word that is not in the name, finds no one.
   * @template {{ name: string, active: boolean }} P
   * @param {string} said the request without its opening words @param {P[]} list @returns {{ who: P, score: number }[]}
   */
  function people(said, list) {
    const ws = words(said);
    if (!ws.length || ws.length > 5) return [];
    const out = [];
    for (const who of list) {
      const parts = who.name.trim().split(/\s+/);
      const last = words(parts[parts.length - 1]), first = parts.slice(0, -1).flatMap(words);
      let sum = 0, surname = false, all = true;
      for (const w of ws) {
        const s = Math.max(0, ...last.map((x) => likeness(w, x))), f = Math.max(0, ...first.map((x) => likeness(w, x)));
        if (s) surname = true;
        if (!s && !f) { all = false; break; }
        sum += Math.max(s, f);
      }
      if (all && surname) out.push({ who, score: sum / ws.length });
    }
    return out.sort((a, b) => b.score - a.score || Number(b.who.active) - Number(a.who.active));
  }

  /** two words of one stem: "posłów" and "posłowie", "komisji" and "komisje" @param {string} a @param {string} b */
  const akin = (a, b) => {
    if (a === b) return true;
    let n = 0;
    while (n < a.length && a[n] === b[n]) n += 1;
    return n >= Math.max(3, Math.min(a.length, b.length) - 2) && Math.max(a.length, b.length) - n <= 3;
  };
  // other names of the site's pages: said → the address in the menu
  /** @type {[RegExp, string][]} */
  const ALIASES = [
    [/^(ostatni(e|ego|m)|najnowsz(e|ego|ym)) (posiedzeni(e|a|u)|obrady)( sejmu)?$|^(last|latest) sitting$/, "ostatnie-posiedzenie.html"],
    [/^(nastepn|kolejn|najblizsz|nadchodzac)(e|ego|ym) posiedzeni(e|a|u)( sejmu)?$|^(next|upcoming) sitting$/, "nadchodzace-posiedzenie.html"],
    [/^(stron(a|e|y) )?glown(a|e|ej)( stron(a|e|y))?$|^(poczatek|start|sejm dzis|home|home page|homepage)$/, "index.html"],
    [/^(kompas(u)?|kompas sejmowy|compass)$/, "kompas.html"],
    [/^(prywatnosc|polityk(a|e) prywatnosci|privacy|privacy policy)$/, "prywatnosc.html"],
    [/^(metodologi(a|e|i)|methodology)$/, "metodologia.html"],
  ];
  /**
   * The page of the site's menu this names, or null: the same number of words, each of the same stem.
   * @param {string} said @param {{ label: string, path: string, href?: string }[]} pages @returns {{ label: string, path: string, href?: string } | null}
   */
  function place(said, pages) {
    const ws = words(said);
    if (!ws.length) return null;
    const alias = ALIASES.find(([re]) => re.test(ws.join(" ")));
    if (alias) return pages.find((p) => p.path === alias[1]) || { label: "", path: alias[1] };
    const same = pages.filter((p) => { const ls = words(p.label); return ls.length === ws.length && ls.every((w, i) => akin(w, ws[i])); });
    return same[0] || null;
  }

  /** whether every longer word said is in this title, in some form @param {string} said @param {string} title */
  function inTitle(said, title) {
    const ts = words(title), ws = words(said).filter((w) => w.length >= 4);
    return ws.length > 0 && ws.every((w) => ts.some((t) => akin(w, t)));
  }

  const SM_WORDS = { norm, command, hear, kompasStep, request, numbered, forms, people, place, inTitle };
  if (typeof module !== "undefined" && module.exports) module.exports = SM_WORDS;
  else root.SM_WORDS = SM_WORDS;
})(typeof window !== "undefined" ? /** @type {any} */ (window) : globalThis);
