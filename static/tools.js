// The tools' shared pieces (Co gdyby?: static/gdyby.js, Przewiduj: static/predict.js), on the choices of the series
// ux/wybory/sejmomat-narzedzia-ux.json: the bar's actions (undo, clear, share: templates/_tools.html), the brush,
// the result as bars with the majority's tick (real vote and the reader's), the changes by club, the list of
// changes with undo, and sharing: the link, a picture with the hall, a ready sentence, a citation and a frame
// for other sites. window.SMTools; loaded after static/hall.js and before the tool's script.
(() => {
  const el = SM.el;
  const CODES = ["Y", "N", "A", "X"];
  const WORD = { Y: gettext("za"), N: gettext("przeciw"), A: gettext("wstrz."), X: gettext("nie gł."), "?": gettext("bez typu") };
  // the frame's mode: ?ramka=1 shows the result and the hall alone, for other sites (templates set the class early)
  const embedded = document.documentElement.classList.contains("tool-embed");

  // ---- the bar's buttons: undo, clear, share (data-tool-act); a tool hands its handlers over ----
  const bar = (handlers) => {
    const btns = {};
    for (const b of document.querySelectorAll("[data-tool-act]")) {
      const act = b.dataset.toolAct;
      if (!handlers[act]) { b.hidden = true; continue; }
      btns[act] = b;
      b.disabled = act === "share" ? false : true;
      b.addEventListener("click", () => handlers[act]());
    }
    return { set: (act, on) => { if (btns[act]) btns[act].disabled = !on; } };
  };

  // ---- undo: the state before each change, newest last ----
  const undoStack = (limit = 100) => {
    const steps = [];
    return {
      push(label, before) { steps.push({ label, before: new Map(before) }); if (steps.length > limit) steps.shift(); },
      pop() { return steps.pop() || null; },
      clear() { steps.length = 0; },
      get size() { return steps.length; },
      list() { return steps.slice(); },
    };
  };

  // ---- the brush: a vote picked here, then dragged across seats (static/chamber.js) ----
  const brush = (box, { codes = CODES, extra = null } = {}) => {
    let on = null;
    const buttons = [];
    const set = (code) => {
      on = on === code ? null : code;
      for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.code === on));
      box.classList.toggle("brush-on", !!on);
    };
    const btn = (code, label) => {
      const b = el("button", { type: "button", className: `tool-brush-b v-${code}` }, CODES.includes(code) && el("i", { className: `vfig ${code}` }), label);
      b.dataset.code = code;
      b.setAttribute("aria-pressed", "false");
      b.onclick = () => set(code);
      buttons.push(b);
      return b;
    };
    const node = el("div", { className: "tool-brush", role: "group", "aria-label": gettext("Pędzel") },
      el("span", { className: "tool-brush-l" }, el("b", {}, gettext("Pędzel")), " ", gettext("wybierz głos i przeciągnij po miejscach")),
      codes.map((c) => btn(c, WORD[c])), extra && btn(extra[0], extra[1]));
    return { node, get: () => on, off: () => { if (on) set(on); } };
  };

  // ---- the result: one bar per row, the votes "za" the vote needs as a tick (templates/_frame.html result_bar) ----
  // rows: [{ label, t: {Y, N, A, X, "?"}, need, note }]; total: the seats counted (the bar's width)
  const bars = (rows) => el("div", { className: "tool-bars" }, rows.map((r) => {
    const total = CODES.reduce((s, k) => s + (r.t[k] || 0), 0) + (r.t["?"] || 0);
    return el("div", { className: `tool-bar-row${r.mine ? " mine" : ""}` },
      el("span", { className: "tool-bar-l" }, r.label),
      el("div", { className: "rbar-track", "aria-hidden": "true" },
        el("div", { className: "rbar-bar" }, [...CODES, "?"].filter((k) => r.t[k]).map((k) =>
          el("i", { className: k === "?" ? "U" : k, style: `flex:${r.t[k]}` }))),
        total && r.need ? el("i", { className: "rbar-tick", style: `left:${(Math.min(r.need, total) / total * 100).toFixed(1)}%` }) : null),
      el("span", { className: "tool-bar-n" }, r.note));
  }));

  // ---- changes by club: each club with changed votes, a figure per changed MP in the club's colour and its
  // count per vote (a vote gained "+", lost "−"); clubs in the order given (by size, the same for every club) ----
  const byClub = (clubs, base, now, clubOf, name) => {
    const rows = [];
    for (const club of clubs) {
      const moved = [...now].filter(([mp, c]) => clubOf.get(mp) === club && base.get(mp) !== c);
      if (!moved.length) continue;
      const d = { Y: 0, N: 0, A: 0, X: 0, "?": 0 };
      for (const [mp, c] of moved) { d[c] += 1; d[base.get(mp)] -= 1; }
      const parts = ["Y", "N", "A"].filter((k) => d[k]).map((k) => `${d[k] > 0 ? "+" : "−"}${Math.abs(d[k])} ${WORD[k]}`);
      if (!parts.length) parts.push(...["X", "?"].filter((k) => d[k]).map((k) => `${d[k] > 0 ? "+" : "−"}${Math.abs(d[k])} ${WORD[k]}`));
      const colour = SM_CLUBS.colourVar(club);
      rows.push(el("li", { style: `--kc:${colour}` },
        el("span", { className: "tool-club-n" }, SM.clubLogo(club), name(club)),
        el("span", { className: "tool-club-f", "aria-hidden": "true" }, moved.map(([, c]) => el("i", { className: `vfig ${c === "?" ? "X" : c}` }))),
        el("span", { className: "tool-club-d" }, parts.join(", "))));
    }
    return rows.length ? el("div", { className: "tool-clubs" }, el("p", { className: "tool-sub" }, gettext("Różnica według klubów")), el("ul", {}, rows)) : null;
  };

  // ---- copying text, with a word on the button for a moment ----
  const copy = async (text, button) => {
    const was = button.textContent;
    try { await navigator.clipboard.writeText(text); button.textContent = gettext("Skopiowano"); }
    catch (e) { button.textContent = gettext("Zaznacz i skopiuj"); }
    setTimeout(() => { button.textContent = was; }, 1600);
  };

  // ---- the picture: the hall with figures in the clubs' colours, the bars, the sentence; light, 1200 wide ----
  const PAPER = { bg: "#f8fbff", text: "#1d1d1f", muted: "#56606e", line: "#c9d8ee", accent: "#1d5fc4",
    Y: "#1c7347", N: "#b3261e", A: "#8a5f00", X: "#cfcdc8", U: "#e3e8f0" };
  const FIG = {
    N: new Path2D("M3.93-7.1L7.1-3.93L3.17 0L7.1 3.93L3.93 7.1L0 3.17L-3.93 7.1L-7.1 3.93L-3.17 0L-7.1-3.93L-3.93-7.1L0-3.17Z"),
    A: new Path2D("M0-8L7.36 5.28L-7.36 5.28Z"),
  };
  const wrap = (d, text, width) => {
    const words = String(text).split(/\s+/), lines = [];
    let line = "";
    for (const w of words) {
      const next = line ? `${line} ${w}` : w;
      if (d.measureText(next).width > width && line) { lines.push(line); line = w; } else line = next;
    }
    if (line) lines.push(line);
    return lines;
  };
  // card: { kicker, title, plan, state: Map, colour(mp) -> hex, bars: rows as for bars(), sentence, link }
  const drawCard = async (card) => {
    try { await Promise.all(["700 20px Lato", "400 20px Lato", "600 20px 'Brygada 1918'"].map((f) => document.fonts.load(f))); } catch (e) { /* system fonts */ }
    const W = 1200, P = 56, inner = W - 2 * P;
    const c = document.createElement("canvas"), d = c.getContext("2d");
    d.font = "600 40px 'Brygada 1918', Georgia, serif";
    const titleLines = wrap(d, card.title, inner).slice(0, 3);
    d.font = "400 26px Lato, Arial, sans-serif";
    const sentLines = wrap(d, card.sentence, inner).slice(0, 4);
    const G = SejmHall.geometry(card.plan, { width: inner, padX: 8, padTop: 8, padBottom: 8 });
    const hallH = G.H;
    const H = P + 28 + 16 + titleLines.length * 48 + 16 + hallH + 24 + card.bars.length * 52 + 12 + sentLines.length * 36 + 28 + 40 + P;
    const k = 2;   // drawn at twice the size, for sharp text
    c.width = W * k; c.height = H * k;
    d.scale(k, k);
    d.fillStyle = PAPER.bg; d.fillRect(0, 0, W, H);
    d.fillStyle = PAPER.accent; d.fillRect(0, 0, W, 8);
    let y = P + 20;
    d.fillStyle = PAPER.accent; d.font = "700 20px Lato, Arial, sans-serif";
    if ("letterSpacing" in d) d.letterSpacing = "2px";
    d.fillText(card.kicker.toUpperCase(), P, y);
    if ("letterSpacing" in d) d.letterSpacing = "0px";
    y += 24;
    d.fillStyle = PAPER.text; d.font = "600 40px 'Brygada 1918', Georgia, serif";
    for (const line of titleLines) { y += 44; d.fillText(line, P, y); }
    y += 20;
    // the hall: each seat its MP's vote as a figure in the club's colour
    const size = 13 * (inner / 1000);
    d.save(); d.translate(P, y);
    for (const [sx, sy, id] of card.plan.seats) {
      const mp = id ? Number(id) : null, cx = G.X(sx), cy = G.Y(sy);
      const code = mp && card.state.has(mp) ? card.state.get(mp) : null;
      if (!code) { d.strokeStyle = PAPER.line; d.setLineDash([2, 2]); d.beginPath(); d.arc(cx, cy, size / 2 - 1, 0, 7); d.stroke(); d.setLineDash([]); continue; }
      const colour = card.colour(mp);
      d.fillStyle = colour; d.strokeStyle = colour;
      if (code === "Y") { d.beginPath(); d.arc(cx, cy, size / 2, 0, 7); d.fill(); }
      else if (code === "X") { d.beginPath(); d.arc(cx, cy, size * 0.19, 0, 7); d.fill(); }
      else if (code === "?") { d.setLineDash([2, 2]); d.lineWidth = 1.2; d.beginPath(); d.arc(cx, cy, size / 2 - 1, 0, 7); d.stroke(); d.setLineDash([]); }
      else { d.save(); d.translate(cx, cy); d.scale(size / 16, size / 16); d.fill(FIG[code]); d.restore(); }
      if (card.moved?.(mp)) { d.strokeStyle = PAPER.text; d.lineWidth = 1.6; d.beginPath(); d.arc(cx, cy, size / 2 + 2.6, 0, 7); d.stroke(); }
    }
    SejmHall.drawRostrum(d, G, { colour: PAPER.muted, font: "700 15px Lato, Arial, sans-serif" });
    d.restore();
    y += hallH + 20;
    // the bars, the tick at the votes needed
    const labW = 200, numW = 260, barW = inner - labW - numW - 24;
    for (const r of card.bars) {
      const total = ["Y", "N", "A", "X", "?"].reduce((s, q) => s + (r.t[q] || 0), 0);
      d.fillStyle = PAPER.text; d.font = `${r.mine ? 700 : 400} 22px Lato, Arial, sans-serif`;
      d.fillText(r.label, P, y + 24);
      let x = P + labW;
      d.save(); d.beginPath(); d.roundRect(x, y + 8, barW, 20, 10); d.clip();
      d.fillStyle = PAPER.U; d.fillRect(x, y + 8, barW, 20);
      for (const q of ["Y", "N", "A", "X", "?"]) {
        const w = total ? (r.t[q] || 0) / total * barW : 0;
        d.fillStyle = q === "?" ? PAPER.U : PAPER[q]; d.fillRect(x, y + 8, w, 20); x += w;
      }
      d.restore();
      if (total && r.need) { const tx = P + labW + Math.min(r.need, total) / total * barW; d.fillStyle = PAPER.text; d.fillRect(tx - 1.5, y, 3, 36); }
      d.fillStyle = PAPER.muted; d.font = "400 20px Lato, Arial, sans-serif"; d.textAlign = "right";
      d.fillText(r.note, W - P, y + 24); d.textAlign = "left";
      y += 52;
    }
    y += 4;
    d.fillStyle = PAPER.text; d.font = "400 26px Lato, Arial, sans-serif";
    for (const line of sentLines) { y += 34; d.fillText(line, P, y); }
    y += 32;
    d.fillStyle = PAPER.line; d.fillRect(P, y, inner, 1.5);
    y += 34;
    d.fillStyle = PAPER.accent; d.font = "700 22px Lato, Arial, sans-serif";
    d.fillText(card.link, P, y);
    d.fillStyle = PAPER.muted; d.font = "400 18px Lato, Arial, sans-serif"; d.textAlign = "right";
    d.fillText(gettext("Dane: API Sejmu RP"), W - P, y); d.textAlign = "left";
    return c;
  };

  // ---- sharing: the link, the ready sentence, the picture, a citation and a frame (series step "udostepnij") ----
  // opts: { feature, title(), link(), sentence(), cite(), frame(), card() -> drawCard's input, file }
  const share = (opts) => {
    const linkIn = el("input", { type: "text", readOnly: true, className: "tool-share-in", "aria-label": gettext("Link") });
    const sentIn = el("textarea", { readOnly: true, rows: 3, className: "tool-share-in", "aria-label": gettext("Gotowe zdanie") });
    const citeIn = el("textarea", { readOnly: true, rows: 3, className: "tool-share-in", "aria-label": gettext("Przypis") });
    const frameIn = el("textarea", { readOnly: true, rows: 3, className: "tool-share-in code", "aria-label": gettext("Kod ramki") });
    for (const i of [linkIn, sentIn, citeIn, frameIn]) i.addEventListener("focus", () => i.select());
    const track = (method, status) => window.smTrack?.(status ? "share_result" : "share_intent", { feature: opts.feature, method, ...(status ? { status } : {}) });
    const copyBtn = (input, method) => {
      const b = el("button", { type: "button", className: "btn2" }, gettext("Kopiuj"));
      b.onclick = () => { track(method); copy(input.value, b); };
      return b;
    };
    const preview = el("img", { className: "tool-card-img", alt: "", hidden: true });
    let canvas = null, drawn = "";
    const pic = async () => {
      const key = opts.link();
      if (!canvas || drawn !== key) { canvas = await drawCard(opts.card()); drawn = key; }
      return canvas;
    };
    const blob = async () => new Promise((res) => (/** @type {HTMLCanvasElement} */ (canvas)).toBlob(res, "image/png"));
    const status = el("p", { className: "muted tool-share-status", role: "status" });
    const showPic = el("button", { type: "button", className: "btn2" }, gettext("Pokaż grafikę"));
    const down = el("button", { type: "button", className: "btn2", hidden: true }, gettext("Pobierz PNG"));
    const send = el("button", { type: "button", className: "btn2", hidden: true }, gettext("Udostępnij grafikę"));
    showPic.onclick = async () => {
      status.textContent = gettext("Rysuję grafikę…");
      try {
        await pic();
        preview.src = canvas.toDataURL("image/png");
        preview.hidden = false; down.hidden = false;
        send.hidden = !(navigator.canShare && navigator.share);
        status.textContent = "";
      } catch (e) { status.textContent = gettext("Nie udało się przygotować grafiki."); }
    };
    down.onclick = async () => {
      await pic();
      track("download");
      const a = el("a", { href: canvas.toDataURL("image/png"), download: `${opts.file()}.png` });
      document.body.append(a); a.click(); a.remove();
    };
    send.onclick = async () => {
      await pic();
      const file = new File([await blob()], `${opts.file()}.png`, { type: "image/png" });
      track("native_image");
      try {
        if (navigator.canShare({ files: [file] })) await navigator.share({ files: [file], text: opts.sentence() });
        else await navigator.share({ url: opts.link(), text: opts.sentence() });
        track("native_image", "success");
      } catch (e) { track("native_image", e.name === "AbortError" ? "cancelled" : "error"); }
    };
    const node = el("section", { className: "tool-share", id: "udostepnij", "aria-labelledby": "udostepnij-h" },
      el("h2", { id: "udostepnij-h" }, gettext("Udostępnij wynik")),
      el("p", { className: "muted" }, gettext("Link zawiera Twoje zmiany; nic nie trafia na nasz serwer.")),
      el("div", { className: "tool-share-grid" },
        el("div", { className: "tool-share-part" }, el("h3", {}, gettext("Link")), el("div", { className: "tool-share-row" }, linkIn, copyBtn(linkIn, "link"))),
        el("div", { className: "tool-share-part" }, el("h3", {}, gettext("Gotowe zdanie")), sentIn, el("div", { className: "tool-share-row" }, copyBtn(sentIn, "text"))),
        el("div", { className: "tool-share-part wide" }, el("h3", {}, gettext("Grafika z salą")),
          el("div", { className: "tool-share-row" }, showPic, down, send), status, preview),
        el("div", { className: "tool-share-part" }, el("h3", {}, gettext("Cytuj")), citeIn, el("div", { className: "tool-share-row" }, copyBtn(citeIn, "cite"))),
        el("div", { className: "tool-share-part" }, el("h3", {}, gettext("Osadź na swojej stronie")), frameIn,
          el("div", { className: "tool-share-row" }, copyBtn(frameIn, "embed")),
          el("p", { className: "muted" }, gettext("Ramka pokazuje salę i wynik z tymi samymi zmianami, z odnośnikiem do Sejmomatu.")))));
    const refresh = () => {
      linkIn.value = opts.link();
      sentIn.value = opts.sentence();
      citeIn.value = opts.cite();
      frameIn.value = opts.frame();
      if (!preview.hidden && drawn !== opts.link()) { preview.hidden = true; down.hidden = true; send.hidden = true; }
    };
    // the bar's "Udostępnij": the native sheet on phones, else the link copied and the panel shown
    const quick = async (button) => {
      const url = opts.link();
      const native = navigator.share && matchMedia("(pointer: coarse)").matches;
      track(native ? "native" : "link");
      try {
        if (native) await navigator.share({ url, title: opts.title(), text: opts.sentence() });
        else { await navigator.clipboard.writeText(url); if (button) { const was = button.lastChild.textContent; button.lastChild.textContent = gettext("Link skopiowany"); setTimeout(() => { button.lastChild.textContent = was; }, 1600); } }
        track(native ? "native" : "link", "success");
      } catch (e) { track(native ? "native" : "link", e.name === "AbortError" ? "cancelled" : "error"); }
      if (!native) node.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    return { node, refresh, quick };
  };

  // the address of this page for a hash, without ?ramka; and its frame's code
  const pageUrl = (hash) => `${location.origin}${location.pathname}${hash ? `#${hash}` : ""}`;
  const frameCode = (hash, title) => `<iframe src="${location.origin}${location.pathname}?ramka=1${hash ? `#${hash}` : ""}" title="${title.replace(/"/g, "&quot;")}" width="100%" height="560" style="border:0;max-width:760px" loading="lazy"></iframe>`;
  // today as the citation writes it (the access date)
  const today = () => new Date().toLocaleDateString(document.documentElement.lang === "en" ? "en-GB" : "pl-PL", { day: "numeric", month: "long", year: "numeric" });

  window.SMTools = { bar, undoStack, brush, bars, byClub, share, drawCard, pageUrl, frameCode, today, embedded, WORD };
})();
