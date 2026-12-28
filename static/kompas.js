// Kompas sejmowy (kompas.html): real votes of the term as questions about the law ("Tak" = for it), the
// reader's answers matched with the sitting clubs and MPs, and a map on two axes (coalition–opposition from
// the data, progressive–conservative from editorial labels). Data: dane/kompas.json (sejmomat/kompas.py).
// Three nested lengths: tier 1 = the first 30 questions, 2 = 60, 3 = 100; 9 = the 2027 budget amendments;
// 8 = "dla bezrobotnych", every substantive vote (dane/kompas-bezrobotni.json, loaded when picked). Answers are kept in this
// browser (localStorage "sejmomat-kompas") and can be shared as a link (#k=<length><one letter a question>);
// nothing is sent to the server unless the reader asks to keep them on their account (Google sign-in, the
// Sejmowa liga's account: server/fantasy.php ?a=kompas); from then on each change is saved there too and the
// newer copy (state.t, ms of the last change) wins when the page opens.
// By voice ("Odpowiadaj głosem", static/voice.js): the page reads the question and takes the answer; see `talk`.
(() => {
  const root = document.getElementById("kompas");
  if (!root) return;
  const L = JSON.parse(root.dataset.labels);
  const body = root.querySelector(".kp-body");
  const status = root.querySelector(".kp-status");
  const KEY = "sejmomat-kompas";
  // "Moja antyteza" in place of "Arcywróg" / "Arcywrogini", the reader's choice at the end of the result, kept in
  // this browser. The labels come from the page (compass.html); the Polish ones stand in until it is rebuilt.
  const ANTI_KEY = "sejmomat-kompas-antyteza";
  let anti = false;
  try { anti = localStorage.getItem(ANTI_KEY) === "1"; } catch { /* the default */ }
  const A = {
    word: L.antiWord, line: L.antiLine, lineLink: L.antiLineLink, img: L.antiImg, share: L.shareTextAnti,
    hall: L.hallNoteAnti, note: L.foeNote, toAnti: L.toAnti, toFoe: L.toFoe,
  };
  const SITE = root.dataset.root || "";
  const h = SM.el;   // static/sm.js
  const svg = (tag, attrs = {}, children = []) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...[].concat(children).filter(Boolean));
    return node;
  };
  // Polish plural: 2-4 (not 12-14) "pytania", else "pytań" (questions are never 1)
  const few = (n) => n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14);
  const fmt = SM.fill;
  const fold = SM.fold;
  const clubVar = SM_CLUBS.colourVar;   // a club's colour (static/clubs.js), "other" for independents
  // a club's page; null while a cached clubs.js from before SM_CLUBS.slug is still in use (its name then shown unlinked)
  const clubPage = (club) => (SM_CLUBS.slug ? `${SITE}klub/${SM_CLUBS.slug(club)}.html` : null);
  const LETTER = { Y: L.yes, N: L.no, A: L.abstain, S: L.skip };
  const LEN_NAMES = { 1: L.len1, 2: L.len2, 3: L.len3, 8: L.len8, 9: L.len9 };
  // a sitting's own set (tools/kompas_sitting.py): its length number is the sitting's, 10 and above
  const SITTING = (len) => len >= 10;
  const lenName = (len) => LEN_NAMES[len] || fmt(L.sittingName, { n: len });

  let data, state, fromLink = false;
  const blank = () => ({ len: null, answers: {}, imp: {}, i: 0, done: false });
  // a reload on a question returns to it: `asking` is set while the questions are on screen and cleared on the start screen
  const remember = () => { if (fromLink) return; try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* storage unavailable */ } };
  const save = () => {
    if (fromLink) return;
    state.t = Date.now();
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* storage unavailable: answers last for this visit */ }
    account.changed();
  };
  // a length's questions: the nested versions (1-3) take every tier up to theirs; the budget set (BUDGET) is its own list
  const BUDGET = 9;
  // "dla bezrobotnych" (LONG): every substantive vote of the term, from its own, larger file (data-src-long),
  // a superset of the main one, loaded only when that set is picked, resumed or opened from a link
  const LONG = 8;
  const questionsFor = (len) => (len === BUDGET ? data.budget.map((id) => data.questions[idx.get(id)])
    : len === LONG ? data.long.filter(Boolean).map((id) => data.questions[idx.get(id)])
    : SITTING(len) ? ((data.sittings || []).find((d) => d.sitting === len)?.ids || []).map((id) => data.questions[idx.get(id)])
    : data.questions.filter((q) => q.tier <= len));
  const set = () => questionsFor(state.len);
  // the ids of a length's questions (the long set's from the main file's list, so it needs no second file), and how many of them
  // the reader has already answered or skipped: answers are kept by question, so a bigger set starts with what a smaller one holds
  const idsOf = (len) => (len === BUDGET ? data.budget : len === LONG ? (data.long || []).filter(Boolean)
    : SITTING(len) ? ((data.sittings || []).find((d) => d.sitting === len)?.ids || []) : data.questions.filter((q) => q.tier <= len).map((q) => q.id));
  const haveOf = (len) => (fromLink ? 0 : idsOf(len).filter((id) => "YNAS".includes(state.answers[id] || "-")).length);
  // a link's places: the questions in order, and in the long set also its empty places (null: a question no longer
  // asked keeps its letter, so the ones after it keep theirs; sejmomat/kompas.py ordered)
  const places = (len) => (len === LONG ? data.long : questionsFor(len).map((q) => q.id));
  // answers needed for a result: 5, or every question of a smaller set (a sitting's)
  const least = (qs) => Math.min(5, qs.length);
  const answered = (qs) => qs.filter((q) => "YNA".includes(state.answers[q.id] || "-"));

  // Milestones survive a reload, while the actual choices stay out of analytics.
  const variant = (len) => SITTING(len) ? "sitting" : ({1:"short", 2:"medium", 3:"long", 8:"full", 9:"budget"})[len] || "other";
  const measure = (event, fields = {}) => window.smTrack?.(event, { quiz_variant: variant(state.len), ...fields });
  const counts = (qs) => ({ answered_count: answered(qs).length, total_count: qs.length });
  const shareResult = (method, status) => measure("share_result", { feature: "kompas", method, status });
  const intent = (method) => measure("share_intent", { feature: "kompas", method });
  // ---- share links: #k=<len><letter per question of that length>, lower case = important ----
  // (static/links.js, checked by tests/links.test.js)
  const encode = () => SM_LINKS.kompas.encode(state.len, places(state.len), state.answers, state.imp);
  const decode = (s) => {
    const got = SM_LINKS.kompas.decode(s, (len) => (data.tiers[len] ? places(len) : null));
    return got && { ...blank(), ...got, done: true };
  };

  // ---- scoring ----
  const agree = (u, p) => (!"YNA".includes(p) ? null : u === p ? 1 : u === "A" || p === "A" ? 0.5 : 0);
  const idx = new Map();
  // share of agreement with a position string (one letter per question of the whole list)
  const match = (pos, qs) => {
    let got = 0, of = 0, cnt = 0;
    for (const q of qs) {
      const u = state.answers[q.id];
      if (!"YNA".includes(u || "-")) continue;
      const a = agree(u, pos[idx.get(q.id)]);
      if (a === null) continue;
      const w = state.imp[q.id] ? 2 : 1;
      got += a * w; of += w; cnt += 1;
    }
    return { pct: of ? got / of : null, cnt };
  };

  // ---- towns (as on the MP list: static/app.js placeIndex) ----
  // the town named exactly first, then those whose name begins with it (Biała Podlaska before
  // Bielsko-Biała), then the bigger towns ("Opol": Opole before Opole Lubelskie)
  const placeIndex = (places, population) => {
    const entries = Object.entries(places || {}).flatMap(([num, names]) => names.map((name) => ({ num: Number(num), name, words: fold(name).split(/[\s-]+/), full: fold(name) })));
    const people = (e) => (population || {})[e.name] || 0;
    return (q) => {
      q = fold(q.trim());
      if (q.length < 4) return [];
      const whole = entries.filter((e) => e.full === q || e.words.includes(q));
      const hits = whole.length ? whole : entries.filter((e) => e.full.startsWith(q) || e.words.some((w) => w.startsWith(q)));
      return hits.sort((a, b) => (a.full !== q) - (b.full !== q) || !a.full.startsWith(q) - !b.full.startsWith(q) ||
        people(b) - people(a) || a.name.localeCompare(b.name, "pl"));
    };
  };

  // ---- the account: answers kept on the Sejmowa liga's account (Google sign-in), only once the reader asks ----
  // Answers can reveal political views (GDPR art. 9), so saving needs explicit consent: a ticked box in the bar,
  // sent with the saves (the server will not start keeping answers without it, and records its version and date).
  // A consent given before signing in waits in sessionStorage for the return from Google.
  const CONSENT = "kompas-1", CONSENT_KEY = "sejmomat-kompas-zgoda";
  const account = (() => {
    const API = root.dataset.account;
    let consent = false;    // given on this page (or just before signing in)
    const bar = h("div", { className: "kp-account" });
    bar.hidden = true;
    root.insertBefore(bar, body);
    let me = null;          // ?a=kompas: {configured, user, saved}
    let on = false;         // saving to the account (the account holds a copy, or the reader just asked)
    let timer = null, busy = false, again = false;
    const outcome = (ui_action, status) => window.smTrack?.("kompas_account_result", { ui_action, status });
    const call = async (method, payload, keepalive = false) => {
      const r = await fetch(`${API}?a=kompas`, method === "GET" ? { credentials: "same-origin" } : {
        method: "POST", credentials: "same-origin", keepalive, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      }).catch((e) => {
        if (method === "POST") outcome(payload.state ? "save" : "remove", "error");
        throw e;
      });
      if (method === "POST") outcome(payload.state ? "save" : "remove", r.ok ? "success" : "error");
      const json = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(json.error || L.accountFail);
      return json;
    };
    const push = async () => {
      clearTimeout(timer); timer = null;
      if (!on || fromLink) return;
      if (busy) { again = true; return; }
      busy = true;
      try { await call("POST", { state, consent: consent ? CONSENT : undefined }); me.saved = { state: { ...state }, t: state.t }; draw(); }
      catch { status.textContent = L.accountFail; }
      busy = false;
      if (again) { again = false; push(); }
    };
    // the consent box: what is kept, where, that it can show political views, how to withdraw; nothing goes out unticked
    const askConsent = (signIn) => {
      bar.replaceChildren();
      const tick = h("input", { type: "checkbox" });
      const go = h("button", { type: "button", className: "btn", textContent: signIn ? L.consentGoSignIn : L.consentGo, disabled: true });
      tick.onchange = () => { go.disabled = !tick.checked; };
      go.onclick = () => {
        if (!tick.checked) return;
        consent = true;
        window.smTrack?.("kompas_account", { ui_action: signIn ? "sign_in" : "save" });
        if (signIn) {
          save();
          try { sessionStorage.setItem(CONSENT_KEY, CONSENT); } catch { /* without it the reader confirms again after signing in */ }
          location.href = `${API}?a=login&back=kompas`;
        } else { on = true; push(); }
      };
      const no = h("button", { type: "button", className: "btn2", textContent: L.consentCancel });
      no.onclick = draw;
      bar.append(h("div", { className: "kp-consent" }, [
        h("p", {}, [L.consentText, " ", h("a", { href: root.dataset.privacy, target: "_blank", rel: "noopener", textContent: L.consentPrivacy })]),
        h("label", { className: "kp-imp" }, [tick, L.consentBox]),
        h("div", { className: "kp-actions" }, [go, no]),
      ]));
      tick.focus();
    };
    const draw = () => {
      bar.replaceChildren();
      bar.hidden = !API || !me || !me.configured || fromLink;
      // the page's sentence about the account, only where the account answers (static copies without the
      // hosting's PHP: neither the sentence nor the button)
      const note = document.querySelector("[data-kp-account-note]");
      if (note) note.hidden = !API || !me || !me.configured;
      if (bar.hidden) return;
      if (!me.user) {
        const go = h("button", { type: "button", className: "btn2", textContent: L.accountSignIn });
        go.onclick = () => askConsent(true);
        bar.append(h("span", { textContent: L.accountPitch }), go);
      } else if (!on) {
        const keep = h("button", { type: "button", className: "btn2", textContent: L.accountSave });
        keep.onclick = () => askConsent(false);
        bar.append(h("span", { textContent: me.user.nick ? fmt(L.accountSignedNick, { nick: me.user.nick }) : L.accountSigned }), keep);
      } else {
        const off = h("button", { type: "button", className: "btn2", textContent: L.accountRemove });
        off.onclick = async () => {
          if (!confirm(L.accountRemoveConfirm)) return;
          try { await call("POST", { state: null }); on = false; me.saved = null; draw(); status.textContent = L.accountRemoved; }
          catch { status.textContent = L.accountFail; }
        };
        bar.append(h("span", { textContent: me.user.nick ? fmt(L.accountOnNick, { nick: me.user.nick }) : L.accountOn }), off);
      }
    };
    return {
      // asked once as the page opens; resolves with the account's copy when it is newer than this browser's
      load: async () => {
        if (!API) return null;
        const q = new URLSearchParams(location.search), ask = q.get("konto");
        if (ask) { q.delete("konto"); history.replaceState(null, "", location.pathname + (q.toString() ? `?${q}` : "") + location.hash); }
        if (ask === "failed") {
          status.textContent = L.accountLoginFailed;
          outcome("sign_in", "error");
          window.smTrack?.("login_error", { entry_point: "kompas", method: "google", error_type: "provider" });
        }
        let given = null;
        try { given = sessionStorage.getItem(CONSENT_KEY); sessionStorage.removeItem(CONSENT_KEY); } catch { /* none */ }
        consent = ask === "zapisz" && given === CONSENT;
        try { me = await call("GET"); } catch { return null; }
        if (ask === "zapisz") {
          outcome("sign_in", me.user ? "success" : "error");
          window.smTrack?.(me.user ? "login" : "login_error", { entry_point: "kompas", method: "google" });
        }
        on = !!(me.user && (me.saved || consent));
        return { newer: me.saved?.state, ask: me.user ? ask : null };
      },
      sync: () => { if (on && (!me.saved || me.saved.t !== state.t)) push(); },
      draw,
      changed: () => { if (on) { clearTimeout(timer); timer = setTimeout(push, 1500); } },
      flush: () => { if (timer && on && !fromLink) { clearTimeout(timer); timer = null; call("POST", { state, consent: consent ? CONSENT : undefined }, true).catch(() => {}); } },
    };
  })();
  addEventListener("pagehide", () => account.flush());

  // ---- views ----
  // ---- the start screen (series ux/wybory/sejmomat-kompas-ux.json: tabs for the groups of sets, the saved answers on top) ----
  let tabSel = null;
  const groupOf = (len) => (SITTING(len) ? "sittings" : len === BUDGET ? "budget" : len === LONG ? "long" : "quick");
  const attr = (node, attrs) => { for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v); return node; };
  const resume = () => ready(state.len).then(() => {
    if (state.done) return results("saved");
    measure("kompas_resume", counts(set()));
    ask();
  });
  const resumeBar = () => {
    const info = state.done ? fmt(L.resumeDone, { name: lenName(state.len) })
      : fmt(L.resumeInfo, { name: lenName(state.len), got: haveOf(state.len), n: data.tiers[state.len] });
    const go = h("button", { type: "button", className: "btn", textContent: state.done ? L.finish : L.resumeGo });
    go.onclick = resume;
    const fresh = h("button", { type: "button", className: "btn2", textContent: L.restart });
    fresh.onclick = () => {
      if (!confirm(L.restartConfirm)) return;
      state = blank(); save(); history.replaceState(null, "", location.pathname); status.textContent = ""; start();
    };
    return h("div", { className: "kp-resumebar" }, [h("div", {}, [h("b", { textContent: L.resumeTitle }), h("span", { className: "muted", textContent: info })]), go, fresh]);
  };
  // a length picked keeps the answers already given (by question, so a longer set starts with what a shorter one holds),
  // and opens at the first question still open; only "Zacznij od nowa" clears them. A shared link's answers are never carried over.
  const pickSet = (len) => ready(len).then(() => {
    const own = fromLink ? blank() : state;
    adopt();
    state = { ...blank(), len, answers: { ...own.answers }, imp: { ...own.imp } };
    state.i = firstOpen();
    save();
    measure("kompas_start", { total_count: set().length });
    if (answered(set()).length === set().length) { state.done = true; save(); results("new"); } else ask();
  });
  const start = () => {
    leaveFocus();
    if (state.asking) { state.asking = false; remember(); }
    body.replaceChildren();
    const any = Object.keys(state.answers).length;
    if (any && state.len && data.tiers[state.len]) body.append(resumeBar());
    body.append(h("h2", { textContent: L.pick }));
    const card = (t, n, note) => {
      const m = Math.max(2, Math.round(n * 0.4));
      const b = h("button", { type: "button", className: "kp-length" }, [
        h("b", { textContent: lenName(Number(t)) }),
        h("span", { textContent: `${fmt(few(n) ? L.lenN2 : L.lenN, { n })} · ${m >= 120 ? fmt(L.lenHours, { h: Math.round(m / 60) }) : fmt(L.lenTime, { m })}` }),
      ]);
      b.onclick = () => pickSet(Number(t));
      if (note) b.append(h("span", { textContent: note }));
      const have = haveOf(Number(t));
      if (have) b.append(h("span", { className: "kp-have", textContent: fmt(L.haveSome, { k: have, n }) }));
      return b;
    };
    const sets = data.sittings || [];
    const groups = [{ id: "quick", label: L.tabQuick, intro: null,
      cards: () => Object.entries(data.tiers).filter(([t]) => Number(t) <= 3).map(([t, n]) => card(t, n)) }];
    if (sets.length) groups.push({ id: "sittings", label: L.tabSittings, intro: L.sittingsIntro,
      cards: () => sets.map((d) => card(d.sitting, d.ids.length, d.dates.length ? d.dates.map((x) => x.slice(8, 10) + "." + x.slice(5, 7)).join(", ") + "." + d.dates[0].slice(0, 4) : null)) });
    if (data.tiers[BUDGET]) groups.push({ id: "budget", label: L.tabBudget, intro: L.budgetIntro, cards: () => [card(BUDGET, data.tiers[BUDGET])] });
    if (data.tiers[LONG] && root.dataset.srcLong) groups.push({ id: "long", label: L.tabLong, intro: fmt(L.longIntro, { n: data.tiers[LONG] }), cards: () => [card(LONG, data.tiers[LONG])] });
    // the tab of the set in progress first, so "resume" and its set are side by side
    const want = any && state.len ? groupOf(state.len) : tabSel;
    tabSel = groups.some((g) => g.id === want) ? want : "quick";
    const tabs = attr(h("div", { className: "kp-tabs" }), { role: "tablist" });
    const panel = attr(h("div", { className: "kp-tabpanel" }), { role: "tabpanel" });
    const show = (id) => {
      tabSel = id;
      for (const b of tabs.children) {
        const on = b.dataset.id === id;
        b.setAttribute("aria-selected", String(on));
        b.tabIndex = on ? 0 : -1;
        b.classList.toggle("on", on);
      }
      const g = groups.find((x) => x.id === id);
      panel.replaceChildren(...(g.intro ? [h("p", { className: "muted", textContent: g.intro })] : []), h("div", { className: "kp-lengths" }, g.cards()));
    };
    for (const g of groups) {
      const b = attr(h("button", { type: "button", className: "kp-tab", textContent: g.label }), { role: "tab" });
      b.dataset.id = g.id;
      b.onclick = () => show(g.id);
      b.onkeydown = (e) => {
        const k = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (!k) return;
        e.preventDefault();
        const next = tabs.children[(groups.findIndex((x) => x.id === tabSel) + k + groups.length) % groups.length];
        next.click(); next.focus();
      };
      tabs.append(b);
    }
    if (groups.length > 1) body.append(tabs);
    body.append(panel);
    show(tabSel);
    talk.at({ kind: "start" });
  };
  const firstOpen = () => {
    const qs = set();
    const k = qs.findIndex((q) => !state.answers[q.id]);
    return k < 0 ? qs.length - 1 : k;
  };

  // what AI wrote carries a visible mark beside its heading, folded or not (series ux/wybory/sejmomat-narzedzia-ux.json,
  // step "objasnienie": the AI mark); the note inside says more
  const aiMark = () => h("span", { className: "ai-mark", textContent: L.aiMark || L.aiExplainBadge });

  // each club group folded too: only "clubs: their line" shows until opened (the page's CSS styles .kp-why-g; the
  // summary's look is set here so the change needs no rebuild)
  const stanceGroups = (q) => q.stances.map((g) => h("details", { className: "kp-why-g" }, [
    h("summary", { style: "cursor:pointer;color:var(--text);font-weight:400;margin:6px 0" }, [h("b", { textContent: g.who }), `: ${g.pos}`]),
    h("ul", {}, g.why.map((t) => h("li", { textContent: t }))),
  ]));
  const stancesBox = (q, cls) => h("details", { className: cls }, [
    h("summary", {}, [L.whyTitle, aiMark()]),
    ...stanceGroups(q), h("p", { className: "muted", textContent: L.whyNote }),
  ]);
  // ---- the questions: one full-screen view, the question in the middle, answers at the bottom, the explanation and
  // (once the reader has answered) how the clubs voted in a sidebar; keys answer (series ux/wybory/sejmomat-kompas-ux.json) ----
  const GLYPH = { Y: "✓", N: "✗", A: "~" };
  let focusOn = false, helpOpen = false, sheetOpen = false, cur = null;
  const FINE = !!window.matchMedia?.("(hover: hover) and (pointer: fine)").matches;
  const KEYS = { t: "Y", 1: "Y", n: "N", 2: "N", w: "A", 3: "A", p: "S", 4: "S" };
  const onKey = (e) => {
    if (!cur || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    if (talk.on() && e.key === "Escape") { e.preventDefault(); talk.stop(); return; }   // the voice first, then the questions
    if (t?.closest?.(".vc")) return;   // the voice panel's own buttons
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    const press = (fn) => { e.preventDefault(); fn(); };
    if (key === "Escape") return press(() => (helpOpen ? cur.help(false) : sheetOpen ? cur.sheet(false) : cur.exit()));
    if (key === "?") return press(() => cur.help(!helpOpen));
    if (helpOpen) return;
    if (KEYS[key]) return press(() => cur.answer(KEYS[key]));
    if ((key === "Enter" || key === "ArrowRight") && cur.revealed) {
      if (t && t.tagName === "BUTTON" && key === "Enter") return;   // a focused button answers to Enter itself
      return press(cur.forward);
    }
    if (key === "ArrowLeft" || key === "Backspace") return press(cur.back);
    if (key === "i") return press(cur.important);
  };
  const enterFocus = () => {
    if (focusOn) return;
    focusOn = true;
    root.classList.add("kp-focus");
    document.documentElement.classList.add("kp-lock");
    document.addEventListener("keydown", onKey);
  };
  const leaveFocus = () => {
    if (!focusOn) return;
    focusOn = false; helpOpen = false; sheetOpen = false; cur = null;
    root.classList.remove("kp-focus", "kp-sheet-open");
    document.documentElement.classList.remove("kp-lock");
    document.removeEventListener("keydown", onKey);
  };
  // the clubs' votes on a question as groups of chips; the group that matches the reader's answer is marked
  const clubGroups = (q, mine) => {
    const k = idx.get(q.id);
    const box = h("div", { className: "kp-groups" });
    for (const a of ["Y", "N", "A"]) {
      const cs = data.clubs.filter((c) => c.pos[k] === a);
      if (!cs.length) continue;
      box.append(h("div", { className: `kp-grp ${a}${a === mine ? " me" : ""}` }, [
        h("b", { className: "kp-grp-t", textContent: `${GLYPH[a]} ${LETTER[a]}${a === mine ? ` · ${L.sameAsYou}` : ""}` }),
        h("span", { className: "kp-chips" }, cs.map((c) => h("span", { className: "kp-chip" }, [h("i", { className: "kp-dot", style: `--club:${clubVar(c.id)}` }), c.name]))),
      ]));
    }
    return box;
  };

  // ---- by voice: the page reads the question, listens, says back what it saved ----
  // One start is enough for the whole Kompas: the set, the questions, "dalej", the result. Nothing is saved from a
  // doubtful reading (static/voice-words.js kompasStep), and the clubs' votes are said only after the answer.
  // The view tells `talk` where it is (`at`), whether the reader got there by voice, a key or a tap.
  const S = {
    label: gettext("Odpowiadaj głosem"),
    setsResume: gettext("Masz zapisane odpowiedzi: {info}. Powiedz „wróć”, by do nich wrócić, albo wybierz długość: krótki, średni albo pełny."),
    sets: gettext("Wybierz długość. Krótki: {a}, średni: {b}, pełny: {c}."), number: gettext("Pytanie {i} z {n}."),
    how: gettext("Powiedz: tak, nie, wstrzymuję się albo pomiń."), saved: gettext("Zapisane: {a}."), next: gettext("Powiedz „dalej”."), nextLast: gettext("To było ostatnie pytanie. Powiedz „dalej”, by usłyszeć wynik."),
    more: gettext("Możesz też powiedzieć „kluby” albo „zmień”."), have: gettext("Masz tu odpowiedź: {a}. Powiedz „dalej” albo „zmień”."),
    stays: gettext("Zostaje: {a}."), change: gettext("Masz zapisane: {a}. Zmienić na: {b}? Powiedz „zmień” albo „zostaw”."), renew: gettext("Podaj nową odpowiedź."),
    unsure: gettext("Nie mam pewności, co słyszę, więc nic nie zapisuję."), unknown: gettext("Nie rozumiem."), first: gettext("Tu nie ma jeszcze odpowiedzi."),
    later: gettext("Głosy klubów usłyszysz po swojej odpowiedzi."), wait: gettext("Na wynik jest za wcześnie: odpowiedz na co najmniej {n} pytań."),
    explain: gettext("Wyjaśnienie napisane przez AI."), noExplain: gettext("To pytanie nie ma wyjaśnienia."), starOn: gettext("Oznaczone jako ważne."), starOff: gettext("Już nie jest oznaczone jako ważne."),
    help: gettext("Możesz powiedzieć: tak, nie, wstrzymuję się, pomiń, dalej, wstecz, powtórz, wyjaśnij, kluby, wynik albo stop."), start: gettext("To pierwsze pytanie."),
    amendYes: gettext("„Tak” to głos za poprawką."), pickSet: gettext("Powiedz: krótki, średni albo pełny."), end: gettext("Koniec. Odpowiedzi zostają w tej przeglądarce."),
  };
  const talk = (() => {
    const lang = SM_VOICE.lang;
    let view = null, mode = "open", pending = null, driving = false, told = false, lastQ = null, lastMine = null;
    // the questions and what AI wrote are in Polish on both versions of the site
    const pl = (text) => ({ text, lang: "pl-PL" });
    const how = () => (view.kind === "start" ? [S.pickSet] : mode === "open" ? [S.how] : mode === "change" ? [fmt(S.change, { a: LETTER[view.mine], b: LETTER[pending] })] : [S.next]);
    const question = () => {
      const { q, qs } = view;
      const lines = [fmt(S.number, { i: state.i + 1, n: qs.length }), pl(q.q)];
      if (q.amend) lines.push(S.amendYes); else if (!told && !q.note) lines.push(L.hintYes);
      if (q.note) lines.push(pl(q.note));
      if (view.mine && mode === "done") lines.push(fmt(S.have, { a: LETTER[view.mine] }));
      else if (!told) lines.push(S.how);
      told = true;
      return lines;
    };
    const sets = () => {
      const saved = Object.keys(state.answers).length && state.len && data.tiers[state.len];
      if (saved) return [fmt(S.setsResume, { info: state.done ? fmt(L.resumeDone, { name: lenName(state.len) }) : fmt(L.resumeInfo, { name: lenName(state.len), got: haveOf(state.len), n: data.tiers[state.len] }) })];
      const count = (n) => fmt(few(n) ? L.lenN2 : L.lenN, { n });
      return [fmt(S.sets, { a: count(data.tiers[1]), b: count(data.tiers[2]), c: count(data.tiers[3]) })];
    };
    const clubs = () => {
      const k = idx.get(view.q.id);
      return ["Y", "N", "A"].flatMap((a) => { const names = data.clubs.filter((c) => c.pos[k] === a).map((c) => c.name); return names.length ? [`${LETTER[a]}: `, pl(`${names.join(", ")}.`)] : []; });
    };
    // says where the reader is now; an answer just given is said back instead of the question again
    const tell = () => {
      if (view.kind === "start") { panel.say(sets()); return; }
      if (view.kind === "result") { panel.finish(view.lines); return; }
      const same = view.q.id === lastQ, changed = view.mine !== lastMine;
      lastQ = view.q.id; lastMine = view.mine;
      mode = view.mine ? "done" : "open"; pending = null;
      if (same && view.mine && changed) panel.say([fmt(S.saved, { a: LETTER[view.mine] }), view.last ? S.nextLast : S.next, ...(tell.more ? [] : [S.more])]);
      else { panel.say(question()); return; }
      tell.more = true;
    };
    const drive = (fn) => { driving = true; try { fn(); } finally { driving = false; } };
    const heard = (alts) => {
      const h1 = SM_WORDS.hear(alts, lang);
      if (h1.cmd === "stop") { panel.stop(S.end); return; }
      if (view.kind === "result") { panel.stop(); return; }
      if (view.kind === "start") {
        const len = h1.sure && /^len[123]$/.test(h1.cmd) ? Number(h1.cmd[3]) : 0;
        if (len && data.tiers[len]) { panel.understood(); drive(() => pickSet(len)); }
        else if (h1.sure && h1.cmd === "back" && state.len && data.tiers[state.len]) { panel.understood(); drive(resume); }
        else if (h1.cmd === "repeat") panel.say(sets());
        else panel.again([S.unknown, S.pickSet]);
        return;
      }
      const step = SM_WORDS.kompasStep({ mode, answer: view.mine, pending }, h1);
      if (step.act !== "unknown" && !step.act.startsWith("unsure")) panel.understood();
      const say = (...lines) => panel.say(lines);
      switch (step.act) {
        case "answer":
          if (mode === "open" && view.mine === step.value) { mode = "done"; say(fmt(S.stays, { a: LETTER[view.mine] }), S.next); break; }
          lastMine = null;
          drive(() => cur.answer(step.value));
          break;
        case "skip": drive(() => cur.answer("S")); break;
        case "next": drive(cur.forward); break;
        case "back": if (state.i > 0) drive(cur.back); else say(S.start, ...how()); break;
        case "repeat": told = false; say(...question()); break;
        case "answer-first": say(S.first, S.how); break;
        case "ask-change": mode = "change"; pending = step.value; say(...how()); break;
        case "unsure-change": panel.again(how()); break;
        case "reopen": mode = "open"; say(S.renew, S.how); break;
        case "keep": mode = view.mine ? "done" : "open"; pending = null; if (view.mine) say(fmt(S.stays, { a: LETTER[view.mine] }), S.next); else say(S.how); break;
        case "clubs-later": say(S.later, S.how); break;
        case "clubs": if (view.mine) say(...clubs(), ...how()); else say(S.later, S.how); break;
        case "explain": if (view.why) say(S.explain, pl(view.why), ...how()); else say(S.noExplain, ...how()); break;
        case "star": cur.important(); say(state.imp[view.q.id] ? S.starOn : S.starOff, ...how()); break;
        case "result": if (answered(view.qs).length >= least(view.qs)) drive(cur.finish); else say(fmt(S.wait, { n: least(view.qs) }), ...how()); break;
        case "help": say(S.help); break;
        case "unsure": panel.again([S.unsure, ...how()]); break;
        default: panel.again([S.unknown, ...how()]);
      }
    };
    const panel = SM_VOICE.panel({
      scope: "kompas", label: S.label, heard, remind: () => how(),
      begin: () => { told = false; lastQ = null; if (view) tell(); },
      ended: () => place(),
    });
    // the panel belongs to choosing a set and answering; the result has none, once it has been read
    const holder = h("div", { className: "kp-voice", hidden: true }, panel.node);
    root.insertBefore(holder, body);
    const place = () => {
      const show = !!view && (panel.on || (view.kind !== "result" && !fromLink));
      if (!show && panel.holdsFocus()) { const head = body.querySelector("h2"); if (head) { head.tabIndex = -1; head.focus({ preventScroll: true }); } }
      holder.hidden = !show;
    };
    SM_VOICE.entry({ when: () => !holder.hidden && !document.querySelector("dialog[open]"), toggle: () => { panel.button.focus({ preventScroll: true }); panel.toggle(); } }, true);
    return {
      at: (v) => { view = v; place(); if (panel.on) tell(); },
      on: () => panel.on,
      stop: () => { if (panel.on) panel.stop(); },
      // spoken to, the page redraws without moving the reader's screen reader to the new question: it is being read aloud
      keepsFocus: () => panel.on && (driving || panel.holdsFocus()),
      focus: () => { if (!panel.holdsFocus()) panel.button.focus({ preventScroll: true }); },
    };
  })();

  const ask = () => {
    const qs = set();
    state.i = Math.max(0, Math.min(state.i, qs.length - 1));
    const q = qs[state.i];
    const mine = state.answers[q.id];
    const revealed = "YNA".includes(mine || "-");
    const last = state.i === qs.length - 1;
    enterFocus();
    sheetOpen = false; root.classList.remove("kp-sheet-open");
    if (!state.asking) { state.asking = true; remember(); }
    const finish = (type) => { state.done = true; save(); results("new", type); };
    const forward = () => { if (!last) { state.i += 1; save(); ask(); } else finish("last_question"); };
    const back = () => { if (state.i > 0) { state.i -= 1; save(); ask(); } };
    const exit = () => { talk.stop(); start(); };
    const answer = (a) => {
      const before = answered(qs).length;
      state.answers[q.id] = a;
      const count = counts(qs);
      if (!fromLink && count.answered_count > before) {
        if (!before && !state.firstAnswered) measure("kompas_first_answer", count);
        state.firstAnswered = true;
        for (const milestone of [25, 50, 75, 100]) {
          if (milestone > (state.progress || 0) && count.answered_count * 100 >= milestone * qs.length) {
            state.progress = milestone;
            measure("kompas_progress", { ...count, milestone });
          }
        }
      }
      // a skip goes straight on; an answer shows how the clubs voted and waits for "Dalej" (Enter)
      if (a === "S") forward(); else { save(); ask(); }
    };
    const starOn = () => !!state.imp[q.id];
    const starText = () => `${starOn() ? "★" : "☆"} ${L.important}`;
    const star = h("button", { type: "button", className: `kp-star${starOn() ? " on" : ""}`, textContent: starText() });
    star.setAttribute("aria-pressed", String(starOn()));
    const important = () => {
      if (starOn()) delete state.imp[q.id]; else state.imp[q.id] = 1;
      save();
      star.classList.toggle("on", starOn()); star.textContent = starText(); star.setAttribute("aria-pressed", String(starOn()));
    };
    star.onclick = important;

    // the bar: out, the set, how far (a counter and a thin bar), help
    const prog = attr(h("div", { className: "kp-progress" }, h("i", { style: `width:${(100 * state.i) / qs.length}%` })),
      { role: "progressbar", "aria-valuemin": "1", "aria-valuemax": String(qs.length), "aria-valuenow": String(state.i + 1), "aria-label": `${state.i + 1} / ${qs.length}` });
    const helpBtn = h("button", { type: "button", className: "kp-help-btn", textContent: "?" });
    helpBtn.setAttribute("aria-label", L.helpTitle);
    const bar = h("div", { className: "kp-fbar" }, [
      h("button", { type: "button", className: "kp-exit", textContent: `‹ ${L.exit}`, onclick: exit }),
      h("b", { className: "kp-fset", textContent: lenName(state.len) }),
      h("span", { className: "kp-fcount muted", textContent: fmt(L.of, { i: state.i + 1, n: qs.length }) }),
      prog, helpBtn,
    ]);

    // the question
    const col = h("div", { className: "kp-fq", tabIndex: -1 });
    const [y, m, d] = q.date.split("-");
    const top = h("div", { className: "kp-qtop" });   // everything above the answers: they keep their height whatever the question's length
    top.append(
      h("div", { className: "kp-fhead" }, [h("p", { className: "kp-short", textContent: q.short }), star]),
      h("h2", { className: "kp-q", textContent: q.q }),
      h("p", { className: "kp-meta" }, [
        ...(q.amend ? [h("b", { textContent: q.flip ? L.senateAmend : q.by ? fmt(q.budget ? L.budgetBy : L.amendBy, { by: q.by }) : (q.budget ? L.budgetAmend : L.amend) }), ` (${L.amendYes}) · `] : []),
        `${fmt(L.vote, { date: `${Number(d)}.${m}.${y}` })}${q.flip ? ` · ${q.amend ? L.flipSenate : L.flipNote}` : ""} · `,
        h("a", { href: `${SITE}glosowanie/${q.id}.html`, target: "_blank", rel: "noopener", textContent: L.seeVote }),
      ]),
    );
    if (!q.amend && !q.note) top.append(h("p", { className: "kp-qhint", textContent: L.hintYes }));
    if (q.note) top.append(h("p", { className: "kp-note", textContent: q.note }));   // the owner's note on a question (data/kompas.json)
    // the amendment's own text (the long set's budget amendments), from the Sejm's print, not AI
    if (q.text) top.append(h("details", { className: "kp-ai" }, [h("summary", {}, L.amendText), h("p", { textContent: q.text })]));
    col.append(top);

    // the answers, right under the question: Tak, Nie, Wstrzymuję się, and a fourth card that is "Pomiń" until the reader
    // has answered and "Dalej" (or "Zobacz wynik") after it, so the row never changes shape
    const ans = h("div", { className: "kp-inans", role: "group" });
    const cards = {};
    for (const a of ["Y", "N", "A"]) {
      const b = h("button", { type: "button", className: `kp-ab kp-${a}${mine === a ? " on" : ""}` }, [h("i", { className: "kp-gl", textContent: GLYPH[a] }), LETTER[a]]);
      b.setAttribute("aria-pressed", String(mine === a));
      b.onclick = () => answer(a);
      ans.append(b); cards[a] = b;
    }
    const fourth = h("button", { type: "button", className: `kp-ab ${revealed ? "kp-D" : "kp-S"}`, textContent: revealed ? (last ? L.finish : `${L.next} →`) : L.skip });
    fourth.onclick = revealed ? forward : () => answer("S");
    ans.append(fourth);
    col.append(ans);

    // the sidebar: the AI explanation of this vote (data/ai/kompas.json; the bill's AI summary only where there is none,
    // as they overlap), and how the clubs voted, only after the reader has answered so it cannot steer them
    const side = h("aside", { className: `kp-side${revealed ? " rev" : ""}` });
    const sheetShut = h("button", { type: "button", className: "kp-grab", "aria-label": L.sheetClose });
    side.append(sheetShut);
    const why = q.explain || q.ai;
    if (why) {
      const expl = h("section", { className: "kp-expl" }, [
        h("h3", {}, [q.explain ? L.aiExplain : L.aiSummary, aiMark()]),
        h("p", { className: "kp-ex-text", textContent: why }),
      ]);
      const more = h("button", { type: "button", className: "kp-more", textContent: L.moreExpl });
      more.onclick = () => { const o = expl.classList.toggle("open"); more.textContent = o ? L.lessExpl : L.moreExpl; };
      expl.append(more, h("p", { className: "muted kp-ex-note", textContent: q.explain ? L.aiExplainNote : L.aiNote }));
      side.append(expl);
    }
    const clubs = h("section", { className: "kp-clubs" }, h("h3", { textContent: L.clubVotes }));
    if (revealed) {
      clubs.append(clubGroups(q, mine));
      if (q.stances && q.stances.length) clubs.append(stancesBox(q, "kp-ai kp-why-card"));
    } else clubs.append(h("p", { className: "kp-locked muted", textContent: L.clubsLocked }));
    side.append(clubs);

    // the sheet (a narrow screen): the sidebar slides up over the question; its bar above the dock says what is in it
    const yes = data.clubs.filter((c) => c.pos[idx.get(q.id)] === "Y").length, no = data.clubs.filter((c) => c.pos[idx.get(q.id)] === "N").length;
    const sheetBtn = h("button", { type: "button", className: "kp-sheetbar" }, [revealed ? fmt(L.sheetClubs, { y: yes, n: no }) : L.sheetAsk, h("b", { textContent: "⌃" })]);
    const setSheet = (on) => { sheetOpen = on; root.classList.toggle("kp-sheet-open", on); sheetBtn.setAttribute("aria-expanded", String(on)); };
    sheetBtn.setAttribute("aria-expanded", "false");
    sheetBtn.onclick = () => setSheet(true);
    sheetShut.onclick = () => setSheet(false);
    const backdrop = h("div", { className: "kp-backdrop", onclick: () => setSheet(false) });

    // the dock: back, the keys (for a mouse) and early finish; the answers are with the question
    const dock = h("div", { className: "kp-fdock" });
    const drow = h("div", { className: "kp-drow" });
    drow.append(state.i > 0 ? h("button", { type: "button", className: "kp-link", textContent: `‹ ${L.back}`, onclick: back }) : h("span"));
    if (FINE) {
      const keys = [["T", L.yes], ["N", L.no], ["W", L.abstain], ["P", L.skip], ["↵", L.next], ["?", ""]];
      drow.append(h("p", { className: "kp-keys", title: L.helpTitle }, keys.flatMap(([k, t], n) => [n ? " · " : "", h("kbd", { className: "kp-kbd", textContent: k }), t && ` ${t}`])));
    }
    drow.append(!last && answered(qs).length >= least(qs) ? h("button", { type: "button", className: "kp-link", textContent: L.finish, onclick: () => finish("early") }) : h("span"));
    dock.append(drow);   // always there, so the answers keep their height from the first question on

    // the shortcuts, on request
    const rows = [["T · 1", L.yes], ["N · 2", L.no], ["W · 3", L.abstain], ["P · 4", L.skip], ["↵ · →", L.next], ["← · ⌫", L.back], ["I", L.important], ["Esc", L.exit], ["?", L.helpTitle]];
    const help = h("div", { className: "kp-help", hidden: !helpOpen }, [
      h("b", { textContent: L.helpTitle }),
      h("dl", {}, rows.flatMap(([k, t]) => [h("dt", {}, h("kbd", { className: "kp-kbd", textContent: k })), h("dd", { textContent: t })])),
      h("button", { type: "button", className: "btn2", textContent: L.helpClose }),
    ]);
    const showHelp = (on) => { helpOpen = on; help.hidden = !on; };
    helpBtn.onclick = () => showHelp(!helpOpen);
    help.lastChild.onclick = () => showHelp(false);

    cur = { answer, forward, back, exit, important, revealed, help: showHelp, sheet: setSheet, finish: () => finish("early") };
    const spoken = talk.keepsFocus();   // before what holds the focus goes
    body.replaceChildren(bar, h("div", { className: "kp-fscroll" }, h("div", { className: "kp-fmain" }, [col, side])), sheetBtn, dock, backdrop, help);
    if (spoken) talk.focus();
    else if (revealed) fourth.focus({ preventScroll: true }); else col.focus({ preventScroll: true });
    talk.at({ kind: "ask", q, qs, mine: revealed ? mine : null, last, why });
  };

  const results = (source, completion_type) => {
    leaveFocus();
    // the result's section links and headings clear the site's sticky header
    root.style.setProperty("--kp-top", `${document.querySelector(".top")?.offsetHeight || 0}px`);
    const qs = set();
    const done = answered(qs);
    body.replaceChildren();
    if (fromLink) status.textContent = L.fromLink;
    if (!done.length || done.length < least(qs)) {
      body.append(h("p", { textContent: qs.length < 5 ? L.tooFewAll : L.tooFew }));
      const go = h("button", { type: "button", className: "btn", textContent: L.back });
      go.onclick = () => { state.done = false; state.i = firstOpen(); ask(); };
      body.append(go);
      talk.at({ kind: "result", lines: [qs.length < 5 ? L.tooFewAll : L.tooFew] });
      return;
    }
    if (fromLink) {
      const own = h("button", { type: "button", className: "btn", textContent: L.tryOwn });
      own.onclick = leaveLink;
      body.append(h("p", { className: "kp-own" }, [own]));
    }
    const h2 = h("h2", { textContent: L.resultTitle });
    body.append(h2);
    // the hall and the clubs side by side on a wide screen (one column on a phone); a row of links to the sections, filled in at the end
    const spis = attr(h("nav", { className: "kp-spis" }), { "aria-label": L.navLabel });
    const salaSec = h("div", { className: "kp-sala" }), klubSec = h("div", { className: "kp-kluby" });
    body.append(spis, h("div", { className: "kp-top" }, [salaSec, klubSec]));

    const clubs = data.clubs.map((c) => ({ ...c, ...match(c.pos, qs) })).filter((c) => c.pct !== null && c.cnt >= 3)
      .sort((a, b) => b.pct - a.pct || b.size - a.size);
    const scored = data.mps.map((m) => ({ ...m, ...match(m.pos, qs) })).filter((m) => m.pct !== null && m.cnt >= 3);
    const need = Math.max(least(qs), Math.ceil(done.length * 0.8));   // the top list: MPs who voted on most of the reader's questions
    const mpScores = scored.filter((m) => m.cnt >= need).sort((a, b) => b.pct - a.pct || b.cnt - a.cnt);
    const best = mpScores[0] || [...scored].sort((a, b) => b.pct - a.pct || b.cnt - a.cnt)[0];
    // the nemesis: the MP who voted least like the reader, from the same pool (ties: more questions in common)
    const pool = mpScores.length ? mpScores : scored;
    const foe = [...pool].sort((a, b) => a.pct - b.pct || b.cnt - a.cnt).find((m) => m !== best);
    const info = new Map(data.mps.map((m) => [m.i, m]));
    const scores = new Map(scored.map((m) => [m.i, m.pct]));
    // for the seat card: agreement, questions in common and place among the MPs scored (1 = most like the reader)
    // ranked within the same pool as the seat and the nemesis (MPs who voted on most of the reader's questions),
    // so the reader's neighbour is first and the nemesis last; others get their agreement without a place
    const ranked = [...pool].sort((a, b) => b.pct - a.pct || b.cnt - a.cnt).filter((m) => m !== foe);
    if (foe) ranked.push(foe);   // among MPs tied at the bottom the nemesis is the one with most questions in common: last
    const place = new Map(ranked.map((m, k) => [m.i, k + 1]));
    const detail = new Map(scored.map((m) => [m.i, { pct: m.pct, cnt: m.cnt, rank: place.get(m.i), of: ranked.length }]));

    // the hall: the reader's seat beside the MP who voted most like them
    salaSec.append(h("h3", { id: "kp-sala", textContent: fromLink ? L.hallTitleLink : L.hallTitle }));
    if (best) {
      const vars = { mp: best.n, club: SM.clubName(best.c, SITE, { link: false, label: clubName(best.c) }), pct: `${Math.round(best.pct * 100)}%` };
      const line = [...rich(fromLink ? L.seatLineLink : L.seatLine, vars)];
      if (clubs[0]) line.push(document.createTextNode(" "), ...rich(L.clubLine, { club: SM.clubName(clubs[0].id, SITE, { link: false, label: clubs[0].name }), pct: `${Math.round(clubs[0].pct * 100)}%` }));
      salaSec.append(h("p", { className: "kp-seat" }, line));
    }
    if (foe) {
      const tpl = anti ? (fromLink ? A.lineLink : A.line) : fromLink ? (foe.f ? L.foeLineLinkF : L.foeLineLinkM) : foe.f ? L.foeLineF : L.foeLineM;
      salaSec.append(h("p", { className: "kp-seat kp-foe" }, rich(tpl, { mp: foe.n, club: SM.clubName(foe.c, SITE, { link: false, label: clubName(foe.c) }), pct: `${Math.round(foe.pct * 100)}%` })));
      if (!anti) salaSec.append(h("p", { className: "muted kp-note kp-foe-note", textContent: A.note }));   // the note is about the arcywróg
    }
    const hallBox = h("div", { className: "kp-hall" });
    salaSec.append(hallBox, h("p", { className: "muted kp-note", textContent: anti ? A.hall : L.hallNote }));
    loadPlan().then((p) => {
      if (!p) { hallBox.remove(); return; }
      hallBox.replaceChildren(hallSvg(p, scores, info, best, foe, detail));
      // a narrow screen scrolls the plan: start with the reader's seat in view
      const you = hallBox.querySelector(".you rect");
      if (you && hallBox.scrollWidth > hallBox.clientWidth) {
        const b = you.getBoundingClientRect(), o = hallBox.getBoundingClientRect();
        hallBox.scrollLeft += b.left + b.width / 2 - o.left - o.width / 2;
      }
    });

    // sharing, right under the seat
    const shareRow = h("div", { className: "kp-actions kp-share" });
    const result = { best, foe, clubs, scores, info, count: done.length };
    const blobFile = async () => { const b = await drawImage(result); return b && new File([b], "kompas-sejmowy.png", { type: "image/png" }); };
    // drawn ahead: a share sheet opened after a long wait loses the tap that allowed it
    let filePromise = null;
    const getFile = () => filePromise ??= blobFile().catch(() => null);
    const canCopyImage = !!(navigator.clipboard?.write && window.ClipboardItem);
    if (navigator.share || canCopyImage) getFile();
    const text = () => best && foe ? fmt(anti ? A.share : foe.f ? L.shareTextF : L.shareTextM, { mp: best.n, club: clubName(best.c), foe: foe.n, foeClub: clubName(foe.c) }) : L.shareTextPlain;
    if (navigator.share) {
      const nat = h("button", { type: "button", className: "btn", textContent: L.shareNative });
      nat.onclick = async () => {
        status.textContent = L.drawing;
        const url = shareUrl();
        intent("native");
        try {
          const file = await getFile();
          const withFile = file && navigator.canShare?.({ files: [file] });
          await navigator.share(withFile ? { files: [file], text: `${text()} ${url}` } : { text: text(), url });
          status.textContent = "";
          shareResult(withFile ? "native_image" : "native_link", "success");
        } catch (e) { shareResult("native", e?.name === "AbortError" ? "cancelled" : "error"); status.textContent = e?.name === "AbortError" ? "" : L.shareFail; }
      };
      shareRow.append(nat);
    }
    // the image straight to the clipboard, to paste into a post or a message (the drawing passed as a promise,
    // so the click's permission holds while it finishes)
    if (canCopyImage) {
      const ci = h("button", { type: "button", className: navigator.share ? "btn2" : "btn", textContent: L.copyImage });
      ci.onclick = async () => {
        intent("image_copy");
        status.textContent = L.drawing;
        try {
          await navigator.clipboard.write([new ClipboardItem({ "image/png": getFile().then((f) => { if (!f) throw new Error("no image"); return f; }) })]);
          status.textContent = L.imageCopied;
          shareResult("image_copy", "success");
        } catch { shareResult("image_copy", "error"); status.textContent = L.imageCopyFail; }
      };
      shareRow.append(ci);
    }
    const png = h("button", { type: "button", className: navigator.share || canCopyImage ? "btn2" : "btn", textContent: L.download });
    png.onclick = async () => {
      status.textContent = L.drawing;
      const b = await drawImage(result).catch(() => null);
      if (!b) { measure("export_result", { feature: "kompas", method: "png", status: "error" }); status.textContent = L.shareFail; return; }
      const a = h("a", { href: URL.createObjectURL(b), download: "kompas-sejmowy.png" });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      status.textContent = "";
      measure("export_result", { feature: "kompas", method: "png", status: "initiated" });
    };
    const copy = h("button", { type: "button", className: "btn2", textContent: L.share });
    copy.onclick = async () => {
      const url = shareUrl();
      intent("link");
      try { await navigator.clipboard.writeText(url); status.textContent = L.copied; shareResult("link", "success"); }
      catch { shareResult("link", "error"); history.replaceState(null, "", url); status.textContent = L.copyFail; }
    };
    shareRow.append(png, copy);
    salaSec.append(shareRow, h("p", { className: "kp-scope", textContent: L.scopeNote }));

    // clubs
    klubSec.append(h("h3", { id: "kp-kluby", textContent: L.clubsTitle }));
    const rank = h("ol", { className: "kp-rank" });
    for (const c of clubs) {
      const bar = h("span", { className: "kp-bar" }, h("i"));
      bar.firstChild.style.width = `${Math.round(c.pct * 100)}%`;
      bar.style.setProperty("--club", clubVar(c.id));
      rank.append(h("li", {}, [
        h("span", {}, [h("b", {}, SM.clubName(c.id, SITE, { label: c.name, link: !!clubPage(c.id) })), h("br"),
          h("span", { className: "n", textContent: fmt(L.basis, { n: c.cnt }) })]),
        bar, h("span", { className: "pct", textContent: `${Math.round(c.pct * 100)}%` }),
      ]));
    }
    klubSec.append(rank, h("p", { className: "muted", textContent: L.clubsNote }));

    // MPs
    body.append(h("h3", { id: "kp-poslowie", textContent: L.mpsTitle }), mpList(mpScores.slice(0, 5)));

    // by town
    body.append(h("h3", { id: "kp-okreg", textContent: L.townTitle }));
    const town = h("input", { type: "search", className: "kp-town", placeholder: L.townPlaceholder });
    town.setAttribute("aria-label", L.townTitle);
    const townOut = h("div");
    const find = placeIndex(data.places, data.population);
    town.oninput = () => {
      const hits = find(town.value);
      townOut.replaceChildren();
      if (town.value.trim().length < 4) return;
      if (!hits.length) { townOut.append(h("p", { className: "muted", textContent: L.townNone })); return; }
      const nums = [...new Set(hits.map((e) => e.num))].slice(0, 2);
      for (const num of nums) {
        const t = hits.find((e) => e.num === num);
        townOut.append(h("p", { className: "muted", textContent: fmt(L.townFound, { town: t.name, num, name: data.districts[num] || "" }) }));
        const all = data.mps.filter((m) => m.d === num).map((m) => ({ ...m, ...match(m.pos, qs) })).filter((m) => m.pct !== null && m.cnt >= 3);
        all.sort((a, b) => b.pct - a.pct);
        townOut.append(mpList(all));
      }
    };
    body.append(town, townOut);

    // answers vs clubs: a row per question, opening to how every club voted (built when opened: the long set has over a thousand)
    body.append(h("h3", { id: "kp-odpowiedzi", textContent: L.answersTitle }));
    const rows = h("div", { className: "kp-qs" });
    for (const q of qs) {
      const u = state.answers[q.id];
      const said = "YNA".includes(u || "-");
      const det = h("details", { className: "kp-qr" }, h("summary", {}, [
        h("b", { textContent: q.short + (state.imp[q.id] ? " ★" : "") }),
        h("span", { className: `kp-you ${said ? u : "S"}`, textContent: said ? `${L.you}: ${GLYPH[u]} ${LETTER[u]}` : `${L.you}: ${u === "S" ? L.skipped : L.noAnswer}` }),
      ]));
      det.addEventListener("toggle", () => {
        if (!det.open || det.dataset.done) return;
        det.dataset.done = "1";
        det.append(clubGroups(q, said ? u : null), h("a", { className: "kp-qlink", href: `${SITE}glosowanie/${q.id}.html`, textContent: L.seeVote }));
      });
      rows.append(det);
    }
    body.append(rows);

    // why the clubs voted as they did (data/ai/kompas_stances.json): only here, after the answers, so it cannot steer them
    const why = qs.filter((q) => q.stances && q.stances.length);
    if (why.length) {
      body.append(h("h3", { id: "kp-dlaczego", textContent: L.whyTitle }), h("p", { className: "muted", textContent: L.whyNote }));
      const list = h("div", { className: "kp-why" });
      for (const q of why) {
        const u = state.answers[q.id];
        list.append(h("details", {}, [
          h("summary", {}, [q.short, u && u !== "S" ? h("span", { className: `kp-you ${u}`, textContent: `${L.you}: ${LETTER[u]}` }) : ""]),
          ...stanceGroups(q),
        ]));
      }
      body.append(list);
    }

    // the links to the sections that exist
    for (const [id, label] of [["kp-sala", L.navHall], ["kp-kluby", L.navClubs], ["kp-poslowie", L.navMps], ["kp-okreg", L.navTown], ["kp-odpowiedzi", L.navAnswers], ["kp-dlaczego", L.navWhy]]) {
      if (body.querySelector(`#${id}`)) spis.append(h("button", { type: "button", textContent: label, onclick: () => body.querySelector(`#${id}`).scrollIntoView({ behavior: "smooth", block: "start" }) }));
    }

    // actions
    const act = h("div", { className: "kp-actions" });
    if (state.len < 3 && data.tiers[state.len + 1]) {
      const next = state.len + 1;
      const more = h("button", { type: "button", className: "btn", textContent: fmt(L.more, { name: LEN_NAMES[next], n: data.tiers[next] }) });
      more.onclick = () => { adopt(); measure("kompas_extend", { new_variant: variant(next) });
        state.len = next; state.progress = 0; state.done = false; state.i = firstOpen(); save(); ask(); };
      act.append(more);
    }
    const again = h("button", { type: "button", className: "btn2", textContent: L.restart });
    again.onclick = () => {
      if (fromLink) { leaveLink(); return; }
      if (!confirm(L.restartConfirm)) return;
      state = blank(); save(); history.replaceState(null, "", location.pathname); status.textContent = ""; start();
    };
    act.append(again);
    // "Arcywróg" or "Moja antyteza": the whole result (and the image) switches, the reader stays where they are
    if (foe) {
      const sw = h("button", { type: "button", className: "btn2", textContent: anti ? A.toFoe : A.toAnti });
      sw.onclick = () => {
        anti = !anti;
        try { localStorage.setItem(ANTI_KEY, anti ? "1" : "0"); } catch { /* this visit only */ }
        const y = scrollY;
        results();
        scrollTo(0, y);
        window.smTrack?.("kompas_foe_word", { ui_value: anti ? "antyteza" : "arcywrog" });
      };
      act.append(sw);
    }
    body.append(act);
    // a result just reached starts at its heading, not under the page's introduction
    if (source === "new") scrollTo(0, Math.max(0, h2.getBoundingClientRect().top + scrollY - (document.querySelector(".top")?.offsetHeight || 0) - 12));
    // Only a rendered result counts. The foe label can repaint the same screen.
    if (source === "new" && !fromLink) measure("kompas_complete", { ...counts(qs), completion_type });
    if (source) measure("kompas_result_view", { result_source: source });
    talk.at({ kind: "result", lines: [L.resultTitle + ".", ...[...salaSec.querySelectorAll(".kp-seat")].map((p) => p.textContent)] });
  };
  // a result opened from a link becomes the reader's own once they carry on with it
  // leaving someone else's result for one's own: the page opens afresh without the link, so this browser's answers
  // (and the account's newer copy) come back as on any visit; blanking them here wiped them, and the account's too
  // once a later visit synced the blank state up
  const leaveLink = () => { location.replace(location.pathname + location.search); };
  const adopt = () => { if (fromLink) { fromLink = false; history.replaceState(null, "", location.pathname); status.textContent = ""; } };

  const mpList = (rows) => h("ul", { className: "kp-mps" }, rows.map((m) => {
    const dot = h("span", { className: "kp-dot" });
    dot.style.setProperty("--club", clubVar(m.c));
    const club = clubName(m.c);
    return h("li", {}, [dot, h("a", { href: `${SITE}posel/${m.i}.html`, textContent: m.n }),
      h("span", { className: "muted", textContent: `${club} · ${Math.round(m.pct * 100)}% · ${fmt(L.basis, { n: m.cnt })}` })]);
  }));

  // ---- the hall: the reader seated beside the MP who voted most like them ----
  let plan;
  const loadPlan = () => plan ??= fetch(root.dataset.sala).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  // the plan's geometry at a given width (static/hall.js; the screen's SVG and the image share it)
  const geom = (p, W, padX, padTop, padBottom) => SejmHall.geometry(p, { width: W, padX, padTop, padBottom });
  // a seat's strength: how often its MP voted like the reader, stretched between the lowest and highest
  // agreement in the hall so the difference shows; an MP with too few questions in common stays faint
  const shader = (scores) => {
    const v = [...scores.values()];
    const lo = Math.min(...v), hi = Math.max(...v);
    return (mp) => {
      const pct = scores.get(mp);
      return pct === undefined ? 0.07 : 0.12 + 0.88 * Math.pow(Math.max(0, (pct - lo) / (hi - lo || 1)), 1.6);
    };
  };
  const seatOf = (p, mp) => p.seats.find((s) => Number(s[2]) === mp);
  const SEAT = 13;
  // the seat card: on hover or keyboard focus a card by the seat; a tap on a phone opens it with a link to the MP
  // (a second tap on the same seat follows the link). One card for the page, fixed, so the plan's scrolling cannot clip it.
  const tip = h("div", { className: "kp-tip", hidden: true });
  tip.setAttribute("role", "tooltip");
  document.body.append(tip);
  let tipFor = null, lastPointer = "mouse";
  const hideTip = () => { tip.hidden = true; tip.classList.remove("open"); tipFor = null; };
  addEventListener("scroll", hideTip, { passive: true });
  document.addEventListener("pointerdown", (e) => { lastPointer = e.pointerType; if (!tip.contains(e.target) && !e.target.closest?.(".kp-hall-plan a")) hideTip(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });
  const showTip = (a, m, d, mark, withLink) => {
    const rows = [h("strong", { textContent: m.n }), h("span", { className: "muted" }, SM.clubName(m.c, SITE, { label: clubName(m.c), link: false }))];
    if (mark) rows.unshift(h("span", { className: `kp-tip-mark ${mark[0]}`, textContent: mark[1] }));
    rows.push(d ? h("span", {}, [h("strong", { textContent: `${Math.round(d.pct * 100)}%` }), ` ${L.tipAgree} · ${fmt(L.basis, { n: d.cnt })}`])
      : h("span", { className: "muted", textContent: L.tipFew }));
    if (d && d.rank) rows.push(h("span", { className: "muted", textContent: fmt(L.tipRank, { rank: d.rank, of: d.of }) }));
    if (withLink) rows.push(h("a", { href: a.getAttribute("href"), textContent: L.tipLink }));
    tip.replaceChildren(SejmHall.card(Number(a.dataset.mp), rows));
    tip.classList.toggle("open", withLink);
    tip.hidden = false;
    const r = a.getBoundingClientRect(), w = tip.offsetWidth, hgt = tip.offsetHeight;
    const left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    const top = r.top - hgt - 10 < 8 ? r.bottom + 10 : r.top - hgt - 10;
    Object.assign(tip.style, { left: `${left}px`, top: `${top}px` });
    tipFor = a;
  };
  const hallSvg = (p, scores, info, best, foe, detail = new Map()) => {
    // the seats and the rostrum (static/hall.js), 40 on top for the "Ty" label over a front seat; each MP's seat a link
    const shade = shader(scores);
    const { svg: g, rects, G } = SejmHall.draw(p, { padTop: 40, size: SEAT, className: "kp-hall-plan", role: "group", label: L.hallTitle,
      rostrumLabel: L.rostrum, has: (mp) => info.has(mp) });
    for (const r of rects) {
      if (!r.dataset.mp) continue;
      const mp = Number(r.dataset.mp), m = info.get(mp);
      r.style.fill = clubVar(m.c);
      r.style.fillOpacity = shade(mp);
      const a = svg("a", { href: `${SITE}posel/${mp}.html`, "aria-label": m.n });
      a.dataset.mp = mp;
      r.replaceWith(a);
      a.append(r);
      const mark = best && mp === best.i ? ["you", L.you] : foe && mp === foe.i ? ["foe", foeWord(foe)] : null;
      const show = (link) => showTip(a, m, detail.get(mp), mark, link);
      a.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") show(false); });
      a.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && !tip.classList.contains("open")) hideTip(); });
      a.addEventListener("focus", () => show(false));
      a.addEventListener("blur", () => { if (!tip.classList.contains("open")) hideTip(); });
      a.addEventListener("click", (e) => {
        if (lastPointer === "mouse" || (tipFor === a && tip.classList.contains("open"))) return;   // a mouse, or the second tap: follow the link
        e.preventDefault();
        show(true);
      });
    }
    // a marked seat: a ring and a label on a pill, above the seat (the nemesis's below, so the two never meet)
    const mark = (m, label, colour, cls, above) => {
      const s = m && seatOf(p, m.i);
      if (!s) return;
      const cx = G.X(s[0]), cy = G.Y(s[1]);
      const w = label.length * 8 + 18;
      const up = above ? cy > 44 : cy > G.H - 34 * G.rostrum.s - 30 || clearsRostrum(G, cx, cy + 34, w), ty = up ? cy - 22 : cy + 34;
      g.append(svg("g", { class: cls }, [
        // colours inline: the plan's own rule for its seats (.sala-plan rect) would outrank attributes
        svg("rect", { x: cx - SEAT / 2 - 5, y: cy - SEAT / 2 - 5, width: SEAT + 10, height: SEAT + 10, rx: 6,
          style: `fill: none; stroke: ${colour}; stroke-width: 4${cls === "foe" ? "; stroke-dasharray: 4 3" : ""}` }),
        svg("rect", { x: cx - w / 2, y: ty - 15, width: w, height: 21, rx: 10.5, style: `fill: ${colour}; stroke: none` }),
        svg("text", { x: cx, y: ty, "text-anchor": "middle" }, document.createTextNode(label)),
      ]));
    };
    mark(foe, foe ? foeWord(foe) : "", "var(--n)", "foe", false);
    mark(best, L.you, "var(--accent)", "you", true);
    return g;
  };
  // a label at (cx, y), w wide, would cover the rostrum (static/hall.js) under the front rows' middle
  const clearsRostrum = (G, cx, y, w) => Math.abs(cx - G.rostrum.cx) < 75 * G.rostrum.s + w / 2 && y > G.rostrum.cy - 30 * G.rostrum.s;
  // the MP who voted least like the reader: arcywróg or arcywrogini by the MP's first name (the build's "f")
  const foeWord = (m) => (anti ? A.word : m.f ? L.foeF : L.foeM);
  const clubName = (c) => (data.clubs.find((k) => k.id === c) || { name: c === "niez." ? L.independent : c }).name;
  // text with its {fields} in bold
  const rich = (tpl, vars) => tpl.split(/(\{\w+\})/).filter(Boolean).map((part) => {
    const k = part.match(/^\{(\w+)\}$/);
    const v = k && k[1] in vars ? vars[k[1]] : null;
    return v === null ? document.createTextNode(part) : v instanceof Node ? h("b", {}, v) : h("b", { textContent: v });
  });

  // ---- sharing: the link (sejmomat.pl/kompas#k=…) and an image of the seat ----
  const shareUrl = () => {
    const short = location.hostname.endsWith("sejmomat.pl") && document.documentElement.lang !== "en";
    return `${location.origin}${short ? "/kompas" : location.pathname}#k=${encode()}`;
  };
  const loadImg = (src, cors) => new Promise((resolve) => {
    const img = new Image();
    if (cors) img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    setTimeout(() => resolve(null), 15000);
    img.src = src;
  });
  const FAMILY = '"Noto Sans", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
  const font = (w, size) => `${w} ${size}px ${FAMILY}`;
  const fitText = (d, text, max) => {
    if (d.measureText(text).width <= max) return text;
    while (text.length > 1 && d.measureText(text + "…").width > max) text = text.slice(0, -1);
    return text + "…";
  };
  // the image: the hall with the reader's seat, the MP beside it, the three closest clubs; in the site's
  // current colours (light or dark), a footer as on the site's other images
  const drawImage = async (r) => {
    const p = await loadPlan();
    if (!p) return null;
    const css = getComputedStyle(root), v = (k) => css.getPropertyValue(k).trim();
    const C = { bg: v("--bg"), surface: v("--surface"), text: v("--text"), muted: v("--muted"), line: v("--line"), accent: v("--accent"), onAccent: v("--on-accent") };
    // "dla bezrobotnych" earns a gold edition: dark and gold whatever the site's theme, a frame, a gold footer
    const gold = state.len === LONG;
    if (gold) Object.assign(C, { bg: "#15110a", surface: "#211a0e", text: "#f7e9c4", muted: "#cdb67e", line: "#4d3f1e", accent: "#e6c35c", onAccent: "#1a1408" });
    const club = (c) => v(`--c-${SM_CLUBS.colourKey(c)}`) || v("--c-other") || "#a3a3a3";
    const W = 1200, PAD = 56, FOOT = 132, TOP = 170;
    const G = geom(p, W, PAD, TOP + 30, 20), seat = 15;
    const CARD = 230, FOE = r.foe ? 56 : 0, H = G.H + 24 + CARD + FOE + 40 + FOOT;
    const term = data.term || 10;
    const [photo, logo] = await Promise.all([
      // the site's copy of the photo (static/foto, also while the Sejm's API is down), else the API's
      r.best ? loadImg(`${SITE}${document.documentElement.lang === "en" ? "../" : ""}static/foto/oryginalne/${r.best.i}.jpg`, false)
        .then((img) => img || loadImg(`https://api.sejm.gov.pl/sejm/term${term}/MP/${r.best.i}/photo-mini`, true)) : null,
      loadImg(`${SITE}${document.documentElement.lang === "en" ? "../" : ""}static/logo-white.png`, false),
    ]);
    const c = Object.assign(document.createElement("canvas"), { width: W, height: H });
    const d = c.getContext("2d");
    d.fillStyle = C.bg; d.fillRect(0, 0, W, H);
    d.fillStyle = C.muted; d.font = font(700, 22); d.fillText(L.imgKicker, PAD, 70);
    d.fillStyle = C.text; d.font = font(700, 54); d.fillText(fitText(d, L.imgTitle, W - 2 * PAD), PAD, 132);
    // the seats
    const shade = shader(r.scores);
    for (const [x, y, id] of p.seats) {
      const mp = id ? Number(id) : null, m = mp && r.info.get(mp);
      const cx = G.X(x), cy = G.Y(y);
      d.beginPath(); d.roundRect(cx - seat / 2, cy - seat / 2, seat, seat, 3);
      if (!m) { d.strokeStyle = C.line; d.lineWidth = 1; d.stroke(); continue; }
      d.globalAlpha = shade(mp); d.fillStyle = club(m.c); d.fill(); d.globalAlpha = 1;
    }
    const marker = (m, label, colour, above, dashed) => {
      const s = m && seatOf(p, m.i);
      if (!s) return;
      const cx = G.X(s[0]), cy = G.Y(s[1]);
      d.strokeStyle = colour; d.lineWidth = 5; d.setLineDash(dashed ? [6, 4] : []);
      d.beginPath(); d.roundRect(cx - seat / 2 - 6, cy - seat / 2 - 6, seat + 12, seat + 12, 7); d.stroke(); d.setLineDash([]);
      d.font = font(800, 24);
      const tw = d.measureText(label).width + 28, ty = above || clearsRostrum(G, cx, cy + 52, tw) ? cy - 30 : cy + 52;
      d.fillStyle = colour; d.beginPath(); d.roundRect(cx - tw / 2, ty - 26, tw, 36, 18); d.fill();
      d.fillStyle = "#ffffff"; d.textAlign = "center"; d.fillText(label, cx, ty); d.textAlign = "left";
    };
    SejmHall.drawRostrum(d, G, { colour: C.muted, label: L.rostrum, font: font(600, Math.round(15 * G.rostrum.s)) });
    marker(r.foe, r.foe ? foeWord(r.foe) : "", v("--n"), false, true);
    marker(r.best, L.imgYou, C.accent, true, false);   // the image speaks as the reader ("Ja"), the page to them ("Ty")
    // the MP beside the reader, and the closest clubs
    const y0 = G.H + 24;
    d.fillStyle = C.surface; d.strokeStyle = C.line; d.lineWidth = 2;
    d.beginPath(); d.roundRect(PAD, y0, W - 2 * PAD, CARD, 16); d.fill(); d.stroke();
    const half = PAD + (W - 2 * PAD) * 0.52;
    if (r.best) {
      const px = PAD + 24, py = y0 + 24, pw = 146, ph = CARD - 48;
      d.save(); d.beginPath(); d.roundRect(px, py, pw, ph, 10); d.clip();
      if (photo) { const k = Math.max(pw / photo.width, ph / photo.height); d.drawImage(photo, px + (pw - photo.width * k) / 2, py, photo.width * k, photo.height * k); }
      else { d.fillStyle = C.line; d.fillRect(px, py, pw, ph); }
      d.restore();
      d.fillStyle = club(r.best.c); d.fillRect(px, py + ph - 7, pw, 7);
      const tx = px + pw + 24, tw = half - tx - 16;
      d.fillStyle = C.muted; d.font = font(700, 20); d.fillText(L.imgBeside, tx, py + 30);
      d.fillStyle = C.text; d.font = font(700, 36);
      const parts = r.best.n.split(" "), first = parts.slice(0, -1).join(" "), last = parts.slice(-1)[0];
      d.fillText(fitText(d, first, tw), tx, py + 76); d.fillText(fitText(d, last, tw), tx, py + 116);
      d.fillStyle = C.muted; d.font = font(400, 24); d.fillText(fitText(d, clubName(r.best.c), tw), tx, py + 152);
      d.fillStyle = C.accent; d.font = font(700, 26); d.fillText(fmt(L.imgAgree, { pct: `${Math.round(r.best.pct * 100)}%` }), tx, py + ph - 4);
    }
    d.fillStyle = C.muted; d.font = font(700, 20); d.fillText(L.imgClubs, half + 16, y0 + 54);
    r.clubs.slice(0, 3).forEach((k, i) => {
      const y = y0 + 92 + i * 48, bx = half + 16, bw = W - PAD - 24 - bx;
      d.fillStyle = C.text; d.font = font(700, 24); d.fillText(fitText(d, k.name, bw - 80), bx, y);
      d.textAlign = "right"; d.fillText(`${Math.round(k.pct * 100)}%`, bx + bw, y); d.textAlign = "left";
      d.fillStyle = C.line; d.beginPath(); d.roundRect(bx, y + 10, bw, 10, 5); d.fill();
      d.fillStyle = club(k.id); d.beginPath(); d.roundRect(bx, y + 10, Math.max(10, bw * k.pct), 10, 5); d.fill();
    });
    if (r.foe) {
      const fy = y0 + CARD + 16;
      d.fillStyle = C.surface; d.strokeStyle = C.line; d.lineWidth = 2;
      d.beginPath(); d.roundRect(PAD, fy, W - 2 * PAD, 44, 12); d.fill(); d.stroke();
      d.fillStyle = v("--n"); d.beginPath(); d.arc(PAD + 24, fy + 22, 7, 0, 7); d.fill();
      d.fillStyle = C.muted; const foeHead = anti ? A.img : r.foe.f ? L.imgFoeF : L.imgFoeM;
      d.font = font(700, 18); d.fillText(foeHead, PAD + 42, fy + 29);
      const lx = PAD + 50 + d.measureText(foeHead).width;
      d.fillStyle = C.text; d.font = font(700, 22);
      d.fillText(fitText(d, `${r.foe.n} (${clubName(r.foe.c)}) · ${fmt(L.imgAgree, { pct: `${Math.round(r.foe.pct * 100)}%` })}`, W - PAD - 16 - lx), lx, fy + 30);
    }
    d.fillStyle = C.muted; d.font = font(400, 19);
    d.fillText(fitText(d, fmt(L.imgBasis, { n: r.count, name: lenName(state.len) }), W - 2 * PAD), PAD, y0 + CARD + FOE + 30);
    // footer
    if (gold) {
      const gf = d.createLinearGradient(0, H - FOOT, W, H);
      gf.addColorStop(0, "#9a6f12"); gf.addColorStop(0.45, "#f3d27a"); gf.addColorStop(0.6, "#e2b84e"); gf.addColorStop(1, "#9a6f12");
      d.fillStyle = gf;
    } else d.fillStyle = "#1d5fc4";
    d.fillRect(0, H - FOOT, W, FOOT);
    const mid = H - FOOT / 2 + 16;
    // the call and the address shrink together until they leave room for the logo
    const lh = 40, lw = logo ? Math.round(logo.width * lh / logo.height) : 0;
    const lead = `${L.imgCta} `, addr = document.documentElement.lang === "en" ? "sejmomat.pl" : "sejmomat.pl/kompas";
    let k = 1, leadW, addrW;
    for (; k > 0.5; k -= 0.04) {
      d.font = font(400, Math.round(34 * k)); leadW = d.measureText(lead).width;
      d.font = font(700, Math.round(46 * k)); addrW = d.measureText(addr).width;
      if (leadW + addrW <= W - 2 * PAD - lw - 32) break;
    }
    d.fillStyle = gold ? "#1a1408" : "#ffffff";
    d.font = font(400, Math.round(34 * k)); d.fillText(lead, PAD, mid);
    d.font = font(700, Math.round(46 * k)); d.fillText(addr, PAD + leadW, mid);
    if (logo && gold) {
      // the white wordmark turned dark for the gold footer
      const t = Object.assign(document.createElement("canvas"), { width: lw, height: lh }), td = t.getContext("2d");
      td.drawImage(logo, 0, 0, lw, lh); td.globalCompositeOperation = "source-in"; td.fillStyle = "#1a1408"; td.fillRect(0, 0, lw, lh);
      d.drawImage(t, W - PAD - lw, H - FOOT / 2 - lh / 2);
    } else if (logo) d.drawImage(logo, W - PAD - lw, H - FOOT / 2 - lh / 2, lw, lh);
    if (gold) {
      d.strokeStyle = "#d4af37"; d.lineWidth = 8; d.strokeRect(4, 4, W - 8, H - 8);
    }
    return new Promise((res) => c.toBlob(res, "image/png"));
  };

  // a share link opened in a tab already on this page: read it like a fresh visit
  addEventListener("hashchange", () => { if (/^#k=/.test(location.hash)) location.reload(); });

  // ---- start ----
  const use = (d) => {
    data = d;
    data.tiers = Object.fromEntries(Object.entries(d.tiers).map(([k, v]) => [Number(k), v]));
    idx.clear();
    data.questions.forEach((q, k) => idx.set(q.id, k));
  };
  const load = (src) => fetch(src).then((r) => (r.ok ? r.json() : Promise.reject(r.status)));
  const accountReady = location.hash.match(/^#k=/) ? Promise.resolve(null) : account.load();
  // the data a length needs: the long set's file once, the rest is in the main one (the long file holds it too)
  let longFile = null;
  const ready = (len) => {
    if (len !== LONG || data.long) return Promise.resolve();
    status.textContent = L.loadingLong;
    return (longFile ??= load(root.dataset.srcLong)).then((d) => { use(d); status.textContent = ""; })
      .catch((e) => { longFile = null; window.smTrack?.("kompas_load_error", { stage: "extended", error_type: "data" }); status.textContent = L.error; throw e; });
  };
  load(root.dataset.src).then((d) => {
    use(d);
    const m = location.hash.match(SM_LINKS.kompas.HASH);
    if (m) {
      return ready(parseInt(m[1], 10)).then(() => {
        const linked = decode(m[1]);
        if (linked) { state = linked; fromLink = true; results("shared"); return true; }
        return false;
      });
    }
    return false;
  }).then(async (shown) => {
    if (shown) { account.draw(); return; }
    try { state = { ...blank(), ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { state = blank(); }
    // the account's copy, when it is newer than this browser's (answered on another device); the page waits
    // for the account at most 2.5 s, else it opens on this browser's answers and the account catches up
    const acc = await Promise.race([accountReady, new Promise((r) => setTimeout(() => r("late"), 2500))]);
    const take = (a) => {
      const theirs = a && a.newer;
      // after "Zapisz przez Google" this browser's answers are the ones to keep, unless it has none
      const mine = Object.keys(state.answers || {}).length;
      const signedIn = a && a.ask === "zapisz";
      if (theirs && theirs.len && !data.tiers[theirs.len]) return false;   // a set this page does not have (yet)
      if (theirs && (signedIn ? !mine : (theirs.t || 0) > (state.t || 0))) {
        state = { ...blank(), ...theirs };
        try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* this visit only */ }
        return true;
      }
      return false;
    };
    if (acc !== "late") take(acc);
    if (state.len && !data.tiers[state.len]) state = blank();
    const wasAsking = !!state.asking && !fromLink && !!state.len && !state.done;   // reloaded on a question: go back to it
    start();
    // back from signing in: straight back to the answers or the result the reader left
    if (acc !== "late" && acc?.ask === "zapisz" && state.len) ready(state.len).then(() => (state.done ? results("saved") : ask()));
    else if (wasAsking) ready(state.len).then(() => { if (!state.done) ask(); });
    if (acc === "late") {
      accountReady.then((a) => {
        if (take(a) && body.querySelector(".kp-lengths")) start();   // still on the start screen: show the account's answers
        account.draw(); account.sync();
      });
    } else { account.draw(); account.sync(); }
  }).catch(() => {
    if (!data) window.smTrack?.("kompas_load_error", { stage: "initial", error_type: "data" });
    status.textContent = L.error;
  });
})();
