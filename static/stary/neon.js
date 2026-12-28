// The motion of the "Neon" look (static/neon.css), a cyberdeck terminal: a boot screen once a visit,
// then the page printed piece by piece (the header, then every heading, paragraph, row, panel and
// button in order, each wiped in and flickering on, the rest as it scrolls into view), headings typed,
// figures that "decrypt", a status bar along the bottom, a glitch now and then, and "kworum" typed
// anywhere shakes the page. Loaded only for readers who chose the look (templates/base.html,
// static/header.js); it starts and stops itself as <html data-style> changes, so switching looks
// needs no reload. Readers who ask for reduced motion get none of it.
// The real text always stays in the page: typed and scrambled copies are only drawn over it, and
// pieces waiting their turn are only transparent (they keep their place; search and screen readers
// still find them). The head script hides the page from the first paint (html.nx-pre), with a CSS
// fallback that shows it after 2.5 s should this script not run.
(() => {
  if (window.SejmomatNeon) return;
  const root = document.documentElement;
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const en = root.lang === "en";
  const GLYPHS = "▓▒░<>/\\|#$%&*+=01ąęłżź";
  const rnd = (s) => s[Math.floor(Math.random() * s.length)];
  let running = false;
  let timers = new Set();
  let observer = null, watcher = null, status = null;
  const touched = new Set();   // elements we drew over, put back by stop()
  const later = (fn, ms) => { const t = setTimeout(() => { timers.delete(t); fn(); }, ms); timers.add(t); return t; };
  const every = (fn, ms) => { const t = setInterval(fn, ms); timers.add(t); return t; };

  // ---------- boot screen ----------
  const BOOT_KEY = "sejmomat-neon-boot";
  const bootLines = () => {
    const pool = en ? [
      "dusting the rostrum", "counting abstentions", "brewing coffee for the Presidium",
      "checking who pulled their voting card", "untangling the agenda", "polishing the Marshal's bell",
    ] : [
      "odkurzanie mównicy", "liczenie wstrzymujących się", "parzenie kawy dla Prezydium",
      "sprawdzanie, kto wyjął kartę", "rozplątywanie porządku obrad", "polerowanie dzwonka marszałka",
    ];
    const picks = pool.sort(() => Math.random() - .5).slice(0, 2);
    return [
      [en ? "connecting to api.sejm.gov.pl" : "łączenie z api.sejm.gov.pl", "OK"],
      [en ? "loading 460 MPs" : "ładowanie 460 posłów", "OK"],
      ...picks.map((p) => [p, "OK"]),
      [en ? "looking for a quorum" : "szukanie kworum", en ? "FOUND" : "JEST"],
    ];
  };
  // shows the boot screen unless seen this visit; calls done() once the page may print
  function boot(done) {
    let seen = false;
    try { seen = sessionStorage.getItem(BOOT_KEY) === "1"; sessionStorage.setItem(BOOT_KEY, "1"); } catch { seen = true; }
    if (seen) { done(); return; }
    const box = document.createElement("div");
    box.className = "nx-boot";
    box.setAttribute("aria-hidden", "true");
    const pre = document.createElement("pre");
    const skip = Object.assign(document.createElement("span"), { className: "nx-skip", textContent: en ? "any key: skip" : "dowolny klawisz: pomiń" });
    box.append(pre, skip);
    document.body.append(box);
    const W = 38;
    const lines = [`SEJMOMAT//DECK v${new Date().getFullYear()}.${String(new Date().getMonth() + 1).padStart(2, "0")}  ${en ? "term" : "kadencja"} X`, ""];
    bootLines().forEach(([a, b]) => lines.push(`> ${a} ${".".repeat(Math.max(3, W - a.length))} ${b}`));
    lines.push("", en ? "> WELCOME, CITIZEN" : "> WITAJ, OBYWATELU");
    let ended = false;
    const end = () => {
      if (ended) return;
      ended = true;
      removeEventListener("keydown", end, true);
      box.classList.add("nx-out");
      later(() => box.remove(), 480);
      later(done, 200);
    };
    box.addEventListener("click", end);
    addEventListener("keydown", end, true);
    const paint = (n) => {
      // lines shown so far, the last one typed up to n characters; OK/JEST in neon
      const html = [];
      let left = n;
      for (const line of lines) {
        if (left <= 0) break;
        const part = line.slice(0, left);
        left -= line.length + 1;
        const esc = part.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
        html.push(esc.replace(/ (OK|FOUND|JEST)$/, ' <span class="nx-ok">$1</span>').replace(/^(&gt; (WITAJ|WELCOME).*)$/, '<span class="nx-hi">$1</span>'));
      }
      pre.innerHTML = html.join("\n") + '<span class="nx-caret"></span>';
    };
    const total = lines.join("\n").length;
    const step = Math.ceil(total / 55);   // about 1.4 s of typing
    let n = 0;
    const t = every(() => {
      if (ended) { clearInterval(t); return; }
      n = Math.min(total, n + step);
      paint(n);
      if (n >= total) { clearInterval(t); later(end, 650); }
    }, 25);
  }

  // ---------- typed headings ----------
  // Only headings holding plain text. The real text stays in a transparent box holding the layout;
  // the typed copy is drawn over that box, in the heading's own colour and glow.
  function type(el) {
    if (touched.has(el) || el.children.length || !el.textContent.trim()) return;
    const text = el.textContent;
    const cs = getComputedStyle(el);
    const ghost = Object.assign(document.createElement("span"), { className: "nx-ghost", textContent: text });
    const typed = document.createElement("span");
    typed.className = "nx-typed";
    typed.setAttribute("aria-hidden", "true");
    typed.style.color = cs.color;
    typed.style.textShadow = cs.textShadow;
    const caret = Object.assign(document.createElement("span"), { className: "nx-caret" });
    caret.setAttribute("aria-hidden", "true");
    el.textContent = "";
    el.append(ghost);
    ghost.append(typed);
    touched.add(el);
    el._nx = { restore: () => { if (el.contains(ghost)) el.textContent = text; } };
    const big = el.tagName === "H1";
    const span = big ? 700 : 420;   // ms for the whole heading, however long
    const tick = 28;
    const step = Math.max(1, Math.ceil(text.length / (span / tick)));
    let n = 0;
    const t = every(() => {
      if (!running || !el.contains(typed)) { clearInterval(t); return; }
      n = Math.min(text.length, n + step);
      // the newest characters are noise for a moment, then settle
      const noise = n < text.length ? Array.from({ length: Math.min(step, 3) }, () => rnd(GLYPHS)).join("") : "";
      typed.textContent = text.slice(0, n) + noise;
      typed.append(caret);
      if (n >= text.length) {
        clearInterval(t);
        el._nx.restore();
        if (big) {   // the title keeps a blinking cursor (no text, so the heading reads as before) and glitches
          el.append(caret);
          el.dataset.nxText = text;
          el.classList.add("nx-glitch");
          el._nx.restore = () => caret.remove();
        }
      }
    }, tick);
  }

  // ---------- figures that decrypt ----------
  function decrypt(el) {
    if (touched.has(el) || el.children.length) return;
    const text = el.textContent;
    if (!/\d/.test(text)) return;
    touched.add(el);
    el.classList.add("nx-scramble");
    let last = "";
    el._nx = { restore: () => { el.classList.remove("nx-scramble"); if (el.textContent === last) el.textContent = text; } };
    let k = 0;
    const steps = 14;
    const t = every(() => {
      // someone else (home.js) rewrote it meanwhile: leave theirs
      if (!running || (last && el.textContent !== last)) { clearInterval(t); el.classList.remove("nx-scramble"); return; }
      k++;
      if (k >= steps) {
        clearInterval(t);
        el.textContent = text;
        last = text;
        el.classList.remove("nx-scramble");
        return;
      }
      // digits settle left to right
      const settled = Math.floor((k / steps) * text.length);
      last = [...text].map((c, i) => (i < settled || !/\d/.test(c) ? c : String(Math.floor(Math.random() * 10)))).join("");
      el.textContent = last;
    }, 40);
  }

  // ---------- the page printed piece by piece ----------
  const TYPE_SEL = "main h1, main h2";
  const NUM_SEL = ".stat b, .wg-stats .st b";
  // panels and groups: they power on as a frame, and their contents print on their own
  const FRAMES = ".card, .wg > div, .interests-form, .tab-bar, .stat, figure";
  // pieces of text and controls: printed whole (nothing inside them is a piece of its own)
  const LEAVES = [
    ".top .brand", ".top .nav-item", ".top .site-search", ".top .lang", ".top .look", ".top .nav-game",
    ".top .nav-share", ".top .nav-toggle",
    "main h1", "main h2", "main h3", "main h4", "main p", "main li", "main tr", "main dt", "main dd",
    "main img", "main svg", "main canvas", "main .btn", "main .btn2", "main .tag", "main .toggle-chip",
    "main .crumbs", "main label", "main select", "main input", "main .badge", ".foot",
  ].join(", ");
  // what prints with an opacity flicker only (a wipe would cut their own shape or does not apply)
  const FLICKER = "tr, .btn, svg, canvas, select, input";
  const MAX_PIECES = 1500;   // per scan: long tables beyond that just show
  let queue = [];
  let paused = true, pumping = false;
  const recent = new WeakMap();   // parent → when pieces were last added under it

  const isPiece = (el) => el.matches?.(LEAVES) || el.matches?.(FRAMES);
  // a leaf inside another leaf (an icon in a button, a paragraph in a list item) prints with it
  const insideLeaf = (el) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (p.matches(LEAVES)) return true;
    return false;
  };
  function mark(scope, hide = true) {
    let n = 0;
    const list = scope.matches?.(`${LEAVES}, ${FRAMES}`) ? [scope] : [];
    list.push(...(scope.querySelectorAll?.(`${LEAVES}, ${FRAMES}`) || []));
    for (const el of list) {
      if (n >= MAX_PIECES) break;
      if (el.dataset.nx || insideLeaf(el) || el.closest(".nx-boot, .nx-status, .nx-toast")) continue;
      el.dataset.nx = "w";
      if (hide) el.classList.add("nx-wait");
      observer.observe(el);
      n++;
    }
  }
  function reveal(el) {
    if (el.dataset.nx !== "w") return;
    // a panel still waiting would keep this piece invisible: it goes first
    const up = el.parentElement?.closest('[data-nx="w"]');
    if (up) reveal(up);
    el.dataset.nx = "d";
    el.classList.remove("nx-wait");
    if (el.matches(TYPE_SEL) && !el.children.length) { type(el); return; }
    if (el.tagName === "IMG") { picture(el); return; }
    const cls = el.matches(FRAMES) ? "nx-in-frame" : el.matches(FLICKER) ? "nx-in-flick" : "nx-in";
    el.classList.add(cls);
    el.addEventListener("animationend", () => el.classList.remove(cls), { once: true });
    if (el.matches(NUM_SEL)) decrypt(el);
    el.querySelectorAll?.(NUM_SEL).forEach((n) => { if (n.dataset.nx !== "w") decrypt(n); });
  }
  // A photo: a glitching, torn signal while it downloads, then switched on like a CRT (a bright line
  // opening out into the picture, a flicker, colours split then settling) under scanlines. A photo
  // already there is switched on the same way. A photo-sized one sits in a box meanwhile (an <img> has
  // no ::before/::after) that carries the tag and the scanlines; the box keeps its place and size.
  function picture(img) {
    let box = null;
    if (img.offsetWidth >= 60 && img.offsetHeight >= 60) {
      box = Object.assign(document.createElement("span"), { className: "nx-img-box" });
      box.dataset.tag = en ? "LOADING" : "ŁADOWANIE";
      img.before(box);
      box.append(img);
    }
    const unbox = () => { if (box?.isConnected) box.replaceWith(img); box = null; };
    img._nxUnbox = unbox;
    const draw = () => {
      img.classList.remove("nx-img-wait");
      box?.classList.add("nx-crt");
      img.classList.add("nx-img-in");
      img.addEventListener("animationend", () => { img.classList.remove("nx-img-in"); unbox(); }, { once: true });
    };
    if (img.complete && img.naturalWidth) { draw(); return; }
    img.classList.add("nx-img-wait");
    img.addEventListener("load", draw, { once: true });
    // a photo that never comes keeps its glitch, stilled and tagged "no signal"
    img.addEventListener("error", () => {
      img.classList.add("nx-img-lost");
      if (box) box.dataset.tag = en ? "NO SIGNAL" : "BRAK SYGNAŁU";
    }, { once: true });
  }
  // the queue prints in document order; the longer it is, the faster it goes
  function pump() {
    if (!running || paused || !queue.length) { pumping = false; return; }
    pumping = true;
    queue.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    const gap = Math.max(10, Math.min(36, 800 / queue.length));
    const batch = Math.max(1, Math.ceil(queue.length / 60));
    queue.splice(0, batch).forEach(reveal);
    later(pump, gap);
  }
  const enqueue = (el) => { queue.push(el); if (!pumping) pump(); };

  // ---------- the status bar ----------
  function statusBar() {
    const bar = document.createElement("div");
    bar.className = "nx-status";
    bar.setAttribute("aria-hidden", "true");
    const path = decodeURIComponent(location.pathname).replace(/\.html$/, "").replace(/\/index$/, "/") || "/";
    bar.innerHTML = `<span class="nx-st-id">SEJMOMAT//DECK</span><span class="nx-st-path">~${path}</span>`
      + `<span class="nx-st-msg"></span><span class="nx-st-link">LINK ●</span><span class="nx-st-clock"></span>`;
    document.body.append(bar);
    const msg = bar.querySelector(".nx-st-msg"), clock = bar.querySelector(".nx-st-clock");
    const msgs = en ? [
      "quorum: PRESENT", "coffee in the Presidium: 37%", "rostrum: dusted", "abstentions: counted",
      "MPs online: 460", "Marshal's bell: charged", "agenda: tangled", "amendments: pending",
    ] : [
      "kworum: JEST", "kawa w Prezydium: 37%", "mównica: odkurzona", "wstrzymujący się: policzeni",
      "posłowie online: 460", "dzwonek marszałka: naładowany", "porządek obrad: splątany", "poprawki: w kolejce",
    ];
    let i = Math.floor(Math.random() * msgs.length);
    const tick = () => { clock.textContent = new Date().toLocaleTimeString(en ? "en-GB" : "pl-PL"); };
    const next = () => {
      const text = msgs[i++ % msgs.length];
      let n = 0;
      const t = every(() => { n++; msg.textContent = text.slice(0, n) + (n < text.length ? "▌" : ""); if (n >= text.length) clearInterval(t); }, 30);
    };
    tick(); next();
    every(tick, 1000);
    every(next, 7000);
    return bar;
  }

  function start() {
    if (running || calm.matches) return;
    running = true;
    paused = true;
    observer = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (!e.isIntersecting) return;
        observer.unobserve(e.target);
        enqueue(e.target);
      });
    }, { rootMargin: "0px 0px -4% 0px" });
    mark(document.body);
    root.classList.remove("nx-pre");
    status = statusBar();
    boot(() => { paused = false; pump(); });
    // home.js and others draw parts of pages later: print those too. Callbacks run before the next
    // paint, so new pieces never show before their turn. A part redrawn again within 10 s (a live
    // status) just shows, so it does not flicker on every update.
    watcher = new MutationObserver((records) => {
      if (!running) return;
      for (const r of records) {
        const now = Date.now();
        const calmPart = now - (recent.get(r.target) || 0) < 10000;
        recent.set(r.target, now);
        r.addedNodes.forEach((n) => { if (n.nodeType === 1) mark(n, !calmPart); });
      }
    });
    watcher.observe(document.body, { childList: true, subtree: true });
    // a short glitch on the logo and the title now and then
    const glitch = () => {
      root.classList.add("nx-glitching");
      const h1 = document.querySelector("main h1.nx-glitch");
      h1?.classList.add("nx-on");
      later(() => { root.classList.remove("nx-glitching"); h1?.classList.remove("nx-on"); }, 500);
      later(glitch, 9000 + Math.random() * 14000);
    };
    later(glitch, 5000);
  }
  function stop() {
    root.classList.remove("nx-pre");
    if (!running) return;
    running = false;
    timers.forEach((t) => { clearTimeout(t); clearInterval(t); });
    timers = new Set();
    observer?.disconnect();
    watcher?.disconnect();
    queue = [];
    pumping = false;
    status?.remove();
    document.querySelectorAll(".nx-boot, .nx-toast, .nx-status").forEach((n) => n.remove());
    touched.forEach((el) => { el._nx?.restore(); el.classList.remove("nx-glitch", "nx-on"); delete el.dataset.nxText; delete el._nx; });
    touched.clear();
    document.querySelectorAll(".nx-img-box > img").forEach((img) => img._nxUnbox?.());
    document.querySelectorAll("[data-nx]").forEach((el) => {
      el.classList.remove("nx-wait", "nx-in", "nx-in-frame", "nx-in-flick", "nx-img-wait", "nx-img-in", "nx-img-lost");
      delete el.dataset.nx;
    });
    root.classList.remove("nx-glitching", "nx-shake");
  }

  // ---------- "kworum": a secret ----------
  const SECRET = "kworum";
  let typedKeys = "";
  addEventListener("keydown", (e) => {
    if (!running || e.target.closest?.("input, textarea, select, [contenteditable]") || e.key.length !== 1) return;
    typedKeys = (typedKeys + e.key.toLowerCase()).slice(-SECRET.length);
    if (typedKeys !== SECRET) return;
    typedKeys = "";
    root.classList.remove("nx-shake");
    void root.offsetWidth;
    root.classList.add("nx-shake");
    const toast = Object.assign(document.createElement("div"), { className: "nx-toast", textContent: en ? "Quorum reached ✓" : "Kworum osiągnięte ✓" });
    toast.setAttribute("role", "status");
    document.body.append(toast);
    later(() => toast.remove(), 2700);
    later(() => root.classList.remove("nx-shake"), 700);
  });

  const sync = () => (root.dataset.style === "neon" && !calm.matches ? start() : stop());
  new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ["data-style"] });
  calm.addEventListener("change", sync);
  window.SejmomatNeon = { start, stop };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", sync);
  else sync();
})();
