// @ts-check
// The command palette (series sejmomat-szukaj-ux "paleta"), on every page (templates/base.html): Ctrl+K (⌘K), or the
// header's search field, opens a window in the middle of the screen. Empty, it lists the pages seen lately and the
// commands; as one types: numbers ("72/13" a vote, "druk 3444" a print, "posiedzenie 72" a sitting), commands (dark or
// light, layout, English, the tools, pinning the MP whose page is open), MPs by name (api/v1/mps.json) and pages from
// the search index (Pagefind), and last the search page for the words. Arrows choose, Enter opens, Escape closes.
// Pages seen lately stay in this browser only (localStorage "sejmomat-ostatnie", the last 8; the privacy page says so)
// and can be cleared from the palette.
// By voice (static/voice.js, static/voice-words.js): "Szukaj głosem" under the field, and "Obsługa głosem" on every page.
// "pokaż Kukiza", "ostatnie posiedzenie", "ustawa o cudzoziemcach": the page says what it found and opens it only after
// "tak"; unsure, it names up to three and asks which.
(() => {
  const me = /** @type {HTMLScriptElement | null} */ (document.currentScript);
  if (!me) return;
  const el = SM.el;   // static/sm.js
  const L = JSON.parse(me.dataset.labels || "{}");
  const ROOT = me.dataset.root || "", SITE = me.dataset.siteRoot || ROOT;
  const RECENT_KEY = "sejmomat-ostatnie", RECENT_MAX = 8;
  const abs = (/** @type {string} */ rel) => new URL(rel, location.href).href;

  // ---- pages seen lately: this one goes first (not the search page, not a missing page)
  /** @returns {{ u: string, t: string }[]} */
  const recent = () => {
    try {
      const list = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
      return Array.isArray(list) ? list.filter((x) => x && typeof x.u === "string" && typeof x.t === "string").slice(0, RECENT_MAX) : [];
    } catch { return []; }
  };
  if (!me.dataset.noRecent) {
    const title = (document.querySelector("main h1")?.textContent || document.title).replace(/\s+/g, " ").trim();
    const u = location.pathname + location.search;
    try {
      localStorage.setItem(RECENT_KEY, JSON.stringify([{ u, t: title }, ...recent().filter((x) => x.u !== u)].slice(0, RECENT_MAX)));
    } catch { /* not remembered */ }
  }

  // ---- what the palette can offer: { label, hint, go() }
  /** @typedef {{ label: string, hint?: string, kind: string, go: () => void, href?: string }} Item */
  const link = (/** @type {string} */ href) => () => { location.href = href; };
  const click = (/** @type {string} */ sel) => () => { /** @type {HTMLElement | null} */ (document.querySelector(sel))?.click(); };
  const mpMatch = location.pathname.match(/\/posel\/(\d+)\.html$/);
  /** @returns {Item[]} */
  const commands = () => {
    const dark = (document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
    /** @type {Item[]} */
    const list = [
      { label: dark ? L.light : L.dark, kind: L.command, go: click(`[data-theme-pick="${dark ? "light" : "dark"}"]`) },
      ...(document.documentElement.dataset.uklad ? ["sala", "dziennik", "pulpit"].filter((x) => x !== document.documentElement.dataset.uklad)
        .map((x) => ({ label: SM.fill(L.layout, { name: L.layouts[x] }), kind: L.command, go: click(`[data-layout-pick="${x}"]`) })) : []),
    ];
    const other = /** @type {HTMLAnchorElement | null} */ (document.querySelector(".lang a[hreflang]"));
    if (other) list.push({ label: L.language, kind: L.command, go: link(other.href) });
    if (mpMatch) {
      const id = Number(mpMatch[1]);
      /** @type {any[]} */
      let pins = [];
      try { pins = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]"); } catch { pins = []; }
      if (!Array.isArray(pins)) pins = [];
      const pinned = pins.some((m) => m && m.id === id);
      list.push({ label: pinned ? L.unpin : L.pin, kind: L.command, go: async () => {
        if (pinned) pins = pins.filter((m) => m && m.id !== id);
        else {
          const mp = (await mps()).find((m) => m.id === id);
          pins.push({ id, name: mp?.name || document.querySelector("main h1")?.textContent?.trim() || String(id), club: mp?.club || "" });
        }
        try { localStorage.setItem("sejmomat-moi-poslowie", JSON.stringify(pins)); } catch { /* not kept */ }
        dispatchEvent(new Event("sejmomat-my-mps"));
        location.reload();   // the header's list and the page's marks drawn afresh
      } });
    }
    for (const [href, label] of L.tools) list.push({ label, kind: L.tool, go: link(abs(`${ROOT}${href}`)) });
    if (document.querySelector("[data-share-open]")) list.push({ label: L.share, kind: L.tool, go: () => { close(); click("[data-share-open]")(); } });
    return list;
  };
  /** @type {Promise<{ id: number, name: string, club: string, active: boolean }[]> | null} */
  let mpList = null;
  /** @returns {Promise<{ id: number, name: string, club: string, active: boolean }[]>} */
  const mps = () => (mpList ??= fetch(`${SITE}api/v1/mps.json`).then((r) => (r.ok ? r.json() : [])).catch(() => []));
  /** @type {any} */
  let pagefind = null;
  const index = async () => {
    if (pagefind) return pagefind;
    pagefind = await import(abs(`${SITE}pagefind/pagefind.js`));
    await pagefind.options({ baseUrl: new URL(SITE, location.href).pathname });
    await pagefind.init();
    return pagefind;
  };
  /** numbers: a vote, a print, a sitting @returns {Item[]} */
  const numbers = (/** @type {string} */ q) => {
    /** @type {Item[]} */
    const out = [];
    const add = (/** @type {string} */ label, /** @type {string} */ rel) => { const href = abs(`${ROOT}${rel}`); out.push({ label, kind: L.number, href, go: link(href) }); };
    const vote = q.match(/^(?:gł(?:osowanie)?\.?\s*)?(\d{1,3})\s*[/\-–.:]\s*(\d{1,4})$/i);
    if (vote) add(SM.fill(L.vote, { s: vote[1], n: vote[2] }), `glosowanie/${vote[1]}-${vote[2]}.html`);
    const print = q.match(/^(?:druk\s*(?:nr\s*)?)?(\d{1,5}(?:-[a-z])?)$/i);
    if (print && (!/^\d{1,2}$/.test(print[1]) || /druk/i.test(q))) {
      add(SM.fill(L.print, { n: print[1].toUpperCase() }), `druk/${print[1].toUpperCase()}.html`);
    }
    const sitting = q.match(/^(?:posiedzenie|pos\.)\s*(\d{1,3})$/i) || q.match(/^(\d{1,2})$/);
    if (sitting) add(SM.fill(L.sitting, { n: sitting[1] }), `posiedzenie/${sitting[1]}.html`);
    return out;
  };

  // ---- the window
  const input = el("input", { type: "search", className: "pal-input", placeholder: L.placeholder, autocomplete: "off", ariaLabel: L.placeholder });
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", "pal-list");
  input.setAttribute("aria-expanded", "true");
  const list = el("ul", { className: "pal-list", id: "pal-list", role: "listbox", ariaLabel: L.title });
  const foot = el("p", { className: "pal-foot muted small" }, L.keys);
  const shut = el("button", { type: "button", className: "pal-close", textContent: "×", title: L.close, ariaLabel: L.close });
  shut.addEventListener("click", () => close());
  const dialog = el("dialog", { className: "palette", ariaLabel: L.title }, el("div", { className: "pal-box" }, el("div", { className: "pal-top" }, input, shut), list, foot));
  const box = /** @type {HTMLElement} */ (dialog.firstElementChild);
  dialog.addEventListener("click", (e) => { if (e.target === dialog) close(); });
  /** @type {Item[]} */
  let items = [];
  let active = 0;
  let moved = false;   // the reader chose an item with the arrows or the mouse: keep it as results come
  const mark = () => {
    list.querySelectorAll("[role=option]").forEach((n, i) => {
      n.setAttribute("aria-selected", String(i === active));
      if (i === active) { input.setAttribute("aria-activedescendant", n.id); n.scrollIntoView({ block: "nearest" }); }
    });
  };
  /** @param {[string, Item[]][]} groups */
  const show = (groups) => {
    items = [];
    list.replaceChildren(...groups.filter(([, xs]) => xs.length).map(([head, xs]) => el("li", { role: "presentation", className: "pal-group" },
      el("p", { className: "pal-gh", textContent: head }),
      el("ul", { role: "presentation" }, xs.map((x) => {
        const i = items.push(x) - 1;
        const li = el("li", { role: "option", id: `pal-${i}`, className: "pal-item" }, el("span", { className: "pal-label", textContent: x.label }),
          x.hint ? el("span", { className: "pal-hint muted small", textContent: x.hint }) : null,
          el("span", { className: "pal-kind muted small", textContent: x.kind }));
        li.addEventListener("click", () => x.go());
        li.addEventListener("mousemove", () => { if (active !== i) { active = i; moved = true; mark(); } });
        return li;
      })))));
    active = 0;
    mark();
  };
  const fold = SM.fold;
  let ticket = 0;
  const update = async () => {
    const mine = ++ticket;
    const q = input.value.trim();
    if (!q) {
      const seen = recent().filter((x) => x.u !== location.pathname + location.search);
      /** @type {Item[]} */
      const seenItems = seen.map((x) => ({ label: x.t, kind: L.recent, go: link(x.u) }));
      if (seen.length) seenItems.push({ label: L.clear, kind: L.command, go: () => { try { localStorage.removeItem(RECENT_KEY); } catch { /* */ } update(); input.focus(); } });
      show([[L.recentHead, seenItems], [L.commandsHead, commands()]]);
      return;
    }
    const f = fold(q);
    const cmds = commands().filter((x) => fold(x.label).includes(f));
    const searchAll = { label: SM.fill(L.searchFor, { q }), kind: L.search, go: link(abs(`${ROOT}szukaj.html?q=${encodeURIComponent(q)}`)) };
    show([[L.numbersHead, numbers(q)], [L.commandsHead, cmds], [L.searchHead, [searchAll]]]);
    // then MPs by name and pages from the index, when they come
    const people = q.length >= 2 ? (await mps()).filter((m) => fold(m.name).split(/\s+/).some((w) => w.startsWith(f)) || fold(m.name).includes(f))
      .sort((a, b) => Number(b.active) - Number(a.active)).slice(0, 5)
      .map((m) => ({ label: m.name, hint: m.club ? SM_CLUBS.label(m.club) : "", kind: L.mp, go: link(abs(`${ROOT}posel/${m.id}.html`)) })) : [];
    /** @type {Item[]} */
    let pages = [];
    if (q.length >= 3) {
      try {
        const pf = await index();
        const found = await pf.debouncedSearch(q, {}, 180);
        if (found) {
          const data = await Promise.all(found.results.slice(0, 6).map((/** @type {any} */ r) => r.data()));
          pages = data.filter((r) => r.meta?.rodzaj !== "Posłowie" || !people.length)
            .map((r) => ({ label: r.meta?.title || r.url, hint: r.meta?.data || "", kind: r.meta?.rodzaj || L.page, go: link(r.url) }));
        }
      } catch { pages = []; }
    }
    if (mine !== ticket) return;
    const keep = moved ? items[active]?.label : undefined;
    show([[L.numbersHead, numbers(q)], [L.mpsHead, people], [L.pagesHead, pages], [L.commandsHead, cmds], [L.searchHead, [searchAll]]]);
    const again = keep === undefined ? -1 : items.findIndex((x) => x.label === keep);
    if (again > 0) { active = again; mark(); }
  };
  input.addEventListener("input", () => { moved = false; update(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!items.length) return;
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      moved = true;
      mark();
    } else if (e.key === "Enter") {
      e.preventDefault();
      items[active]?.go();
    }
  });
  /** @type {Element | null} */
  let back = null;
  const open = (/** @type {string} */ text = "", byVoice = false) => {
    if (dialog.open) return;
    if (!dialog.isConnected) document.body.append(dialog);
    back = document.activeElement;
    input.value = text;
    moved = false;
    dialog.showModal();
    if (byVoice) voice.button.focus(); else input.focus();
    update();
  };
  const close = () => {
    if (!dialog.open) return;
    dialog.close();
  };
  dialog.addEventListener("close", () => { voice.stop(); if (back instanceof HTMLElement) back.focus(); });
  addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (dialog.open) close(); else open();
    }
  });

  // ---- by voice ----
  const V = {
    label: gettext("Szukaj głosem"), ask: gettext("Kogo albo czego szukasz? Powiedz nazwisko, ustawę albo dział strony."), hint: gettext("Powiedz na przykład: pokaż Kukiza albo ostatnie posiedzenie."),
    confirm: gettext("{what}. Otworzyć?"), did: gettext("Czy chodzi o: {what}?"), yesNo: gettext("Powiedz „tak” albo „nie”."), opening: gettext("Otwieram: {what}."),
    choose: gettext("Nie mam pewności, o co chodzi."), first: gettext("Pierwsze: {what}."), second: gettext("Drugie: {what}."), third: gettext("Trzecie: {what}."),
    which: gettext("Powiedz numer albo zapytaj inaczej."), none: gettext("Nic nie pasuje do „{q}”. Powiedz to inaczej."), again: gettext("Dobrze. Czego szukasz?"),
    unclear: gettext("Nie rozumiem."), missing: gettext("Nie ma takiej strony: {what}."), formerMp: gettext("były poseł lub była posłanka"),
  };
  /** @typedef {{ label: string, say: string, href: string }} Hit what was found, how it is said, where it is */
  /** @type {{ mode: "ask" | "confirm" | "choose", hits: Hit[], last: any[] }} */
  let talk = { mode: "ask", hits: [], last: [] };
  /** the header's menu: the sections, the tools and their pages; `path` from the site's root of this language @returns {{ label: string, path: string, href: string }[]} */
  const menu = () => [...document.querySelectorAll("#site-nav a[href]")].filter((a) => !a.hasAttribute("hreflang")).map((a) => {
    const copy = /** @type {HTMLElement} */ (a.cloneNode(true));
    copy.querySelectorAll(".nav-beta").forEach((b) => b.remove());
    const href = /** @type {HTMLAnchorElement} */ (a).href;
    return { label: (copy.textContent || "").trim(), path: href.replace(abs(ROOT || "./"), ""), href };
  });
  const exists = (/** @type {string} */ href) => fetch(href, { method: "HEAD" }).then((r) => r.ok).catch(() => true);
  const tell = (/** @type {any[]} */ lines) => { talk.last = lines; voice.say(lines); };
  const reply = (/** @type {"ask" | "confirm" | "choose"} */ mode, /** @type {Hit[]} */ hits, /** @type {any[]} */ lines) => {
    talk = { mode, hits, last: lines };
    voice.understood();
    voice.say(lines);
  };
  const visit = async (/** @type {Hit} */ hit) => { if (await voice.finish([SM.fill(V.opening, { what: hit.label })])) location.href = hit.href; };
  /** the laws and other pages for these words, from the search index @returns {Promise<{ hits: Hit[], clear: boolean }>} */
  const pagesFor = async (/** @type {string} */ q, /** @type {boolean} */ law) => {
    try {
      const pf = await index();
      let found = law ? await pf.search(q, { filters: { rodzaj: "Ustawy" } }) : null;
      if (!found?.results.length) found = await pf.search(q);
      const data = await Promise.all(found.results.slice(0, 3).map((/** @type {any} */ r) => r.data()));
      const hits = data.map((r) => ({ label: r.meta?.title || r.url, say: `${r.meta?.title || r.url}${r.meta?.rodzaj ? `, ${r.meta.rodzaj}` : ""}`, href: r.url }));
      return { hits, clear: !!hits[0] && SM_WORDS.inTitle(q, hits[0].label) && !(hits[1] && SM_WORDS.inTitle(q, hits[1].label)) };
    } catch { return { hits: [], clear: false }; }
  };
  /** @param {{ text: string, confidence: number }[]} alts */
  const seek = async (alts) => {
    const asked = alts.map((a) => ({ text: a.text, ...SM_WORDS.request(a.text, SM_VOICE.lang) }));
    const q = asked[0].rest;
    input.value = q;   // the list under the field shows it too
    moved = false;
    update();
    const sureOf = (/** @type {Hit} */ hit) => reply("confirm", [hit], [SM.fill(V.confirm, { what: hit.say })]);
    for (const a of asked) {
      const n = SM_WORDS.numbered(a.text), item = n && numbers(n)[0];
      if (item && item.href) {
        if (await exists(item.href)) sureOf({ label: item.label, say: item.label, href: item.href });
        else reply("ask", [], [SM.fill(V.missing, { what: item.label }), V.ask]);
        return;
      }
      const page = SM_WORDS.place(a.rest, menu());
      if (page) {
        const href = page.href || abs(`${ROOT}${page.path}`);
        const label = page.label || (page.path === "index.html" ? gettext("Strona główna") : page.path === "prywatnosc.html" ? gettext("Prywatność") : gettext("Metodologia"));
        sureOf({ label, say: label, href });
        return;
      }
    }
    const list = await mps();
    const ranked = asked.map((a) => (a.law ? [] : SM_WORDS.people(a.rest, list)));
    const best = ranked.find((r) => r.length && r[0].score === 1) || ranked.find((r) => r.length) || [];
    /** @returns {Hit} */
    const mpHit = (/** @type {any} */ { who }) => ({ label: who.name, say: [who.name, who.active ? L.mp : V.formerMp, who.club ? SM_CLUBS.label(who.club) : ""].filter(Boolean).join(", "), href: abs(`${ROOT}posel/${who.id}.html`) });
    const exact = best.filter((r) => r.score === 1), inOffice = exact.filter((r) => r.who.active);
    if (exact.length === 1 || inOffice.length === 1) { sureOf(mpHit(inOffice[0] || exact[0])); return; }
    let hits = (exact.length ? exact : best).slice(0, 3).map(mpHit);
    if (!hits.length) {
      const pages = await pagesFor(q, asked[0].law);
      if (pages.clear) { sureOf(pages.hits[0]); return; }
      hits = pages.hits;
    }
    if (!voice.on) return;
    if (!hits.length) voice.again([SM.fill(V.none, { q })]);
    else if (hits.length === 1) reply("confirm", hits, [SM.fill(V.did, { what: hits[0].say })]);
    else reply("choose", hits, [V.choose, ...hits.map((x, i) => SM.fill([V.first, V.second, V.third][i], { what: x.say })), V.which]);
  };
  const voice = SM_VOICE.panel({
    scope: "search", label: V.label,
    begin: () => reply("ask", [], [V.ask]),
    remind: () => (talk.mode === "ask" ? [V.hint] : talk.last),
    heard: (/** @type {{ text: string, confidence: number }[]} */ alts) => {
      const { cmd, sure } = SM_WORDS.hear(alts, SM_VOICE.lang);
      if (cmd === "stop") { voice.stop(gettext("Koniec. Mikrofon wyłączony.")); return; }
      if (cmd === "repeat") { tell(talk.last); return; }
      if (cmd === "help") { tell([V.hint]); return; }
      const pick = cmd && /^pick[123]$/.test(cmd) ? Number(cmd[4]) - 1 : -1;
      if (talk.mode === "confirm") {
        if (sure && (cmd === "Y" || cmd === "open")) { visit(talk.hits[0]); return; }
        if (sure && (cmd === "N" || cmd === "other")) { reply("ask", [], [V.again]); return; }
        if (cmd) { voice.again([V.unclear, V.yesNo]); return; }
      } else if (talk.mode === "choose") {
        if (sure && talk.hits[pick]) { visit(talk.hits[pick]); return; }
        if (sure && (cmd === "N" || cmd === "other")) { reply("ask", [], [V.again]); return; }
        if (cmd) { voice.again([V.unclear, V.which]); return; }
      } else if (cmd === "Y" || cmd === "N") { voice.again([V.hint]); return; }
      seek(alts);
    },
  });
  /** @type {Element} */ (box.firstElementChild).after(voice.node);
  SM_VOICE.entry({ when: () => true, toggle: () => { if (!dialog.open) open("", true); voice.toggle(); } });

  // the header's search field opens the palette with what is typed in it
  const field = /** @type {HTMLInputElement | null} */ (document.getElementById("site-q"));
  if (field && "showModal" in dialog) {
    // on a click, Enter or the first letter, never on focus alone: closing the palette gives the field its focus
    // back, which would open it again at once
    const take = () => { const text = field.value; field.value = ""; open(text); };
    field.addEventListener("click", take);
    field.addEventListener("input", take);
    field.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === "ArrowDown") { e.preventDefault(); take(); } });
    field.setAttribute("aria-haspopup", "dialog");
    field.setAttribute("aria-keyshortcuts", "Control+K");
  }
  window.SejmomatPalette = { open };
})();
