// The Sejm's plenary hall, drawn once for every page that shows it: the home page's plan
// (static/home.js), the editable vote of Co gdyby? and Przewiduj (static/chamber.js) and the
// Kompas's seat (static/kompas.js, also its share image). The seats come from dane/sala.json
// (the Chancellery's plan, tools/seating.py); each page colours them and adds its own hover,
// taps and marks. Loaded before those scripts; its <script> tag carries data-term for the
// photos' fallback address.
//
// window.SejmHall:
//   geometry(plan, opts) -> { X, Y, width, H, rostrum: { cx, cy, s } }   seat coordinates -> drawing
//     opts: width (1000), padX (16), padTop (16), padBottom (16), rostrum (true: room for it below)
//   draw(plan, opts) -> { svg, rects, G }   an <svg class="sala-plan …"> with a <rect> per seat
//     (data-mp when opts.has(mp), else class "free"), the rostrum and its label
//     opts: as geometry, and size (13), className, label (aria-label), role ("img"), has(mp),
//     rostrumLabel ("Mównica" / "Rostrum"), below (height kept free under the rostrum)
//   drawRostrum(ctx, G, { colour, font })   the same rostrum on a canvas
//   card(mp, rows) -> <div class="hall-card">: the MP's photo beside rows (nodes or text)
//   photo(mp) -> <img>   the site's copy (static/foto/), else the Sejm's API, else none
window.SejmHall = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const me = document.currentScript;
  const STATIC = me?.src ? me.src.replace(/stary\/hall\.js(\?.*)?$/, "") : "/static/";
  const TERM = me?.dataset.term || "10";
  window.gettext ||= (s) => s;   // pages built before templates/base.html defined it: Polish until the rebuild
  const ROSTRUM = gettext("Mównica");
  const node = (tag, attrs = {}) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };

  const geometry = (plan, { width = 1000, padX = 16, padTop = 16, padBottom = 16, rostrum = true } = {}) => {
    const xs = plan.seats.map((p) => p[0]), ys = plan.seats.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const unit = (width - 2 * padX) / (x1 - x0);
    const X = (x) => padX + (x - x0) * unit, Y = (y) => padTop + (y - y0) * unit / plan.aspect;
    // the rostrum: in front of the front rows' middle; its sizes as drawn 1000 wide, scaled with the drawing
    const s = (width - 2 * padX) / 968;
    const front = Math.max(...plan.seats.filter((p) => Math.abs(p[0] - (x0 + x1) / 2) < (x1 - x0) * 0.08).map((p) => p[1]));
    return { X, Y, width, H: Math.round(Y(y1) + padBottom + (rostrum ? 34 * s : 0)), rostrum: { cx: width / 2, cy: Y(front) + 26 * s, s } };
  };

  const draw = (plan, opts = {}) => {
    const G = geometry(plan, opts);
    const size = opts.size || 13, below = opts.below || 0;
    const svg = node("svg", { viewBox: `0 0 ${G.width} ${G.H + below}`, class: `sala-plan ${opts.className || ""}`.trim(), role: opts.role || "img" });
    if (opts.label) svg.setAttribute("aria-label", opts.label);
    const rects = plan.seats.map(([x, y, id]) => {
      const r = node("rect", { x: (G.X(x) - size / 2).toFixed(1), y: (G.Y(y) - size / 2).toFixed(1), width: size, height: size, rx: 3 });
      const mp = id ? Number(id) : null;
      if (mp && (opts.has ? opts.has(mp) : true)) r.dataset.mp = mp;
      else r.setAttribute("class", "free");
      svg.append(r);
      return r;
    });
    if (opts.rostrum !== false) {
      const { cx, cy, s } = G.rostrum;
      svg.append(node("path", { d: `M ${cx - 70 * s} ${cy + 8 * s} Q ${cx} ${cy - 22 * s} ${cx + 70 * s} ${cy + 8 * s}`, class: "sala-rostrum" }));
      const t = node("text", { x: cx, y: cy + 26 * s, class: "sala-rostrum-label" });
      t.textContent = opts.rostrumLabel || ROSTRUM;
      svg.append(t);
    }
    return { svg, rects, G };
  };

  const drawRostrum = (d, G, { colour, font, label } = {}) => {
    const { cx, cy, s } = G.rostrum;
    d.save();
    d.strokeStyle = colour; d.lineWidth = 3 * s; d.lineCap = "round";
    d.beginPath(); d.moveTo(cx - 70 * s, cy + 8 * s); d.quadraticCurveTo(cx, cy - 22 * s, cx + 70 * s, cy + 8 * s); d.stroke();
    d.fillStyle = colour; d.font = font || `600 ${Math.round(15 * s)}px system-ui, sans-serif`; d.textAlign = "center";
    if ("letterSpacing" in d) d.letterSpacing = `${(0.06 * 15 * s).toFixed(1)}px`;
    d.fillText((label || ROSTRUM).toUpperCase(), cx, cy + 26 * s);
    d.restore();
  };

  const photo = (mp) => {
    const img = Object.assign(document.createElement("img"), { className: "hall-card-photo", src: `${STATIC}foto/${mp}.jpg`, alt: "", width: 55, height: 68 });
    img.addEventListener("error", () => {
      if (!img.dataset.api) { img.dataset.api = "1"; img.src = `https://api.sejm.gov.pl/sejm/term${TERM}/MP/${mp}/photo-mini`; } else img.remove();
    });
    return img;
  };

  const card = (mp, rows) => {
    const text = document.createElement("div");
    text.className = "hall-card-text";
    text.append(...rows.filter((r) => r !== null && r !== undefined && r !== false));
    const box = document.createElement("div");
    box.className = "hall-card";
    box.append(photo(mp), text);
    return box;
  };

  return { geometry, draw, drawRostrum, card, photo };
})();
