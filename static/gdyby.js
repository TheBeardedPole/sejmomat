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
  const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids.filter((k) => k !== null && k !== undefined && k !== ""));
    return e;
  };
  const cache = new Map();
  const get = (url) => cache.get(url) || cache.set(url, fetch(url).then((r) => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  })).get(url);

  const pick = box.querySelector("#sim-vote");
  const out = box.querySelector("#sim-out");
  for (const v of VOTES) pick.append(el("option", { value: `${v.s}-${v.n}`, textContent: `${v.date.slice(0, 10)} · ${v.s}-${v.n} · ${v.topic || v.title}`.slice(0, 120) }));

  let vote, now, was, clubOf, names;   // the vote, MP -> choice now, MP -> choice cast, MP -> club
  const open = new Set();               // clubs whose MPs are shown: kept open across redraws

  const passed = (y, n, a) => vote.rule === "SIMPLE_MAJORITY" ? y > n : vote.rule === "ABSOLUTE_MAJORITY" ? y > n + a : y >= vote.need;
  const tally = (map) => {
    const t = { Y: 0, N: 0, A: 0, X: 0 };
    for (const c of map.values()) t[c] += 1;
    return t;
  };
  // votes still needed to turn it: each MP moving across shifts a simple or absolute majority by two
  const short = (t) => {
    const m = vote.rule === "SIMPLE_MAJORITY" ? t.Y - t.N : vote.rule === "ABSOLUTE_MAJORITY" ? t.Y - t.N - t.A : t.Y - vote.need + 1;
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
    draw();
  };

  const draw = () => {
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
      el("div", { className: "sim-moves" },
        el("button", { type: "button", className: "btn2", textContent: L.moveAbsent, onclick: () => move("absent") }),
        el("button", { type: "button", className: "btn2", textContent: L.moveLosers, onclick: () => move("losers") }),
        el("button", { type: "button", className: "btn2", textContent: L.moveHall, onclick: () => move("hall") }),
        el("button", { type: "button", className: "btn2 sim-reset", textContent: L.reset, onclick: () => { now = new Map(was); draw(); } })),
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
            draw();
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
            .sort(([a], [b]) => (names[a] || "").split(" ").at(-1).localeCompare((names[b] || "").split(" ").at(-1)))
            .map(([mp, c]) => {
              const w = was.get(mp) === "X" ? why(mp) : null;
              return el("button", {
                type: "button", className: `sim-mp v-${c}${c !== was.get(mp) ? " moved" : ""}${w ? ` was-${w}` : ""}`,
                disabled: w === "cannot",
                title: `${L[c]}${w ? ` · ${L.why[w]}` : ""}${factionOf(mp, club) ? ` · ${FACT.names[factionOf(mp, club)]}` : ""}`,
                textContent: names[mp] || `#${mp}`,
                onclick: () => { now.set(mp, CYCLE[now.get(mp)]); draw(); },
              });
            })));
          const row = el("tr", { className: "names-row" }, list);
          row.hidden = !open.has(club);
          const name = club === "niez." ? L.indep : (CLUB[club] || club);
          const head = el("tr", { className: moved ? "changed" : "" },
            el("td", {}, el("button", { type: "button", className: "club-toggle", textContent: name,
              ariaExpanded: String(open.has(club)),
              onclick: () => { open.has(club) ? open.delete(club) : open.add(club); draw(); } })),
            el("td", {}, el("div", { className: "bar" }, ...["Y", "N", "A", "X"].map((k) =>
              el("span", { className: k, style: `width:${(ct[k] / total) * 100}%` })))),
            ...["Y", "N", "A", "X"].map((k) => {
              const d = ct[k] - c0[k];
              return el("td", { className: `num v-${k}` }, String(ct[k]),
                d ? el("span", { className: "delta", textContent: `${d > 0 ? "+" : "−"}${Math.abs(d)}` }) : null);
            }));
          return [head, row];
        })))));
  };

  const load = async (key) => {
    const v = VOTES.find((x) => `${x.s}-${x.n}` === key) || VOTES[0];
    if (!v) return;
    pick.value = `${v.s}-${v.n}`;
    out.replaceChildren(el("p", { className: "muted", textContent: L.loading }));
    try {
      const [ballots, who] = await Promise.all([get(`${base}dane/glosy/${v.s}.json`), get(`${base}dane/poslowie.json`)]);
      vote = v;
      names = who;
      open.clear();
      was = new Map();
      clubOf = new Map();
      for (const [club, groups] of Object.entries(ballots[v.n] || {})) {
        for (const k of ["Y", "N", "A", "X"]) for (const mp of groups[k] || []) { was.set(mp, k); clubOf.set(mp, club); }
      }
      now = new Map(was);
      draw();
    } catch (e) {
      out.replaceChildren(el("p", { className: "muted", textContent: L.failedLoad }));
    }
  };
  pick.addEventListener("change", () => { history.replaceState(null, "", `#${pick.value}`); load(pick.value); });
  window.addEventListener("hashchange", () => load(location.hash.slice(1)));
  load(location.hash.slice(1));
})();
