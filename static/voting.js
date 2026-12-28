// @ts-check
// A vote's page (templates/voting.html):
//   - the votes by club ([data-vote-clubs], templates/_votes.html club_votes): a club's row opens its MPs' names by
//     vote, those who did not vote split into away, left the hall and in the hall without voting (data-left,
//     data-hall from sejmomat/absences.py), those against the club's line marked; names from dane/poslowie.json,
//     loaded on first use;
//   - the reader's pinned MPs (localStorage "sejmomat-moi-poslowie", static/header.js): a line under the result and
//     rows on top of the clubs, each with their vote;
//   - a small menu at each number of the result: show those MPs, copy the number with what it counts, cite;
//   - "Cytuj i osadź": the dialog's two texts, copied with a button.
(() => {
  const el = SM.el;
  const table = /** @type {HTMLElement | null} */ (document.querySelector("[data-vote-clubs]"));
  if (!table) return;
  const T = table.dataset;
  const L = JSON.parse(T.labels || "{}");
  /** @type {Record<string, Record<string, number[]>>} club -> code -> ids */
  const ballots = JSON.parse(T.ballots || "{}");
  /** @type {Promise<Record<string, string>> | null} */
  let names = null;
  const loadNames = () => names ??= SM.json(T.mps || "").catch((e) => { names = null; throw e; });
  const ids = (/** @type {string | undefined} */ s) => new Set((s || "").split(",").filter(Boolean).map(Number));
  const ORDER = ["Y", "A", "N", "X"];

  // ---- a club's names, by vote
  const fill = async (/** @type {HTMLElement} */ row, /** @type {HTMLElement} */ cell) => {
    const n = await loadNames();
    const groups = ballots[row.dataset.club || ""] || {};
    const rebels = ids(row.dataset.rebels), hall = ids(row.dataset.hall), left = ids(row.dataset.left);
    /** @type {[string, string, number[], Record<string, string>][]} */
    const lists = [];
    for (const code of ORDER) {
      const g = groups[code];
      if (!g?.length) continue;
      if (code === "X") {
        const away = g.filter((id) => !hall.has(id) && !left.has(id)), gone = g.filter((id) => left.has(id)), there = g.filter((id) => hall.has(id));
        if (away.length) lists.push(["X", L.absent, away, {}]);
        if (gone.length) lists.push(["L", L.left, gone, { className: "left-hall", title: L.leftTip }]);
        if (there.length) lists.push(["H", L.hall, there, { className: "in-hall", title: L.hallTip }]);
      } else lists.push([code, L[code], g, {}]);
    }
    const colour = row.style.getPropertyValue("--kc");
    cell.replaceChildren(...lists.map(([code, label, g, extra]) => {
      const fig = el("i", { className: `vfig ${code}` });
      fig.setAttribute("aria-hidden", "true");
      if (colour) fig.style.setProperty("--kc", colour);
      return el("div", {},
        el("p", { className: `v-${code}` }, fig, el("strong", { textContent: label }), ` (${g.length})`),
        el("ul", {}, g.map((id) => el("li", rebels.has(id) ? { className: "rebel", title: L.rebel } : extra,
          el("a", { href: `${T.root}posel/${id}.html`, textContent: n[id] ?? `#${id}` })))));
    }));
  };
  for (const row of /** @type {NodeListOf<HTMLElement>} */ (table.querySelectorAll(".vt-club"))) {
    const btn = /** @type {HTMLButtonElement} */ (row.querySelector(".vt-toggle"));
    const panel = /** @type {HTMLElement} */ (document.getElementById(btn.getAttribute("aria-controls") || ""));
    const cell = /** @type {HTMLElement} */ (panel.querySelector(".name-cols"));
    const toggle = () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", String(open));
      row.classList.toggle("open", open);
      panel.hidden = !open;
      if (open && !cell.childElementCount) {
        cell.replaceChildren(el("p", { className: "muted", textContent: L.loading }));
        fill(row, cell).catch(() => cell.replaceChildren(el("p", { className: "muted", role: "alert", textContent: "…" })));
      }
    };
    row.addEventListener("click", (e) => { if (!(e.target instanceof Element && e.target.closest("a"))) toggle(); });
  }

  // ---- the reader's pinned MPs
  /** @type {{id: number, name: string}[]} */
  let mine = [];
  try { mine = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]").filter((/** @type {any} */ m) => m && m.id); } catch { mine = []; }
  if (mine.length) {
    /** @type {Map<number, [string, string]>} */
    const seat = new Map();
    for (const [club, groups] of Object.entries(ballots)) for (const [code, g] of Object.entries(groups)) for (const id of g) seat.set(Number(id), [code, club]);
    const figure = (/** @type {number} */ id) => {
      const s = seat.get(id);
      const f = el("i", { className: `vfig ${code(id) || "X"}` });
      f.setAttribute("aria-hidden", "true");
      if (s) f.style.setProperty("--kc", window.SM_CLUBS.colourVar(s[1]));
      return f;
    };
    // who did not vote: away, left the hall or in it without voting, as the club rows say
    const left = new Set(), hall = new Set();
    for (const row of /** @type {NodeListOf<HTMLElement>} */ (table.querySelectorAll(".vt-club"))) {
      ids(row.dataset.left).forEach((id) => left.add(id));
      ids(row.dataset.hall).forEach((id) => hall.add(id));
    }
    const code = (/** @type {number} */ id) => { const s = seat.get(id); return !s ? "" : s[0] !== "X" ? s[0] : left.has(id) ? "L" : hall.has(id) ? "H" : "X"; };
    const vote = (/** @type {number} */ id) => { const c = code(id); return !c ? "—" : c === "L" ? L.leftOne : c === "H" ? L.hallOne : L[c]; };
    const line = /** @type {HTMLElement | null} */ (document.querySelector("[data-mine-line]"));
    if (line) {
      line.hidden = false;
      mine.forEach((m, i) => line.append(i ? " · " : "", figure(Number(m.id)), el("a", { href: `${T.root}posel/${m.id}.html`, textContent: m.name }), ` ${vote(Number(m.id))}`));
    }
    const rows = /** @type {HTMLElement | null} */ (table.querySelector("[data-mine]"));
    if (rows) {
      rows.hidden = false;
      rows.append(el("p", { className: "vt-mine-h", textContent: L.mine }), ...mine.map((m) => {
        const s = seat.get(Number(m.id));
        const r = el("div", { className: "vt-r vt-mine-r" }, el("span", { className: "vt-n" }, el("a", { href: `${T.root}posel/${m.id}.html`, textContent: m.name })),
          ...ORDER.map((code) => el("span", { className: `vt-c ${code}` }, s && s[0] === code ? figure(Number(m.id)) : "")));
        if (s) r.style.setProperty("--kc", window.SM_CLUBS.colourVar(s[1]));
        return r;
      }));
    }
  }

  // ---- a menu at each number of the result
  const result = /** @type {HTMLElement | null} */ (document.querySelector("[data-vote-result]"));
  const R = result ? JSON.parse(result.dataset.labels || "{}") : {};
  const url = /** @type {HTMLLinkElement | null} */ (document.querySelector('link[rel="canonical"]'))?.href || location.href;
  const copy = (/** @type {string} */ text, /** @type {HTMLElement} */ say) => navigator.clipboard?.writeText(text).then(() => {
    say.textContent = R.copied || L.copied || "✓";
    setTimeout(() => { say.textContent = ""; }, 2500);
  }, () => {});
  const cite = /** @type {HTMLDialogElement | null} */ (document.getElementById("cytuj"));
  // the MPs who voted one way, by club, in a window
  const listOf = async (/** @type {string} */ code) => {
    const n = await loadNames();
    const box = el("dialog", { className: "cite-dialog vnames-dialog" });
    const close = el("button", { type: "button", className: "icon-btn", textContent: "×", title: R.close });
    close.setAttribute("aria-label", R.close);
    close.addEventListener("click", () => box.close());
    const clubs = Object.entries(ballots).filter(([, g]) => g[code]?.length).sort((a, b) => b[1][code].length - a[1][code].length);
    box.append(el("div", { className: "cite-head" }, el("h2", {}, `${R[`list${code}`]} (${clubs.reduce((s, [, g]) => s + g[code].length, 0)})`), close),
      el("ul", { className: "vnames" }, clubs.map(([club, g]) => el("li", {}, el("b", {}, SM.clubName(club, T.root || "")), " ",
        g[code].map((id, i) => [i ? ", " : "", el("a", { href: `${T.root}posel/${id}.html`, textContent: n[id] ?? `#${id}` })])))));
    box.addEventListener("close", () => box.remove());
    document.body.append(box);
    box.showModal();
  };
  if (result) {
    for (const li of /** @type {NodeListOf<HTMLElement>} */ (result.querySelectorAll(".rbar-nums li"))) {
      const code = ["Y", "N", "A", "X"].find((c) => li.classList.contains(c));
      if (!code) continue;
      const n = Number(li.querySelector("b")?.textContent || 0);
      const said = el("span", { className: "muted vnum-said", role: "status" });
      const menu = el("details", { className: "vnum-menu" });
      const sum = el("summary", { title: R.more });
      sum.setAttribute("aria-label", `${R.more}: ${li.textContent?.trim()}`);
      sum.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>';
      const item = (/** @type {string} */ text, /** @type {() => void} */ act) => {
        const b = el("button", { type: "button", textContent: text });
        b.addEventListener("click", () => { act(); if (text !== R.copy) menu.open = false; });
        return el("li", {}, b);
      };
      const line = `${SM.fill(R[code], { n })}. ${result.dataset.kicker}, ${result.dataset.agenda} (${result.dataset.when}). Sejmomat: ${url}`;
      menu.append(sum, el("ul", {}, item(R.show, () => { listOf(code).catch(() => {}); }), item(R.copy, () => copy(line, said)),
        cite ? item(R.cite, () => cite.showModal()) : null));
      li.append(menu, said);
      if (!n) menu.hidden = true;
    }
    // one menu open at a time; a click elsewhere closes it
    document.addEventListener("click", (e) => {
      for (const m of /** @type {NodeListOf<HTMLDetailsElement>} */ (document.querySelectorAll(".vnum-menu[open]"))) {
        if (!(e.target instanceof Node && m.contains(e.target))) m.open = false;
      }
    });
  }

  // ---- "Cytuj i osadź"
  if (cite) {
    for (const b of document.querySelectorAll("[data-cite-open]")) b.addEventListener("click", () => cite.showModal());
    const areas = cite.querySelectorAll("textarea");
    const say = /** @type {HTMLElement} */ (cite.querySelector("[data-copied]"));
    for (const b of /** @type {NodeListOf<HTMLElement>} */ (cite.querySelectorAll("[data-copy-from]"))) {
      b.addEventListener("click", () => copy(areas[Number(b.dataset.copyFrom)].value, say));
    }
    for (const a of areas) a.addEventListener("focus", () => a.select());
    cite.addEventListener("click", (e) => { if (e.target === cite) cite.close(); });
  }
})();
