// @ts-check
// Sejmomat Wrapped (templates/wrapped.html, sejmomat/wrapped.py): each card as an image to download or share, drawn
// from what the card itself shows; and any MP's year as a card (dane/wrapped-<year>.json, ?posel=<id> in the address).
(() => {
  const C = /** @type {any} */ (window).SM_CLUBS;
  const box = document.getElementById("wrapped");
  if (!box) return;
  const { el, fold, plural, fill } = SM;
  const L = JSON.parse(box.dataset.labels || "{}");
  const ROOT = box.dataset.root || "", YEAR = box.dataset.year || "", PHOTO = box.dataset.photo || "";
  const lang = document.documentElement.lang === "en" ? "en-GB" : "pl-PL";
  const num = new Intl.NumberFormat(lang, { useGrouping: true });
  const pct = new Intl.NumberFormat(lang, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const whole = new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 0 });
  /** @param {string} club */
  const clubLabel = (club) => (C.isClub(club) ? C.label(club) : L.clubless);
  const text = (/** @type {Element | null | undefined} */ n) => (n?.textContent || "").replace(/\s+/g, " ").trim();

  // ---------- a card as an image, 1080x1350 (4:5)
  const W = 1080, H = 1350, PAD = 84;
  /** @param {CanvasRenderingContext2D} ctx @param {string} s @param {number} width */
  const wrap = (ctx, s, width) => {
    /** @type {string[]} */
    const lines = [];
    for (const word of s.split(" ")) {
      const last = lines[lines.length - 1];
      if (last !== undefined && ctx.measureText(`${last} ${word}`).width <= width) lines[lines.length - 1] = `${last} ${word}`;
      else lines.push(word);
    }
    return lines;
  };
  /** @param {CanvasRenderingContext2D} ctx @param {string} s @param {number} width */
  const cut = (ctx, s, width) => {
    if (ctx.measureText(s).width <= width) return s;
    while (s && ctx.measureText(`${s}…`).width > width) s = s.slice(0, -1);
    return `${s.trimEnd()}…`;
  };
  /** @param {HTMLElement} card @returns {Promise<Blob>} */
  const picture = async (card) => {
    await Promise.all(["800 100px 'Brygada 1918'", "400 30px Lato", "700 30px Lato"].map((f) => document.fonts.load(f).catch(() => [])));
    // photos further down may not have been asked for yet
    await Promise.all([...card.querySelectorAll("img")].map((i) => { i.loading = "eager"; return i.decode().catch(() => {}); }));
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    const s = getComputedStyle(card), ink = s.color, mark = s.getPropertyValue("--mark").trim() || ink, line = s.getPropertyValue("--rule").trim() || ink;
    const head = "'Brygada 1918', Georgia, serif", ui = "Lato, system-ui, sans-serif";
    ctx.fillStyle = s.backgroundColor;
    ctx.fillRect(0, 0, W, H);
    ctx.textBaseline = "alphabetic";
    let y = PAD + 30;
    ctx.fillStyle = ink;
    ctx.font = `700 34px ${ui}`;
    ctx.fillText(cut(ctx, text(card.querySelector(".wr-k")), W - 2 * PAD - 330), PAD, y);
    ctx.textAlign = "right";
    ctx.font = `400 30px ${ui}`;
    ctx.fillText(card.classList.contains("wr-cover") ? "" : `Wrapped ${YEAR}`, W - PAD, y);
    ctx.textAlign = "left";
    // an MP's photo beside their name
    const face = /** @type {HTMLImageElement | null} */ (card.querySelector(".wr-face"));
    const big = text(card.querySelector(".wr-big"));
    let size = 210;
    do { ctx.font = `800 ${size}px ${head}`; size -= 6; } while (ctx.measureText(big).width > W - 2 * PAD - (face ? 230 : 0) && size > 60);
    y += Math.max(120, size * 0.95);
    if (face?.complete && face.naturalWidth) {
      const h = 236, w = 190, k = Math.max(w / face.naturalWidth, h / face.naturalHeight);
      ctx.drawImage(face, (face.naturalWidth - w / k) / 2, 0, w / k, h / k, W - PAD - w, PAD + 60, w, h);
    }
    ctx.fillStyle = mark;
    ctx.fillText(big, PAD, y);
    ctx.fillStyle = ink;
    ctx.font = `600 50px ${head}`;
    y += 34;
    for (const l of wrap(ctx, text(card.querySelector(".wr-t")), W - 2 * PAD - (face && y < PAD + 260 ? 230 : 0))) ctx.fillText(l, PAD, y += 58);
    y += 26;
    // what follows, in the card's order: sentences and rows; rows share the height left
    const parts = [...card.querySelectorAll(".wr-sub, .wr-rows > li, .wr-list")].filter((n) => !n.querySelector(":scope > a:only-child") || n.matches("li, .wr-list"));
    const rows = parts.filter((n) => n.matches("li")).length, other = parts.length - rows;
    const row = Math.min(134, (H - PAD - 70 - y - other * 66) / Math.max(1, rows));
    for (const n of parts) {
      if (!n.matches("li")) {
        ctx.font = `400 32px ${ui}`;
        const s2 = n.matches(".wr-list") ? [...n.children].map(text).join(" · ") : text(n);
        for (const l of wrap(ctx, s2, W - 2 * PAD)) { if (y + 42 < H - PAD - 60) ctx.fillText(l, PAD, y += 42); }
        y += 22;
        continue;
      }
      ctx.fillStyle = line;
      ctx.fillRect(PAD, y, W - 2 * PAD, 2);
      ctx.fillStyle = ink;
      ctx.textBaseline = "middle";
      let x = PAD;
      const img = /** @type {HTMLImageElement | null} */ (n.querySelector(".wr-photo"));
      if (img) {
        const h = row - 14, w = h * 0.8;
        if (img.complete && img.naturalWidth) {
          const k = Math.max(w / img.naturalWidth, h / img.naturalHeight);
          ctx.drawImage(img, (img.naturalWidth - w / k) / 2, 0, w / k, h / k, x, y + 8, w, h);
        }
        x += w + 20;
      }
      const value = text(n.querySelector("b")), note = text(n.querySelector("small"));
      const label = text(n.querySelector(".wr-l")), main = note && label.endsWith(note) ? label.slice(0, -note.length).trim() : label;
      ctx.font = `700 ${Math.min(48, row * 0.4)}px ${ui}`;
      const right = Math.min(ctx.measureText(value).width, 460);
      ctx.textAlign = "right";
      ctx.fillText(cut(ctx, value, 460), W - PAD, y + row / 2 + 2);
      ctx.textAlign = "left";
      const room = W - PAD - right - 28 - x, two = note && row >= 62;
      ctx.font = `700 ${Math.min(41, row * 0.36)}px ${ui}`;
      ctx.fillText(cut(ctx, main, room), x, y + row / 2 + (two ? -row * 0.17 : 2));
      if (two) {
        ctx.font = `400 ${Math.min(31, row * 0.27)}px ${ui}`;
        ctx.fillText(cut(ctx, note, room), x, y + row / 2 + row * 0.24);
      }
      ctx.textBaseline = "alphabetic";
      y += row;
      if (!n.nextElementSibling) y += 14;
    }
    ctx.font = `700 32px ${ui}`;
    ctx.fillText("sejmomat.pl/wrapped", PAD, H - PAD + 20);
    return new Promise((ok, no) => canvas.toBlob((b) => (b ? ok(b) : no(new Error("no image"))), "image/png"));
  };

  /** the buttons under a card @param {HTMLElement} card */
  const buttons = (card) => {
    const act = /** @type {HTMLElement | null} */ (card.querySelector("[data-wr-act]"));
    if (!act) return;
    const name = `sejmomat-wrapped-${YEAR}-${card.dataset.file || card.id}.png`;
    const get = el("button", { type: "button", className: "wr-btn", textContent: L.download });
    get.addEventListener("click", async () => {
      const url = URL.createObjectURL(await picture(card));
      el("a", { href: url, download: name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    });
    const kids = [get];
    if (navigator.canShare?.({ files: [new File([""], name, { type: "image/png" })] })) {
      const send = el("button", { type: "button", className: "wr-btn", textContent: L.share });
      send.addEventListener("click", async () => {
        const file = new File([await picture(card)], name, { type: "image/png" });
        await navigator.share({ files: [file] }).catch(() => {});   // closed without sharing
      });
      kids.push(send);
    }
    act.replaceChildren(...kids);
    act.hidden = false;
  };
  // a photo that is not kept (an MP who has left) leaves its place empty
  const lost = (/** @type {Event} */ e) => { /** @type {HTMLElement} */ (e.target).style.visibility = "hidden"; };
  for (const img of box.querySelectorAll("img")) img.addEventListener("error", lost);
  for (const card of /** @type {NodeListOf<HTMLElement>} */ (box.querySelectorAll(".wr-card"))) buttons(card);

  // ---------- an MP's year
  /** @typedef {{ id: number, name: string, club: string, votes: number, cast: number, missed: number, against: number | null, speeches: number,
   *   minutes: number, questions: number, word: string | null, turnout: number, above: Record<string, number>, mate: [number, string, string, number] | null }} Year */
  const form = /** @type {HTMLFormElement} */ (box.querySelector(".wr-find"));
  const input = /** @type {HTMLInputElement} */ (form.querySelector("input"));
  const hits = /** @type {HTMLElement} */ (form.querySelector(".wr-hits"));
  const out = /** @type {HTMLElement} */ (box.querySelector(".wr-out"));
  /** @type {Year[]} */
  let all = [];
  const time = (/** @type {number} */ m) => (m < 60 ? `${m} ${L.min}` : `${Math.floor(m / 60)} ${L.h}${m % 60 ? ` ${m % 60} ${L.min}` : ""}`);
  /** @param {string} label @param {string} value @param {SMChild} [note] */
  const row = (label, value, note) => el("li", {}, el("span", { className: "wr-l" }, label, note ? [" ", el("small", {}, note)] : null), " ", el("b", {}, value));

  /** @param {Year} m */
  const show = (m) => {
    // the headline: the figure in which the MP stands out most, if they are in the upper half; else the votes they cast
    const best = Object.entries(m.above).sort((a, b) => b[1] - a[1])[0];
    const stands = best && best[1] >= 0.5;
    const face = el("img", { className: "wr-face", src: fill(PHOTO, { id: m.id }), alt: "", width: 95, height: 118 });
    face.addEventListener("error", () => face.remove());
    const card = el("section", { className: "wr-card wr-navy wr-year", id: "rok-posla", "aria-labelledby": "rok-posla-h" },
      face,
      el("p", { className: "wr-k" }, `${m.name}, ${clubLabel(m.club)}`),
      el("h3", { id: "rok-posla-h" },
        // never "more than 100%": of the others
        el("span", { className: "wr-big" }, stands ? whole.format(Math.min(0.99, Math.floor(best[1] * 100) / 100)) : num.format(m.cast)), " ",
        el("span", { className: "wr-t" }, stands ? L[best[0]] : L.cast)),
      el("ul", { className: "wr-rows" },
        row(L.rowCast, pct.format(m.turnout), fill(L.rowCastNote, { a: num.format(m.cast), b: num.format(m.votes) })),
        m.against === null ? null : row(L.rowAgainst, `${num.format(m.against)} ${plural(m.against, L.votes)}`),
        row(L.rowTime, time(m.minutes), `${num.format(m.speeches)} ${plural(m.speeches, L.speeches)}`),
        row(L.rowQuestions, num.format(m.questions)),
        m.word ? row(L.rowWord, m.word.toUpperCase()) : null,
        m.mate ? row(L.rowMate, pct.format(m.mate[3]), `${m.mate[1]}, ${clubLabel(m.mate[2])}`) : null),
      el("p", { className: "wr-act", "data-wr-act": "" }));
    card.dataset.file = `posel-${m.id}`;
    const page = el("p", {}, el("a", { href: `${ROOT}posel/${m.id}.html` }, m.name), " ", el("span", { className: "muted" }, clubLabel(m.club)));
    out.replaceChildren(card, page);
    buttons(card);
    const u = new URL(location.href);
    u.searchParams.set("posel", String(m.id));
    history.replaceState(null, "", u);
  };
  const find = () => {
    const words = fold(input.value.trim()).split(/\s+/).filter(Boolean);
    const found = words.length ? all.filter((m) => { const n = fold(m.name); return words.every((w) => n.includes(w)); }).slice(0, 8) : [];
    hits.replaceChildren(...(found.length || !words.length ? found.map((m) => {
      const b = el("button", { type: "button", className: "wr-hit" }, m.name, " ", el("small", {}, clubLabel(m.club)));
      b.addEventListener("click", () => { show(m); input.value = m.name; hits.replaceChildren(); });
      return b;
    }) : [el("p", { className: "muted" }, L.none)]));
    return found;
  };
  SM.json(box.dataset.src || "").then((/** @type {{ mps: Year[] }} */ d) => {
    all = d.mps;
    form.hidden = false;
    input.addEventListener("input", find);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const first = find()[0];
      if (first) { show(first); hits.replaceChildren(); }
    });
    const asked = Number(new URLSearchParams(location.search).get("posel"));
    const m = all.find((x) => x.id === asked);
    if (m) {
      show(m);
      input.value = m.name;
      document.getElementById("posel")?.scrollIntoView();
    }
  }).catch(() => {});
})();
