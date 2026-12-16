// Predict a vote (templates/predict.html): a bill from the upcoming sitting, the MPs in office on the seating
// plan (static/chamber.js, dane/sala.json), each one's vote set by club, faction or seat. Kept in the reader's
// browser (localStorage "sejmomat-przewidywania", by "<sitting>:<root print>") and in a share link
// (#p=<sitting>:<root>.<votes>), nothing sent. Once the bill's final vote is in the build (PRED.results), the prediction
// is set against it: the result, and the seats guessed right among those predicted.
(() => {
  const box = document.getElementById("pred");
  if (!box) return;
  const PRED = JSON.parse(document.getElementById("pred-data").textContent);
  const L = JSON.parse(box.dataset.labels);
  const base = box.dataset.site, root = box.dataset.root;
  const CLUB = JSON.parse(box.dataset.clubs || "{}");
  const FACT = JSON.parse(box.dataset.factions || '{"of": {}, "names": {}}');
  const COALITION = new Set(SM_CLUBS.COALITION);
  const KEY = "sejmomat-przewidywania";
  const CODES = "YNAX?";
  const el = SM.el;   // static/sm.js
  const store = {
    all() { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } },
    put(k, v) { try { const a = this.all(); a[k] = v; localStorage.setItem(KEY, JSON.stringify(a)); return true; } catch (e) { /* private mode */ } },
  };

  const pickItem = box.querySelector("#pred-item"), pickRule = box.querySelector("#pred-rule"), out = box.querySelector("#pred-out");
  // an item is a bill at a sitting ("71:3150"): the list grouped by sitting, the finished one marked
  const keyOf = (it) => `${it.sitting}:${it.root}`;
  for (const s of [...new Set(PRED.items.map((it) => it.sitting))]) {
    const done = PRED.items.find((it) => it.sitting === s).done;
    const grp = el("optgroup", { label: `${s}. ${L.sitting} · ${done ? L.doneTag : L.nextTag}` });
    for (const it of PRED.items.filter((x) => x.sitting === s)) {
      grp.append(el("option", { value: keyOf(it), textContent: `${L.point} ${it.n} · ${it.title}`.slice(0, 140) }));
    }
    pickItem.append(grp);
  }
  for (const [k, v] of Object.entries(L.rules)) pickRule.append(el("option", { value: k, textContent: v }));

  let plan, ids, clubOf, state, chamber, chamberWrap, item, group = "", fromLink = false, showActual = false, actual = null;
  const factionOf = (mp) => { const f = FACT.of[mp]; return f && f[0] === clubOf.get(mp) ? f[1] : null; };
  const clubName = (c) => c === "niez." ? L.indep : (CLUB[c] || c);

  // the votes as text, one character per MP in id order, run-length coded ("Y155N147?158")
  const encode = () => ids.map((mp) => state.get(mp)).join("").replace(/(.)\1*/g, (m, c) => c + (m.length > 1 ? m.length : ""));
  const decode = (txt) => {
    const seq = [];
    for (const [, c, n] of txt.matchAll(/([YNAX?])(\d*)/g)) for (let i = 0; i < (n ? Number(n) : 1); i++) seq.push(c);
    return seq.length === ids.length ? seq : null;
  };
  const save = () => {
    if (!item) return;
    const key = keyOf(item), prev = store.all()[key], v = encode(), rule = pickRule.value;
    if (prev?.v === v && prev.rule === rule) return;
    const saved = store.put(key, { v, rule, at: Date.now() });
    store.put("_last", key);
    if (saved && !item.done && [...state.values()].some((code) => code !== "?")) {
      window.smTrack?.("prediction_saved", { save_type: prev ? "update" : "new", mode: "local" });
    }
  };

  // Polish plural of "głos" (1 głos, 2-4 głosy, 5+ głosów; 12-14 głosów)
  const forms = (n) => { const f = L.voteForms || [L.votesShort, L.votesShort, L.votesShort];
    return n === 1 ? f[0] : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? f[1] : f[2]; };
  const tally = () => {
    const t = { Y: 0, N: 0, A: 0, X: 0, "?": 0 };
    for (const mp of ids) t[state.get(mp)] += 1;
    return t;
  };
  const passes = (t, rule) => rule === "ABSOLUTE_MAJORITY" ? t.Y > t.N + t.A
    : rule === "THREE_FIFTHS" ? t.Y + t.N + t.A >= 230 && t.Y * 5 >= (t.Y + t.N + t.A) * 3
    : t.Y > t.N;
  const needFor = (t, rule) => rule === "ABSOLUTE_MAJORITY" ? t.N + t.A + 1
    : rule === "THREE_FIFTHS" ? Math.ceil((t.Y + t.N + t.A) * 3 / 5) : t.N + 1;

  const members = (key) => key.startsWith("f:") ? ids.filter((mp) => factionOf(mp) === key.slice(2))
    : key ? ids.filter((mp) => clubOf.get(mp) === key.slice(2)) : [];
  const changed = () => { fromLink = false; save(); draw(); };

  const buildChamber = () => {
    const clubs = [...new Set(clubOf.values())].sort((a, b) => members(`c:${b}`).length - members(`c:${a}`).length);
    const facs = [...new Set(ids.map(factionOf).filter(Boolean))];
    const select = el("select", { "aria-label": L.pickGroup, onchange: (e) => { group = e.target.value; chamber.light(members(group)); } },
      el("option", { value: "", textContent: L.pickGroup }),
      ...clubs.map((c) => el("option", { value: `c:${c}`, textContent: clubName(c) })),
      ...facs.map((f) => el("option", { value: `f:${f}`, textContent: `${L.faction} ${FACT.names[f] || f}` })));
    const setGroup = (code) => { for (const mp of members(group)) state.set(mp, code); changed(); };
    const quick = (fn) => () => { for (const mp of ids) state.set(mp, fn(mp)); changed(); };
    const host = el("div");
    chamberWrap = el("div", {},
      el("div", { className: "chamber-toolbar" }, select,
        ...["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, textContent: L[k], onclick: () => setGroup(k) })),
        el("button", { type: "button", textContent: L.clear, onclick: () => setGroup("?") })),
      host,
      el("div", { className: "chamber-legend" }, ...["Y", "N", "A", "X"].map((k) =>
        el("span", {}, el("i", { style: `background:${k === "X" ? "color-mix(in srgb, var(--x) 45%, var(--surface))" : `var(--${k.toLowerCase()})`}` }), L[k])),
        el("span", {}, el("i", { style: "border:1px dashed var(--x)" }), L.unset), el("span", { textContent: L.chamberHint })),
      el("div", { className: "pred-actions" },
        el("button", { type: "button", className: "btn2", textContent: L.coalition, onclick: quick((mp) => COALITION.has(clubOf.get(mp)) ? "Y" : clubOf.get(mp) === "niez." ? "?" : "N") }),
        el("button", { type: "button", className: "btn2", textContent: L.allYes, onclick: quick(() => "Y") }),
        el("button", { type: "button", className: "btn2", textContent: L.resetAll, onclick: quick(() => "?") }),
        el("button", { type: "button", className: "btn2", textContent: L.share, onclick: share })));
    chamber = window.SejmChamber(host, plan, {
      state, voters: ids, labels: { ...L, reset: L.reset },
      info: (mp) => ({ name: plan.mps[mp][0], club: clubName(clubOf.get(mp)), clubId: clubOf.get(mp), extra: FACT.names[factionOf(mp)] || "" }),
      onSet: (mp, code) => { state.set(mp, code || "?"); changed(); },
    });
  };

  async function share(e) {
    const url = `${location.origin}${location.pathname}#p=${keyOf(item)}.${encode()}`;
    const native = navigator.share && matchMedia("(pointer: coarse)").matches;
    const info = { feature: "prediction", method: native ? "native" : "link" };
    window.smTrack?.("share_intent", info);
    try {
      if (native) await navigator.share({ url, title: document.title });
      else { await navigator.clipboard.writeText(url); e.target.textContent = L.copied; setTimeout(() => { e.target.textContent = L.share; }, 1600); }
      window.smTrack?.("share_result", { ...info, status: "success" });
    } catch (err) {
      window.smTrack?.("share_result", { ...info, status: err.name === "AbortError" ? "cancelled" : "error" });
    }
  }

  const draw = () => {
    const t = tally(), rule = pickRule.value, ok = passes(t, rule), set = ids.length - t["?"];
    const bar = el("div", { className: "bar" }, ...["Y", "N", "A", "X"].map((k) => el("span", { className: k, style: `width:${t[k] / ids.length * 100}%` })));
    const kids = [];
    if (item.ai) kids.push(el("details", { className: "pred-ai" }, el("summary", { textContent: L.summary }), el("p", { textContent: item.ai })));
    if (fromLink) kids.push(el("p", { className: "muted", textContent: L.fromLink }));
    kids.push(el("div", { className: `pred-result ${set ? (ok ? "pass" : "fail") : ""}` },
      set ? el("b", { className: "res", textContent: ok ? L.passed : L.failed }) : el("b", { textContent: L.unset }),
      ` ${t.Y} : ${t.N} : ${t.A}`,
      el("span", { className: "muted", textContent: ` · ${L.X} ${t.X}${t["?"] ? ` · ${L.unset} ${t["?"]}` : ""} · ${L.need} ${needFor(t, rule)} ${forms(needFor(t, rule))}` }),
      bar));
    if (actual) {
      // the real vote: its result and the seats the prediction got right, among those predicted
      const real = actual.ballots, hit = ids.filter((mp) => state.get(mp) !== "?" && real.get(mp) === state.get(mp)).length;
      const r = PRED.results[keyOf(item)];   // as the Sejm decided, from its own counts and rule
      const realPass = SM_VOTES.passed({ yes: r.yes, no: r.no, abstain: r.abstain, majorityType: r.rule, majorityVotes: r.need });
      kids.push(el("div", { className: "pred-check" },
        el("b", { textContent: `${L.actual}: ` }), `${realPass ? L.passed : L.failed} ${r.yes} : ${r.no} : ${r.abstain}`,
        el("span", { className: "muted", textContent: ` · ${r.date} · ${r.topic}` }), el("br"),
        el("b", { textContent: set ? (realPass === ok ? L.rightResult : L.wrongResult) : "" }),
        set ? ` · ${L.hit}: ${hit} ${L.of} ${set} (${Math.round(hit / set * 100)}%)` : "",
        el("br"),
        el("button", { type: "button", className: "btn2", textContent: showActual ? L.showMine : L.showActual,
          onclick: () => { showActual = !showActual; draw(); } })));
    }
    out.replaceChildren(...kids, chamberWrap);
    if (showActual && actual) {
      const real = new Map(ids.map((mp) => [mp, actual.ballots.get(mp) || "X"]));
      chamber.light(null);
      const keep = new Map(state);
      for (const [mp, c] of real) state.set(mp, c);
      chamber.update();
      for (const [mp, c] of keep) state.set(mp, c);   // the prediction stays as it is
    } else chamber.update();
  };

  const choose = async (rootKey, linked) => {
    item = PRED.items.find((x) => keyOf(x) === rootKey) || PRED.items.find((x) => !x.done) || PRED.items[0];
    pickItem.value = keyOf(item);
    const saved = store.all()[keyOf(item)];
    pickRule.value = saved?.rule || item.rule;
    state.clear();
    const seq = linked ? decode(linked) : saved ? decode(saved.v) : null;
    ids.forEach((mp, i) => state.set(mp, seq ? seq[i] : "?"));
    fromLink = !!linked;
    showActual = false;
    actual = null;
    const r = PRED.results[keyOf(item)];
    if (r) {
      try {
        const ballots = await (await fetch(`${base}dane/glosy/${r.s}.json`)).json();
        const m = new Map();
        for (const groups of Object.values(ballots[r.n] || {})) for (const k of "YNAX") for (const mp of groups[k] || []) m.set(mp, k);
        actual = { ballots: m };
      } catch (e) { actual = null; window.smTrack?.("data_load_error", { feature: "prediction", error_type: "data" }); }
    }
    group = "";
    chamber.light(null);
    draw();
    if (saved && !linked && actual && [...state.values()].some((code) => code !== "?")) {
      window.smTrack?.("prediction_result_view", { entry_point: "revisit" });
    }
  };

  (async () => {
    try {
      plan = await (await fetch(`${base}dane/sala.json`)).json();
    } catch (e) { out.replaceChildren(el("p", { className: "muted", textContent: "—" })); return; }
    ids = Object.keys(plan.mps).map(Number).filter((mp) => plan.seats.some((s) => s[2] === mp || s[2] === String(mp))).sort((a, b) => a - b);
    clubOf = new Map(ids.map((mp) => [mp, plan.mps[mp][1] || "niez."]));
    state = new Map(ids.map((mp) => [mp, "?"]));
    buildChamber();
    const m = location.hash.match(/^#p=([^.]+)\.(.+)$/);
    pickItem.addEventListener("change", () => { history.replaceState(null, "", location.pathname); store.put("_last", pickItem.value); choose(pickItem.value); });
    pickRule.addEventListener("change", () => { save(); draw(); });
    // from a link, else the bill last predicted (if still on the agenda), else the first
    const last = store.all()._last;
    const first = PRED.items.find((x) => !x.done) || PRED.items[0];
    const start = m ? decodeURIComponent(m[1]) : PRED.items.some((x) => keyOf(x) === last) ? last : keyOf(first);
    choose(start, m ? decodeURIComponent(m[2]) : null);
  })();
})();
