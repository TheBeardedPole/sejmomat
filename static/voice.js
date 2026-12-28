// @ts-check
// The site by voice: the page speaks (speechSynthesis, the device's own voices) and listens (the browser's
// SpeechRecognition), shared by the Kompas (static/kompas.js) and the search (static/palette.js). What was said is
// understood in static/voice-words.js. window.SM_VOICE.
//
// The microphone opens only after the reader starts it (the panel's button, "Obsługa głosem" after the skip link, or
// Ctrl+Shift+Enter) and has agreed: recognition is the browser's, so the recording may go to its maker, and the
// Kompas answers can show political views (its consent is separate). The consent and the voice settings are kept in
// localStorage "sejmomat-glos". Recognition on the device goes first where the browser has it for the language
// (Chrome 139+ and Firefox on a computer). Never listens while the page speaks: it would hear itself.
// Where nothing can recognise the language, none of this shows.
(function () {
  "use strict";
  const el = SM.el;   // static/sm.js
  const me = /** @type {HTMLScriptElement | null} */ (document.currentScript);
  const PRIVACY = me?.dataset.privacy || "prywatnosc.html";
  const KEY = "sejmomat-glos", CONSENT = 1;   // a new consent text needs a new number: everyone is asked again
  const EN = document.documentElement.lang === "en";
  const LANG = EN ? "en-US" : "pl-PL";
  const Recognition = /** @type {any} */ (window).SpeechRecognition || /** @type {any} */ (window).webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  const T = {
    title: gettext("Obsługa głosem"), agree: gettext("Zgadzam się, włącz mikrofon"), cancel: gettext("Anuluj"), privacy: gettext("Polityka prywatności"),
    when: gettext("Mikrofon działa tylko wtedy, gdy słychać sygnał i widać „Słucham”."),
    cloud: gettext("Mowę rozpoznaje Twoja przeglądarka. Nagranie głosu, a przy części głosów także czytany tekst, może trafić do jej dostawcy: Google, Apple albo Microsoftu. Sejmomat nagrania nie dostaje."),
    local: gettext("Mowę rozpoznaje Twoja przeglądarka na tym urządzeniu. Nagranie głosu go nie opuszcza, Sejmomat też go nie dostaje."),
    download: gettext("Przeglądarka pobierze model mowy, by rozpoznawać Cię na tym urządzeniu. Dopóki go nie ma, nagranie głosu, a przy części głosów także czytany tekst, może trafić do jej dostawcy: Google, Apple albo Microsoftu. Sejmomat nagrania nie dostaje."),
    kompas: gettext("W Kompasie mówisz na głos swoje odpowiedzi, a one mogą zdradzać poglądy polityczne. Zgoda obejmuje także to."),
    withdraw: gettext("Zgodę wycofasz w „Ustawieniach głosu” albo na stronie o prywatności."),
    opening: gettext("Włączam mikrofon…"), listening: gettext("Słucham"), speaking: gettext("Mówię"), thinking: gettext("Sprawdzam…"), off: gettext("Mikrofon wyłączony"),
    cut: gettext("Przerwij czytanie"), heard: gettext("Słyszę: „{text}”"),
    settings: gettext("Ustawienia głosu"), aloud: gettext("Czytaj na głos"), voice: gettext("Głos czytający"), rate: gettext("Tempo"), best: gettext("najlepszy dostępny"),
    online: gettext("przez internet"), rates: [[0.8, gettext("wolno")], [1, gettext("zwykłe")], [1.25, gettext("szybko")], [1.6, gettext("bardzo szybko")]],
    sample: gettext("Posłuchaj próbki"), sampleText: gettext("Dzień dobry, tu Sejmomat."), forget: gettext("Wycofaj zgodę na mikrofon"), forgotten: gettext("Zgoda wycofana. Mikrofon wyłączony."),
    noVoice: gettext("To urządzenie nie ma polskiego głosu, więc strona odpowiada tylko tekstem."),
    keys: gettext("Włączysz i wyłączysz głos także skrótem Ctrl+Shift+Enter."),
    stopped: gettext("Koniec. Mikrofon wyłączony."), quiet: gettext("Nic nie słychać, więc mikrofon jest już wyłączony. Włączysz go ponownie tym samym przyciskiem."),
    lost: gettext("Nie udaje się rozpoznać mowy, więc mikrofon jest już wyłączony. Odpowiadać możesz też klawiaturą albo dotykiem."),
    denied: gettext("Przeglądarka nie ma zgody na mikrofon. Zezwól na niego w ustawieniach tej strony i spróbuj ponownie."),
    service: gettext("Rozpoznawanie mowy jest wyłączone na tym urządzeniu. W Safari trzeba włączyć Siri albo dyktowanie w ustawieniach systemu."),
    noMic: gettext("Nie widać mikrofonu. Podłącz go i spróbuj ponownie."),
    network: gettext("Brak połączenia z usługą rozpoznawania mowy. Sprawdź internet i spróbuj ponownie."),
    language: gettext("Ta przeglądarka nie rozpoznaje mowy w tym języku."), failed: gettext("Rozpoznawanie mowy nie działa. Spróbuj ponownie."),
  };

  // ---- what is remembered ----
  /** @typedef {{ consent?: { v: number, at: number, search?: { cloud: boolean }, kompas?: { cloud: boolean } }, voice?: string, rate?: number, aloud?: boolean }} Kept */
  /** @type {Kept | null} */
  let memory = null;   // this visit's, where the browser keeps nothing
  /** @returns {Kept} */
  const kept = () => {
    if (memory) return memory;
    try { const k = JSON.parse(localStorage.getItem(KEY) || "{}"); return k && typeof k === "object" ? k : {}; } catch { return {}; }
  };
  /** @typedef {"kompas" | "search"} Scope */
  /** what was agreed to for this part of the site: `cloud` only where the text said the recording may leave the device.
   * The Kompas's consent says more than the search's, so it covers the search too, never the other way round.
   * @param {Scope} scope @returns {{ cloud: boolean } | null} */
  const granted = (scope) => {
    const c = kept().consent;
    if (!c || c.v !== CONSENT) return null;
    if (scope === "kompas") return c.kompas || null;
    return c.search || c.kompas ? { cloud: !!(c.search?.cloud || c.kompas?.cloud) } : null;
  };
  const keep = (/** @type {Kept} */ change) => {
    const next = { ...kept(), ...change };
    try { localStorage.setItem(KEY, JSON.stringify(next)); memory = null; } catch { memory = next; }
  };

  // ---- what this browser can do ----
  /** local: recognition on the device for this language; cloud: by the browser's maker
   * @typedef {{ local: "available" | "downloadable" | "no", cloud: boolean }} Ability */
  /** @returns {Promise<Ability>} */
  const ability = async () => {
    if (!Recognition) return { local: "no", cloud: false };
    if (typeof Recognition.available !== "function") return { local: "no", cloud: true };   // Safari, Chrome on Android
    const ask = async (/** @type {boolean} */ processLocally) => {
      try { return String(await Recognition.available({ langs: [LANG], processLocally })); } catch { return "error"; }
    };
    const here = await ask(true), any = await ask(false);
    return { local: here === "available" ? "available" : here === "downloadable" || here === "downloading" ? "downloadable" : "no",
      cloud: any !== "unavailable" };
  };
  const supported = ability().then((a) => a.local !== "no" || a.cloud);

  // ---- speaking ----
  const tagOf = (/** @type {SpeechSynthesisVoice} */ v) => v.lang.replace("_", "-").toLowerCase();
  /** @type {Promise<SpeechSynthesisVoice[]> | null} */
  let voiceList = null;
  /** the device's voices: some browsers give them only a moment later */
  const voices = () => (voiceList ??= new Promise((done) => {
    if (!synth) { done([]); return; }
    const now = synth.getVoices();
    if (now.length) { done(now); return; }
    const later = () => done(synth.getVoices());
    synth.addEventListener?.("voiceschanged", later, { once: true });
    setTimeout(later, 1500);
  }));
  /** how good a voice is likely to sound, from its name: the neural and downloaded ones first, the robotic last */
  const quality = (/** @type {SpeechSynthesisVoice} */ v) => {
    const n = `${v.name} ${v.voiceURI}`.toLowerCase();
    return (/natural|neural|wavenet/.test(n) ? 40 : 0) + (/premium/.test(n) ? 35 : 0) + (/enhanced|ulepszon|rozszerzon/.test(n) ? 30 : 0) + (/siri/.test(n) ? 25 : 0)
      + (/google/.test(n) ? 20 : 0) + (/online/.test(n) ? 5 : 0) - (/compact|espeak|eloquence/.test(n) ? 30 : 0) + (v.default ? 1 : 0);
  };
  /** the voices for a language, the best first; without consent to the browser's maker only those on the device */
  const voicesFor = async (/** @type {string} */ lang, /** @type {Scope} */ scope) => {
    const cloud = !!granted(scope)?.cloud, short = lang.slice(0, 2);
    return (await voices()).filter((v) => tagOf(v).startsWith(short) && (v.localService || cloud)).sort((a, b) => quality(b) - quality(a));
  };
  const pickVoice = async (/** @type {string} */ lang, /** @type {Scope} */ scope) => {
    const list = await voicesFor(lang, scope), mine = kept().voice;
    return list.find((v) => v.voiceURI === mine) || list[0] || null;
  };
  /** sentences, and long ones cut at commas or spaces: Chrome falls silent in the middle of a long text */
  const pieces = (/** @type {string} */ text) => (text.match(/[^.!?…]+[.!?…]*[”")]*\s*/g) || [text]).flatMap((s) => {
    const out = [];
    let rest = s.trim();
    while (rest.length > 180) {
      const cut = Math.max(rest.lastIndexOf(", ", 180) + 1, rest.lastIndexOf(" ", 180), 60);
      out.push(rest.slice(0, cut).trim());
      rest = rest.slice(cut).trim();
    }
    return rest ? [...out, rest] : out;
  });
  /** @typedef {string | { text: string, lang: string }} Line a text, in the page's language unless it says another */
  let speech = 0;
  /** @type {(() => void) | null} */
  let cutShort = null;
  const hush = () => { speech += 1; if (synth && (synth.speaking || synth.pending)) synth.cancel(); cutShort?.(); };
  /** says the lines aloud; resolves true when all was said, false when there is no voice for it or it was cut short
   * @param {Line[]} lines @param {Scope} scope @returns {Promise<boolean>} */
  const speak = async (lines, scope) => {
    hush();
    const mine = speech;
    if (!synth) return false;
    let said = false;
    for (const line of lines) {
      const { text, lang } = typeof line === "string" ? { text: line, lang: LANG } : line;
      const voice = await pickVoice(lang, scope);
      if (!voice) continue;
      for (const piece of pieces(text)) {
        if (mine !== speech) return false;
        await new Promise((/** @type {(v?: any) => void} */ done) => {
          const u = new SpeechSynthesisUtterance(piece);
          u.voice = voice; u.lang = voice.lang; u.rate = kept().rate || 1;
          // some browsers never say that they finished: go on after longer than it can take
          const timer = setTimeout(() => { if (mine === speech) synth.cancel(); end(); }, 4000 + piece.length * 160 / u.rate);
          const end = () => { clearTimeout(timer); cutShort = null; done(); };
          u.onend = end; u.onerror = end; cutShort = end;
          synth.speak(u);
        });
        said = true;
      }
    }
    return said && mine === speech;
  };

  // ---- the short sounds: rising, the microphone is on; falling, off ----
  /** @type {AudioContext | null} */
  let audio = null;
  const tone = async (/** @type {boolean} */ on) => {
    if (!audio || audio.state !== "running") return;
    const t = audio.currentTime;
    for (const [i, hz] of (on ? [520, 780] : [780, 520]).entries()) {
      const osc = audio.createOscillator(), gain = audio.createGain();
      osc.frequency.value = hz;
      gain.gain.setValueAtTime(0.0001, t + i * 0.09);
      gain.gain.exponentialRampToValueAtTime(0.12, t + i * 0.09 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.09 + 0.085);
      osc.connect(gain).connect(audio.destination);
      osc.start(t + i * 0.09); osc.stop(t + i * 0.09 + 0.09);
    }
    await new Promise((r) => setTimeout(r, 240));
  };
  /** in the reader's click or key press: browsers let a page make sound only from there on */
  const unlock = () => {
    try {
      audio ??= new AudioContext();
      if (audio.state !== "running") audio.resume().catch(() => {});
      if (synth && !synth.speaking) { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); }
    } catch { /* silent */ }
  };

  // ---- the consent ----
  const covers = (/** @type {Ability} */ a, /** @type {Scope} */ scope) => {
    const c = granted(scope);
    return !!c && (c.cloud || a.local === "available");
  };
  /** the box: short, the keyboard at its start; "agree" goes straight on to listening @returns {Promise<boolean>} */
  const askConsent = (/** @type {Ability} */ a, /** @type {Scope} */ scope) => new Promise((done) => {
    let agreed = false;
    const head = el("h2", { id: "vc-h", textContent: T.title, tabIndex: -1 });
    const go = el("button", { type: "button", className: "btn", textContent: T.agree });
    const no = el("button", { type: "button", className: "btn2", textContent: T.cancel });
    const box = el("dialog", { className: "vc-consent", "aria-labelledby": "vc-h", "aria-describedby": "vc-d" }, head,
      el("div", { id: "vc-d" }, el("p", {}, a.local === "available" ? T.local : a.local === "downloadable" ? T.download : T.cloud),
        scope === "kompas" ? el("p", {}, el("strong", {}, T.kompas)) : null, el("p", {}, `${T.when} ${T.withdraw}`)),
      el("div", { className: "vc-actions" }, go, no, el("a", { href: PRIVACY, target: "_blank", rel: "noopener", textContent: T.privacy })));
    go.addEventListener("click", () => {
      unlock();
      agreed = true;
      const old = kept().consent;
      // for this part only, and `cloud` exactly as the text shown here said
      keep({ consent: { ...(old?.v === CONSENT ? old : {}), v: CONSENT, at: Date.now(), [scope]: { cloud: a.local !== "available" } } });
      box.close();
    });
    no.addEventListener("click", () => box.close());
    box.addEventListener("close", () => { box.remove(); done(agreed); });
    // the palette and the Kompas answer to keys of their own: none while this is open
    box.addEventListener("keydown", (e) => e.stopPropagation());
    document.body.append(box);
    box.showModal();
    head.focus();
  });

  // ---- a panel: the button, what it does now, what was said, the settings ----
  /** @typedef {{ scope: Scope, label: string, begin: () => void, heard: (alts: { text: string, confidence: number }[]) => void,
   *   remind?: () => Line[], ended?: () => void }} PanelOptions
   *  begin: the reader started it (say something); heard: what recognition offers; remind: said again after a silence */
  /** @type {{ stop: (last?: string) => void } | null} */
  let current = null;
  const MIC = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3.5 3.5 0 0 0 3.5-3.5v-5a3.5 3.5 0 0 0-7 0v5A3.5 3.5 0 0 0 12 15zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';

  /** @param {PanelOptions} o */
  const panel = (o) => {
    const button = el("button", { type: "button", className: "vc-main", innerHTML: MIC, "aria-pressed": "false", "aria-keyshortcuts": "Control+Shift+Enter" }, el("span", {}, o.label));
    const state = el("span", { className: "vc-state" });
    const cut = el("button", { type: "button", className: "vc-cut", textContent: T.cut, hidden: true });
    const line = el("p", { className: "vc-line" });
    // read by a screen reader only when the page does not say it aloud, so that nothing is heard twice
    const live = el("p", { className: "visually-hidden", role: "status" });
    const set = el("details", { className: "vc-set" }, el("summary", {}, T.settings));
    const node = el("section", { className: "vc", "aria-label": T.title, hidden: true }, el("div", { className: "vc-row" }, button, state, cut, set), line, live);
    supported.then((yes) => { node.hidden = !yes; });

    let on = false, turn = 0, silences = 0, misses = 0, local = false;
    /** @type {any} */
    let rec = null;
    const show = (/** @type {string} */ mode, /** @type {string} */ text) => { node.dataset.state = mode; state.textContent = text; cut.hidden = mode !== "speaking"; };
    const drop = () => { const r = rec; rec = null; if (r) { try { r.abort(); } catch { /* already over */ } } };

    /** says it (aloud, or to the screen reader), then listens again @param {Line[]} lines @param {{ listen?: boolean }} [how] */
    const say = async (lines, { listen = true } = {}) => {
      const mine = ++turn;
      drop();
      const text = lines.map((l) => (typeof l === "string" ? l : l.text)).join(" ");
      line.textContent = text;
      live.textContent = "";
      const aloud = kept().aloud !== false && (await Promise.all(lines.map((l) => pickVoice(typeof l === "string" ? LANG : l.lang, o.scope)))).some(Boolean);
      if (mine !== turn) return;
      if (aloud) { show("speaking", T.speaking); await speak(lines, o.scope); } else { hush(); live.textContent = text; }
      if (mine !== turn) return;
      if (listen && on) hear(mine); else show("off", "");
    };
    const stop = (/** @type {string} */ last = "") => {
      const was = on;
      on = false; turn += 1;
      const heard = !!rec;
      drop(); hush();
      if (current === self) current = null;
      button.setAttribute("aria-pressed", "false");
      show("off", was ? T.off : "");
      if (was && heard) tone(false);
      if (last) say([last], { listen: false }); else if (was) line.textContent = "";
      if (was) o.ended?.();
    };
    const fail = (/** @type {string} */ error) => stop({ "not-allowed": T.denied, "service-not-allowed": T.service, "audio-capture": T.noMic, network: T.network, "language-not-supported": T.language }[error] || T.failed);

    const hear = (/** @type {number} */ mine) => {
      show("opening", T.opening);
      if (mine !== turn || !on) return;
      const r = new Recognition();
      rec = r;
      r.lang = LANG; r.continuous = false; r.interimResults = false; r.maxAlternatives = 5;
      if (local) r.processLocally = true;
      /** @type {{ text: string, confidence: number }[] | null} */
      let got = null;
      /** @type {string | null} */
      let error = null;
      let over = false;
      const giveUp = () => { try { r.abort(); } catch { /* already over */ } setTimeout(end, 800); };
      let guard = setTimeout(giveUp, 120000);   // the browser may be asking for the microphone: time to answer it
      const end = () => {
        if (over) return;
        over = true;
        clearTimeout(guard);
        if (rec !== r) return;   // stopped, or the page has begun to say something else
        rec = null;
        show("thinking", T.thinking);
        tone(false);
        if (got) {
          silences = 0;
          line.textContent = SM.fill(T.heard, { text: got[0].text.trim() });
          o.heard(got);
        } else if (error === "language-not-supported" && local && granted(o.scope)?.cloud) {
          local = false;   // the device's model is missing after all: the browser's own service, which the reader agreed to
          hear(mine);
        } else if (error && error !== "no-speech" && error !== "aborted") fail(error);
        else if (++silences >= 3) stop(T.quiet);
        else if (silences === 1 && o.remind) say(o.remind());
        else hear(mine);
      };
      r.onstart = () => {
        clearTimeout(guard);
        guard = setTimeout(giveUp, 25000);
        if (rec === r) { show("listening", T.listening); tone(true); }
      };
      r.onresult = (/** @type {any} */ e) => {
        const res = e.results[e.results.length - 1];
        if (res && res.isFinal !== false && res.length) got = Array.from(res, (/** @type {any} */ x) => ({ text: String(x.transcript), confidence: Number(x.confidence) || 0 }));
      };
      r.onerror = (/** @type {any} */ e) => { error = e.error || "unknown"; };
      r.onend = end;
      try { r.start(); } catch { error = "unknown"; end(); }
    };

    const start = async () => {
      if (on) return;
      unlock();
      current?.stop();
      const a = await ability();
      if (!covers(a, o.scope)) {
        const agreed = await askConsent(a, o.scope);
        if (!agreed) { line.textContent = ""; button.focus({ preventScroll: true }); return; }
        button.focus({ preventScroll: true });
      }
      else button.focus({ preventScroll: true });   // Safari does not focus a clicked button
      on = true; silences = 0; misses = 0; current = self;
      local = a.local === "available";
      button.setAttribute("aria-pressed", "true");
      // the model for the device downloads once, in the background; until it is there the browser's own service listens
      if (a.local === "downloadable") {
        try { Promise.resolve(Recognition.install({ langs: [LANG], processLocally: true })).then((ok) => { if (ok) ability().then((b) => { local = b.local === "available"; }); }).catch(() => {}); } catch { /* not this time */ }
      }
      drawSettings();
      o.begin();
    };
    const toggle = () => (on ? stop(T.stopped) : start());
    button.addEventListener("click", toggle);
    cut.addEventListener("click", () => { if (!on) { hush(); return; } hush(); button.focus({ preventScroll: true }); });

    // ---- the settings
    const drawSettings = async () => {
      const list = await voicesFor(LANG, o.scope), k = kept();
      const aloud = el("input", { type: "checkbox", checked: k.aloud !== false && list.length > 0, disabled: !list.length });
      aloud.addEventListener("change", () => { keep({ aloud: aloud.checked }); if (!aloud.checked) hush(); });
      const which = el("select", {}, el("option", { value: "", textContent: T.best }), list.map((v) => el("option", { value: v.voiceURI, textContent: `${v.name}${v.localService ? "" : ` (${T.online})`}` })));
      which.value = list.some((v) => v.voiceURI === k.voice) ? k.voice || "" : "";
      which.addEventListener("change", () => keep({ voice: which.value || undefined }));
      const rate = el("select", {}, T.rates.map(([n, t]) => el("option", { value: String(n), textContent: String(t) })));
      rate.value = String(k.rate || 1);
      rate.addEventListener("change", () => keep({ rate: Number(rate.value) }));
      const sample = el("button", { type: "button", className: "btn2", textContent: T.sample });
      sample.addEventListener("click", () => { unlock(); if (on) stop(); speak([T.sampleText], o.scope); });
      const forget = el("button", { type: "button", className: "btn2", textContent: T.forget });
      forget.addEventListener("click", () => { withdraw(); button.focus(); drawSettings(); line.textContent = live.textContent = T.forgotten; });
      set.replaceChildren(set.firstChild || "", el("div", { className: "vc-opts" },
        el("label", { className: "vc-check" }, aloud, T.aloud),
        list.length ? [el("label", {}, T.voice, which), el("label", {}, T.rate, rate), sample] : el("p", {}, T.noVoice),
        k.consent ? forget : null, el("p", { className: "muted small" }, T.keys)));
    };
    set.addEventListener("toggle", () => { if (set.open) drawSettings(); });

    const self = {
      node, button, say, stop, toggle, start,
      /** the last words, then off; false when the reader stopped it meanwhile @param {Line[]} lines */
      finish: async (lines) => {
        const mine = turn + 1;
        await say(lines, { listen: false });
        const whole = on && mine === turn;
        if (whole) stop();
        return whole;
      },
      get on() { return on; },
      /** not understood: counted, and after five in a row the microphone goes off @param {Line[]} lines */
      again: (lines) => { misses += 1; if (misses >= 5) stop(T.lost); else say(lines); },
      understood: () => { misses = 0; },
      holdsFocus: () => node.contains(document.activeElement),
    };
    return self;
  };

  const withdraw = () => { keep({ consent: undefined }); current?.stop(); };
  // the microphone never stays on in a tab out of sight
  document.addEventListener("visibilitychange", () => { if (document.hidden) current?.stop(); });
  addEventListener("pagehide", () => current?.stop());

  // ---- starting it without aiming at a button ----
  // the first of these that applies now: the Kompas on its page, else the search
  /** @type {{ when: () => boolean, toggle: () => void }[]} */
  const entries = [];
  const run = () => { if (current) { current.stop(T.stopped); return; } entries.find((e) => e.when())?.toggle(); };
  supported.then((yes) => {
    if (!yes) return;
    // Ctrl+Shift+Enter: with modifiers (WCAG 2.1.4), no letter, so any keyboard layout; not VoiceOver's (Ctrl+Option),
    // NVDA's or JAWS's (Insert, CapsLock) and not a browser's outside its address bar
    addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || !e.shiftKey || e.altKey || !(e.ctrlKey || e.metaKey) || e.repeat) return;
      if (document.querySelector(".vc-consent[open]")) return;
      e.preventDefault(); e.stopPropagation();
      run();
    }, true);
    const place = () => {
      const b = el("button", { type: "button", className: "skip-link vc-skip", textContent: T.title, "aria-keyshortcuts": "Control+Shift+Enter" });
      b.addEventListener("click", run);
      const skip = document.querySelector("a.skip-link");
      if (skip) skip.after(b); else document.body.prepend(b);
    };
    if (document.readyState === "complete") place(); else addEventListener("load", place, { once: true });
    // the privacy page: withdrawing without opening a panel
    for (const b of /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll("[data-voice-withdraw]"))) {
      b.hidden = !kept().consent;
      b.addEventListener("click", () => { withdraw(); b.replaceWith(el("strong", { role: "status", textContent: T.forgotten })); });
    }
  });

  window.SM_VOICE = { supported, panel, entry: (/** @type {{ when: () => boolean, toggle: () => void }} */ e, first = false) => { if (first) entries.unshift(e); else entries.push(e); }, lang: EN ? "en" : "pl", tag: LANG };
})();
