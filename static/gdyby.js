// "Co gdyby?" simulator (templates/absences.html): a vote's ballots from
// dane/glosy/<sitting>.json, each MP a button that cycles their vote (za, przeciw,
// wstrzymał się, nie głosował), and quick moves: the absent voting with their club, only
// the losing side's absent, those in the hall. The result is worked out under the vote's own
// rule (sejmomat/absences.py: simple majority, absolute, statutory). MPs who could not vote
// (data/cannot_vote.json) stay as they are. The chosen vote is kept in the address: #67-67.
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
  const cache = new Map();
  // a failed load is forgotten, so the next try fetches again
  const get = (url) => cache.get(url) || cache.set(url, fetch(url).then((r) => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).catch((e) => { cache.delete(url); throw e; })).get(url);

  const pick = box.querySelector("#sim-vote");
  const out = box.querySelector("#sim-out");
  for (const v of VOTES) pick.append(el("option", { value: `${v.s}-${v.n}`, textContent: `${v.date.slice(0, 10)} · ${v.s}-${v.n} · ${v.topic || v.title}`.slice(0, 120) }));

  let vote, now, was, clubOf, names;   // the vote, MP -> choice now, MP -> choice cast, MP -> club
  let plan, chamber, chamberWrap, group = "";   // the seating plan, the chamber (static/chamber.js), its toolbar's pick
  const open = new Set();               // clubs whose MPs are shown: kept open across redraws

  // the vote rule (static/votes.js, from sejmomat/votes.py) with these numbers
  const passed = (y, n, a) => SM_VOTES.passes(y, n, a, vote.rule, vote.need);
  const tally = (map) => {
    const t = { Y: 0, N: 0, A: 0, X: 0 };
    for (const c of map.values()) t[c] += 1;
    return t;
  };
  // votes still needed to turn it: each MP moving across shifts a simple or absolute majority by two
  const short = (t) => {
    const m = SM_VOTES.margin(t.Y, t.N, t.A, vote.rule, vote.need);
    if (vote.rule === "STATUTORY_MAJORITY") return m > 0 ? m : 1 - m;
    return m > 0 ? Math.ceil(m / 2) : Math.floor(-m / 2) + 1;
  };
  const clubLine = (club) => {   // the club's choice among those who voted, as cast
    const t = { Y: 0, N: 0, A: 0 };
    for (const [mp, c] of was) if (clubOf.get(mp) === club && c !== "X") t[c] += 1;
    const best = Object.entries(t).sort((x, y) => y[1] - x[1])[0];
    return best && best[1] ? best[0] : null;
  };
  const why = (mp) => vote.cannot.includes(mp) ? "cannot" : vote.hall.includes(mp) ? "hall" : (vote.left || []).includes(mp) ? "left" : "absent";

  const move = (which) => {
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
    draw("preset");
  };

  let previous, resultTimer, started = false;
  const resetTracking = () => {
    clearTimeout(resultTimer);
    started = false;
    previous = null;
  };
  const draw = (change_type) => {
    const t = tally(now), t0 = tally(was), ok = passed(t.Y, t.N, t.A), ok0 = passed(t0.Y, t0.N, t0.A);
    const changed = [...now].filter(([mp, c]) => c !== was.get(mp)).length;
    const clubs = [...new Set(clubOf.values())].sort((a, b) => {
      const n = (c) => [...clubOf].filter(([, x]) => x === c).length;
      return n(b) - n(a);
    });
    out.replaceChildren(
      el("p", { className: "sim-title" }, el("a", { href: `${root}glosowanie/${vote.s}-${vote.n}.html`, textContent: vote.title }),
        vote.topic ? el("span", { className: "muted", textContent: ` · ${vote.topic}` }) : null),
      el("div", { className: "sim-result" + (ok !== ok0 ? " turned" : "") },
        el("b", { textContent: ok ? L.passed : L.failed }),
        ` ${t.Y} : ${t.N} : ${t.A}`,
        el("span", { className: "muted", textContent: ` · ${L.rules[vote.rule]} · ${L.really} ${ok0 ? L.passed : L.failed} ${t0.Y} : ${t0.N} : ${t0.A}` }),
        el("br"),
        el("span", { textContent: ok !== ok0 ? `${L.turned} (${L.changed}: ${changed})` : `${L.short}: ${short(t)}${changed ? ` · ${L.changed}: ${changed}` : ""}` })),
      chamberWrap || null,
      el("div", { className: "sim-moves" },
        el("button", { type: "button", className: "btn2", textContent: L.moveAbsent, onclick: () => move("absent") }),
        el("button", { type: "button", className: "btn2", textContent: L.moveLosers, onclick: () => move("losers") }),
        el("button", { type: "button", className: "btn2", textContent: L.moveHall, onclick: () => move("hall") }),
        el("button", { type: "button", className: "btn2 sim-reset", textContent: L.reset, onclick: () => { for (const [mp, c] of was) now.set(mp, c); resetTracking(); draw(); } })),
      el("div", { className: "table-scroll" }, el("table", { className: "clubs-table sim-clubs" },
        el("thead", {}, el("tr", {}, el("th", { textContent: L.club }), el("th"),
          ...[L.Y, L.N, L.A, L.X].map((h) => el("th", { className: "num", textContent: h })))),
        el("tbody", {}, ...clubs.flatMap((club) => {
          const mine = [...now].filter(([mp]) => clubOf.get(mp) === club);
          const ct = { Y: 0, N: 0, A: 0, X: 0 }, c0 = { Y: 0, N: 0, A: 0, X: 0 };
          for (const [mp, c] of mine) { ct[c] += 1; c0[was.get(mp)] += 1; }
          const total = mine.length || 1, moved = mine.some(([mp, c]) => c !== was.get(mp));
          // the whole club, or one of its factions, at once: every member who could vote set to one choice, or
          // back to the real votes
          const keys = [...new Set(mine.map(([mp]) => factionOf(mp, club)).filter(Boolean))];
          const chosen = keys.includes(pickedFaction.get(club)) ? pickedFaction.get(club) : "";
          const setClub = (code) => {
            const only = keys.includes(pickedFaction.get(club)) ? pickedFaction.get(club) : "";   // as chosen now, not at the last redraw
            for (const [mp] of mine) {
              if (only && factionOf(mp, club) !== only) continue;
              if (why(mp) !== "cannot" || was.get(mp) !== "X") now.set(mp, code === "R" ? was.get(mp) : code);
            }
            draw("group");
          };
          const who = keys.length
            ? el("select", { className: "sim-faction", onchange: (e) => pickedFaction.set(club, e.target.value) },
                el("option", { value: "", textContent: L.wholeClub.replace(/:$/, ""), selected: !chosen }),
                ...keys.map((k) => el("option", { value: k, textContent: `${L.faction} ${FACT.names[k] || k}`, selected: k === chosen })))
            : L.wholeClub;
          const flip = el("div", { className: "sim-clubflip" }, who,
            ...["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, textContent: L[k], onclick: () => setClub(k) })),
            el("button", { type: "button", textContent: L.restoreClub, onclick: () => setClub("R") }));
          const list = el("td", { colSpan: 6 }, flip, el("div", { className: "sim-mps" }, ...mine
            .sort(([a], [b]) => (names[a] || "").split(" ").at(-1).localeCompare((names[b] || "").split(" ").at(-1), "pl"))
            .map(([mp, c]) => {
              const w = was.get(mp) === "X" ? why(mp) : null;
              return el("button", {
                type: "button", className: `sim-mp v-${c}${c !== was.get(mp) ? " moved" : ""}${w ? ` was-${w}` : ""}`,
                disabled: w === "cannot",
                title: `${L[c]}${w ? ` · ${L.why[w]}` : ""}${factionOf(mp, club) ? ` · ${FACT.names[factionOf(mp, club)]}` : ""}`,
                textContent: names[mp] || `#${mp}`,
                onclick: () => { now.set(mp, CYCLE[now.get(mp)]); draw("seat"); },
              });
            })));
          const row = el("tr", { className: "names-row" }, list);
          row.hidden = !open.has(club);
          const name = club === "niez." ? L.indep : (CLUB[club] || club);
          const head = el("tr", { className: moved ? "changed" : "" },
            el("td", {}, el("button", { type: "button", className: "club-toggle",
              ariaExpanded: String(open.has(club)),
              onclick: () => { open.has(club) ? open.delete(club) : open.add(club); draw(); } }, SM.clubLogo(club), name)),
            el("td", {}, el("div", { className: "bar" }, ...["Y", "N", "A", "X"].map((k) =>
              el("span", { className: k, style: `width:${(ct[k] / total) * 100}%` })))),
            ...["Y", "N", "A", "X"].map((k) => {
              const d = ct[k] - c0[k];
              return el("td", { className: `num v-${k}` }, String(ct[k]),
                d ? el("span", { className: "delta", textContent: `${d > 0 ? "+" : "−"}${Math.abs(d)}` }) : null);
            }));
          return [head, row];
        })))));
    if (chamber) chamber.update();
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

  // the chamber: built once per vote, recoloured on each redraw; its toolbar picks a club or a faction
  // (its seats lit), then sets them all to one choice or back
  const members = (key) => key.startsWith("f:")
    ? [...now.keys()].filter((mp) => factionOf(mp, clubOf.get(mp)) === key.slice(2))
    : key ? [...now.keys()].filter((mp) => clubOf.get(mp) === key.slice(2)) : [];
  const buildChamber = () => {
    group = "";
    const clubs = [...new Set(clubOf.values())].sort((a, b) =>
      [...clubOf.values()].filter((x) => x === b).length - [...clubOf.values()].filter((x) => x === a).length);
    const facs = [...new Set([...now.keys()].map((mp) => factionOf(mp, clubOf.get(mp))).filter(Boolean))];
    const select = el("select", { "aria-label": L.pickGroup, onchange: (e) => { group = e.target.value; chamber.light(members(group)); } },
      el("option", { value: "", textContent: L.pickGroup }),
      ...clubs.map((c) => el("option", { value: `c:${c}`, textContent: c === "niez." ? L.indep : (CLUB[c] || c) })),
      ...facs.map((f) => el("option", { value: `f:${f}`, textContent: `${L.faction} ${FACT.names[f] || f}` })));
    const setGroup = (code) => {
      for (const mp of members(group)) {
        if (why(mp) === "cannot" && was.get(mp) === "X") continue;
        now.set(mp, code === "R" ? was.get(mp) : code);
      }
      draw("group");
    };
    const box2 = el("div");
    chamberWrap = el("div", { className: "sim-chamber" },
      el("div", { className: "chamber-toolbar" }, select,
        ...["Y", "N", "A", "X"].map((k) => el("button", { type: "button", className: `v-${k}`, textContent: L[k], onclick: () => setGroup(k) })),
        el("button", { type: "button", textContent: L.restoreClub, onclick: () => setGroup("R") })),
      box2,
      el("div", { className: "chamber-legend" }, ...["Y", "N", "A", "X"].map((k) =>
        el("span", {}, el("i", { style: `background:${k === "X" ? "color-mix(in srgb, var(--x) 45%, var(--surface))" : `var(--${k.toLowerCase()})`}` }), L[k])),
        el("span", { textContent: L.chamberHint })));
    chamber = window.SejmChamber(box2, plan, {
      state: now, was, voters: [...was.keys()], labels: { ...L, reset: L.restoreClub, close: L.close, extra: L.extraSeats },
      info: (mp) => {
        const f = factionOf(mp, clubOf.get(mp)), w = was.get(mp) === "X" ? L.why[why(mp)] : null;
        const c = clubOf.get(mp);
        return { name: names[mp] || `#${mp}`, club: c === "niez." ? L.indep : (CLUB[c] || c), clubId: c, extra: [f && FACT.names[f], w].filter(Boolean).join(" · ") };
      },
      disabled: (mp) => why(mp) === "cannot" && was.get(mp) === "X",
      onSet: (mp, code) => { now.set(mp, code || was.get(mp)); draw("seat"); },
    });
  };

  const load = async (key) => {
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
      was = new Map();
      clubOf = new Map();
      for (const [club, groups] of Object.entries(ballots[v.n] || {})) {
        for (const k of ["Y", "N", "A", "X"]) for (const mp of groups[k] || []) { was.set(mp, k); clubOf.set(mp, club); }
      }
      now = new Map(was);
      chamber = chamberWrap = null;
      if (plan && window.SejmChamber) buildChamber();
      draw();
    } catch (e) {
      window.smTrack?.("data_load_error", { feature: "simulation", error_type: "data" });
      out.replaceChildren(el("p", { className: "muted", textContent: L.failedLoad }));
    }
  };
  pick.addEventListener("change", () => { history.replaceState(null, "", `#${pick.value}`); load(pick.value); });
  window.addEventListener("hashchange", () => load(location.hash.slice(1)));
  load(location.hash.slice(1));
})();
