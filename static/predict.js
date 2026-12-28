// Predict a vote (templates/predict.html): a bill from the upcoming sitting, the MPs in office on the seating
// plan (static/chamber.js, dane/sala.json: each seat a figure in its club's colour, a dashed ring while not set),
// each one's vote set by a seat's menu, the brush (static/tools.js), a club or faction, or a quick start. Every change
// is listed and can be undone. Kept in the reader's browser (localStorage "sejmomat-przewidywania", by
// "<sitting>:<root print>") and in a share link (#p=<sitting>:<root>.<votes>, static/links.js), nothing sent. The
// result is a sentence and a bar with the majority's tick; once the bill's final vote is in the build
// (PRED.results), the real vote's bar, the result and the seats guessed right among those predicted, and the changes
// by club against it. With ?ramka=1 the page is a frame for other sites: the result and the hall alone.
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
  const el = SM.el;   // static/sm.js
  const Tl = window.SMTools;   // static/tools.js
  // strings used inside template literals, where pybabel does not find them
  const S = { name: gettext("Przewiduj głosowanie"), data: gettext("Dane: API Sejmu RP"), brush: gettext("Pędzel"), yes: gettext("za"), order: gettext("za : przeciw : wstrzymało się") };
  const store = {
    all() { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } },
    put(k, v) { try { const a = this.all(); a[k] = v; localStorage.setItem(KEY, JSON.stringify(a)); return true; } catch (e) { /* private mode */ } },
  };

  const pickItem = box.querySelector("#pred-item"), pickRule = box.querySelector("#pred-rule"), out = box.querySelector("#pred-out");
  // an item is a bill at a sitting ("71:3150"): the list grouped by sitting, the finished one marked
  const keyOf = SM_LINKS.predict.key;
  for (const s of [...new Set(PRED.items.map((it) => it.sitting))]) {
    const done = PRED.items.find((it) => it.sitting === s).done;
    const grp = el("optgroup", { label: `${s}. ${L.sitting} · ${done ? L.doneTag : L.nextTag}` });
    for (const it of PRED.items.filter((x) => x.sitting === s)) {
      grp.append(el("option", { value: keyOf(it), textContent: `${L.point} ${it.n} · ${it.title}`.slice(0, 140) }));
    }
    pickItem.append(grp);
  }
  for (const [k, v] of Object.entries(L.rules)) pickRule.append(el("option", { value: k, textContent: v }));

  let plan, ids, clubOf, state, chamber, item, group = "", fromLink = false, showActual = false, actual = null, clubs = [];
  const undo = Tl.undoStack();
  const factionOf = (mp) => { const f = FACT.of[mp]; return f && f[0] === clubOf.get(mp) ? f[1] : null; };
  const clubName = (c) => c === "niez." ? L.indep : (CLUB[c] || c);
  const nameOf = (mp) => plan.mps[mp][0];

  // the votes as text, one character per MP in id order, run-length coded ("Y155N147?158"; static/links.js)
  const encode = () => SM_LINKS.predict.encode(ids.map((mp) => state.get(mp)));
  const decode = (txt) => SM_LINKS.predict.decode(txt, ids.length);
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

  const tally = (map = state) => {
    const t = { Y: 0, N: 0, A: 0, X: 0, "?": 0 };
    for (const mp of ids) t[map.get(mp) || "X"] += 1;
    return t;
  };
  const passes = (t, rule) => rule === "ABSOLUTE_MAJORITY" ? t.Y > t.N + t.A
    : rule === "THREE_FIFTHS" ? t.Y + t.N + t.A >= 230 && t.Y * 5 >= (t.Y + t.N + t.A) * 3
    : t.Y > t.N;
  const needFor = (t, rule) => rule === "ABSOLUTE_MAJORITY" ? t.N + t.A + 1
    : rule === "THREE_FIFTHS" ? Math.ceil((t.Y + t.N + t.A) * 3 / 5) : t.N + 1;

  const members = (key) => key.startsWith("f:") ? ids.filter((mp) => factionOf(mp) === key.slice(2))
    : key ? ids.filter((mp) => clubOf.get(mp) === key.slice(2)) : [];
  // every change goes through here: the state before it kept for "Cofnij", with a line for the list of changes
  const change = (label, fn) => {
    const before = new Map(state);
    fn();
    if (ids.some((mp) => before.get(mp) !== state.get(mp))) undo.push(label, before);
    fromLink = false; save(); draw();
  };
  const stepBack = () => {
    const s = undo.pop();
    if (!s) return;
    for (const [mp, c] of s.before) state.set(mp, c);
    fromLink = false; save(); draw();
  };
  const groupName = (key) => key.startsWith("f:") ? `${L.faction} ${FACT.names[key.slice(2)] || key.slice(2)}` : clubName(key.slice(2));
  const quick = (label, fn) => () => change(label, () => { for (const mp of ids) state.set(mp, fn(mp)); });
  const resetAll = quick(L.resetAll, () => "?");

  // ---- the page's parts, built once ----
  const result = el("div", { className: "tool-result" });
  const check = el("div");
  const diff = el("div");
  const list = el("div", { className: "tool-changes" });
  const table = el("div", { className: "sim-table" });
  const titleBox = el("p", { className: "sim-title" });
  const aiBox = el("div", { className: "pred-aibox" });
  const linkNote = el("div", { className: "pred-linknote" });
  const hallBox = el("div");
  const brush = Tl.brush(box, { extra: ["?", L.unset] });
  let sharing = null;

  const longWord = (c) => (c === "?" ? L.unset : L.long[c]);
  const readySentence = () => {
    const t = tally(), rule = pickRule.value, ok = passes(t, rule);
    const head = SM.fill(gettext("Mój typ w Sejmomacie: {title} ({s}. posiedzenie, pkt {n})"), { title: item.title, s: item.sitting, n: item.n });
    const counts = SM.fill(gettext("{y} za, {n} przeciw, {a} wstrzymało się"), { y: t.Y, n: t.N, a: t.A });
    let text = `${head}: ${ok ? L.passed : L.failed}, ${counts}.`;
    const r = PRED.results[keyOf(item)];
    if (r && actual) {
      const realPass = SM_VOTES.passed({ yes: r.yes, no: r.no, abstain: r.abstain, majorityType: r.rule, majorityVotes: r.need });
      const then = SM.fill(gettext("Naprawdę: {word}, {y} za, {n} przeciw. Trafione miejsca: {hit} z {set}."), { word: realPass ? L.passed : L.failed, y: r.yes, n: r.no, ...hits() });
      text += ` ${then}`;
    }
    return text;
  };
  const hits = () => {
    const set = ids.filter((mp) => state.get(mp) !== "?").length;
    return { hit: actual ? ids.filter((mp) => state.get(mp) !== "?" && actual.ballots.get(mp) === state.get(mp)).length : 0, set };
  };
  const barRows = () => {
    const t = tally(), rule = pickRule.value, rows = [];
    const r = PRED.results[keyOf(item)];
    if (r && actual) {
      const tr = tally(actual.ballots);
      rows.push({ label: gettext("Naprawdę"), t: tr, need: r.need || needFor(tr, r.rule), note: SM.fill(gettext("{y} : {n}, próg {need}"), { y: r.yes, n: r.no, need: r.need || needFor(tr, r.rule) }) });
    }
    rows.push({ label: gettext("Twój typ"), t, need: needFor(t, rule), mine: true, note: SM.fill(gettext("{y} : {n}, próg {need}"), { y: t.Y, n: t.N, need: needFor(t, rule) }) });
    return rows;
  };

  const build = () => {
    const select = el("select", { "aria-label": L.pickGroup, onchange: (e) => { group = e.target.value; chamber.light(members(group)); } },
      el("option", { value: "", textContent: L.pickGroup }),
      clubs.map((c) => el("option", { value: `c:${c}`, textContent: clubName(c) })),
      [...new Set(ids.map(factionOf).filter(Boolean))].map((f) => el("option", { value: `f:${f}`, textContent: `${L.faction} ${FACT.names[f] || f}` })));
    const setGroup = (code) => change(`${groupName(group)}: ${longWord(code)}`, () => { for (const mp of members(group)) state.set(mp, code); });
    const toolbar = el("div", { className: "chamber-toolbar" }, select,
      ["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, onclick: () => setGroup(k) }, el("i", { className: `vfig ${k}` }), L[k])),
      el("button", { type: "button", onclick: () => setGroup("?") }, L.clear));
    const legend = el("div", { className: "chamber-legend" },
      ["Y", "N", "A", "X"].map((k) => el("span", {}, el("i", { className: `vfig ${k}` }), L[k])),
      el("span", { className: "tool-unset-key" }, el("i"), L.unset));
    const moves = el("div", { className: "pred-actions" },
      el("button", { type: "button", className: "btn2", onclick: quick(L.coalition, (mp) => COALITION.has(clubOf.get(mp)) ? "Y" : clubOf.get(mp) === "niez." ? "?" : "N") }, L.coalition),
      el("button", { type: "button", className: "btn2", onclick: quick(L.allYes, () => "Y") }, L.allYes),
      el("button", { type: "button", className: "btn2", onclick: resetAll }, L.resetAll));
    sharing = Tl.share({
      feature: "prediction", title: () => document.title,
      link: () => Tl.pageUrl(`p=${keyOf(item)}.${encode()}`), sentence: readySentence,
      cite: () => SM.fill(gettext("Sejmomat, „Przewiduj głosowanie”: {title}, {s}. posiedzenie Sejmu, pkt {n}. {url} (dostęp: {today})."),
        { title: item.title, s: item.sitting, n: item.n, url: Tl.pageUrl(`p=${keyOf(item)}.${encode()}`), today: Tl.today() }),
      frame: () => Tl.frameCode(`p=${keyOf(item)}.${encode()}`, `Sejmomat: ${S.name} ${item.sitting}, ${L.point} ${item.n}`),
      file: () => `sejmomat-przewiduj-${item.sitting}-${item.root}`,
      card: () => ({ kicker: `${S.name} · Sejmomat`, title: `${item.sitting}. ${L.sitting}, ${L.point} ${item.n}: ${item.title}`,
        plan, state, colour: (mp) => SM_CLUBS.COLOURS.light[SM_CLUBS.colourKey(clubOf.get(mp))] || "#888",
        bars: barRows(), sentence: readySentence(), link: `${location.host}${location.pathname}` }),
    });
    const src = el("p", { className: "tool-embed-src" }, el("a", { href: Tl.pageUrl(""), target: "_blank", rel: "noopener" }, `Sejmomat · ${S.name}`), ` · ${S.data}`);
    out.replaceChildren(titleBox, aiBox, linkNote,
      el("div", { className: "tool-stage" },
        el("div", { className: "tool-stage-hall" },
          el("p", { className: "tool-hint" }, gettext("Twój typ: figura to głos posła, kolor to jego klub. Przerywane kółko: jeszcze bez typu.")),
          toolbar, hallBox, legend),
        el("div", { className: "tool-stage-panel" }, result, check, diff, moves, brush.node, list)),
      el("details", { className: "tool-fold" }, el("summary", {}, gettext("Kluby: dokładne liczby")), table),
      sharing.node, src);
    chamber = window.SejmChamber(hallBox, plan, {
      state, voters: ids, readonly: Tl.embedded, labels: { ...L, reset: L.reset },
      colour: (mp) => SM_CLUBS.colourVar(clubOf.get(mp)),
      info: (mp) => ({ name: nameOf(mp), club: clubName(clubOf.get(mp)), clubId: clubOf.get(mp), extra: FACT.names[factionOf(mp)] || "" }),
      onSet: (mp, code) => change(`${nameOf(mp)}: ${longWord(code || "?")}`, () => state.set(mp, code || "?")),
      brush: () => brush.get(),
      onBrush: (mps, code) => change(`${S.brush}: ${longWord(code)} (${mps.length})`, () => { for (const mp of mps) state.set(mp, code === "R" ? "?" : code); }),
    });
  };

  const drawChanges = () => {
    const steps = undo.list().reverse();
    if (!steps.length) { list.replaceChildren(el("p", { className: "muted tool-sub" }, gettext("Twoje zmiany pojawią się tutaj. Każdą można cofnąć."))); return; }
    list.replaceChildren(
      el("div", { className: "tool-changes-head" },
        el("b", {}, gettext("Twoje zmiany")), el("span", { className: "muted" }, SM.count(steps.length, [gettext("{n} krok"), gettext("{n} kroki"), gettext("{n} kroków")])),
        el("button", { type: "button", className: "btn2", onclick: stepBack }, gettext("Cofnij")),
        el("button", { type: "button", className: "btn2", onclick: resetAll }, L.resetAll)),
      el("ol", { className: "tool-steps" }, steps.slice(0, 12).map((s) => el("li", {}, s.label))),
      steps.length > 12 ? el("p", { className: "muted tool-sub" }, SM.fill(gettext("i jeszcze {n} wcześniejszych"), { n: steps.length - 12 })) : null);
  };

  const drawTable = () => {
    const cols = ["Y", "A", "N", "X", "?"];
    const rows = clubs.map((club) => {
      const ct = { Y: 0, N: 0, A: 0, X: 0, "?": 0 };
      for (const mp of ids) if (clubOf.get(mp) === club) ct[state.get(mp)] += 1;
      return { club, ct };
    });
    const widths = cols.map((k) => Math.max(4, ...rows.map((r) => r.ct[k])));
    table.replaceChildren(el("div", { className: "vt sim-vt pred-vt", role: "table", "aria-label": gettext("Twój typ według klubów"),
      style: `--vt:${widths.map((w) => `minmax(var(--vmin),${w}fr)`).join(" ")}` },
      el("div", { className: "vt-r hd", role: "row" }, el("span", { role: "columnheader" }, gettext("Klub lub koło")),
        cols.map((k) => el("span", { role: "columnheader" }, k === "?" ? null : el("i", { className: `vfig ${k}` }), el("em", { className: "vt-l" }, longWord(k)), el("em", { className: "vt-s" }, k === "?" ? L.unset : L[k])))),
      rows.map(({ club, ct }) => el("div", { className: "vt-r", role: "row", style: `--kc:${SM_CLUBS.colourVar(club)}` },
        el("span", { className: "vt-n", role: "rowheader" }, SM.clubLogo(club), el("span", {}, clubName(club))),
        cols.map((k) => el("span", { className: `vt-c ${k === "?" ? "U" : k}`, role: "cell" }, el("b", {}, String(ct[k])),
          el("span", { className: "vt-f" }, Array.from({ length: ct[k] }, () => el("i")))))))));
  };

  const draw = () => {
    const t = tally(), rule = pickRule.value, ok = passes(t, rule), set = ids.length - t["?"], need = needFor(t, rule);
    titleBox.replaceChildren(el("b", {}, `${item.sitting}. ${L.sitting}, ${L.point} ${item.n}`), ` · ${item.title}`,
      item.prints?.length ? el("span", { className: "muted" }, ` · ${L.print} ${item.prints.join(", ")}`) : null);
    aiBox.replaceChildren(item.ai ? el("details", { className: "pred-ai" },
      el("summary", {}, L.summary, " ", el("span", { className: "ai-mark" }, gettext("napisane przez AI"))),
      el("p", {}, item.ai), el("p", { className: "muted" }, gettext("Streszczenie napisane przez AI na podstawie projektu, bez ludzkiej weryfikacji."))) : "");
    linkNote.replaceChildren(fromLink ? el("p", { className: "muted" }, L.fromLink) : "");
    result.replaceChildren(
      el("div", { className: `pred-result sim-result ${set ? (ok ? "pass" : "fail") : ""}` },
        set ? el("span", { className: `badge ${ok ? "adopted" : "rejected"}` }, ok ? L.passed : L.failed) : el("span", { className: "badge neutral" }, L.unset),
        // the tally as "for : against : abstained" (tools/check_pages.js reads it from a share link)
        " ", el("b", {}, `${t.Y} : ${t.N} : ${t.A}`), el("span", { className: "muted" }, ` (${S.order})`),
        el("br"),
        el("span", { className: "muted" }, `${L.X} ${t.X}${t["?"] ? ` · ${L.unset} ${t["?"]}` : ""} · ${L.need} `),
        el("b", {}, `${need} ${SM.plural(need, L.voteForms)}`), el("span", { className: "muted" }, ` ${S.yes} (${L.rules[rule]})`)),
      Tl.bars(barRows()),
      el("p", { className: "tool-hint" }, gettext("Kreska na pasku: ile głosów „za” potrzeba przy tej większości.")));
    if (actual) {
      // the real vote: its result and the seats the prediction got right, among those predicted
      const r = PRED.results[keyOf(item)];   // as the Sejm decided, from its own counts and rule
      const realPass = SM_VOTES.passed({ yes: r.yes, no: r.no, abstain: r.abstain, majorityType: r.rule, majorityVotes: r.need });
      const { hit } = hits();
      check.replaceChildren(el("div", { className: "pred-check" },
        el("b", {}, `${L.actual}: `), `${realPass ? L.passed : L.failed} ${r.yes} : ${r.no} : ${r.abstain}`,
        el("span", { className: "muted" }, ` · ${r.date} · ${r.topic}`), el("br"),
        set ? el("b", {}, realPass === ok ? L.rightResult : L.wrongResult) : null,
        set ? ` · ${L.hit}: ${hit} ${L.of} ${set} (${Math.round(hit / set * 100)}%)` : "",
        el("br"),
        el("button", { type: "button", className: "btn2", onclick: () => { showActual = !showActual; draw(); } }, showActual ? L.showMine : L.showActual)));
      // the changes by club, the real vote taken as the start (an MP not in its ballots as not voting)
      const real = new Map(ids.map((mp) => [mp, actual.ballots.get(mp) || "X"]));
      diff.replaceChildren(Tl.byClub(clubs, real, new Map(ids.map((mp) => [mp, state.get(mp)])), clubOf, clubName) || "");
    } else { check.replaceChildren(); diff.replaceChildren(); }
    drawChanges();
    drawTable();
    if (showActual && actual) {
      const real = new Map(ids.map((mp) => [mp, actual.ballots.get(mp) || "X"]));
      chamber.light(null);
      const keep = new Map(state);
      for (const [mp, c] of real) state.set(mp, c);
      chamber.update();
      for (const [mp, c] of keep) state.set(mp, c);   // the prediction stays as it is
    } else chamber.update();
    sharing.refresh();
    bar.set("undo", undo.size > 0);
    bar.set("clear", set > 0);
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
    undo.clear();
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

  const bar = Tl.bar({ undo: stepBack, clear: resetAll, share: () => sharing?.quick(document.querySelector("[data-tool-act=share]")) });
  (async () => {
    try {
      plan = await (await fetch(`${base}dane/sala.json`)).json();
    } catch (e) { out.replaceChildren(el("p", { className: "muted", textContent: "—" })); return; }
    ids = Object.keys(plan.mps).map(Number).filter((mp) => plan.seats.some((s) => s[2] === mp || s[2] === String(mp))).sort((a, b) => a - b);
    clubOf = new Map(ids.map((mp) => [mp, plan.mps[mp][1] || "niez."]));
    clubs = [...new Set(clubOf.values())].sort((a, b) => members(`c:${b}`).length - members(`c:${a}`).length || a.localeCompare(b));
    state = new Map(ids.map((mp) => [mp, "?"]));
    item = PRED.items[0];
    build();
    const m = location.hash.match(SM_LINKS.predict.HASH) || location.hash.match(/^#p=([^.]+)$/);   // the agenda's links name only the bill
    pickItem.addEventListener("change", () => { history.replaceState(null, "", `${location.pathname}${location.search}`); store.put("_last", pickItem.value); choose(pickItem.value); });
    pickRule.addEventListener("change", () => { save(); draw(); });
    // from a link, else the bill last predicted (if still on the agenda), else the first
    const last = store.all()._last;
    const first = PRED.items.find((x) => !x.done) || PRED.items[0];
    const start = m ? decodeURIComponent(m[1]) : PRED.items.some((x) => keyOf(x) === last) ? last : keyOf(first);
    choose(start, m?.[2] ? decodeURIComponent(m[2]) : null);
  })();
})();
