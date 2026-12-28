// "Co gdyby?" simulator (templates/absences.html): a vote's ballots from dane/glosy/<sitting>.json on the hall
// (static/chamber.js: each seat its MP's vote as a figure in the club's colour), changed by a seat's menu, the brush
// (static/tools.js) or a club's or faction's row, and quick moves: the absent voting with their club, only the
// losing side's absent, those in the hall. The result is worked out under the vote's own rule (sejmomat/absences.py:
// simple majority, absolute, statutory) and shown as a sentence, two bars with the majority's tick (the real vote and
// the reader's hall) and the changes by club; every change is listed and can be undone. MPs who could not vote
// (data/cannot_vote.json) stay as they are. The vote, and the votes set by hand, are kept in the address
// (static/links.js gdyby: #67-67 or #67-67.<votes>). With ?ramka=1 the page is a frame for other sites: the result
// and the hall alone.
(() => {
  const box = document.getElementById("sim");
  if (!box) return;
  const VOTES = JSON.parse(document.getElementById("sim-data").textContent);
  const L = JSON.parse(box.dataset.labels);
  const base = box.dataset.site, root = box.dataset.root;
  const CLUB = JSON.parse(box.dataset.clubs || "{}");
  // factions within clubs by party (data/parties.json): MP -> [club, key]; key -> name. Counted only while
  // the MP votes with that club
  const FACT = JSON.parse(box.dataset.factions || '{"of": {}, "names": {}}');
  const factionOf = (mp, club) => { const f = FACT.of[mp]; return f && f[0] === club ? f[1] : null; };
  const pickedFaction = new Map();   // club -> faction key chosen in its row ("" the whole club), kept across redraws
  const CYCLE = { Y: "N", N: "A", A: "X", X: "Y" };
  const el = SM.el;   // static/sm.js
  const Tl = window.SMTools;   // static/tools.js
  // strings used inside template literals, where pybabel does not find them
  const S = { sitting: gettext("posiedzenie"), voteNo: gettext("głosowanie nr"), name: gettext("Co gdyby?"), data: gettext("Dane: API Sejmu RP"), restore: gettext("Przywróć ten głos") };
  const cache = new Map();
  // a failed load is forgotten, so the next try fetches again
  const get = (url) => cache.get(url) || cache.set(url, fetch(url).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }).catch((e) => { cache.delete(url); throw e; })).get(url);

  const pick = box.querySelector("#sim-vote");
  const out = box.querySelector("#sim-out");
  for (const v of VOTES) pick.append(el("option", { value: `${v.s}-${v.n}`, textContent: `${v.date.slice(0, 10)} · ${v.s}-${v.n} · ${v.short || v.topic || v.title}`.slice(0, 120) }));

  let vote, now, was, clubOf, names, ids;   // the vote, MP -> choice now, MP -> choice cast, MP -> club, MPs in id order
  let plan, chamber, group = "", clubs = [];   // the seating plan, the chamber (static/chamber.js), its toolbar's pick
  const open = new Set();               // clubs whose MPs are shown: kept open across redraws
  const undo = Tl.undoStack();
  let parts = null;                     // the vote's page parts, built once per vote (see build)
  let showAll = false;                  // the list of changes past its first 40

  // the vote rule (static/votes.js, from sejmomat/votes.py) with these numbers
  const passed = (y, n, a) => SM_VOTES.passes(y, n, a, vote.rule, vote.need);
  const tally = (map) => {
    const t = { Y: 0, N: 0, A: 0, X: 0 };
    for (const c of map.values()) t[c] += 1;
    return t;
  };
  // the votes "za" the rule needs with these numbers: one more than against (simple), than against and abstaining
  // (absolute), or the fixed number (statutory)
  const need = (t) => vote.rule === "SIMPLE_MAJORITY" ? t.N + 1 : vote.rule === "ABSOLUTE_MAJORITY" ? t.N + t.A + 1 : vote.need;
  // votes still needed to turn it: each MP moving across shifts a simple or absolute majority by two
  const short = (t) => {
    const m = SM_VOTES.margin(t.Y, t.N, t.A, vote.rule, vote.need);
    if (vote.rule === "STATUTORY_MAJORITY") return m > 0 ? m : 1 - m;
    return m > 0 ? Math.ceil(m / 2) : Math.floor(-m / 2) + 1;
  };
  // what passing or failing means for this vote ("Poprawka Senatu odrzucona"), from the build (votes.outcome)
  const word = (ok) => (vote.words ? vote.words[ok ? 0 : 1] : ok ? L.passed : L.failed);
  const clubLine = (club) => {   // the club's choice among those who voted, as cast
    const t = { Y: 0, N: 0, A: 0 };
    for (const [mp, c] of was) if (clubOf.get(mp) === club && c !== "X") t[c] += 1;
    const best = Object.entries(t).sort((x, y) => y[1] - x[1])[0];
    return best && best[1] ? best[0] : null;
  };
  const why = (mp) => vote.cannot.includes(mp) ? "cannot" : vote.hall.includes(mp) ? "hall" : (vote.left || []).includes(mp) ? "left" : "absent";
  const locked = (mp) => why(mp) === "cannot" && was.get(mp) === "X";
  const clubName = (c) => (c === "niez." ? L.indep : (CLUB[c] || c));
  const changedCount = () => [...now].filter(([mp, c]) => c !== was.get(mp)).length;

  // every change goes through here: the state before it kept for "Cofnij"
  const change = (label, fn, type) => {
    const before = new Map(now);
    fn();
    if ([...now].some(([mp, c]) => before.get(mp) !== c)) undo.push(label, before);
    draw(type);
  };

  const move = (which) => change(which, () => {
    const t0 = tally(was), won = passed(t0.Y, t0.N, t0.A);
    for (const [mp, c] of was) {
      if (c !== "X" || why(mp) === "cannot" || clubOf.get(mp) === "niez.") continue;
      const line = clubLine(clubOf.get(mp));
      if (!line) continue;
      const against = won ? line === "N" || (line === "A" && vote.rule === "ABSOLUTE_MAJORITY") : line === "Y";
      const away = why(mp) === "absent" || why(mp) === "left";   // left the hall: absent like the rest
      if (which === "absent" && away) now.set(mp, line);
      if (which === "losers" && away && against) now.set(mp, line);
      if (which === "hall" && why(mp) === "hall") now.set(mp, line);
    }
  }, "preset");
  const restoreAll = () => change("reset", () => { for (const [mp, c] of was) now.set(mp, c); }, "reset");
  const stepBack = () => {
    const s = undo.pop();
    if (!s) return;
    for (const [mp, c] of s.before) now.set(mp, c);   // the same map: the chamber reads it
    draw("undo");
  };

  // ---- the address: the vote, and the votes when any differ from the real ones ----
  const hashNow = () => SM_LINKS.gdyby.encode(vote.s, vote.n, changedCount() ? ids.map((mp) => now.get(mp)) : null);

  // ---- sentences: the result now, and the one to copy (neutral: the counts, no side named) ----
  const counts = (t) => SM.fill(gettext("{y} za, {n} przeciw, {a} wstrzymało się"), { y: t.Y, n: t.N, a: t.A });
  const readySentence = () => {
    const t = tally(now), t0 = tally(was), ok0 = passed(t0.Y, t0.N, t0.A), ok = passed(t.Y, t.N, t.A), c = changedCount();
    const head = SM.fill(gettext("Głosowanie {s}-{n} z {date} ({what})"), { s: vote.s, n: vote.n, date: vote.date.slice(0, 10), what: vote.short || vote.topic || vote.title });
    const real = `${head}: ${word(ok0)}, ${counts(t0)}.`;
    const after = c
      ? SM.fill(gettext("Po zmianie {c} głosów w symulatorze Co gdyby?: {word}, {counts}."), { c, word: word(ok).toLowerCase(), counts: counts(t) })
      : SM.fill(gettext("Do zmiany wyniku brakowało głosów: {k}."), { k: short(t0) });
    return `${real} ${after}`;
  };

  // ---- the parts of the page for one vote: built once, then each draw fills them ----
  const build = () => {
    const title = el("p", { className: "sim-title" },
      el("a", { href: `${root}glosowanie/${vote.s}-${vote.n}.html` }, `${vote.s}. ${S.sitting}, ${S.voteNo} ${vote.n}`),
      vote.short ? el("b", {}, ` · ${vote.short}`) : null,
      el("span", { className: "muted" }, ` · ${vote.title}`));
    const result = el("div", { className: "tool-result" });
    const diff = el("div");
    const brush = Tl.brush(box, { extra: ["R", L.restoreClub] });
    // the chamber's toolbar: a club or faction picked (its seats lit), then set to one choice or back
    const select = el("select", { "aria-label": L.pickGroup, onchange: (e) => { group = e.target.value; chamber.light(members(group)); } },
      el("option", { value: "", textContent: L.pickGroup }),
      clubs.map((c) => el("option", { value: `c:${c}`, textContent: clubName(c) })),
      [...new Set(ids.map((mp) => factionOf(mp, clubOf.get(mp))).filter(Boolean))]
        .map((f) => el("option", { value: `f:${f}`, textContent: `${L.faction} ${FACT.names[f] || f}` })));
    const setGroup = (code) => change(`group:${group}`, () => {
      for (const mp of members(group)) if (!locked(mp)) now.set(mp, code === "R" ? was.get(mp) : code);
    }, "group");
    const toolbar = el("div", { className: "chamber-toolbar" }, select,
      ["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, onclick: () => setGroup(k) }, el("i", { className: `vfig ${k}` }), L[k])),
      el("button", { type: "button", onclick: () => setGroup("R") }, L.restoreClub));
    const hallBox = el("div");
    const legend = el("div", { className: "chamber-legend" },
      ["Y", "N", "A", "X"].map((k) => el("span", {}, el("i", { className: `vfig ${k}` }), L[k])),
      el("span", { className: "tool-ring-key" }, el("i"), gettext("zmieniony głos")));
    const moves = el("div", { className: "sim-moves" },
      el("button", { type: "button", className: "btn2", onclick: () => move("absent") }, L.moveAbsent),
      el("button", { type: "button", className: "btn2", onclick: () => move("losers") }, L.moveLosers),
      el("button", { type: "button", className: "btn2", onclick: () => move("hall") }, L.moveHall));
    const list = el("div", { className: "tool-changes" });
    const table = el("div", { className: "sim-table" });
    const fold = el("details", { className: "tool-fold" }, el("summary", {}, gettext("Kluby i posłowie: dokładne liczby")), table);
    const sharing = Tl.share({
      feature: "simulation", title: () => document.title, link: () => Tl.pageUrl(hashNow()), sentence: readySentence,
      cite: () => SM.fill(gettext("Sejmomat, „Co gdyby?”: {s}. posiedzenie Sejmu, głosowanie nr {n} z {date}, {title}. {url} (dostęp: {today})."),
        { s: vote.s, n: vote.n, date: vote.date.slice(0, 10), title: vote.short || vote.title, url: Tl.pageUrl(hashNow()), today: Tl.today() }),
      frame: () => Tl.frameCode(hashNow(), `Sejmomat: ${S.name} ${vote.s}-${vote.n}`),
      file: () => `sejmomat-co-gdyby-${vote.s}-${vote.n}`,
      card: () => {
        const t = tally(now), t0 = tally(was);
        return { kicker: `${S.name} · Sejmomat`, title: `${vote.s}. ${S.sitting}, ${S.voteNo} ${vote.n}: ${vote.short || vote.title}`,
          plan, state: now, colour: (mp) => SM_CLUBS.COLOURS.light[SM_CLUBS.colourKey(clubOf.get(mp))] || "#888",
          moved: (mp) => now.get(mp) !== was.get(mp),
          bars: barRows(t0, t), sentence: readySentence(), link: `${location.host}${location.pathname}` };
      },
    });
    const src = el("p", { className: "tool-embed-src" }, el("a", { href: Tl.pageUrl(""), target: "_blank", rel: "noopener" }, `Sejmomat · ${S.name}`), ` · ${S.data}`);
    out.replaceChildren(title,
      el("div", { className: "tool-stage" },
        el("div", { className: "tool-stage-hall" },
          el("p", { className: "tool-hint" }, gettext("Twoja sala: figura to głos posła, kolor to jego klub. Obwódka: zmieniony głos.")),
          toolbar, hallBox, legend),
        el("div", { className: "tool-stage-panel" }, result, diff, moves, brush.node, list)),
      fold, sharing.node, src);
    parts = { result, diff, list, table, hallBox, sharing, brush };
  };
  const members = (key) => key.startsWith("f:")
    ? ids.filter((mp) => factionOf(mp, clubOf.get(mp)) === key.slice(2))
    : key ? ids.filter((mp) => clubOf.get(mp) === key.slice(2)) : [];
  const rebuildChamber = () => {
    if (!plan || !window.SejmChamber) return;
    group = "";
    chamber = window.SejmChamber(parts.hallBox, plan, {
      state: now, was, voters: ids, readonly: Tl.embedded,
      labels: { ...L, reset: L.restoreClub, close: L.close, extra: L.extraSeats },
      colour: (mp) => SM_CLUBS.colourVar(clubOf.get(mp)),
      info: (mp) => {
        const f = factionOf(mp, clubOf.get(mp)), w = was.get(mp) === "X" ? L.why[why(mp)] : null;
        const c = clubOf.get(mp);
        return { name: names[mp] || `#${mp}`, club: clubName(c), clubId: c, extra: [f && FACT.names[f], w].filter(Boolean).join(" · ") };
      },
      disabled: locked,
      onSet: (mp, code) => change(`seat:${mp}`, () => now.set(mp, code || was.get(mp)), "seat"),
      brush: () => parts.brush.get(),
      onBrush: (mps, code) => change(`brush:${code}`, () => { for (const mp of mps) if (!locked(mp)) now.set(mp, code === "R" ? was.get(mp) : code); }, "brush"),
    });
  };

  // the bars: the real vote over the reader's hall, each with the majority's tick and its numbers
  const barRows = (t0, t) => [
    { label: gettext("Naprawdę"), t: t0, need: need(t0), note: SM.fill(gettext("{y} : {n}, próg {need}"), { y: t0.Y, n: t0.N, need: need(t0) }) },
    { label: gettext("Twoja sala"), t, need: need(t), mine: true, note: SM.fill(gettext("{y} : {n}, próg {need}"), { y: t.Y, n: t.N, need: need(t) }) },
  ];

  let previous, resultTimer, started = false;
  const resetTracking = () => { clearTimeout(resultTimer); started = false; previous = null; };
  let bar = null;
  const draw = (change_type) => {
    const t = tally(now), t0 = tally(was), ok = passed(t.Y, t.N, t.A), ok0 = passed(t0.Y, t0.N, t0.A);
    const changed = changedCount();
    // the result: the sentence, then the two bars
    parts.result.replaceChildren(
      el("div", { className: "sim-result" + (ok !== ok0 ? " turned" : "") },
        el("span", { className: `badge ${ok ? "adopted" : "rejected"}` }, word(ok)), " ",
        el("b", {}, counts(t)), el("span", { className: "muted" }, ` · ${L.rules[vote.rule]}`),
        el("br"),
        el("span", { className: "muted" }, `${L.really} ${word(ok0).toLowerCase()}, ${t0.Y} : ${t0.N} : ${t0.A}. `),
        el("span", {}, ok !== ok0 ? `${L.turned}. ` : `${L.short}: `, ok !== ok0 ? null : el("b", {}, String(short(t))), ok !== ok0 ? null : ". "),
        changed ? el("span", { className: "muted" }, `${L.changed}: ${changed}.`) : null),
      Tl.bars(barRows(t0, t)),
      el("p", { className: "tool-hint" }, gettext("Kreska na pasku: ile głosów „za” potrzeba przy tej większości (dane Sejmu).")));
    parts.diff.replaceChildren(Tl.byClub(clubs, was, now, clubOf, clubName) || "");
    drawChanges();
    drawTable();
    if (chamber) chamber.update();
    parts.sharing.refresh();
    bar.set("undo", undo.size > 0);
    bar.set("clear", changed > 0);
    // the address follows the changes (the vote alone when there are none), so it can be shared as it is
    const h = `#${hashNow()}`;
    if (location.hash !== h) history.replaceState(null, "", `${location.pathname}${location.search}${h}`);
    // Compare successive states locally. Do not send ballots or the simulated outcome.
    const snapshot = [...now.values()].join("");
    if (change_type && snapshot !== previous) {
      if (!started) window.smTrack?.("simulation_start", { change_type, entry_point: location.hash ? "vote" : "tool" });
      started = true;
      clearTimeout(resultTimer);
      resultTimer = setTimeout(() => window.smTrack?.("simulation_result", {
        change_type, changes_bucket: !changed ? "none" : changed === 1 ? "one" : changed <= 5 ? "two_to_five" : "six_plus",
      }), 250);
    }
    previous = snapshot;
  };

  // ---- the list of changes: each changed MP, from and to, with a way back; "Cofnij" steps back ----
  const drawChanges = () => {
    const moved = ids.filter((mp) => now.get(mp) !== was.get(mp))
      .sort((a, b) => clubs.indexOf(clubOf.get(a)) - clubs.indexOf(clubOf.get(b)) || (names[a] || "").localeCompare(names[b] || "", "pl"));
    if (!moved.length) { parts.list.replaceChildren(el("p", { className: "muted tool-sub" }, gettext("Twoje zmiany pojawią się tutaj. Każdą można cofnąć."))); return; }
    const shown = showAll ? moved : moved.slice(0, 40);
    parts.list.replaceChildren(
      el("div", { className: "tool-changes-head" },
        el("b", {}, gettext("Twoje zmiany")), el("span", { className: "muted" }, SM.count(moved.length, [gettext("{n} głos"), gettext("{n} głosy"), gettext("{n} głosów")])),
        el("button", { type: "button", className: "btn2", disabled: !undo.size, onclick: stepBack }, gettext("Cofnij")),
        el("button", { type: "button", className: "btn2", onclick: restoreAll }, gettext("Przywróć wszystko"))),
      el("ul", {}, shown.map((mp) => {
        const c = clubOf.get(mp);
        return el("li", { style: `--kc:${SM_CLUBS.colourVar(c)}` },
          el("i", { className: `vfig ${was.get(mp)}` }), "→", el("i", { className: `vfig ${now.get(mp)}` }),
          el("a", { href: `${root}posel/${mp}.html` }, names[mp] || `#${mp}`),
          el("span", { className: "muted" }, SM.fill(gettext("{club}: {was}, teraz {now}"), { club: clubName(c), was: L.long[was.get(mp)], now: L.long[now.get(mp)] })),
          el("button", { type: "button", className: "tool-x", title: gettext("Przywróć ten głos"), "aria-label": `${S.restore}: ${names[mp] || mp}`,
            onclick: () => change(`seat:${mp}`, () => now.set(mp, was.get(mp)), "seat") }, "×"));
      })),
      moved.length > shown.length ? el("button", { type: "button", className: "btn2", onclick: () => { showAll = true; drawChanges(); } },
        SM.fill(gettext("Pokaż wszystkie ({n})"), { n: moved.length })) : null);
  };

  // ---- the clubs' table (folded): counts with figures and the change against the real vote; a club opens to its
  // MPs, each a button cycling its vote, and to setting the whole club or one of its factions at once ----
  const drawTable = () => {
    const cols = ["Y", "A", "N", "X"];
    const rows = clubs.map((club) => {
      const mine = ids.filter((mp) => clubOf.get(mp) === club);
      const ct = { Y: 0, N: 0, A: 0, X: 0 }, c0 = { Y: 0, N: 0, A: 0, X: 0 };
      for (const mp of mine) { ct[now.get(mp)] += 1; c0[was.get(mp)] += 1; }
      return { club, mine, ct, c0 };
    });
    const widths = cols.map((k) => Math.max(4, ...rows.map((r) => r.ct[k])));
    const grid = `--vt:${widths.map((w) => `minmax(var(--vmin),${w}fr)`).join(" ")}`;
    const head = el("div", { className: "vt-r hd", role: "row" }, el("span", { role: "columnheader" }, L.club),
      cols.map((k) => el("span", { role: "columnheader" }, el("i", { className: `vfig ${k}` }), el("em", { className: "vt-l" }, L.long[k]), el("em", { className: "vt-s" }, L[k]))));
    const body = rows.flatMap(({ club, mine, ct, c0 }) => {
      const moved = mine.some((mp) => now.get(mp) !== was.get(mp));
      const isOpen = open.has(club);
      const row = el("div", { className: `vt-r${moved ? " changed" : ""}`, role: "row", style: `--kc:${SM_CLUBS.colourVar(club)}` },
        el("span", { className: "vt-n", role: "rowheader" },
          el("button", { type: "button", className: "club-toggle", ariaExpanded: String(isOpen),
            onclick: () => { isOpen ? open.delete(club) : open.add(club); drawTable(); } }, SM.clubLogo(club), el("span", {}, clubName(club)))),
        cols.map((k) => {
          const d = ct[k] - c0[k];
          return el("span", { className: `vt-c ${k}`, role: "cell" },
            el("b", {}, String(ct[k]), d ? el("span", { className: "delta" }, `${d > 0 ? "+" : "−"}${Math.abs(d)}`) : null),
            el("span", { className: "vt-f" }, Array.from({ length: ct[k] }, () => el("i"))));
        }));
      if (!isOpen) return [row];
      // the whole club, or one of its factions, at once: every member who could vote set to one choice, or back
      const keys = [...new Set(mine.map((mp) => factionOf(mp, club)).filter(Boolean))];
      const chosen = keys.includes(pickedFaction.get(club)) ? pickedFaction.get(club) : "";
      const setClub = (code) => change(`club:${club}`, () => {
        const only = keys.includes(pickedFaction.get(club)) ? pickedFaction.get(club) : "";   // as chosen now, not at the last redraw
        for (const mp of mine) {
          if (only && factionOf(mp, club) !== only) continue;
          if (!locked(mp)) now.set(mp, code === "R" ? was.get(mp) : code);
        }
      }, "group");
      const who = keys.length
        ? el("select", { className: "sim-faction", "aria-label": L.pickGroup, onchange: (e) => pickedFaction.set(club, e.target.value) },
            el("option", { value: "", textContent: L.wholeClub.replace(/:$/, ""), selected: !chosen }),
            keys.map((k) => el("option", { value: k, textContent: `${L.faction} ${FACT.names[k] || k}`, selected: k === chosen })))
        : L.wholeClub;
      const flip = el("div", { className: "sim-clubflip" }, who,
        ["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, onclick: () => setClub(k) }, L[k])),
        el("button", { type: "button", onclick: () => setClub("R") }, L.restoreClub));
      const list = el("div", { className: "sim-mps" }, mine
        .slice().sort((a, b) => (names[a] || "").split(" ").at(-1).localeCompare((names[b] || "").split(" ").at(-1), "pl"))
        .map((mp) => {
          const c = now.get(mp), w = was.get(mp) === "X" ? why(mp) : null;
          return el("button", {
            type: "button", className: `sim-mp v-${c}${c !== was.get(mp) ? " moved" : ""}${w ? ` was-${w}` : ""}`,
            disabled: w === "cannot",
            title: `${L[c]}${w ? ` · ${L.why[w]}` : ""}${factionOf(mp, club) ? ` · ${FACT.names[factionOf(mp, club)]}` : ""}`,
            onclick: () => change(`seat:${mp}`, () => now.set(mp, CYCLE[now.get(mp)]), "seat"),
          }, el("i", { className: `vfig ${c}` }), names[mp] || `#${mp}`);
        }));
      return [row, el("div", { className: "sim-names", style: `--kc:${SM_CLUBS.colourVar(club)}` }, flip, list)];
    });
    parts.table.replaceChildren(
      el("p", { className: "muted" }, gettext("Liczby z plusem i minusem to różnica względem prawdziwego głosowania. Rozwiń klub, żeby zmienić głosy jego posłów; przycisk posła przestawia głos na następny.")),
      el("div", { className: "vt sim-vt", style: grid, role: "table", "aria-label": gettext("Jak głosowały kluby") }, head, body));
  };

  const load = async (hash) => {
    const linked = SM_LINKS.gdyby.decode(`#${hash}`, () => -1);   // the vote; its votes are read once its MPs are known
    const key = linked ? `${linked.sitting}-${linked.vote}` : "";
    const v = VOTES.find((x) => `${x.s}-${x.n}` === key) || VOTES[0];
    if (!v) return;
    resetTracking();
    pick.value = `${v.s}-${v.n}`;
    out.replaceChildren(el("p", { className: "muted", textContent: L.loading }));
    try {
      const [ballots, who, seats] = await Promise.all([get(`${base}dane/glosy/${v.s}.json`), get(`${base}dane/poslowie.json`),
        get(`${base}dane/sala.json`).catch(() => null)]);
      plan = seats;
      vote = v;
      names = who;
      open.clear();
      undo.clear();
      showAll = false;
      was = new Map();
      clubOf = new Map();
      for (const [club, groups] of Object.entries(ballots[v.n] || {})) {
        for (const k of ["Y", "N", "A", "X"]) for (const mp of groups[k] || []) { was.set(mp, k); clubOf.set(mp, club); }
      }
      ids = [...was.keys()].sort((a, b) => a - b);
      clubs = [...new Set(clubOf.values())].sort((a, b) =>
        ids.filter((mp) => clubOf.get(mp) === b).length - ids.filter((mp) => clubOf.get(mp) === a).length || a.localeCompare(b));
      now = new Map(was);
      // votes set by hand in the link (one per MP of this vote, else the real ones)
      const codes = key === `${v.s}-${v.n}` ? SM_LINKS.gdyby.decode(`#${hash}`, () => ids.length)?.codes : null;
      if (codes) ids.forEach((mp, i) => { if (!locked(mp)) now.set(mp, codes[i]); });
      build();
      rebuildChamber();
      draw();
    } catch (e) {
      window.smTrack?.("data_load_error", { feature: "simulation", error_type: "data" });
      out.replaceChildren(el("p", { className: "muted", textContent: L.failedLoad }));
    }
  };
  bar = Tl.bar({ undo: stepBack, clear: restoreAll, share: () => parts?.sharing.quick(document.querySelector("[data-tool-act=share]")) });
  pick.addEventListener("change", () => { history.replaceState(null, "", `${location.pathname}${location.search}#${pick.value}`); load(pick.value); });
  window.addEventListener("hashchange", () => { if (!vote || location.hash !== `#${hashNow()}`) load(location.hash.slice(1)); });
  load(location.hash.slice(1));
})();
