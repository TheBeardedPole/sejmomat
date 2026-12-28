// @ts-check
// The amendment viewer (templates/_amend.html): the reader's choice of view for what an amendment changes (today's
// adaptive one, in the text, side by side, after the amendment, a list), of words or phrases, the lines beyond a
// change, the whole article, the act around it, a printout. The views are drawn by static/amenddiff.js from each
// change's data-av-change; "today's" view is the server's own html and is put back as it was.
// The reader's choice is kept in this browser (localStorage "sejmomat-widok-poprawki") and, once made, in the
// address (?widok=…&zakres=…), so a copied address opens the same view; an address's view is not saved over the
// reader's own.
(() => {
  "use strict";
  const w = /** @type {any} */ (window);
  const { el } = w.SM;
  const A = w.SM_AMEND;
  const KEY = "sejmomat-widok-poprawki";
  const VIEWS = ["dzis", "tekst", "obok", "po", "lista"];
  const MODES = ["slowa", "frazy"];
  const STEP = 3;

  /** @type {{ view: string, mode: string }} */
  let pref = { view: "dzis", mode: "slowa" };
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) || "null");
    if (kept && VIEWS.includes(kept.view)) pref.view = kept.view;
    if (kept && MODES.includes(kept.mode)) pref.mode = kept.mode;
  } catch (e) { /* no storage: the default */ }
  const q = new URLSearchParams(location.search);
  if (VIEWS.includes(q.get("widok") || "")) pref.view = /** @type {string} */ (q.get("widok"));
  if (MODES.includes(q.get("zakres") || "")) pref.mode = /** @type {string} */ (q.get("zakres"));

  /** @type {Map<string, Promise<any>>} */
  const acts = new Map();
  const here = /** @type {HTMLScriptElement | null} */ (document.currentScript);
  const dane = here ? new URL("../dane/ustawa/", here.src).href : "";
  /** The whole act, [[label, one-liner, [[depth, line], …]], …], loaded once. @param {string} act */
  const fetchAct = (act) => {
    if (!acts.has(act)) acts.set(act, w.SM.json(`${dane}${act}.json`));
    return /** @type {Promise<any>} */ (acts.get(act));
  };

  /** @typedef {{ box: HTMLElement, data: any, view: HTMLElement, orig: Node[], up: number, down: number, full: boolean, sync?: () => void }} Ch */

  /** @type {{ box: HTMLElement, ctl: HTMLElement, changes: Ch[], panel: HTMLElement | null, refresh: () => void }[]} */
  const viewers = [];

  /** The address with the reader's view, for a copied link. @param {string} [hash] */
  const address = (hash) => {
    const u = new URL(location.href);
    u.searchParams.set("widok", pref.view);
    if (pref.view !== "dzis") u.searchParams.set("zakres", pref.mode); else u.searchParams.delete("zakres");
    u.hash = hash || u.hash;
    return u.href;
  };

  function remember() {
    try { localStorage.setItem(KEY, JSON.stringify(pref)); } catch (e) { /* not kept */ }
    history.replaceState(null, "", address());
  }

  /**
   * The text of the change in the chosen view, or today's as the server drew it.
   * @param {Ch} c
   */
  function draw(c) {
    const view = /** @type {any} */ (pref.view);
    if (c.full) { drawFull(c); return; }
    if (view === "dzis") {
      c.view.replaceChildren(...c.orig.map((n) => n.cloneNode(true)));
    } else {
      c.view.innerHTML = A.render(c.data, view, pref.mode, w.gettext);
    }
    unfold(c);
  }

  /** The lines beyond the rows, as many as the reader has unfolded, in the view's rows. @param {Ch} c */
  function unfold(c) {
    const pair = c.view.querySelector(".av-pairs");
    const rows = pair || c.view.querySelector(".rows");
    if (!rows) return;
    const up = c.up ? c.data.u.slice(-c.up) : [], down = c.data.d.slice(0, c.down);
    if (up.length) rows.insertAdjacentHTML("afterbegin", A.farRows(up, !!pair));
    if (down.length) rows.insertAdjacentHTML("beforeend", A.farRows(down, !!pair));
  }

  /** The change in its whole article (the act is loaded the first time). @param {Ch} c */
  function drawFull(c) {
    const box = /** @type {HTMLElement} */ (c.box.closest("[data-av]"));
    c.view.replaceChildren(el("p", { className: "muted" }, w.gettext("Wczytuję ustawę…")));
    fetchAct(box.dataset.act || "").then((act) => {
      const art = act.find((/** @type {any} */ a) => a[0] === c.data.a);
      if (!c.full) return;
      if (!art) { c.full = false; draw(c); return; }
      c.view.innerHTML = A.article(art[2], c.data, pref.mode);
    }).catch(() => { c.full = false; c.view.replaceChildren(el("p", { className: "muted" }, w.gettext("Nie udało się wczytać ustawy."))); });
  }

  /** @param {HTMLElement} box */
  function enhance(box) {
    const ctl = /** @type {HTMLElement} */ (box.querySelector("[data-av-ctl]"));
    /** @type {Ch[]} */
    const changes = [];
    for (const node of /** @type {HTMLElement[]} */ ([...box.querySelectorAll("[data-av-change]")])) {
      const view = /** @type {HTMLElement} */ (node.querySelector(".av-view"));
      let data;
      try { data = JSON.parse(node.dataset.avChange || ""); } catch (e) { continue; }
      /** @type {Ch} */
      const c = { box: node, data, view, orig: [...view.childNodes], up: 0, down: 0, full: false };
      changes.push(c);
      // before and after the rows: more of the lines around, three at a time; the whole article
      if (data.u.length || data.d.length || data.a) {
        const more = el("div", { className: "av-more no-print" });
        const upBtn = el("button", { type: "button", className: "av-btn" });
        const downBtn = el("button", { type: "button", className: "av-btn" });
        const fullBtn = el("button", { type: "button", className: "av-btn", "aria-pressed": "false" }, w.gettext("Cały artykuł"));
        const sync = () => {
          const rowless = pref.view === "lista";   // a list has no rows to unfold into
          upBtn.hidden = rowless || c.full || c.up >= data.u.length;
          downBtn.hidden = rowless || c.full || c.down >= data.d.length;
          const higher = w.SM.fill(w.gettext("{n} wyżej"), { n: Math.min(STEP, data.u.length - c.up) });
          const lower = w.SM.fill(w.gettext("{n} niżej"), { n: Math.min(STEP, data.d.length - c.down) });
          upBtn.textContent = "▲ " + higher;
          downBtn.textContent = "▼ " + lower;
          fullBtn.hidden = !data.a;
          fullBtn.setAttribute("aria-pressed", String(c.full));
          fullBtn.classList.toggle("on", c.full);
        };
        upBtn.onclick = () => { c.up += STEP; draw(c); sync(); };
        downBtn.onclick = () => { c.down += STEP; draw(c); sync(); };
        fullBtn.onclick = () => { c.full = !c.full; draw(c); sync(); };
        more.append(upBtn, downBtn, fullBtn);
        c.view.after(more);
        c.sync = sync;
        sync();
      }
      // a link to this change, with the view in the address
      const instr = node.querySelector(".av-instr"), fold = node.querySelector(":scope > summary");
      const link = el("button", {
        type: "button", className: "av-link no-print", title: w.gettext("Kopiuj link do tej zmiany"), "aria-label": w.gettext("Kopiuj link do tej zmiany"),
        onclick: (/** @type {Event} */ e) => { e.preventDefault(); e.stopPropagation(); copy(address(`#${node.id}`), link); },
      }, "🔗");
      // never inside a <summary>: a button in a button is lost to a screen reader; a folded change has it once opened
      const alone = () => el("p", { className: "av-instr no-print" }, link);
      if (instr) instr.append(link); else if (fold) fold.after(alone()); else node.prepend(alone());
    }
    if (!changes.length) return;

    // the reader's choice of view and of words or phrases
    /** @type {Record<string, string>} */
    const labels = { dzis: w.gettext("Dziś"), tekst: w.gettext("W tekście"), obok: w.gettext("Obok siebie"), po: w.gettext("Po poprawce"), lista: w.gettext("Lista zmian") };
    const viewBtns = VIEWS.map((v) => el("button", {
      type: "button", className: "av-btn", "data-view": v, onclick: () => { pref.view = v; remember(); refresh(); },
    }, labels[v]));
    const modeBtns = MODES.map((m) => el("button", {
      type: "button", className: "av-btn", "data-mode": m, onclick: () => { pref.mode = m; remember(); refresh(); },
    }, m === "slowa" ? w.gettext("Słowa") : w.gettext("Frazy")));
    const modeBox = el("div", { className: "av-seg", role: "group", "aria-label": w.gettext("Drobiazgowość") }, modeBtns);
    const panelBtn = box.dataset.outline && box.dataset.outline !== "[]"
      ? el("button", { type: "button", className: "av-btn", "aria-pressed": "false", onclick: () => togglePanel() }, w.gettext("Ustawa wokół")) : null;
    const printBtn = el("button", { type: "button", className: "av-btn", onclick: () => printIt() }, w.gettext("Drukuj"));
    const linkBtn = el("button", { type: "button", className: "av-btn", onclick: () => copy(address(`#${changes[0].box.id}`), linkBtn) }, w.gettext("Kopiuj link"));
    ctl.append(
      el("div", { className: "av-seg", role: "group", "aria-label": w.gettext("Widok różnicy") }, viewBtns),
      modeBox,
      el("span", { className: "av-ctl-end" }, panelBtn, linkBtn, printBtn),
    );
    ctl.hidden = false;

    /** @type {HTMLElement | null} */
    let panel = null;
    function togglePanel() {
      if (panel) { panel.remove(); panel = null; box.classList.remove("has-panel"); /** @type {HTMLElement} */ (panelBtn).setAttribute("aria-pressed", "false"); return; }
      const made = buildPanel(box);
      panel = made;
      box.append(made);
      box.classList.add("has-panel");
      /** @type {HTMLElement} */ (panelBtn).setAttribute("aria-pressed", "true");
    }
    function printIt() {
      box.dataset.printing = "";
      for (const d of box.querySelectorAll("details")) d.open = true;
      document.documentElement.classList.add("av-print");
      const done = () => { delete box.dataset.printing; document.documentElement.classList.remove("av-print"); window.removeEventListener("afterprint", done); };
      window.addEventListener("afterprint", done);
      window.print();
    }
    function refresh() {
      for (const b of viewBtns) { const on = b.dataset.view === pref.view; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
      for (const b of modeBtns) { const on = b.dataset.mode === pref.mode; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
      modeBox.hidden = pref.view === "dzis";
      box.dataset.avView = pref.view;
      for (const c of changes) { draw(c); if (c.sync) c.sync(); }
    }
    viewers.push({ box, ctl, changes, panel, refresh });
    refresh();
  }

  /**
   * The act around the amendment: the articles near the first one it touches, the whole act on request.
   * @param {HTMLElement} box
   */
  function buildPanel(box) {
    /** @type {[string, string, number][]} */
    const near = JSON.parse(box.dataset.outline || "[]");
    const list = el("ul", { className: "av-arts" });
    const artWord = w.gettext("art.");
    /** @param {string} label @param {string} line @param {boolean} on @param {[number, string][]} [lines] */
    const item = (label, line, on, lines) => {
      const li = el("li", { className: on ? "on" : "" });
      const b = el("button", { type: "button", className: "av-art", "aria-expanded": "false" }, el("b", {}, `${artWord} ${label}`), " ", el("span", { lang: "pl" }, line.replace(/^Art\.\s*\S+\s*/, "")));
      const body = el("div", { className: "av-art-body", lang: "pl", hidden: true });
      b.onclick = () => {
        const open = body.hidden;
        const fill = (/** @type {[number, string][]} */ ls) => { body.replaceChildren(...ls.map(([d, s]) => el("p", { style: `--d:${d}` }, s))); };
        if (open && !body.childNodes.length) {
          if (lines) fill(lines);
          else fetchAct(box.dataset.act || "").then((act) => { const a = act.find((/** @type {any} */ x) => x[0] === label); if (a) fill(a[2]); });
        }
        body.hidden = !open;
        b.setAttribute("aria-expanded", String(open));
      };
      li.append(b, body);
      return li;
    };
    for (const [label, line, on] of near) list.append(item(label, line, !!on));
    const all = el("button", { type: "button", className: "av-btn" }, w.gettext("Pokaż całą ustawę"));
    all.onclick = () => {
      all.disabled = true;
      fetchAct(box.dataset.act || "").then((act) => {
        list.replaceChildren(...act.map((/** @type {any} */ a) => item(a[0], a[1], a[0] === box.dataset.art, a[2])));
        const on = list.querySelector("li.on");
        if (on) on.scrollIntoView({ block: "center" });
        all.remove();
      }).catch(() => { all.disabled = false; all.textContent = w.gettext("Nie udało się wczytać ustawy."); });
    };
    return el("aside", { className: "av-panel no-print", "aria-label": w.gettext("Ustawa wokół") },
      el("p", { className: "df-h" }, w.gettext("Ustawa wokół")), list, all);
  }

  /** @param {string} text @param {HTMLElement} on */
  function copy(text, on) {
    const done = () => { const was = on.textContent; on.classList.add("done"); on.title = w.gettext("Skopiowano"); if (on.textContent) { on.textContent = w.gettext("Skopiowano"); setTimeout(() => { on.textContent = was; on.classList.remove("done"); }, 1500); } else setTimeout(() => on.classList.remove("done"), 1500); };
    (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(done).catch(() => { prompt(w.gettext("Skopiuj link"), text); });
  }

  // the amendment's wording, folded to three lines with "więcej" when longer
  for (const box of /** @type {HTMLElement[]} */ ([...document.querySelectorAll("[data-av-clamp]")])) {
    box.classList.add("av-clamp");
    if (box.scrollHeight <= box.clientHeight + 2) { box.classList.remove("av-clamp"); continue; }
    const more = el("button", { type: "button", className: "av-btn av-textmore no-print", "aria-expanded": "false" }, w.gettext("więcej"));
    more.onclick = () => { const open = box.classList.toggle("av-clamp"); more.textContent = open ? w.gettext("więcej") : w.gettext("mniej"); more.setAttribute("aria-expanded", String(!open)); };
    box.after(more);
  }

  for (const box of /** @type {HTMLElement[]} */ ([...document.querySelectorAll("[data-av]")])) enhance(box);
  // an address with a change in it (#poprawka-5-zmiana-2) opens its folded change
  const target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (target instanceof HTMLDetailsElement) target.open = true;
  if (target) target.scrollIntoView();
})();
