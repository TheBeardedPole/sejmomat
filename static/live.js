// The Sejm's plenary sitting as it happens, or its last day again (templates/_cards.html, live_box; series
// sejmomat-na-zywo-ux): the picture and the hall side by side, under them a strip of the day's votes with a slider
// over them, the chosen vote's result, and what can be done with it.
//
// Live (on the sitting's days): the browser asks the Sejm's API for today's streams (videos/today); the plenary
// stream plays (HLS through hls.js, lowest quality first, never above the player's size), muted unless asked for
// with a click. Sejmomat's own coverage on YouTube, when it is on, takes the stream's place (static/yt.js). With
// data-on-request (the home page) nothing plays by itself: the box stays shut until the reader asks for the stream
// ("sejmomat:watch", sent by the broadcast line's "Oglądaj transmisję", static/home.js).
// Replay (data-replay-day, between sittings): the latest sitting's last day, its recording played on a click; a vote
// picked on the strip takes the recording to it.
//
// The votes come from the API about a minute after they are taken; the picture runs LAG seconds behind the hall. The
// reader picks whether results wait for the picture or show at once (localStorage "sejmomat-live-delay"). The hall
// shows the chosen vote: each MP's figure in the club's colour (static/hall.js), MPs who voted otherwise than their
// club ringed and named, the reader's pinned MPs (localStorage "sejmomat-moi-poslowie") named and listed with their
// vote. The API gives no item "under discussion": the page names only what the votes say.
(() => {
  const box = document.querySelector(".live-box");
  if (!box) return;
  const L = JSON.parse(box.dataset.labels);
  // the API's times are Warsaw time without a zone; compare them as text
  const warsaw = () => new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).format(new Date()).replace(" ", "T");
  const sittingDay = (box.dataset.dates || "").split(",").includes(warsaw().slice(0, 10));
  const replayDay = box.dataset.replayDay || "";
  if (!sittingDay && !replayDay && !(box.dataset.yt && window.SejmomatYT)) return;

  const el = SM.el;   // static/sm.js
  const onRequest = box.dataset.onRequest === "1";
  let asked = !onRequest;   // has the reader asked for the stream (always, without data-on-request)
  let start = null;         // what starts the player once asked
  let ready = false;        // the box has something to show
  const reveal = () => {
    if (!ready || !asked) return;
    box.hidden = false;
    const go = start;
    start = null;
    go?.();
  };
  document.addEventListener("sejmomat:watch", () => {
    asked = true;
    reveal();
  });
  let playing = false;
  let ours = null;     // the YouTube video on show, when it is ours
  let hlsNow = null;   // the Sejm's stream's player, stopped when ours takes over
  const LAG = 100;
  let synced = null;   // {video, start (ms)}: the votes follow the video's clock
  const ROOT = box.dataset.root || "";
  const SITE = box.dataset.siteRoot || ROOT;

  // ---- whether results wait for the picture: "obraz" (with the picture) or "teraz" (at once)
  const DELAY_KEY = "sejmomat-live-delay";
  let delay = (() => {
    try { return localStorage.getItem(DELAY_KEY) === "teraz" ? "teraz" : "obraz"; } catch { return "obraz"; }
  })();

  // the player; asked for with a click, it may start with sound
  const loadHls = () => (window.Hls ? Promise.resolve() : new Promise((resolve, reject) => {
    document.head.append(el("script", { src: box.dataset.hls, onload: resolve, onerror: reject }));
  }));
  const player = async (stream, { live = true, muted = !onRequest, startMs = null } = {}) => {
    playing = true;
    const video = el("video", { controls: true, playsInline: true, muted, autoplay: true, className: "live-video" });
    synced = { video, start: startMs ?? (Number(new URL(stream).searchParams.get("start")) || null) };
    video.addEventListener("timeupdate", () => votes && follow());
    // hls.js wherever it can run (it starts LAG seconds behind live and keeps the quality down);
    // the browser's own HLS where it cannot (iPhone)
    if (!window.MediaSource && video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = stream;
      return video;
    }
    try {
      await loadHls();
      const hls = hlsNow = new window.Hls(live
        ? { liveSyncDuration: LAG, liveMaxLatencyDuration: LAG + 90, startLevel: 0, capLevelToPlayerSize: true }
        : { startLevel: 0, capLevelToPlayerSize: true });
      hls.on(window.Hls.Events.ERROR, (_, d) => {
        if (d.fatal) {
          video.dispatchEvent(new Event("error"));
          synced = null;
          video.replaceWith(el("p", { className: "muted live-failed", textContent: L.failed }));
        }
      });
      hls.loadSource(stream);
      hls.attachMedia(video);
    } catch {
      window.smTrack?.("media_error", { media_type: live ? "live" : "recording", provider: "sejm", stage: "startup", error_type: "player" });
      synced = null;
      return el("p", { className: "muted live-failed", textContent: L.failed });
    }
    return video;
  };

  // ---- the votes: the sitting's list read once, then only the next vote's number asked for (a short 404 until it
  // exists); each vote's title names its agenda item ("Pkt. 17 ...")
  const agenda = JSON.parse(box.dataset.agenda || "{}");
  const VOTES = replayDay && !sittingDay ? box.dataset.replayVotes : box.dataset.votes;
  const TERM = (VOTES || "").match(/term(\d+)/)?.[1] || "10";
  const PRINT = (n) => `https://www.sejm.gov.pl/Sejm${TERM}.nsf/druk.xsp?nr=${n}`;
  let votes = null;
  const passed = SM_VOTES.passed;   // the vote rule (static/votes.js, from sejmomat/votes.py)
  const pointOf = (v) => (v.title || "").match(/^\s*Pkt\.?\s*(\d+)/)?.[1];
  const hhmm = (iso) => iso.slice(11, 16);
  // a vote's page here (glosowanie-na-zywo.html goes on to the regular page once the site has it)
  const votePage = (v) => `${ROOT}glosowanie-na-zywo.html?posiedzenie=${v.sitting}&nr=${v.votingNumber}`;
  const badge = (v) => el("span", { className: `badge ${passed(v) ? "adopted" : "rejected"}`, textContent: passed(v) ? L.passed : L.rejected });
  // a time from the API (Warsaw time, no zone) as a moment
  const warsawMs = (iso) => {
    const guess = Date.parse(`${iso}Z`);
    const there = Date.parse(`${new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(guess)).replace(" ", "T")}Z`);
    return guess - (there - guess);
  };
  // the moment the video shows (its start plus the position), or now without one or when results come at once
  const clock = () => (delay === "obraz" && synced?.start && synced.video.readyState > 0 ? synced.start + synced.video.currentTime * 1000 : Date.now());
  // "wniosek mniejszości 5" and "poprawka 3" linked to their text, when the report has a page here
  const topicNode = (v, item) => {
    const t = v.topic || v.title || "";
    const minority = t.match(/wniosek mniejszości (?:nr )?(\d+)/i), amendment = t.match(/^poprawka (?:nr )?(\d+)/i);
    if (minority && item?.[3]) return el("a", { href: `${ROOT}druk/${item[3]}.html#wniosek-${minority[1]}`, textContent: t });
    if (amendment && item?.[4]) return el("a", { href: `${ROOT}druk/${item[4]}.html#poprawka-${amendment[1]}`, textContent: t });
    return t;
  };

  // ---- the parts of the box, made once
  const main = el("div", { className: "live-main" });
  const hallBox = el("div", { className: "live-hall" });
  const strip = el("div", { className: "live-strip", role: "listbox", ariaLabel: L.strip });
  const slider = el("input", { type: "range", min: "0", max: "0", step: "1", value: "0", className: "live-slider", ariaLabel: L.slider });
  const followBtn = el("button", { type: "button", className: "btn2 live-follow", hidden: true, textContent: L.follow });
  const now = el("div", { className: "live-now", ariaLive: "polite" });
  const note = el("p", { className: "live-note muted small" });
  const delayBox = el("fieldset", { className: "live-delay" }, el("legend", { className: "visually-hidden", textContent: L.delayLegend }),
    el("span", { className: "muted small", ariaHidden: "true", textContent: `${L.delayLegend}:` }),
    ["obraz", "teraz"].map((k) => {
      const input = el("input", { type: "radio", name: "live-delay", value: k, checked: delay === k });
      input.addEventListener("change", () => {
        delay = k;
        try { localStorage.setItem(DELAY_KEY, k); } catch { /* not remembered */ }
        shownCount = -1;
        follow();
      });
      return el("label", { className: "toggle-chip" }, input, k === "obraz" ? L.delayPicture : L.delayNow);
    }));
  // what can be done: the Sejm's own player, notifications (a place only: nothing behind it yet), the sittings'
  // calendar, the share window (static/share.js, opened by static/header.js)
  const notify = el("button", { type: "button", className: "btn2 live-notify", disabled: true, title: L.notifySoon }, L.notify);
  const share = el("button", { type: "button", className: "btn2", textContent: L.share });
  share.setAttribute("data-share-open", "");
  share.setAttribute("aria-haspopup", "dialog");
  const sejmLink = el("a", { className: "btn2", target: "_blank", rel: "noopener", hidden: true, textContent: `${L.sejm} ↗` });
  const setSejm = (href) => {
    sejmLink.hidden = !href;
    if (href) sejmLink.href = href;
  };
  const actions = el("div", { className: "live-actions" },
    sejmLink, notify,
    el("a", { className: "btn2", href: `${SITE}kalendarz/posiedzenia.ics`, download: "posiedzenia-sejmu.ics", textContent: L.ics }),
    share, el("span", { className: "muted small live-notify-note", textContent: L.notifySoon }));

  let chosen = null;      // the vote picked by the reader (index into the day's), or null: the latest shown
  let shownCount = -1;
  const dayOf = () => (replayDay && !sittingDay ? replayDay : warsaw().slice(0, 10));
  const dayVotes = () => (votes || []).filter((v) => v.date.startsWith(dayOf()));
  const shownVotes = () => {
    const all = dayVotes();
    if (replayDay && !sittingDay && !(delay === "obraz" && synced?.start)) return all;   // a recording not playing: all of it
    const t = clock();
    return all.filter((v) => warsawMs(v.date) <= t);
  };

  // ---- the hall: drawn once, its figures changed with each vote
  let hall = null;        // { svg, rects, G, byMp: Map }
  let hallPlan = null;
  const ballots = new Map();   // vote number -> promise of the API's ballots
  // the reader's MPs (pinned in the header, or a whole constituency's from static/district.js), as many as are kept
  const readPins = () => {
    try {
      const list = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]");
      return Array.isArray(list) ? list.filter((m) => m && Number.isInteger(m.id) && typeof m.name === "string") : [];
    } catch { return []; }
  };
  let pins = readPins();
  const PIN_LABELS = 6;   // more than this: rings without surnames (all of them named in the row under the plan)
  const loadHall = () => {
    if (hallPlan) return hallPlan;
    const need = window.SejmHall ? Promise.resolve() : new Promise((resolve, reject) => {
      const s = el("script", { src: box.dataset.hall, onload: resolve, onerror: reject });
      s.dataset.term = TERM;
      document.head.append(s);
    });
    hallPlan = need.then(() => fetch(box.dataset.sala)).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    return hallPlan;
  };
  const getBallots = (v) => {
    if (!ballots.has(v.votingNumber)) {
      ballots.set(v.votingNumber, fetch(`${VOTES}/${v.votingNumber}`).then((r) => (r.ok ? r.json() : null)).then((x) => x?.votes || null).catch(() => null));
    }
    return ballots.get(v.votingNumber);
  };
  const NS = "http://www.w3.org/2000/svg";
  const svgNode = (tag, attrs) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, val] of Object.entries(attrs)) n.setAttribute(k, String(val));
    return n;
  };
  const MIN_CLUB_VOTERS = 3, NO_CLUB = new Set(SM_CLUBS.NO_CLUB);
  // who voted otherwise than their club: the line is the club's most common choice among its members who voted, if
  // more than half of them and at least three voted (sejmomat/analysis.py); independents have none
  const rebelsOf = (list) => {
    const clubs = new Map();
    for (const b of list) {
      const code = SM_VOTES.API_CODE[b.vote];
      if (!code || code === "X" || NO_CLUB.has(b.club)) continue;
      const c = clubs.get(b.club) || { Y: 0, N: 0, A: 0 };
      c[code] += 1;
      clubs.set(b.club, c);
    }
    const line = new Map();
    for (const [club, c] of clubs) {
      const cast = c.Y + c.N + c.A;
      const top = ["Y", "N", "A"].sort((a, b) => c[b] - c[a])[0];
      if (cast >= MIN_CLUB_VOTERS && c[top] * 2 > cast) line.set(club, top);
    }
    return list.filter((b) => {
      const code = SM_VOTES.API_CODE[b.vote];
      return line.has(b.club) && code && code !== "X" && code !== line.get(b.club);
    });
  };
  const LABELS_MAX = 12;   // rebels named on the drawing; all of them in the line under it
  let hallFor = null;
  const drawHall = async (v) => {
    if (hallFor === v.votingNumber) return;
    hallFor = v.votingNumber;
    const [plan, list] = await Promise.all([loadHall(), getBallots(v)]);
    if (hallFor !== v.votingNumber) return;   // another vote was picked meanwhile
    if (!plan || !window.SejmHall) {
      hallBox.hidden = true;
      return;
    }
    if (!hall) {
      const d = window.SejmHall.draw(plan, { label: L.hall, size: 16, figures: { vote: () => "X", colour: () => "var(--muted)" } });
      hall = { ...d, byMp: new Map(d.rects.filter((r) => r.dataset.mp).map((r) => [Number(r.dataset.mp), r])), marks: null };
      hall.svg.classList.add("live-hall-plan");
    }
    const byMp = new Map((list || []).map((b) => [b.MP, b]));
    for (const [mp, r] of hall.byMp) {
      const b = byMp.get(mp);
      r.setAttribute("class", `v-${b ? SM_VOTES.API_CODE[b.vote] || "X" : "X"}`);
      r.style.setProperty("--kc", b ? SM_CLUBS.colourVar(b.club) : "var(--line)");
    }
    // the marks: rebels ringed (dashed) and named, the reader's MPs ringed and named
    hall.marks?.remove();
    const marks = hall.marks = svgNode("g", { class: "live-marks" });
    const rebels = list ? rebelsOf(list) : [];
    const mark = (mp, name, cls, labelled) => {
      const r = hall.byMp.get(mp);
      if (!r) return;
      const cx = Number(r.getAttribute("x")) + Number(r.getAttribute("width")) / 2, cy = Number(r.getAttribute("y")) + Number(r.getAttribute("height")) / 2;
      marks.append(svgNode("circle", { cx, cy, r: 10.5, class: cls }));
      if (!labelled) return;
      const t = svgNode("text", { x: cx, y: cy - 14, class: "sala-mine-label" });
      t.textContent = name;
      marks.append(t);
    };
    rebels.forEach((b, i) => mark(b.MP, b.lastName, "live-rebel-ring", i < LABELS_MAX));
    for (const m of pins) mark(m.id, m.name.split(/\s+/).pop() || m.name, "sala-mine-ring", pins.length <= PIN_LABELS);
    hall.svg.append(marks);
    // under the drawing: the vote it shows, the legend, the reader's MPs with their figure, the rebels by name
    const pinRow = pins.length ? el("p", { className: "live-pins" }, el("span", { className: "muted small", textContent: `${L.mine}:` }),
      pins.map((m) => {
        const b = byMp.get(m.id);
        const code = b ? SM_VOTES.API_CODE[b.vote] || "X" : null;
        const fig = code ? el("i", { className: `vfig ${code}`, role: "img", ariaLabel: L.codes[code] }) : el("span", { className: "muted", textContent: "·" });
        if (code) fig.style.setProperty("--kc", SM_CLUBS.colourVar(b.club));
        return el("span", { className: "live-pin" }, fig, el("a", { href: `${ROOT}posel/${m.id}.html`, textContent: m.name }));
      })) : null;
    const rebelRow = list ? el("p", { className: "live-rebels small" },
      el("span", { className: "live-rebels-key", ariaHidden: "true" }), `${L.rebels}: `,
      rebels.length ? rebels.map((b, i) => [i ? ", " : "", el("a", { href: `${ROOT}posel/${b.MP}.html`, textContent: `${b.firstName} ${b.lastName}` }),
        ` (${SM_CLUBS.label(b.club)}, ${L.codes[SM_VOTES.API_CODE[b.vote]]})`]) : L.noRebels) : el("p", { className: "muted small", textContent: L.noBallots });
    hallBox.hidden = false;
    hallBox.replaceChildren(...[
      el("p", { className: "live-hall-head" }, el("b", {}, `${L.vote} ${v.votingNumber}`), ` · ${hhmm(v.date)} · `, badge(v)),
      hall.svg,
      el("p", { className: "live-legend small" },
        ["Y", "N", "A", "X"].map((c) => el("span", {}, el("i", { className: `vfig ${c}`, ariaHidden: "true" }), L.codes[c])),
        el("span", {}, el("span", { className: "live-rebels-key", ariaHidden: "true" }), L.rebelsKey),
        pins.length ? el("span", {}, el("span", { className: "sala-sw sala-sw-mine", ariaHidden: "true" }), L.mineKey) : null),
      pinRow, rebelRow].filter(Boolean));
  };

  // ---- the strip, the slider, the chosen vote
  const pick = (i) => {
    const day = shownVotes();
    chosen = i === null || i >= day.length - 1 ? null : Math.max(0, i);
    // a recording playing goes to the vote (45 s before its result, when it is being called)
    const v = day[chosen ?? day.length - 1];
    if (v && replayDay && !sittingDay && synced?.start && synced.video.readyState > 0 && i !== null) {
      synced.video.currentTime = Math.max(0, (warsawMs(v.date) - synced.start) / 1000 - 45);
      chosen = null;
    }
    shownCount = -1;
    render();
  };
  addEventListener("sejmomat-my-mps", () => { pins = readPins(); hallFor = null; render(); });
  slider.addEventListener("input", () => pick(Number(slider.value)));
  followBtn.addEventListener("click", () => pick(null));

  const render = () => {
    const day = shownVotes();
    const idx = chosen ?? day.length - 1;
    strip.replaceChildren(...day.map((v, i) => {
      const cell = el("button", { type: "button", role: "option", className: `live-cell ${passed(v) ? "adopted" : "rejected"}`,
        ariaSelected: String(i === idx), title: `${L.no_} ${v.votingNumber} · ${hhmm(v.date)} · ${v.topic || v.title || ""}`, textContent: String(v.votingNumber) });
      cell.addEventListener("click", () => pick(i));
      return cell;
    }));
    strip.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    slider.max = String(Math.max(day.length - 1, 0));
    slider.value = String(Math.max(idx, 0));
    slider.disabled = day.length < 2;
    followBtn.hidden = chosen === null;
    note.textContent = replayDay && !sittingDay ? L.replayNote : delay === "obraz" && synced ? L.synced : L.delay;
    if (!day.length) {
      now.replaceChildren(el("p", { className: "muted" }, L.none));
      hallBox.hidden = true;
      return;
    }
    const v = day[idx], n = pointOf(v), item = n && agenda[n];
    // the item from the agenda (with its links), else the vote's own title
    const title = item
      ? el("a", { href: `${ROOT}nadchodzace-posiedzenie.html#punkt-${n}`, textContent: `${L.item} ${n}. ${item[0]}` })
      : (v.title || "").replace(/^\s*Pkt\.?\s*\d+\.?\s*/, n ? `${L.item} ${n}. ` : "");
    const links = el("p", { className: "live-links" });
    if (item?.[1]) links.append(el("a", { href: `${ROOT}ustawa/${item[1]}.html`, textContent: `${L.bill} →` }), " ");
    if (item?.[2]?.length) {
      links.append(`${L.prints}: `);
      item[2].forEach((p, i) => links.append(i ? ", " : "", el("a", { href: PRINT(p), textContent: p })));
    }
    now.replaceChildren(
      el("div", { className: "muted small" }, el("a", { href: votePage(v), textContent: `${L.vote} ${v.votingNumber}` }), ` · ${hhmm(v.date)}`),
      el("div", { className: "item", lang: "pl" }, title),
      el("div", { className: "topic", lang: "pl" }, topicNode(v, item)),
      el("p", { className: "counts" }, badge(v), ` ${v.yes} ${L.yes} · ${v.no} ${L.no} · ${v.abstain} ${L.abstain}`),
      ...(links.childNodes.length ? [links] : []));
    drawHall(v);
  };
  // called on every tick of the video and with each new vote: redrawn only when what is shown changes
  const follow = () => {
    const n = shownVotes().length;
    if (n === shownCount) return;
    shownCount = n;
    render();
  };

  const nextVotes = async () => {
    // after one vote comes another, often within seconds: keep asking until a 404
    for (;;) {
      const r = await fetch(`${VOTES}/${(votes.at(-1)?.votingNumber || 0) + 1}`).catch(() => null);
      if (!r?.ok) return;
      const v = await r.json();
      ballots.set(v.votingNumber, Promise.resolve(v.votes || null));
      votes.push(v);
      follow();
    }
  };
  const startVotes = async () => {
    if (votes) return;
    try {
      votes = (await (await fetch(VOTES)).json()).sort((a, b) => a.votingNumber - b.votingNumber);
    } catch {
      votes = [];
    }
    shownCount = -1;
    follow();
    if (sittingDay) setInterval(nextVotes, 20 * 1000);
  };

  // the box's layout: the heading, picture and hall, the strip with its slider and the delay switch, the vote
  const layout = (heading, sub, withVotes) => {
    box.replaceChildren(...[heading, sub,
      el("div", { className: `live-grid${withVotes ? " with-hall" : ""}` }, main, withVotes ? hallBox : null),
      withVotes ? el("div", { className: "live-day" },
        el("div", { className: "live-day-head" }, el("h3", { textContent: replayDay && !sittingDay ? L.stripReplay : L.strip }), delayBox),
        strip, el("div", { className: "live-slide" }, slider, followBtn), now, note) : null,
      actions].filter(Boolean));
  };

  const show = async (v, nowIso) => {
    const live = v.startDateTime <= nowIso && (!v.endDateTime || nowIso < v.endDateTime);
    main.replaceChildren();
    layout(el("h2", {}, live ? el("span", { className: "live-dot", ariaHidden: "true" }) : null, live ? L.live : `${L.today} ${hhmm(v.startDateTime)}`),
      el("p", { className: "muted" }, `${v.title}${v.room ? ` · ${v.room}` : ""}`), true);
    setSejm(v.playerLink);
    start = () => {
      startVotes();
      if (live && v.videoLink) {
        player(v.videoLink).then((video) => {
          video.dataset.live = "yes";
          main.prepend(video);
          video.play?.().catch(() => {});
        });
      }
    };
    ready = true;
    if (asked) reveal();
  };

  // Sejmomat on YouTube: its player in the stream's place
  const showOurs = (yt) => {
    hlsNow?.destroy();
    hlsNow = null;
    playing = false;
    synced = null;
    setSejm(null);
    ours = window.SejmomatYT.key(yt);
    // asked for with a click: YouTube's player made only then (loading it reaches Google), with sound
    main.replaceChildren(onRequest ? "" : window.SejmomatYT.player(yt),
      el("p", { className: "live-links" },
        el("a", { href: window.SejmomatYT.watchUrl(yt), target: "_blank", rel: "noopener", textContent: `${window.SejmomatYT.T.open} ↗` })));
    layout(el("h2", {}, el("span", { className: "live-dot", ariaHidden: "true" }), L.ours),
      el("p", { className: "muted", lang: "pl", textContent: yt.title || "" }), sittingDay);
    start = () => {
      if (onRequest) main.prepend(window.SejmomatYT.player(yt, { start: true }));
      if (sittingDay) startVotes();
    };
    ready = true;
    if (asked) reveal();
  };

  // between sittings: the latest sitting's last day, its recording on a click, its votes on the strip
  const showReplay = async () => {
    let video = null;
    try {
      // "till" is the day after (the API leaves it out)
      const after = new Date(Date.parse(`${replayDay}T12:00:00Z`) + 86400000).toISOString().slice(0, 10);
      const list = await (await fetch(`${box.dataset.videos}?since=${replayDay}&till=${after}&type=posiedzenie`)).json();
      video = list.filter((x) => x.type === "posiedzenie" && x.startDateTime?.startsWith(replayDay) && x.videoLink)
        .sort((a, b) => a.startDateTime.localeCompare(b.startDateTime))[0] || null;
    } catch {
      video = null;
    }
    const play = el("button", { type: "button", className: "btn live-replay-play" }, L.replayPlay);
    main.replaceChildren(el("div", { className: "live-replay-poster" }, video ? play : el("p", { className: "muted", textContent: L.replayNone })));
    play.addEventListener("click", async () => {
      const startMs = video.videoLink.match(/[?&]start=(\d+)/) ? null : warsawMs(video.startDateTime);
      const node = await player(video.videoLink, { live: false, muted: false, startMs });
      main.replaceChildren(node);
      node.play?.().catch(() => {});
    });
    layout(el("h2", {}, SM.fill(L.replay, { day: new Intl.DateTimeFormat(document.documentElement.lang === "en" ? "en-GB" : "pl",
      { weekday: "long", day: "numeric", month: "long" }).format(new Date(`${replayDay}T12:00:00`)) })),
    el("p", { className: "muted" }, L.replaySub), true);
    setSejm(video?.playerLink);
    startVotes();
    ready = true;
    if (asked) reveal();
  };

  let replaying = false;
  const check = async () => {
    const yt = await window.SejmomatYT?.check(box.dataset.yt, ours !== null);
    if (yt) {
      if (window.SejmomatYT.key(yt) !== ours) showOurs(yt);
      return;
    }
    if (ours) {
      // ours has ended: the Sejm's stream again, if there is one
      ours = null;
      ready = false;
      box.hidden = true;
    }
    if (!sittingDay) {
      if (replayDay && !replaying) {
        replaying = true;
        showReplay();
      }
      return;
    }
    if (playing) return;
    let videos;
    try {
      videos = await (await fetch(box.dataset.api)).json();
    } catch {
      return;   // no answer: leave the box hidden
    }
    const nowIso = warsaw();
    const plenary = videos.filter((v) => v.type === "posiedzenie" && v.startDateTime?.slice(0, 10) === nowIso.slice(0, 10))
      .sort((a, b) => a.startDateTime.localeCompare(b.startDateTime));
    // the one under way, else the next today; once the day's last has ended the box goes
    const v = plenary.find((x) => x.startDateTime <= nowIso && (!x.endDateTime || nowIso < x.endDateTime))
      || plenary.find((x) => x.startDateTime > nowIso);
    if (v) show(v, nowIso);
    else {
      ready = false;
      box.hidden = true;
    }
  };
  check();
  // a stream that starts or ends while the page is open
  setInterval(check, 5 * 60 * 1000);
})();
