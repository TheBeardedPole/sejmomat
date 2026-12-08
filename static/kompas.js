// Kompas sejmowy (kompas.html): real votes of the term as questions about the law ("Tak" = for it), the
// reader's answers matched with the sitting clubs and MPs, and a map on two axes (coalition–opposition from
// the data, progressive–conservative from editorial labels). Data: dane/kompas.json (sejmomat/kompas.py).
// Three nested lengths: tier 1 = the first 30 questions, 2 = 60, 3 = 100. Answers are kept in this
// browser (localStorage "sejmomat-kompas") and can be shared as a link (#k=<length><one letter a question>);
// nothing is sent to the server.
(() => {
  const root = document.getElementById("kompas");
  if (!root) return;
  const L = JSON.parse(root.dataset.labels);
  const body = root.querySelector(".kp-body");
  const status = root.querySelector(".kp-status");
  const KEY = "sejmomat-kompas";
  const SITE = root.dataset.root || "";
  const h = (tag, props = {}, children = []) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...[].concat(children).filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  };
  const svg = (tag, attrs = {}, children = []) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...[].concat(children).filter(Boolean));
    return node;
  };
  const fmt = (s, vars) => Object.entries(vars).reduce((t, [k, v]) => t.replace(`{${k}}`, v), s);
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ł/g, "l");
  const clubVar = (c) => `var(--c-${{ "Polska2050-TD": "Polska2050", "niez.": "other" }[c] || c}, var(--c-other))`;
  const LETTER = { Y: L.yes, N: L.no, A: L.abstain, S: L.skip };
  const LEN_NAMES = { 1: L.len1, 2: L.len2, 3: L.len3 };

  let data, state, fromLink = false;
  const blank = () => ({ len: null, answers: {}, imp: {}, i: 0, done: false });
  const save = () => {
    if (fromLink) return;
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* storage unavailable: answers last for this visit */ }
  };
  const set = () => data.questions.filter((q) => q.tier <= state.len);
  const answered = (qs) => qs.filter((q) => "YNA".includes(state.answers[q.id] || "-"));

  // ---- share links: #k=<len><letter per question of that length>, lower case = important ----
  const encode = () => state.len + set().map((q) => {
    const a = state.answers[q.id] || "-";
    return state.imp[q.id] && a !== "-" ? a.toLowerCase() : a;
  }).join("");
  const decode = (s) => {
    const len = Number(s[0]);
    if (!data.tiers[len]) return null;
    const st = { ...blank(), len, done: true };
    data.questions.filter((q) => q.tier <= len).forEach((q, k) => {
      const c = s[k + 1];
      if (!c || !"YNASyna".includes(c)) return;
      st.answers[q.id] = c.toUpperCase();
      if (c !== c.toUpperCase()) st.imp[q.id] = 1;
    });
    return st;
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
  // a point on the editorial map for any answer function q -> "Y" | "N" | "A" | other (not counted):
  // x from the economic tags (L: "tak" pulls left, R: right), y from the social ones (P: up, K: down)
  const point = (ans, qs) => {
    let xs = 0, xn = 0, ys = 0, yn = 0;
    for (const q of qs) {
      const a = ans(q);
      if (!"YNA".includes(a || "-")) continue;
      const v = a === "Y" ? 1 : a === "N" ? -1 : 0;
      if (q.econ) { xs += v * (q.econ === "R" ? 1 : -1); xn += 1; }
      if (q.soc) { ys += v * (q.soc === "P" ? 1 : -1); yn += 1; }
    }
    // an axis resting on fewer than MIN_TAGGED answers would say more about those few votes than about anyone
    return { x: xn >= MIN_TAGGED ? xs / xn : null, y: yn >= MIN_TAGGED ? ys / yn : null, xn, yn };
  };
  const MIN_TAGGED = 3;

  // ---- towns (as on the MP list: static/app.js placeIndex) ----
  const placeIndex = (places) => {
    const entries = Object.entries(places || {}).flatMap(([num, names]) => names.map((name) => ({ num: Number(num), name, words: fold(name).split(/[\s-]+/), full: fold(name) })));
    return (q) => {
      q = fold(q.trim());
      if (q.length < 4) return [];
      const whole = entries.filter((e) => e.full === q || e.words.includes(q));
      return whole.length ? whole : entries.filter((e) => e.full.startsWith(q) || e.words.some((w) => w.startsWith(q)));
    };
  };

  // ---- views ----
  const start = () => {
    body.replaceChildren();
    const any = Object.keys(state.answers).length;
    body.append(h("h2", { textContent: L.pick }));
    const grid = h("div", { className: "kp-lengths" });
    for (const [t, n] of Object.entries(data.tiers)) {
      const b = h("button", { type: "button", className: "kp-length" }, [
        h("b", { textContent: LEN_NAMES[t] }),
        h("span", { textContent: `${fmt(L.lenN, { n })} · ${fmt(L.lenTime, { m: Math.max(2, Math.round(n * 0.4)) })}` }),
      ]);
      // a length picked here is a fresh start; earlier answers are kept only by "resume" and by extending a result
      b.onclick = () => { adopt(); state = { ...blank(), len: Number(t) }; save(); ask(); };
      grid.append(b);
    }
    body.append(grid);
    if (any && state.len) {
      const r = h("button", { type: "button", className: "btn2 kp-resume", textContent: L.resume });
      r.onclick = () => (state.done ? results() : ask());
      body.append(r);
    }
  };
  const firstOpen = () => {
    const qs = set();
    const k = qs.findIndex((q) => !state.answers[q.id]);
    return k < 0 ? qs.length - 1 : k;
  };

  const ask = () => {
    const qs = set();
    state.i = Math.max(0, Math.min(state.i, qs.length - 1));
    const q = qs[state.i];
    const card = h("div", { className: "kp-card" });
    const prog = h("div", { className: "kp-progress" }, h("i"));
    prog.firstChild.style.width = `${(100 * state.i) / qs.length}%`;
    card.append(prog, h("p", { className: "kp-count", textContent: fmt(L.of, { i: state.i + 1, n: qs.length }) }));
    card.append(h("p", { className: "kp-short", textContent: q.short }), h("h2", { className: "kp-q", textContent: q.q }));
    const [y, m, d] = q.date.split("-");
    card.append(h("p", { className: "kp-meta" }, [
      `${fmt(L.vote, { date: `${Number(d)}.${m}.${y}` })}${q.flip ? ` · ${L.flipNote}` : ""} · `,
      h("a", { href: `${SITE}glosowanie/${q.id}.html`, target: "_blank", rel: "noopener", textContent: L.seeVote }),
    ]));
    if (q.ai) {
      const det = h("details", { className: "kp-ai" }, [
        h("summary", {}, [L.aiSummary, h("span", { className: "badge", textContent: L.aiBadge })]),
        h("p", { textContent: q.ai }), h("p", { className: "muted", textContent: L.aiNote }),
      ]);
      card.append(det);
    }
    const ans = h("div", { className: "kp-answers" });
    for (const a of ["Y", "N", "A", "S"]) {
      const b = h("button", { type: "button", className: a === "S" ? "btn2" : "btn", textContent: LETTER[a] });
      if (state.answers[q.id] === a) b.classList.add("on");
      b.onclick = () => {
        state.answers[q.id] = a;
        if (state.i < qs.length - 1) { state.i += 1; save(); ask(); }
        else { state.done = true; save(); results(); }
      };
      ans.append(b);
    }
    card.append(ans);
    const imp = h("input", { type: "checkbox", checked: !!state.imp[q.id] });
    imp.onchange = () => { if (imp.checked) state.imp[q.id] = 1; else delete state.imp[q.id]; save(); };
    const row = h("div", { className: "kp-row" }, [h("label", { className: "kp-imp" }, [imp, L.important])]);
    const nav = h("span", { className: "kp-actions" });
    if (state.i > 0) {
      const back = h("button", { type: "button", className: "btn2", textContent: L.back });
      back.onclick = () => { state.i -= 1; save(); ask(); };
      nav.append(back);
    }
    if (answered(qs).length >= 5) {
      const fin = h("button", { type: "button", className: "btn2", textContent: L.finish });
      fin.onclick = () => { state.done = true; save(); results(); };
      nav.append(fin);
    }
    row.append(nav);
    card.append(row);
    body.replaceChildren(card);
    card.querySelector(".kp-answers button").focus({ preventScroll: true });
  };

  const results = () => {
    const qs = set();
    const done = answered(qs);
    body.replaceChildren();
    if (fromLink) status.textContent = L.fromLink;
    if (done.length < 5) {
      body.append(h("p", { textContent: L.tooFew }));
      const go = h("button", { type: "button", className: "btn", textContent: L.back });
      go.onclick = () => { state.done = false; state.i = firstOpen(); ask(); };
      body.append(go);
      return;
    }
    body.append(h("h2", { textContent: L.resultTitle }));

    // clubs
    const clubs = data.clubs.map((c) => ({ ...c, ...match(c.pos, qs) })).filter((c) => c.pct !== null && c.cnt >= 3)
      .sort((a, b) => b.pct - a.pct || b.size - a.size);
    body.append(h("h3", { textContent: L.clubsTitle }));
    const rank = h("ol", { className: "kp-rank" });
    for (const c of clubs) {
      const bar = h("span", { className: "kp-bar" }, h("i"));
      bar.firstChild.style.width = `${Math.round(c.pct * 100)}%`;
      bar.style.setProperty("--club", clubVar(c.id));
      rank.append(h("li", {}, [
        h("span", {}, [h("b", { textContent: c.name }), h("br"), h("span", { className: "n", textContent: fmt(L.basis, { n: c.cnt }) })]),
        bar, h("span", { className: "pct", textContent: `${Math.round(c.pct * 100)}%` }),
      ]));
    }
    body.append(rank, h("p", { className: "muted", textContent: L.clubsNote }));

    // two maps: from the data (main components of the MPs' votes) and editorial (coalition axis, tags)
    body.append(h("h3", { textContent: L.mapTitle }));
    const tabs = h("div", { className: "kp-tabs", role: "tablist" });
    const mapBox = h("div");
    const views = { data: () => dataMap(qs), ed: () => editorialMap(qs) };
    const show = (k) => {
      mapView = k;
      for (const b of tabs.children) b.setAttribute("aria-selected", String(b.dataset.k === k));
      mapBox.replaceChildren(views[k]());
    };
    for (const [k, label] of [["data", L.mapData], ["ed", L.mapEd]]) {
      const b = h("button", { type: "button", className: "btn2", textContent: label });
      b.dataset.k = k; b.setAttribute("role", "tab"); b.onclick = () => show(k);
      tabs.append(b);
    }
    body.append(tabs, mapBox, h("p", { className: "kp-scope", textContent: L.scopeNote }));
    show(mapView);

    // MPs
    const need = Math.max(5, Math.ceil(done.length * 0.8));   // the top list: MPs who voted on most of the reader's questions
    const mpScores = data.mps.map((m) => ({ ...m, ...match(m.pos, qs) })).filter((m) => m.pct !== null && m.cnt >= need);
    mpScores.sort((a, b) => b.pct - a.pct || b.cnt - a.cnt);
    body.append(h("h3", { textContent: L.mpsTitle }), mpList(mpScores.slice(0, 5)));

    // by town
    body.append(h("h3", { textContent: L.townTitle }));
    const town = h("input", { type: "search", className: "kp-town", placeholder: L.townPlaceholder });
    town.setAttribute("aria-label", L.townTitle);
    const townOut = h("div");
    const find = placeIndex(data.places);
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

    // answers vs clubs
    body.append(h("h3", { textContent: L.answersTitle }));
    const shown = data.clubs;   // every sitting club, small ones too (Razem, KKP)
    const table = h("table", { className: "kp-table" });
    table.append(h("thead", {}, h("tr", {}, [h("th", { textContent: L.question }), h("th", { textContent: L.yourAnswer }),
      ...shown.map((c) => h("th", { textContent: c.name }))])));
    const tb = h("tbody");
    const cell = (a) => h("td", { className: "YNA".includes(a || "-") ? a : "x", textContent: "YNA".includes(a || "-") ? LETTER[a] : "–" });
    for (const q of qs) {
      const u = state.answers[q.id];
      tb.append(h("tr", {}, [
        h("td", {}, h("a", { href: `${SITE}glosowanie/${q.id}.html`, textContent: q.short + (state.imp[q.id] ? " ★" : "") })),
        cell(u === "S" ? null : u), ...shown.map((c) => cell(c.pos[idx.get(q.id)])),
      ]));
    }
    table.append(tb);
    body.append(h("div", { className: "kp-table-wrap" }, table));

    // actions
    const act = h("div", { className: "kp-actions" });
    if (data.tiers[state.len + 1]) {
      const next = state.len + 1;
      const more = h("button", { type: "button", className: "btn", textContent: fmt(L.more, { name: LEN_NAMES[next], n: data.tiers[next] }) });
      more.onclick = () => { adopt(); state.len = next; state.done = false; state.i = firstOpen(); save(); ask(); };
      act.append(more);
    }
    const share = h("button", { type: "button", className: "btn2", textContent: L.share });
    share.onclick = async () => {
      const url = `${location.origin}${location.pathname}#k=${encode()}`;
      try { await navigator.clipboard.writeText(url); status.textContent = L.copied; } catch { history.replaceState(null, "", url); status.textContent = L.copyFail; }
    };
    const again = h("button", { type: "button", className: "btn2", textContent: L.restart });
    again.onclick = () => {
      if (!fromLink && !confirm(L.restartConfirm)) return;
      fromLink = false; state = blank(); save(); history.replaceState(null, "", location.pathname); status.textContent = ""; start();
    };
    act.append(share, again);
    body.append(act);
  };
  // a result opened from a link becomes the reader's own once they carry on with it
  const adopt = () => { if (fromLink) { fromLink = false; history.replaceState(null, "", location.pathname); status.textContent = ""; } };

  const mpList = (rows) => h("ul", { className: "kp-mps" }, rows.map((m) => {
    const dot = h("span", { className: "kp-dot" });
    dot.style.setProperty("--club", clubVar(m.c));
    const club = (data.clubs.find((c) => c.id === m.c) || { name: m.c === "niez." ? "niezrzeszony" : m.c }).name;
    return h("li", {}, [dot, h("a", { href: `${SITE}posel/${m.i}.html`, textContent: m.n }),
      h("span", { className: "muted", textContent: `${club} · ${Math.round(m.pct * 100)}% · ${fmt(L.basis, { n: m.cnt })}` })]);
  }));

  let mapView = "data";
  // A map: points from pt(answer function) -> {x, y} (y null on a one-axis map), axis end labels, notes.
  // Axis names sit outside the frame; the reader's star and the axis names are obstacles for the club labels,
  // which move up or down (or to the other side of their dot) until they overlap nothing and stay inside.
  const draw = (pt, ends, two, notes = []) => {
    const PX = 64, PY = 34, S = 312;
    const W = S + 2 * PX, H = two ? S + 2 * PY + 22 : 230;
    const clip = (v) => Math.max(-1, Math.min(1, v));
    const X = (x) => PX + ((clip(x) + 1) / 2) * S;
    const Y = (y) => (two ? PY + ((1 - clip(y)) / 2) * S : 100);
    const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "kp-map", role: "img", "aria-label": L.mapTitle });
    const text = (x, y, anchor, t) => svg("text", { x, y, "text-anchor": anchor }, document.createTextNode(t));
    const width = (t) => t.length * 7.2 + 4;
    const boxes = [];   // {x0, y (baseline), w}
    const free = (x0, y, w) => x0 >= 2 && x0 + w <= W - 2 && y - 11 >= 0 && y + 3 <= H &&
      !boxes.some((b) => Math.abs(b.y - y) < 14 && x0 < b.x0 + b.w && b.x0 < x0 + w);
    const fixed = (x, y, anchor, t) => {
      const w = width(t), x0 = anchor === "middle" ? x - w / 2 : anchor === "end" ? x - w : x;
      boxes.push({ x0, y, w });
      g.append(text(x, y, anchor, t));
    };
    const bottom = two ? PY + S : 100;
    g.append(svg("rect", { x: PX, y: two ? PY : 99, width: S, height: two ? S : 2, fill: "none", stroke: "var(--line)" }));
    if (two) {
      g.append(svg("line", { x1: PX + S / 2, y1: PY, x2: PX + S / 2, y2: PY + S, stroke: "var(--line)" }), svg("line", { x1: PX, y1: PY + S / 2, x2: PX + S, y2: PY + S / 2, stroke: "var(--line)" }));
      if (ends.top) fixed(PX + S / 2, PY - 12, "middle", ends.top);
      if (ends.bottom) fixed(PX + S / 2, bottom + 20, "middle", ends.bottom);
    }
    const sideY = two ? bottom + 40 : H - 8;
    if (ends.left) fixed(PX, sideY, "start", `← ${ends.left}`);
    if (ends.right) fixed(PX + S, sideY, "end", `${ends.right} →`);
    const ok = (p) => p && p.x !== null && (!two || p.y !== null);
    let seed = 7;   // the same jitter on every drawing of a one-axis map
    const jitter = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280 - 0.5) * 30;
    for (const m of data.mps) {
      const p = pt((q) => m.pos[idx.get(q.id)]);
      if (!ok(p)) continue;
      const c = svg("circle", { cx: X(p.x), cy: Y(two ? p.y : 0) + (two ? 0 : jitter()), r: 2.5, fill: clubVar(m.c), opacity: 0.35 });
      c.append(svg("title", {}, document.createTextNode(m.n)));
      g.append(c);
    }
    const you = pt((q) => (state.answers[q.id] === "S" ? undefined : state.answers[q.id]));
    const spots = data.clubs.filter((c) => c.size >= 3).map((c) => ({ c, p: pt((q) => c.pos[idx.get(q.id)]) })).filter((x) => ok(x.p))
      .map(({ c, p }) => ({ name: c.name, id: c.id, cx: X(p.x), cy: Y(two ? p.y : 0) }));
    const me = ok(you) ? { name: L.you, cx: X(you.x), cy: Y(two ? you.y : 0), you: true } : null;
    for (const s of [...spots, ...(me ? [me] : [])]) boxes.push({ x0: s.cx - 9, y: s.cy + 5, w: 18 });   // the dots
    const label = (s) => {
      const w = width(s.name);
      const sides = s.cx > W / 2 ? ["end", "start"] : ["start", "end"];
      for (const dy of [0, -14, 14, -28, 28, -42, 42, -56, 56, -70, 70]) {
        for (const side of sides) {
          const gap = s.you ? 20 : 12;   // the reader's label sits on a pill, clear of the ring
          const x = side === "start" ? s.cx + gap : s.cx - gap, x0 = side === "start" ? x : x - w, y = s.cy + 4 + dy;
          if (free(x0, y, w)) { boxes.push({ x0, y, w }); const t = text(x, y, side, s.name); t.box = { x0, y, w }; return t; }
        }
      }
      return null;   // nowhere free: the dot keeps its tooltip
    };
    for (const s of spots) {
      const dot = svg("circle", { cx: s.cx, cy: s.cy, r: 7, fill: clubVar(s.id), stroke: "var(--surface)", "stroke-width": 2 });
      dot.append(svg("title", {}, document.createTextNode(s.name)));
      g.append(svg("g", { class: "club" }, [dot]));
    }
    if (me) {
      // the reader: dashed lines across the map at their place, a ring in the accent, "Ty" on a filled label
      const lines = [svg("line", { x1: PX, y1: me.cy, x2: PX + S, y2: me.cy, stroke: "var(--accent)", "stroke-dasharray": "3 4", opacity: 0.6 })];
      if (two) lines.push(svg("line", { x1: me.cx, y1: PY, x2: me.cx, y2: PY + S, stroke: "var(--accent)", "stroke-dasharray": "3 4", opacity: 0.6 }));
      const ring = [svg("circle", { cx: me.cx, cy: me.cy, r: 9, fill: "var(--surface)", stroke: "var(--accent)", "stroke-width": 4 }),
        svg("circle", { cx: me.cx, cy: me.cy, r: 3, fill: "var(--accent)" })];
      const t = label(me);
      const tag = [];
      if (t) {
        t.setAttribute("fill", "var(--on-accent)");
        tag.push(svg("rect", { x: t.box.x0 - 5, y: t.box.y - 13, width: t.box.w + 6, height: 18, rx: 9, fill: "var(--accent)" }), t);
      }
      g.prepend(...lines.map((l) => { l.setAttribute("class", "you-line"); return l; }));
      g.append(svg("g", { class: "you" }, [...ring, ...tag]));
    }
    for (const s of spots) { const t = label(s); if (t) g.append(svg("g", { class: "club" }, [t])); }
    return h("div", {}, [g, ...notes.map((n) => h("p", { className: "muted kp-note", textContent: n }))]);
  };

  // Editorial map: a classic compass, economically left–right across, progressive–conservative up and down,
  // both from editorial tags. With no answered question on one axis, only the other is drawn.
  const editorialMap = (qs) => {
    const you = point((q) => state.answers[q.id], qs);
    const hasX = you.x !== null, hasY = you.y !== null;
    if (!hasX && !hasY) return h("p", { className: "muted kp-note", textContent: L.edNone });
    // a one-axis map lies across: the social axis is then drawn left (conservative) to right (progressive)
    const pt = (ans) => {
      const p = point(ans, qs);
      return hasX && hasY ? p : { x: hasX ? p.x : p.y, y: null };
    };
    const ends = hasX ? { left: L.axisEconL, right: L.axisEconR, top: L.axisProg, bottom: L.axisCons } : { left: L.axisCons, right: L.axisProg };
    return draw(pt, ends, hasX && hasY, [L.edNote, ...(hasX && hasY ? [] : [hasX ? L.edNoSoc : L.edNoEcon])]);
  };

  // Data map: the two main components of the sitting MPs' votes on this length's questions (from the build).
  const dataMap = (qs) => {
    const c = data.pca[state.len];
    const val = { Y: 1, N: -1, A: 0 };
    const pt = (ans) => {
      const s = [0, 0];
      c.q.forEach((k, j) => {
        const a = ans(data.questions[k]);
        const d = a in val ? val[a] - c.mean[j] : 0;   // a skipped or missed question: the mean
        s[0] += d * c.axes[0][j]; s[1] += d * c.axes[1][j];
      });
      return { x: s[0] / c.scale[0], y: s[1] / c.scale[1] };
    };
    // the questions that pull hardest towards each end of an axis ("tak" pulls towards the sign of its loading)
    const pull = (a, sign) => c.q.map((k, j) => [data.questions[k].short, c.axes[a][j] * sign])
      .sort((x, y) => y[1] - x[1]).slice(0, 3).map((x) => x[0]).join(", ");
    const pct = (v) => `${Math.round(v * 100)}%`;
    return draw(pt, { left: L.axisOpp, right: L.axisCoal, top: fmt(L.axisN, { n: 2 }) }, true, [
      L.dataNote,
      fmt(L.axisDesc1, { share: pct(c.share[0]), plus: pull(0, 1), minus: pull(0, -1) }),
      fmt(L.axisDesc2, { share: pct(c.share[1]), plus: pull(1, 1), minus: pull(1, -1) }),
    ]);
  };

  // a share link opened in a tab already on this page: read it like a fresh visit
  addEventListener("hashchange", () => { if (/^#k=/.test(location.hash)) location.reload(); });

  // ---- start ----
  fetch(root.dataset.src).then((r) => (r.ok ? r.json() : Promise.reject(r.status))).then((d) => {
    data = d;
    data.tiers = Object.fromEntries(Object.entries(d.tiers).map(([k, v]) => [Number(k), v]));
    data.questions.forEach((q, k) => idx.set(q.id, k));
    const m = location.hash.match(/^#k=([1-9][YNASyna-]*)$/);
    const linked = m && decode(m[1]);
    if (linked) { state = linked; fromLink = true; results(); return; }
    try { state = { ...blank(), ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { state = blank(); }
    if (state.len && !data.tiers[state.len]) state = blank();
    start();
  }).catch(() => { status.textContent = L.error; });
})();
