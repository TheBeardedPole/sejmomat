// @ts-check
// The stats page (templates/stats.html). One map of MPs placed by how alike they vote (positions from
// sejmomat/stats.py, dane/statystyki.json), drawn on a canvas in club colours, with a switch of periods (the term,
// each half-year; arrow keys move it): hover names the MP, a click opens their page, a club in the legend is
// highlighted. The seating plan in the MPs' share of votes cast (static/hall.js). And under each chart's heading:
// "Pobierz grafikę" (the chart drawn into a PNG with its title, its figure and the source), "Cytuj" (a ready
// citation with the date of the data and a link to the chart). The other charts are inline SVG from the build.
(() => {
  const W = /** @type {any} */ (window);
  const C = W.SM_CLUBS;
  const page = document.getElementById("stats");
  if (!page) return;
  /** @type {Record<string, string>} */
  const L = JSON.parse(page.dataset.labels || "{}");
  const ROOT = page.dataset.root || "";
  const css = getComputedStyle(page);
  /** @param {string} club */
  const colour = (club) => css.getPropertyValue(`--c-${C.colourKey(club)}`).trim() || "#999";
  /** @param {string} club */
  const key = (club) => C.SAME_COLOUR[club] || club;

  // ---------- the map ----------
  /** @typedef {[number, number, number, string, string]} MapMP  id, x, y, club, name */
  /** @typedef {{ mps: MapMP[], edges: [number, number][], votes: number }} MapData */
  /** @typedef {{ id: number, club: string, name: string, px: number, py: number }} Pt */
  const canvas = /** @type {HTMLCanvasElement | null} */ (document.getElementById("stats-map"));
  /** @type {{ data: MapData | null, pts: Pt[] }} */
  const map = { data: null, pts: [] };
  /** @type {string | null} */
  let focus = null;

  const draw = () => {
    const data = map.data;
    if (!canvas || !data) return;
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const edgeRGB = css.getPropertyValue("--edge").trim();
    // fit the map to the canvas, keeping its proportions
    const pad = 22, xs = data.mps.map((p) => p[1]), ys = data.mps.map((p) => p[2]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const s = Math.min((w - 2 * pad) / ((x1 - x0) || 1), (h - 2 * pad) / ((y1 - y0) || 1));
    const ox = (w - (x1 - x0) * s) / 2 - x0 * s, oy = (h - (y1 - y0) * s) / 2 - y0 * s;
    map.pts = data.mps.map(([id, x, y, club, name]) => ({ id, club, name, px: ox + x * s, py: oy + y * s }));
    /** @param {Pt} p */
    const lit = (p) => !focus || key(p.club) === focus;
    ctx.lineWidth = 0.5;
    for (const [i, j] of data.edges) {
      const a = map.pts[i], b = map.pts[j];
      const on = focus && lit(a) && lit(b);
      ctx.strokeStyle = `rgba(${edgeRGB}, ${focus ? (on ? 0.35 : 0.03) : 0.12})`;
      ctx.beginPath();
      ctx.moveTo(a.px, a.py);
      ctx.lineTo(b.px, b.py);
      ctx.stroke();
    }
    for (const p of [...map.pts].sort((a, b) => Number(lit(a)) - Number(lit(b)))) {
      ctx.globalAlpha = lit(p) ? 1 : 0.15;
      ctx.fillStyle = colour(p.club);
      ctx.beginPath();
      ctx.arc(p.px, p.py, w < 500 ? 2.6 : 3.2, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    // each club's name at the middle of its MPs
    /** @type {Map<string, Pt[]>} */
    const groups = new Map();
    for (const p of map.pts) {
      const k = key(p.club);
      if (k === "niez.") continue;
      const g = groups.get(k);
      if (g) g.push(p); else groups.set(k, [p]);
    }
    const ink = getComputedStyle(document.body).color, paper = css.getPropertyValue("--surface").trim() || "#fff";
    ctx.font = `700 ${w < 500 ? 11 : 13}px Lato, system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (const [club, ps] of groups) {
      if (ps.length < 3 || (focus && club !== focus)) continue;
      const x = ps.reduce((t, p) => t + p.px, 0) / ps.length, y = ps.reduce((t, p) => t + p.py, 0) / ps.length;
      ctx.lineWidth = 4;
      ctx.strokeStyle = paper;
      ctx.strokeText(C.label(club), x, y);
      ctx.fillStyle = ink;
      ctx.fillText(C.label(club), x, y);
    }
  };

  // hover: the nearest MP within reach; click: their page
  const tip = Object.assign(document.createElement("div"), { className: "stats-tip", hidden: true });
  /** @param {PointerEvent | MouseEvent} e */
  const near = (e) => {
    if (!canvas) return null;
    const box = canvas.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
    /** @type {Pt | null} */
    let best = null, dist = 12 * 12;
    for (const p of map.pts) {
      const d = (p.px - x) ** 2 + (p.py - y) ** 2;
      if (d < dist) { best = p; dist = d; }
    }
    return best && { p: best, x, y };
  };
  if (canvas) {
    const holder = /** @type {HTMLElement} */ (canvas.parentElement);
    holder.style.position = "relative";
    canvas.addEventListener("pointermove", (e) => {
      const hit = near(e);
      if (!hit) { tip.hidden = true; canvas.style.cursor = ""; return; }
      holder.append(tip);
      tip.textContent = `${hit.p.name} · ${hit.p.club === "niez." ? L.other : C.label(hit.p.club)}`;
      tip.hidden = false;
      tip.style.left = `${Math.min(hit.x + 12, canvas.clientWidth - tip.offsetWidth)}px`;
      tip.style.top = `${hit.y + 12}px`;
      canvas.style.cursor = "pointer";
    });
    canvas.addEventListener("pointerleave", () => { tip.hidden = true; });
    canvas.addEventListener("click", (e) => {
      const hit = near(e);
      if (hit) location.href = `${ROOT}posel/${hit.p.id}.html`;
    });
  }

  /** the legend: a button per club with its MPs on the map shown; one pressed highlights it */
  const legend = () => {
    const box = document.getElementById("stats-legend");
    if (!box || !map.data) return;
    /** @type {Map<string, number>} */
    const count = new Map();
    for (const [, , , club] of map.data.mps) count.set(key(club), (count.get(key(club)) || 0) + 1);
    /** @param {string | null} k @param {string} label */
    const button = (k, label) => {
      const b = SM.el("button", { type: "button", className: "st-pill" });
      b.setAttribute("aria-pressed", String(focus === k));
      if (k) {
        const dot = SM.el("i");
        dot.style.background = colour(k);
        b.append(dot);
      }
      const logo = k && SM.clubLogo(k);
      if (logo) b.append(logo);
      b.append(label);
      b.addEventListener("click", () => {
        focus = focus === k ? null : k;
        legend();
        draw();
      });
      return b;
    };
    box.replaceChildren(button(null, L.all), ...[...count].sort((a, b) => b[1] - a[1])
      .map(([club, n]) => button(club, `${club === "niez." ? L.other : C.label(club)} ${n}`)));
  };

  // the periods: the term or a half-year on the one map; its dot lit on the line beside
  const periods = /** @type {HTMLElement | null} */ (document.querySelector(".st-periods"));
  const note = document.querySelector(".st-period-note");
  /** @type {{ term: MapData, panels: MapData[] } | null} */
  let all = null;
  /** @param {HTMLButtonElement} b */
  const choose = (b) => {
    if (!all || !periods) return;
    for (const x of periods.querySelectorAll("button")) x.setAttribute("aria-pressed", String(x === b));
    const p = b.dataset.period;
    map.data = p === "term" ? all.term : all.panels[Number(p)];
    if (note) note.textContent = b.dataset.note || "";
    for (const d of document.querySelectorAll(".st-between .dot")) d.classList.toggle("on", d.getAttribute("data-key") === b.dataset.key);
    legend();
    draw();
  };
  if (periods) {
    periods.addEventListener("click", (e) => {
      const b = /** @type {HTMLElement} */ (e.target).closest("button");
      if (b) choose(b);
    });
    periods.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const bs = [...periods.querySelectorAll("button")];
      const at = bs.findIndex((b) => b.getAttribute("aria-pressed") === "true");
      const next = bs[Math.max(0, Math.min(bs.length - 1, at + (e.key === "ArrowRight" ? 1 : -1)))];
      if (next) { next.focus(); choose(next); e.preventDefault(); }
    });
  }
  if (canvas) {
    SM.json(page.dataset.src || "").then((data) => {
      all = data;
      map.data = data.term;
      if (periods) periods.hidden = false;
      legend();
      draw();
      /** @type {number | undefined} */
      let t;
      window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(draw, 150); });
      new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }).catch(() => {});
  }

  // ---------- the hall: each seat in the shade of its MP's share of votes cast ----------
  const hallBox = /** @type {HTMLElement | null} */ (document.querySelector("[data-st-hall]"));
  if (hallBox && W.SejmHall) {
    /** @type {[number, number, number][]} */
    const rows = JSON.parse(hallBox.dataset.hall || "[]");
    const by = new Map(rows.map((r) => [r[0], r]));
    const pct = new Intl.NumberFormat(document.documentElement.lang === "en" ? "en-GB" : "pl-PL", { style: "percent", maximumFractionDigits: 1 });
    Promise.all([SM.json(hallBox.dataset.plan || ""), SM.json(hallBox.dataset.mps || "").catch(() => ({}))]).then(([plan, names]) => {
      const { svg, rects } = W.SejmHall.draw(plan, { label: hallBox.dataset.label, has: (/** @type {number} */ mp) => by.has(mp), size: 15 });
      svg.classList.add("st-hall-svg");
      for (const r of /** @type {SVGRectElement[]} */ (rects)) {
        const row = by.get(Number(r.dataset.mp));
        if (!row) continue;
        r.classList.add(`s${row[2]}`);
        r.append(Object.assign(document.createElementNS("http://www.w3.org/2000/svg", "title"),
          { textContent: `${names[row[0]] || ""} ${pct.format(row[1])}`.trim() }));
      }
      hallBox.append(svg);
    }).catch(() => {});
  }

  // ---------- each chart's image and citation ----------
  const lang = document.documentElement.lang === "en" ? "en-GB" : "pl-PL";
  const dataDate = page.dataset.date ? new Date(`${page.dataset.date}T12:00:00`).toLocaleDateString(lang, { day: "numeric", month: "long", year: "numeric" }) : "";
  /** the chart's lasting address: the page's canonical link, else this one, with the chart's anchor */
  const link = (/** @type {string} */ id) => {
    const canon = /** @type {HTMLLinkElement | null} */ (document.querySelector('link[rel="canonical"]'));
    const u = new URL(canon?.href || location.href);
    u.hash = id;
    u.search = "";
    return u.href;
  };

  /** an SVG as an image, its computed colours and type written into it (the page's CSS does not reach an image) */
  const svgImage = (/** @type {SVGSVGElement} */ svg, /** @type {DOMRect} */ box) => {
    const copy = /** @type {SVGSVGElement} */ (svg.cloneNode(true));
    const from = [svg, ...svg.querySelectorAll("*")], to = [copy, ...copy.querySelectorAll("*")];
    from.forEach((el, i) => {
      const s = getComputedStyle(el), t = /** @type {SVGElement} */ (to[i]);
      for (const p of ["fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "stroke-opacity", "fill-opacity",
        "vector-effect", "opacity", "font-size", "font-family", "font-weight", "letter-spacing"]) {
        const v = s.getPropertyValue(p);
        if (v) t.style.setProperty(p, v);
      }
    });
    copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    copy.setAttribute("width", String(box.width));
    copy.setAttribute("height", String(box.height));
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(copy)], { type: "image/svg+xml" }));
    return new Promise((ok) => {
      const img = new Image();
      img.onload = () => { ok(img); URL.revokeObjectURL(url); };
      img.onerror = () => { ok(null); URL.revokeObjectURL(url); };
      img.src = url;
    });
  };

  /** wraps text to a width; the lines */
  const wrap = (/** @type {CanvasRenderingContext2D} */ ctx, /** @type {string} */ text, /** @type {number} */ width) => {
    const lines = [""];
    for (const word of text.split(/\s+/)) {
      const tryLine = lines[lines.length - 1] ? `${lines[lines.length - 1]} ${word}` : word;
      if (ctx.measureText(tryLine).width > width && lines[lines.length - 1]) lines.push(word);
      else lines[lines.length - 1] = tryLine;
    }
    return lines;
  };

  /** the chart (the section's [data-st-figure]) as a PNG: title, the answer, the chart, the source and its link */
  const picture = async (/** @type {HTMLElement} */ tools) => {
    const section = /** @type {HTMLElement} */ (tools.closest("section"));
    const fig = /** @type {HTMLElement | null} */ (section.querySelector("[data-st-figure]"));
    if (!fig) return;
    const box = fig.getBoundingClientRect();
    const pad = 28, scale = 2, width = Math.max(560, Math.ceil(box.width)) + 2 * pad;
    const body = getComputedStyle(document.body), ink = body.color, muted = css.getPropertyValue("--muted").trim() || ink;
    const paper = css.getPropertyValue("--surface").trim() || "#fff";
    const measure = /** @type {CanvasRenderingContext2D} */ (document.createElement("canvas").getContext("2d"));
    measure.font = "16px Lato, system-ui, sans-serif";
    const answer = wrap(measure, tools.dataset.answer || "", width - 2 * pad);
    const head = pad + 30 + answer.length * 22 + 14;
    const height = head + Math.ceil(box.height) + 52;
    const out = document.createElement("canvas");
    out.width = width * scale;
    out.height = height * scale;
    const ctx = /** @type {CanvasRenderingContext2D} */ (out.getContext("2d"));
    ctx.scale(scale, scale);
    ctx.fillStyle = paper;
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = ink;
    ctx.textBaseline = "alphabetic";
    ctx.font = "600 24px 'Brygada 1918', Georgia, serif";
    ctx.fillText(tools.dataset.title || "", pad, pad + 20);
    ctx.font = "16px Lato, system-ui, sans-serif";
    answer.forEach((line, i) => ctx.fillText(line, pad, pad + 48 + i * 22));
    const ox = pad + Math.max(0, (width - 2 * pad - box.width) / 2) - box.left, oy = head - box.top;
    for (const el of fig.querySelectorAll("svg, canvas, img.club-logo, .x-box, .x-text")) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height || el.closest("[hidden]")) continue;
      const x = ox + r.left, y = oy + r.top;
      if (el instanceof HTMLCanvasElement || el instanceof HTMLImageElement) {
        if (el instanceof HTMLImageElement) {
          // a logo's tile in this theme (PiS's navy on dark): its background and padding, as on the page
          const ls = getComputedStyle(el), bg = ls.backgroundColor;
          if (bg && bg !== "rgba(0, 0, 0, 0)" && bg !== "transparent") {
            ctx.fillStyle = bg;
            ctx.fillRect(x, y, r.width, r.height);
          }
          const p = parseFloat(ls.paddingLeft) || 0;
          try { ctx.drawImage(el, x + p, y + p, r.width - 2 * p, r.height - 2 * p); } catch { /* an image not loaded */ }
          continue;
        }
        try { ctx.drawImage(el, x, y, r.width, r.height); } catch { /* an image not loaded */ }
        continue;
      }
      if (el instanceof SVGSVGElement) {
        const img = await svgImage(el, r);
        if (img) ctx.drawImage(/** @type {HTMLImageElement} */ (img), x, y, r.width, r.height);
        continue;
      }
      const s = getComputedStyle(el);
      if (el.classList.contains("x-box") && s.backgroundColor && s.backgroundColor !== "rgba(0, 0, 0, 0)") {
        ctx.fillStyle = s.backgroundColor;
        ctx.fillRect(x, y, r.width, r.height);
      }
      if (el.classList.contains("x-text")) {
        ctx.fillStyle = s.color;
        ctx.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
        ctx.textBaseline = "middle";
        const centre = el.classList.contains("x-box");
        const words = (el.textContent || "").replace(/\s+/g, " ").trim();
        if (s.writingMode.startsWith("vertical")) {
          // a column's label set upright (the triangle's foot): drawn turned, reading upwards
          ctx.save();
          ctx.translate(x + r.width / 2, y + r.height / 2);
          ctx.rotate(-Math.PI / 2);
          ctx.textAlign = "center";
          ctx.fillText(words, 0, 0);
          ctx.restore();
          ctx.textBaseline = "alphabetic";
          continue;
        }
        ctx.textAlign = centre ? "center" : "left";
        ctx.fillText(words, centre ? x + r.width / 2 : x, y + r.height / 2, r.width + 40);
        ctx.textAlign = "left";
        ctx.textBaseline = "alphabetic";
      }
    }
    ctx.strokeStyle = css.getPropertyValue("--line").trim() || muted;
    ctx.beginPath();
    ctx.moveTo(pad, height - 38);
    ctx.lineTo(width - pad, height - 38);
    ctx.stroke();
    ctx.fillStyle = muted;
    ctx.font = "13px Lato, system-ui, sans-serif";
    const id = tools.dataset.stTools || "";
    ctx.fillText(`${L.source}, ${L.upto} ${dataDate} · ${link(id).replace(/^https?:\/\//, "")}`, pad, height - 16, width - 2 * pad);
    out.toBlob((blob) => {
      if (!blob) return;
      const a = SM.el("a", { href: URL.createObjectURL(blob), download: `sejmomat-statystyki-${id}.png` });
      document.body.append(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    }, "image/png");
  };

  for (const tools of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-st-tools]"))) {
    const img = /** @type {HTMLButtonElement | null} */ (tools.querySelector("[data-st-image]"));
    const cite = /** @type {HTMLButtonElement | null} */ (tools.querySelector("[data-st-cite]"));
    const box = /** @type {HTMLElement | null} */ (tools.querySelector(".st-cite"));
    const text = tools.querySelector(".st-cite-text");
    const copy = /** @type {HTMLButtonElement | null} */ (tools.querySelector("[data-st-copy]"));
    const id = tools.dataset.stTools || "";
    if (img) { img.hidden = false; img.addEventListener("click", () => { picture(tools); }); }
    if (cite && box && text) {
      cite.hidden = false;
      text.textContent = `${tools.dataset.title}: ${tools.dataset.answer} Sejmomat, ${L.upto} ${dataDate}, ${link(id)}`;
      cite.addEventListener("click", () => {
        box.hidden = !box.hidden;
        cite.setAttribute("aria-expanded", String(!box.hidden));
      });
    }
    copy?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text?.textContent || "");
        const label = copy.textContent;
        copy.textContent = L.copied;
        setTimeout(() => { copy.textContent = label; }, 2000);
      } catch { /* the text stays there to copy by hand */ }
    });
  }
})();
