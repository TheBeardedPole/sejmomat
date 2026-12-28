// @ts-check
// Sejmplayer (templates/sejmplayer.html, sejmomat/player.py): a sitting day's recorded debate on the whole screen.
// The page holds the day's debated items (#spx-data: each its video span, statements and their parts of the debate, how
// the speakers voted in the item's vote) and their context panels; the statements' texts and times come from the day's
// captions file (static/captions.js). The item and the moment come from the address (SM_LINKS.player); the reader moves
// between the day's items in the page (the list under the title, the arrows, the card at a debate's end), the address
// following (series ux/wybory/sejmomat-sejmplayer-ux2.json).
// The Sejm gives each statement's start and end, not a time per word: the statement being spoken is known, the place
// in its text only roughly, and the page says so (the marker is "mniej więcej").
// Kept in the browser only: the text size (localStorage "sejmomat-sejmplayer-pismo"), the speed
// ("sejmomat-sejmplayer-tempo"), the statements the reader liked ("sejmomat-polubione") and the reader's MPs
// ("sejmomat-moi-poslowie", as the header keeps them).
(() => {
  const script = /** @type {HTMLScriptElement} */ (document.currentScript);
  const D = script.dataset;
  const root = D.root || "";
  const { el, fold, count, fill } = SM;
  const C = window.SM_CLUBS;
  const W = /** @type {any} */ (window);
  const clock = SM_CAPTIONS.clock;
  const $ = (/** @type {string} */ f) => /** @type {HTMLElement} */ (document.querySelector(`[data-f="${f}"]`));

  /** @typedef {[number, number, string, number, string, string, string]} Statement */
  /** @typedef {{ n: string, also?: string[], video: string, from: number, to: number, nums: number[],
   *   roles: Record<string, string>, vote: Record<string, string>, same: Record<string, [number, number]> }} Item */
  /** @typedef {{ d: number | null, dn: string | null, sp: number, mv: number }} MpFacts */
  /** @typedef {{ key: string, items: Item[], mps: Record<string, MpFacts> }} Data */
  /** @typedef {{ num: number, st: Statement, at: number, len: number, role: string, el?: HTMLElement,
   *   body?: HTMLElement, row?: HTMLElement, full?: boolean, hits: number[] }} Entry */

  const data = /** @type {Data} */ (JSON.parse(/** @type {HTMLElement} */ (document.getElementById("spx-data")).textContent || "{}"));
  const subjects = /** @type {string[]} */ (JSON.parse(D.subjects || "[]"));
  const pick = SM_LINKS.player.parse(location.search);
  let index = Math.max(0, data.items.findIndex((it) => pick.p ? it.n === pick.p || (it.also || []).includes(pick.p)
    : pick.n !== null ? it.nums.includes(pick.n) : true));
  let item = data.items[index];
  /** A liked statement: its day's page, item and number, and what names it in a list.
   *  @typedef {{ s: string, d: string, p: string, n: number, t: number, name: string, club: string, x: string }} Liked */
  const START = 0, END = 1, NAME = 2, ID = 3, CLUB = 4, FN = 5, TEXT = 6;

  const GROUP = { rap: gettext("Sprawozdawca"), club: gettext("Stanowiska klubów"), debate: gettext("Pytania i dyskusja"), guest: gettext("Rząd i goście") };
  const ROLE = { rap: gettext("sprawozdawca"), club: gettext("stanowisko klubu"), debate: gettext("w dyskusji") };
  const VOTE = { Y: gettext("za"), N: gettext("przeciw"), A: gettext("wstrzymał(a) się"), X: gettext("nie głosował(a)") };

  // ---- the page's frame for the item shown: its title, the list of the day's items, the arrows ----
  const pickButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="points"]'));
  const pointsList = $("points");
  const frame = () => {
    $("n").textContent = item.n;
    $("subject").textContent = subjects[index] || "";
    $("length").textContent = clock(item.to - item.from);
    $("pos").textContent = fill(gettext("{i} z {n}"), { i: index + 1, n: data.items.length });
    for (const a of /** @type {NodeListOf<HTMLAnchorElement>} */ (document.querySelectorAll("a[data-back]"))) a.href = a.dataset.back + item.n;
    for (const box of document.querySelectorAll(".spx-item")) box.toggleAttribute("hidden", (/** @type {HTMLElement} */ (box)).dataset.n !== item.n);
    for (const b of pointsList.querySelectorAll("button")) b.setAttribute("aria-current", String(Number((/** @type {HTMLElement} */ (b)).dataset.i) === index));
    showPane(pane);
  };
  // the point, its vote and its prints: one card, the choice kept from item to item
  const context = /** @type {HTMLElement} */ (document.getElementById("spx-context"));
  let pane = "point";
  const showPane = (/** @type {string} */ name) => {
    pane = name;
    const has = context.querySelector(`.spx-item:not([hidden]) [data-pane="${name}"]`);
    context.dataset.show = has ? name : "point";
    for (const b of /** @type {NodeListOf<HTMLElement>} */ (context.querySelectorAll("[data-show-pane]")))
      b.setAttribute("aria-pressed", String(b.dataset.showPane === context.dataset.show));
  };
  const showPoints = (/** @type {boolean} */ on) => {
    pointsList.hidden = !on;
    pickButton.setAttribute("aria-expanded", String(on));
    if (on) (/** @type {HTMLElement | null} */ (pointsList.querySelector('[aria-current="true"]')))?.focus();
  };
  document.addEventListener("click", (ev) => {
    if (!pointsList.hidden && !(/** @type {Element} */ (ev.target)).closest(".spx-pick")) showPoints(false);
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !pointsList.hidden) { showPoints(false); pickButton.focus(); } });

  const toast = (/** @type {string} */ text) => {
    const box = $("toast");
    box.textContent = text;
    box.hidden = false;
    clearTimeout(Number(box.dataset.timer));
    box.dataset.timer = String(setTimeout(() => { box.hidden = true; }, 3500));
  };
  const copy = async (/** @type {string} */ text, /** @type {string} */ done) => {
    try {
      await navigator.clipboard.writeText(text);
      toast(done);
    } catch {
      window.prompt(gettext("Skopiuj:"), text);
    }
  };
  const momentLink = (/** @type {number} */ t) =>
    `${location.origin}${location.pathname}?${SM_LINKS.player.query({ p: item.n, n: null, t })}`;

  // ---- liked statements, kept in this browser ----
  /** @returns {Liked[]} */
  const liked = () => { try { return JSON.parse(localStorage.getItem("sejmomat-polubione") || "[]"); } catch { return []; } };
  const isLiked = (/** @type {number} */ num) => liked().some((l) => l.s === D.sitting && l.d === D.date && l.n === num);
  /** A heart for a statement; every heart of it on the page changes together. @param {Entry} e */
  const heart = (e) => {
    const b = el("button", { type: "button", className: "spx-heart", onclick: () => like(e) });
    b.dataset.like = String(e.num);
    paintHeart(b, isLiked(e.num));
    return b;
  };
  const paintHeart = (/** @type {HTMLElement} */ b, /** @type {boolean} */ on) => {
    b.setAttribute("aria-pressed", String(on));
    b.replaceChildren(el("span", { "aria-hidden": "true", textContent: on ? "♥" : "♡" }),
      el("span", { className: "spx-sr", textContent: on ? gettext("Polubiona wypowiedź") : gettext("Polub wypowiedź") }));
    b.title = on ? gettext("Polubiona wypowiedź") : gettext("Polub wypowiedź");
  };
  /** @param {Entry} e */
  const like = (e) => {
    const on = !isLiked(e.num);
    const list = liked().filter((l) => !(l.s === D.sitting && l.d === D.date && l.n === e.num));
    if (on) list.unshift({ s: D.sitting || "", d: D.date || "", p: item.n, n: e.num, t: e.at, name: e.st[NAME], club: e.st[CLUB], x: e.st[TEXT].replace(/\s+/g, " ").slice(0, 90) });
    try { localStorage.setItem("sejmomat-polubione", JSON.stringify(list)); } catch { toast(gettext("Przeglądarka nie pozwala zapisać polubienia.")); return; }
    for (const b of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll(`[data-like="${e.num}"]`))) paintHeart(b, on);
    e.row?.parentElement?.classList.toggle("liked", on);
    drawLiked();
  };

  // ---- the video ----
  const video = /** @type {HTMLVideoElement} */ (document.querySelector(".spx-video video"));
  const failBox = $("failed");
  const failed = () => { video.hidden = true; failBox.hidden = false; startBox.hidden = true; player.classList.remove("waiting"); };
  const loadHls = () => W.Hls ? Promise.resolve() : new Promise((resolve, reject) => {
    document.head.append(el("script", { src: D.hls, onload: resolve, onerror: reject }));
  });
  /** @type {any} */
  let hls = null;
  const loadVideo = async () => {
    const src = `${item.video}?start=${item.from * 1000}&stop=${item.to * 1000}`;
    hls?.destroy();
    hls = null;
    video.hidden = false;
    failBox.hidden = true;
    for (const t of video.querySelectorAll("track")) t.remove();
    if (!window.MediaSource && video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = src;   // an iPhone plays HLS itself
    } else {
      try {
        await loadHls();
      } catch {
        failed();
        return;
      }
      hls = new W.Hls();
      hls.on(W.Hls.Events.ERROR, (/** @type {unknown} */ _, /** @type {{ fatal: boolean }} */ d) => d.fatal && failed());
      hls.loadSource(src);
      hls.attachMedia(video);
    }
  };

  // ---- the statements ----
  /** @type {Entry[]} */
  let entries = [];
  /** @type {Entry | null} */
  let current = null;
  let follow = true;

  /** @param {number} t seconds into the recording */
  const seek = (t) => {
    video.currentTime = Math.max(0, t);
    video.play().catch(() => {});
  };

  /** A jump the reader asks for (a time, a name, a row, the bar): the recording goes there and the journal and the list
   *  follow it at once, whether or not they were following before. @param {number} t seconds into the recording */
  const jumpTo = (t) => {
    setFollow(true);
    seek(t);
    tick();
    keepInView();
  };

  /** The text of a statement in paragraphs, the query's hits marked. @param {Entry} e */
  const fullText = (e) => e.st[TEXT].split(/\n+/).map((p) => el("p", {}, marked(p)));

  let query = "";
  /** Text with the query's hits in <mark>; the folded text keeps the original's length (sm.js fold). @param {string} text */
  const marked = (text) => {
    if (!query) return [text];
    const f = fold(text), out = [];
    let at = 0, i;
    while ((i = f.indexOf(query, at)) >= 0) {
      out.push(text.slice(at, i), el("mark", { textContent: text.slice(i, i + query.length) }));
      at = i + query.length;
    }
    out.push(text.slice(at));
    return out;
  };
  /** The opening of a statement, or the place of its first hit. @param {Entry} e */
  const preview = (e) => {
    const text = e.st[TEXT].replace(/\s*\n+\s*/g, " ");
    if (query && e.hits.length) {
      const from = Math.max(0, e.hits[0] - 70);
      const cut = text.slice(from, e.hits[0] + query.length + 110);
      return [el("p", {}, from ? "…" : "", marked(cut), "…", el("span", { className: "spx-hitcount", textContent: ` · ${count(e.hits.length, [gettext("{n} trafienie"), gettext("{n} trafienia"), gettext("{n} trafień")])}` }))];
    }
    return [el("p", {}, text.length > 190 ? `${text.slice(0, 190).replace(/\s+\S*$/, "")}…` : text)];
  };
  /** Shows a statement's whole text (the current one) or its opening. @param {Entry} e @param {boolean} full */
  const fill_ = (e, full) => {
    e.full = full;
    e.body?.replaceChildren(...(full ? fullText(e) : preview(e)));
  };

  const who = (/** @type {Statement} */ st) => st[ID] && st[CLUB] ? SM.clubName(st[CLUB], root, { frag: "#wystapienia" })
    : el("span", { className: "muted", textContent: st[FN] });

  const journal = $("journal");
  const axis = $("axis");
  const axisBox = /** @type {HTMLElement} */ (axis.parentElement);   // what scrolls
  const bar = $("bar");
  const playhead = el("i", { className: "spx-playhead" });

  /** @param {Entry} e */
  const face = (e) => {
    const initials = el("span", { className: "spx-ini", textContent: e.st[NAME].split(" ").slice(-2).map((w) => w[0]).join("") });
    if (!e.st[ID]) return initials;
    const img = el("img", { className: "spx-face", alt: "", loading: "lazy", width: 34, height: 42, src: `${D.foto}${e.st[ID]}.jpg` });
    img.onerror = () => img.replaceWith(initials);
    return img;
  };

  // ---- the list of statements over the transcript (a tab of its own on a phone), with the liked ones ----
  const textBox = /** @type {HTMLElement} */ (document.getElementById("spx-text"));
  const listButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="list"]'));
  const likedButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="liked"]'));
  const phone = window.matchMedia("(max-width: 56.1875em)");
  const showList = (/** @type {boolean} */ on) => {
    textBox.classList.toggle("listing", on);
    listButton.setAttribute("aria-expanded", String(on));
    if (on) keepInView();
  };
  const drawLiked = () => {
    const all = liked();
    const here = all.filter((l) => l.s === D.sitting && l.d === D.date);
    const inside = here.filter((l) => entries.some((e) => e.num === l.n)).length;
    $("likedn").textContent = String(inside);
    const only = likedButton.getAttribute("aria-pressed") === "true";
    axis.classList.toggle("only-liked", only);
    $("noliked").hidden = !only || inside > 0;
    const rest = all.filter((l) => !entries.some((e) => l.s === D.sitting && l.d === D.date && e.num === l.n));
    $("elsewhere").hidden = !only || !rest.length;
    $("elselist").replaceChildren(...rest.map((l) => el("li", {}, el("a", { href: `${l.s}-${l.d}.html?${SM_LINKS.player.query({ p: l.p, n: l.n, t: null })}` },
      el("b", { textContent: l.name }), " ", el("span", { className: "muted", textContent: `${C.short(l.club) || ""} · ${l.d}` }), el("span", { className: "spx-elsex", lang: "pl", textContent: `${l.x}…` })))));
  };

  /** @param {[string, Statement][]} inside the statements in the recording by their numbers, in order */
  const draw = (inside) => {
    entries = inside.map(([num, st]) => ({ num: Number(num), st, at: st[START] - item.from, len: Math.max(st[END] - st[START], 1),
      role: item.roles[num] || "chair", hits: [] }));
    $("count").textContent = $("listn").textContent = String(entries.filter((e) => e.role !== "chair").length);
    // the journal: a dot in the speaker's club's colour on the time line, the opening of each statement
    let part = "";
    journal.replaceChildren(...entries.flatMap((e) => {
      const st = e.st;
      const time = el("button", { type: "button", className: "spx-time", textContent: clock(e.at), title: gettext("Odtwórz od tego miejsca"), onclick: () => jumpTo(e.at) });
      // the name, like the time, puts the recording on this statement (the MP's page is one click away in the speaker's box)
      const name = el("button", { type: "button", className: "spx-pname", textContent: st[NAME], title: gettext("Odtwórz od tego miejsca"), onclick: () => jumpTo(e.at) });
      e.body = el("div", { className: "spx-tx" });
      e.el = el("article", { className: `spx-e${e.role === "chair" ? " chair" : ""}`, style: /** @type {any} */ (`--kc:${st[ID] && st[CLUB] ? C.colourVar(st[CLUB]) : "var(--muted)"}`) },
        el("i", { className: "spx-dot" }),
        el("h2", { className: "spx-eh" }, time, el("b", {}, name), " ", who(st), el("span", { className: "spx-approx", hidden: true }),
          el("span", { className: "spx-dur", textContent: clock(e.len) }), e.role === "chair" ? "" : heart(e)),
        e.body, el("i", { className: "spx-prog", hidden: true }));
      fill_(e, false);
      if (e.role === "chair" || e.role === part) return [e.el];
      part = e.role;
      return [el("p", { className: "spx-part" }, GROUP[/** @type {keyof GROUP} */ (e.role)] || ""), e.el];
    }));
    // the parts of the debate, each statement a jump
    const list = [];
    let last = "";
    const longest = Math.max(1, ...entries.filter((e) => e.role !== "chair").map((e) => e.len));
    for (const e of entries) {
      if (e.role !== "chair" && e.role !== last) {
        const n = entries.filter((x, i) => x.role === e.role && entries.slice(entries.indexOf(e), i + 1).every((y) => y.role === e.role || y.role === "chair")).length;
        list.push(el("li", { className: "spx-g" }, GROUP[/** @type {keyof GROUP} */ (e.role)] || "", el("span", { className: "muted", textContent: ` ${n}` })));
        last = e.role;
      }
      e.row = el("button", { type: "button", className: "spx-row", onclick: () => { jumpTo(e.at); if (!phone.matches) showList(false); } },
        e.role === "chair" ? "" : face(e),
        el("span", { className: "spx-rname", textContent: e.st[NAME] }),
        e.st[ID] && e.st[CLUB] ? el("span", { className: "spx-rclub muted" }, SM.clubLogo(e.st[CLUB]), C.short(e.st[CLUB])) : "",
        el("span", { className: "spx-time", textContent: clock(e.at) }),
        e.role === "chair" ? "" : el("span", { className: "spx-rlen", title: clock(e.len) }, el("i", { style: /** @type {any} */ (
          `width:${(e.len / longest * 100).toFixed(1)}%;background:${e.st[ID] && e.st[CLUB] ? C.colourVar(e.st[CLUB]) : "var(--x)"}`) })));
      list.push(el("li", { className: [e.role === "chair" ? "chair" : "", isLiked(e.num) ? "liked" : ""].join(" ").trim() }, e.row));
    }
    axis.replaceChildren(...list);
    // the recording's bar: each statement in its speaker's club's colour
    const total = item.to - item.from;
    bar.replaceChildren(...entries.filter((e) => e.role !== "chair").map((e) => el("i", {
      className: "spx-seg",
      style: /** @type {any} */ (`left:${(e.at / total * 100).toFixed(2)}%;width:${Math.max(e.len / total * 100 - .15, .25).toFixed(2)}%;background:${e.st[ID] && e.st[CLUB] ? C.colourVar(e.st[CLUB]) : "var(--x)"}`),
    })), playhead);
    bar.setAttribute("aria-valuemax", String(Math.round(total)));
    hideTip();
    drawLiked();
  };

  // ---- who is speaking ----
  const whoBox = $("who");
  const mine = () => { try { return JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]"); } catch { return []; } };
  /** @type {HTMLElement | null} */
  let timeBar = null;
  /** @type {HTMLElement | null} */
  let timeText = null;
  /** @param {Entry} e */
  const speaker = (e) => {
    const st = e.st, id = st[ID];
    const facts = id ? data.mps[String(id)] : null;
    const photo = id ? el("img", { className: "spx-photo", alt: "", width: 60, height: 74, src: `${D.foto}${id}.jpg` }) : null;
    if (photo) photo.onerror = () => {
      if (photo.dataset.api) return photo.remove();
      photo.dataset.api = "1";
      photo.src = `https://api.sejm.gov.pl/sejm/term${D.term}/MP/${id}/photo-mini`;
    };
    const role = ROLE[/** @type {keyof ROLE} */ (e.role)];
    const line = [id && facts?.d ? `${gettext("poseł")} · ${fill(gettext("okręg nr {n} {name}"), { n: facts.d, name: facts.dn || "" })}` : st[FN], role].filter(Boolean).join(" · ");
    timeBar = el("i");
    timeText = el("span", { className: "muted" });
    const code = id ? item.vote[String(id)] : null;
    const same = id ? item.same[String(id)] : null;
    const voteLine = code && same ? el("p", { className: "spx-voted" }, el("span", { className: "muted", textContent: `${gettext("W głosowaniu")}: ` }),
      el("b", { className: `v-${code}` }, el("i", { className: `vfig ${code}`, style: /** @type {any} */ (`--kc:${C.colourVar(st[CLUB])}`) }), " ", VOTE[/** @type {keyof VOTE} */ (code)]),
      el("span", { className: "muted", textContent: ` · ${fill(gettext("tak samo jak {k} z {n} posłów klubu"), { k: same[0], n: same[1] })}` })) : null;
    const pinned = () => mine().some((/** @type {{ id: number }} */ m) => m.id === id);
    const star = id ? el("button", { type: "button", className: "spx-star", "aria-pressed": String(pinned()) }) : null;
    const label = () => { if (star) { const on = pinned(); star.setAttribute("aria-pressed", String(on)); star.textContent = on ? `★ ${gettext("W Twoich posłach")}` : `☆ ${gettext("Do Twoich posłów")}`; } };
    if (star) {
      label();
      star.onclick = () => {
        const list = mine().filter((/** @type {{ id: number }} */ m) => m.id !== id);
        if (!pinned()) list.push({ id, name: st[NAME], club: st[CLUB] });
        try { localStorage.setItem("sejmomat-moi-poslowie", JSON.stringify(list)); } catch { /* private mode: nothing kept */ }
        label();
      };
    }
    whoBox.replaceChildren(el("div", { className: "spx-who-in" },
      el("div", { className: "spx-who-top" }, photo,
        el("div", { className: "spx-who-main" },
          el("p", { className: "spx-name" }, id ? el("a", { href: `${root}posel/${id}.html`, textContent: st[NAME] }) : st[NAME], " ", id && st[CLUB] ? SM.clubName(st[CLUB], root) : ""),
          el("p", { className: "muted spx-line", lang: "pl", textContent: line }),
          el("p", { className: "spx-time-line" }, el("span", { className: "spx-tbar" }, timeBar), timeText)),
        el("div", { className: "spx-who-act" }, e.role === "chair" ? "" : heart(e), star)),
      voteLine,
      id && facts ? el("p", { className: "spx-facts" },
        el("span", { textContent: count(facts.sp, [gettext("{n} wystąpienie w kadencji"), gettext("{n} wystąpienia w kadencji"), gettext("{n} wystąpień w kadencji")]) }),
        el("span", { textContent: count(facts.mv, [gettext("{n} zmiana klubu"), gettext("{n} zmiany klubu"), gettext("{n} zmian klubu")]) }),
        el("a", { href: `${root}posel/${id}.html`, textContent: `${gettext("Strona posła")} ›` })) : null));
  };

  // the name on the picture, as television shows it
  const lower = $("lower");
  /** @param {Entry} e */
  const caption = (e) => {
    const st = e.st;
    lower.replaceChildren(...[
      st[ID] && st[CLUB] ? el("i", { style: /** @type {any} */ (`background:${C.colourVar(st[CLUB])}`) }) : "",
      el("b", { textContent: st[NAME] }),
      el("span", { textContent: [st[ID] && st[CLUB] ? C.short(st[CLUB]) : st[FN], ROLE[/** @type {keyof ROLE} */ (e.role)]].filter(Boolean).join(" · ") }),
    ].filter(Boolean));
  };

  // ---- before the first play: a large button saying where the recording begins ----
  const startBox = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="play"]'));
  let started = false;
  /** @param {Entry | undefined} from the statement it begins at, if it was picked @param {number | null} t a moment */
  const offerStart = (from, t) => {
    const first = from || entries.find((e) => e.role !== "chair");
    const name = first ? [first.st[NAME], ROLE[/** @type {keyof ROLE} */ (first.role)]].filter(Boolean).join(", ") : "";
    $("from").textContent = t !== null ? fill(gettext("od chwili {t}"), { t: clock(t) })
      : from ? fill(gettext("od wystąpienia: {name}"), { name }) : [gettext("od początku"), name].filter(Boolean).join(": ");
    startBox.hidden = started || !video.paused;
  };
  startBox.onclick = () => { video.play().catch(() => {}); };
  const playIcon = $("playicon");
  video.addEventListener("play", () => { started = true; startBox.hidden = true; lower.hidden = false; playIcon.textContent = "❚❚"; });
  video.addEventListener("pause", () => { playIcon.textContent = "▶"; });

  // ---- the controls under the video: speakers, 15 seconds, speed ----
  const speeds = /** @type {HTMLElement[]} */ ([...document.querySelectorAll("[data-speed]")]);
  let speed = 1;
  try { speed = Number(localStorage.getItem("sejmomat-sejmplayer-tempo")) || 1; } catch { /* none kept */ }
  const setSpeed = (/** @type {number} */ s) => {
    speed = s;
    video.defaultPlaybackRate = video.playbackRate = s;   // the default: a new source starts at it too
    for (const b of speeds) b.setAttribute("aria-pressed", String(Number(b.dataset.speed) === s));
    try { localStorage.setItem("sejmomat-sejmplayer-tempo", String(s)); } catch { /* private mode */ }
  };
  setSpeed(speed);
  video.addEventListener("loadedmetadata", () => { video.playbackRate = speed; });
  /** To the next statement, or back: to this one's start, and from there to the one before. @param {number} step */
  const toSpeaker = (step) => {
    const spoken = entries.filter((e) => e.role !== "chair");
    const t = video.currentTime || 0;
    const to = step > 0 ? spoken.find((e) => e.at > t + 0.5) : [...spoken].reverse().find((e) => e.at < t - 3);
    if (to) jumpTo(to.at + 0.2);
  };

  // ---- our own player: the clubs' bar is the only timeline; who speaks at the pointed moment; full screen ----
  const player = $("player");
  const tip = $("tip");
  const clockBox = $("clock");
  const length = () => item.to - item.from;
  /** The statement going on at a moment of the recording (the chair's too: the gaps in the bar). @param {number} t */
  const at = (t) => {
    let found = entries[0] || null;
    for (const e of entries) if (e.at <= t + 0.5) found = e;
    return found;
  };
  /** The time under the video and what a screen reader hears on the bar. */
  const showTime = () => {
    const t = Math.min(video.currentTime || 0, length());
    clockBox.textContent = `${clock(t)} / ${clock(length())}`;
    bar.setAttribute("aria-valuenow", String(Math.round(t)));
    bar.setAttribute("aria-valuetext", [clock(t), at(t)?.st[NAME]].filter(Boolean).join(", "));
  };

  /** @param {number} x the pointer, in the window @returns {number} the moment of the recording there */
  const pointed = (x) => {
    const r = bar.getBoundingClientRect();
    return Math.min(Math.max((x - r.left) / r.width, 0), 1) * length();
  };
  const hideTip = () => { tip.hidden = true; };
  /** Over the bar: who speaks there, of which club, in what part of the debate. @param {number} x */
  const showTip = (x) => {
    const t = pointed(x), e = at(t);
    if (!e) return;
    const st = e.st, club = st[ID] ? st[CLUB] : "";
    tip.replaceChildren(...[
      el("span", { className: "spx-tip-time", textContent: clock(t) }),
      el("b", { textContent: st[NAME] }),
      club ? el("span", { className: "spx-tip-club" }, SM.clubLogo(club), C.short(club)) : "",
      el("span", { className: "spx-tip-role", lang: "pl", textContent: ROLE[/** @type {keyof ROLE} */ (e.role)] || st[FN] }),
    ].filter(Boolean));
    tip.style.borderTopColor = club ? C.colourVar(club) : "var(--muted)";
    tip.hidden = false;
    const r = bar.getBoundingClientRect();
    tip.style.left = `${Math.min(Math.max(x - r.left - tip.offsetWidth / 2, 0), Math.max(r.width - tip.offsetWidth, 0))}px`;
  };
  // a press jumps there at once, dragging scrubs; a finger sees the tooltip while it is down
  let scrubbing = false;
  bar.addEventListener("pointerdown", (ev) => {
    if (ev.button) return;
    scrubbing = true;
    bar.setPointerCapture(ev.pointerId);
    showTip(ev.clientX);
    jumpTo(pointed(ev.clientX));
  });
  bar.addEventListener("pointermove", (ev) => {
    showTip(ev.clientX);
    if (scrubbing) { video.currentTime = pointed(ev.clientX); tick(); }
  });
  for (const type of ["pointerup", "pointercancel"]) bar.addEventListener(type, (ev) => {
    scrubbing = false;
    if (/** @type {PointerEvent} */ (ev).pointerType !== "mouse") hideTip();
  });
  bar.addEventListener("pointerleave", () => { if (!scrubbing) hideTip(); });

  /** @param {number} step seconds */
  const skip = (step) => { video.currentTime = Math.min(Math.max(video.currentTime + step, 0), length()); };
  const toggle = () => { if (video.paused) video.play().catch(() => {}); else video.pause(); };

  // sound
  const volume = /** @type {HTMLInputElement} */ ($("vol"));
  const muteButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="mute"]'));
  volume.addEventListener("input", () => { video.volume = Number(volume.value); video.muted = video.volume === 0; });
  video.addEventListener("volumechange", () => {
    muteButton.setAttribute("aria-pressed", String(video.muted));
    volume.value = String(video.muted ? 0 : video.volume);
  });

  // the transcript's captions: off until asked for, and then kept for the next item too
  const ccButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="cc"]'));
  let captions = false;
  const setCaptions = (/** @type {boolean} */ on) => {
    captions = on;
    ccButton.setAttribute("aria-pressed", String(on));
    const track = video.querySelector("track")?.track;
    if (track) track.mode = on ? "showing" : "disabled";
  };

  // full screen: the whole player, so the bar and its tooltip come along; where a box cannot go full screen (an
  // iPhone), the player covers the window instead. Its controls hide while the recording plays and nothing moves.
  const fullButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="full"]'));
  const box = /** @type {any} */ (player), doc = /** @type {any} */ (document);
  const canFull = !!(box.requestFullscreen || box.webkitRequestFullscreen);
  let covering = false, idleTimer = 0, wokenByTouch = false;
  const isFull = () => covering || (doc.fullscreenElement || doc.webkitFullscreenElement) === player;
  const wake = () => {
    player.classList.remove("idle");
    clearTimeout(idleTimer);
    if (!isFull()) return;
    idleTimer = window.setTimeout(() => {
      if (!video.paused && !scrubbing && !player.querySelector(".spx-dock:hover")) { player.classList.add("idle"); hideTip(); }
      else wake();
    }, 2800);
  };
  const showFull = () => {
    const on = isFull();
    player.classList.toggle("full", on);
    fullButton.setAttribute("aria-pressed", String(on));
    hideTip();
    wake();
  };
  const toggleFull = () => {
    if (!canFull) covering = !covering;
    else if (isFull()) (doc.exitFullscreen || doc.webkitExitFullscreen).call(doc);
    else (box.requestFullscreen || box.webkitRequestFullscreen).call(box);
    showFull();
  };
  for (const type of ["fullscreenchange", "webkitfullscreenchange"]) document.addEventListener(type, showFull);
  player.addEventListener("pointermove", wake);
  player.addEventListener("pointerdown", (ev) => {
    wokenByTouch = ev.pointerType !== "mouse" && player.classList.contains("idle");
    wake();
  }, true);
  // a click on the picture plays or pauses; a finger that only brought the controls back does not
  video.addEventListener("click", () => { if (!wokenByTouch) toggle(); });
  video.addEventListener("dblclick", toggleFull);
  for (const type of ["waiting", "seeking"]) video.addEventListener(type, () => player.classList.toggle("waiting", !video.paused));
  for (const type of ["playing", "pause", "seeked", "canplay"]) video.addEventListener(type, () => player.classList.remove("waiting"));

  document.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const target = /** @type {Element} */ (ev.target);
    // typing, the text being scrolled, the volume and an open list keep their keys
    if (target.closest('input, textarea, [data-f="journal"], [data-f="points"], .spx-pop')) return;
    const k = ev.key.toLowerCase();
    if (k === " " && target.closest("button, a, summary")) return;
    if (k === " " || k === "k") toggle();
    else if (k === "arrowleft" || k === "arrowright") skip(k === "arrowleft" ? -5 : 5);
    else if (k === "f") toggleFull();
    else if (k === "m") video.muted = !video.muted;
    else if (k === "c") setCaptions(!captions);
    else if (k === "escape" && covering) toggleFull();
    else return;
    ev.preventDefault();
    wake();
  });

  // ---- at a debate's end: the day's next item, which begins by itself unless the reader stays ----
  const endBox = $("end");
  const NEXT_AFTER = 8;
  let countdown = 0, ending = false;
  const stopCountdown = () => { clearInterval(countdown); countdown = 0; };
  const hideEnd = () => { stopCountdown(); endBox.hidden = true; };
  const showEnd = () => {
    if (ending) return;
    ending = true;
    const next = data.items[index + 1];
    endBox.hidden = false;
    (/** @type {HTMLElement} */ (endBox.querySelector("[data-end-next]"))).hidden = !next;
    (/** @type {HTMLElement} */ (endBox.querySelector("[data-end-last]"))).hidden = !!next;
    if (!next) return;
    $("next").textContent = `${next.n}. ${subjects[index + 1] || ""}`;
    let left = NEXT_AFTER;
    const say = () => { $("go").textContent = fill(gettext("Odtwórz za {n} s ›"), { n: left }); };
    say();
    stopCountdown();
    countdown = Number(setInterval(() => {
      left -= 1;
      say();
      if (left <= 0) openItem(index + 1, { play: true });
    }, 1000));
  };
  video.addEventListener("ended", showEnd);
  video.addEventListener("seeking", () => { if (ending && video.currentTime < item.to - item.from - 2) { ending = false; hideEnd(); } });

  // ---- following the recording ----
  const nowButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="now"]'));
  const followButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="follow"]'));
  const setFollow = (/** @type {boolean} */ on) => {
    follow = on;
    followButton.setAttribute("aria-pressed", String(on));
    nowButton.hidden = on || !current;
  };
  /** @param {HTMLElement} box @param {HTMLElement} target @param {number} [gap] */
  const scrollTo = (box, target, gap = 12) => {
    const top = target.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - gap;
    box.scrollTo({ top, behavior: "smooth" });
  };
  const keepInView = () => {
    if (!current?.el) return;
    scrollTo(journal, current.el);
    if (current.row && axisBox.clientHeight) scrollTo(axisBox, current.row, axisBox.clientHeight / 3);
  };
  // the reader scrolling the text stops the following; "Wróć do bieżącej" starts it again
  for (const type of ["wheel", "touchmove"]) journal.addEventListener(type, () => follow && setFollow(false), { passive: true });
  journal.addEventListener("keydown", (ev) => { if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(ev.key)) setFollow(false); });
  followButton.onclick = () => { setFollow(!follow); if (follow) keepInView(); };
  nowButton.onclick = () => { setFollow(true); keepInView(); };

  const tick = () => {
    const t = video.currentTime || 0;
    const now = item.from + t;
    let e = entries[0] || null;
    for (const x of entries) if (x.st[START] <= now + 0.5) e = x;
    if (e !== current) {
      if (current) {
        current.el?.classList.remove("now");
        current.row?.classList.remove("now");
        current.el?.querySelector(".spx-prog")?.setAttribute("hidden", "");
        current.el?.querySelector(".spx-approx")?.setAttribute("hidden", "");
        fill_(current, false);
      }
      current = e;
      if (e) {
        e.el?.classList.add("now");
        e.row?.classList.add("now");
        e.el?.querySelector(".spx-prog")?.removeAttribute("hidden");
        e.el?.querySelector(".spx-approx")?.removeAttribute("hidden");
        fill_(e, true);
        speaker(e);
        caption(e);
        if (follow) keepInView();
      }
      nowButton.hidden = follow || !current;
    }
    if (e) {
      const done = Math.min(Math.max(now - e.st[START], 0), e.len);
      const part = `${(done / e.len * 100).toFixed(1)}%`;
      const prog = /** @type {HTMLElement | null} */ (e.el?.querySelector(".spx-prog"));
      if (prog) prog.style.height = part;
      const approx = e.el?.querySelector(".spx-approx");
      if (approx) approx.textContent = fill(gettext("mniej więcej {a} z {b}"), { a: clock(done), b: clock(e.len) });
      if (timeBar) timeBar.style.width = part;
      if (timeText) timeText.textContent = fill(gettext("mówi {a} z {b}"), { a: clock(done), b: clock(e.len) });
    }
    playhead.style.left = `${(t / (item.to - item.from) * 100).toFixed(2)}%`;
    showTime();
    // the archive's stream may run on a little past the item's span: its end is the item's end
    if (!video.paused && t >= item.to - item.from - 0.5) { video.pause(); showEnd(); }
  };
  video.addEventListener("timeupdate", tick);
  video.addEventListener("seeked", tick);

  // ---- the search ----
  const input = /** @type {HTMLInputElement} */ ($("q"));
  const hitsBox = $("hits");
  /** @type {[Entry, number][]} */
  let hits = [];
  let hitAt = -1;
  const search = () => {
    query = fold(input.value.trim());
    hits = [];
    for (const e of entries) {
      e.hits = [];
      if (query.length >= 2) {
        const f = fold(e.st[TEXT].replace(/\s*\n+\s*/g, " "));
        for (let i = f.indexOf(query); i >= 0; i = f.indexOf(query, i + query.length)) e.hits.push(i);
        for (const i of e.hits) hits.push([e, i]);
      }
      fill_(e, e === current);
    }
    if (query.length < 2) query = "";
    hitAt = -1;
    hitsBox.hidden = !query;
    $("hitn").textContent = query ? (hits.length ? count(hits.length, [gettext("{n} trafienie"), gettext("{n} trafienia"), gettext("{n} trafień")]) : gettext("brak trafień")) : "";
  };
  input.addEventListener("input", search);
  /** @param {number} step */
  const jump = (step) => {
    if (!hits.length) return;
    hitAt = (hitAt + step + hits.length) % hits.length;
    const [e, i] = hits[hitAt];
    $("hitn").textContent = fill(gettext("{i} z {n}"), { i: hitAt + 1, n: hits.length });
    setFollow(false);
    // the moment as the captions place it: the hit's share of the statement's text, of its time
    seek(e.at + e.len * i / Math.max(e.st[TEXT].length, 1) - 2);
    requestAnimationFrame(() => {
      if (!e.full) fill_(e, true);
      const marks = e.el?.querySelectorAll("mark");
      const before = hits.slice(0, hitAt).filter(([x]) => x === e).length;
      const mark = /** @type {HTMLElement | undefined} */ (marks?.[before]);
      if (mark) scrollTo(journal, mark, journal.clientHeight / 3);
    });
  };
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); jump(ev.shiftKey ? -1 : 1); } });

  // ---- text size ----
  const SIZES = [0.9, 1, 1.1, 1.22, 1.36];
  let size = 1;
  try { size = Math.min(Math.max(Number(localStorage.getItem("sejmomat-sejmplayer-pismo") ?? 1), 0), SIZES.length - 1); } catch { /* none kept */ }
  const setSize = (/** @type {number} */ s) => {
    size = Math.min(Math.max(s, 0), SIZES.length - 1);
    journal.style.setProperty("--spx-fs", String(SIZES[size]));
    try { localStorage.setItem("sejmomat-sejmplayer-pismo", String(size)); } catch { /* private mode */ }
  };
  journal.style.setProperty("--spx-fs", String(SIZES[size]));

  // ---- quoting a passage with a link to its moment ----
  const quoteButton = /** @type {HTMLButtonElement} */ (document.querySelector('[data-act="quote"]'));
  const textPane = /** @type {HTMLElement} */ (document.getElementById("spx-text"));
  const selected = () => {
    const sel = window.getSelection();
    const text = sel?.toString().trim().replace(/\s+/g, " ") || "";
    const node = sel?.anchorNode;
    const art = node ? (node instanceof Element ? node : node.parentElement)?.closest(".spx-e") : null;
    const e = art ? entries.find((x) => x.el === art) : null;
    return text && e && journal.contains(art || null) ? { text, e, sel } : null;
  };
  document.addEventListener("selectionchange", () => {
    const s = selected();
    if (!s || !s.sel) { quoteButton.hidden = true; return; }
    const r = s.sel.getRangeAt(0).getBoundingClientRect(), box = textPane.getBoundingClientRect();
    quoteButton.style.top = `${Math.max(r.top - box.top - 40, 48)}px`;
    quoteButton.style.left = `${Math.min(Math.max(r.left - box.left, 8), box.width - 150)}px`;
    quoteButton.hidden = false;
  });
  quoteButton.onmousedown = (ev) => ev.preventDefault();   // keeps the selection
  quoteButton.onclick = () => {
    const s = selected();
    if (!s) return;
    const at = fold(s.e.st[TEXT].replace(/\s*\n+\s*/g, " ")).indexOf(fold(s.text.slice(0, 40)));
    const t = s.e.at + (at > 0 ? s.e.len * at / s.e.st[TEXT].length : 0);
    copy(`„${s.text}” (${s.e.st[NAME]}, ${gettext("Sejm")}, ${D.dateText}) ${momentLink(t)}`, gettext("Skopiowano cytat z linkiem do tej chwili nagrania."));
    quoteButton.hidden = true;
  };

  // ---- the small boxes of the transcript's head: the text size, where the text comes from ----
  const POPS = { aa: "aabox", note: "notebox" };
  const showPop = (/** @type {string} */ open) => {
    for (const [act, box] of Object.entries(POPS)) {
      const on = act === open;
      $(box).hidden = !on;
      document.querySelector(`[data-act="${act}"]`)?.setAttribute("aria-expanded", String(on));
    }
  };
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    showPop("");
    if (textBox.classList.contains("listing")) { showList(false); listButton.focus(); }
  });

  // ---- the buttons, the tabs (a phone) ----
  document.addEventListener("click", (ev) => {
    if (!(/** @type {Element} */ (ev.target)).closest('[data-act="aa"], [data-act="note"], .spx-pop')) showPop("");
    const b = /** @type {HTMLElement | null} */ ((/** @type {Element} */ (ev.target)).closest("[data-act], [data-tab-to], [data-i], [data-speed], [data-show-pane]"));
    if (!b) return;
    const act = b.dataset.act;
    if (act === "points") showPoints(pointsList.hidden);
    else if (b.dataset.i !== undefined && b.closest('[data-f="points"]')) { showPoints(false); openItem(Number(b.dataset.i), { play: started }); }
    else if (act === "sp-prev" || act === "sp-next") toSpeaker(act === "sp-next" ? 1 : -1);
    else if (act === "back" || act === "forward") skip(act === "back" ? -15 : 15);
    else if (act === "toggle") toggle();
    else if (act === "mute") video.muted = !video.muted;
    else if (act === "cc") setCaptions(!captions);
    else if (act === "full") toggleFull();
    else if (act === "list") showList(!textBox.classList.contains("listing"));
    else if (act === "liked") { likedButton.setAttribute("aria-pressed", String(likedButton.getAttribute("aria-pressed") !== "true")); drawLiked(); }
    else if (act === "aa" || act === "note") showPop($(POPS[act]).hidden ? act : "");
    else if (b.dataset.speed) setSpeed(Number(b.dataset.speed));
    else if (b.dataset.showPane) showPane(b.dataset.showPane);
    else if (act === "go-next") openItem(index + 1, { play: true });
    else if (act === "stay") hideEnd();
    else if (act === "share") copy(momentLink(video.currentTime || 0), fill(gettext("Skopiowano link do chwili {t}."), { t: clock(video.currentTime || 0) }));
    else if (act === "next") jump(1);
    else if (act === "prev") jump(-1);
    else if (act === "smaller") setSize(size - 1);
    else if (act === "larger") setSize(size + 1);
    else if (b.dataset.tabTo) {
      document.body.dataset.tab = b.dataset.tabTo;
      for (const t of document.querySelectorAll("[data-tab-to]")) t.setAttribute("aria-selected", String(t === b));
      showList(false);
      if ((b.dataset.tabTo === "text" && follow) || b.dataset.tabTo === "axis") keepInView();
    }
  });

  // ---- an item: its frame, video, statements and where to begin ----
  const rows = SM_CAPTIONS.day(D.captions || "", data.key);
  /** @param {number} i the item's place in the day @param {{ n?: number | null, t?: number | null, play?: boolean }} [at] */
  const openItem = async (i, at = {}) => {
    if (i < 0 || i >= data.items.length) return;
    const moved = item !== data.items[i];
    index = i;
    item = data.items[i];
    hideEnd();
    ending = false;
    if (current) { current.el?.classList.remove("now"); current = null; }
    frame();
    if (moved) history.replaceState(null, "", `?${SM_LINKS.player.query({ p: item.n, n: null, t: null })}`);
    await loadVideo();
    let all;
    try {
      all = await rows;
    } catch {
      journal.replaceChildren(el("p", { className: "muted", textContent: gettext("Nie udało się wczytać tekstu wystąpień.") }));
      return;
    }
    const inside = /** @type {[string, Statement][]} */ (Object.entries(all))
      .filter(([, st]) => st[END] > item.from && st[START] < item.to).sort((a, b) => a[1][START] - b[1][START]);
    draw(inside);
    if (input.value.trim()) search();
    SM_CAPTIONS.attach(video, SM_CAPTIONS.cues(inside.map(([, st]) => st), item.from), gettext("Napisy ze stenogramu"), "pl");
    setCaptions(captions);
    // where to begin: a moment, else a statement's start
    const first = entries.find((e) => e.num === at.n);
    const t = at.t ?? null;
    const start = t !== null ? t : first ? first.at + 0.2 : 0;
    const go = () => {
      if (start > 0) video.currentTime = start;
      if (at.play) video.play().catch(() => offerStart(first, t));
    };
    if (video.readyState >= 1) go();
    else video.addEventListener("loadedmetadata", go, { once: true });
    offerStart(first, t);
    journal.scrollTop = 0;
    axisBox.scrollTop = 0;
    tick();
    if (start > 0) requestAnimationFrame(() => { current = null; tick(); });
  };
  openItem(index, { n: pick.n, t: pick.t });
  document.body.dataset.tab = "text";
})();
