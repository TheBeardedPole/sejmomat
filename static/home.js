// The home page's own parts (templates/index.html): the broadcast at the top,
// the reader's interests and what happened in them, and MPs whose work is on
// those topics. The rules are plain functions, exported for Node at the end
// (tests/home.test.js); the page code runs only in a browser.
//
// Broadcasts come from the Sejm's API (videos: every broadcast with its
// scheduled times and stream address). A schedule alone never makes a
// broadcast "live": it is live only when its stream has video in it (the
// stream's playlist lists segments; a planned one lists none). The video
// servers answer only Polish addresses, so elsewhere a broadcast stays
// "scheduled" rather than being called live.
//
// Interests stay in this browser (localStorage "sejmomat-interests"), as the
// theme does; nothing about them is sent anywhere. The data they are matched
// against is dane/zainteresowania.json (sejmomat/interests.py), loaded only
// when the reader has picked something.

const INTERESTS_KEY = "sejmomat-interests";
const REMIND_DAYS = 30;

// ---- time: the API's times are Warsaw time without a zone ("2026-11-05T10:00:00")
const warsawNow = (now = new Date()) => new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
}).format(now).replace(" ", "T");

// "5 listopada, 10:00" from a Warsaw time, without the browser's own zone getting in the way
const formatWhen = (iso, lang = "pl", withYear = false) => {
  const [d, t] = iso.split("T");
  const [y, m, day] = d.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, day, 12));
  const opts = { timeZone: "UTC", day: "numeric", month: "long", ...(withYear ? { year: "numeric" } : {}) };
  const text = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "pl-PL", opts).format(date);
  return t ? `${text}, ${t.slice(0, 5)}` : text;
};

const daysBetween = (a, b) => Math.round((Date.parse(`${b}T12:00:00Z`) - Date.parse(`${a}T12:00:00Z`)) / 86400000);

// "czwartek, 5 listopada 2026" / "Thursday 5 November 2026" for a day
const formatDay = (day, lang = "pl", weekday = true) => {
  const [y, m, d] = day.slice(0, 10).split("-").map(Number);
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "pl-PL", {
    timeZone: "UTC", day: "numeric", month: "long", year: "numeric", ...(weekday ? { weekday: "long" } : {}),
  }).format(new Date(Date.UTC(y, m - 1, d, 12)));
};

// "20–22 października 2026", as the build's date_range filter has it
const dateRange = (first, last, lang = "pl") => {
  const one = (x) => formatDay(x, lang, false);
  if (first.slice(0, 10) === last.slice(0, 10)) return one(first);
  if (first.slice(0, 7) !== last.slice(0, 7)) return `${one(first)} – ${one(last)}`;
  return `${Number(first.slice(8, 10))}–${one(last)}`;
};

// the Polish form for n: plural(n, ["temat", "tematy", "tematów"]); English passes [one, other, other]
const plural = (n, [one, few, many]) => {
  if (n === 1) return one;
  return n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? few : many;
};

// ---- broadcasts
const PLENARY = "posiedzenie";

// Of the API's broadcasts: those whose scheduled time has come and not passed
// (candidates for live; plenary first), and the next one to start (with the
// next plenary sitting too, when the next broadcast is something else).
const pickBroadcasts = (videos, now) => {
  const today = now.slice(0, 10);
  const byStart = [...videos].filter((v) => v.startDateTime).sort((a, b) => a.startDateTime.localeCompare(b.startDateTime));
  const current = byStart
    .filter((v) => v.startDateTime <= now && v.startDateTime.slice(0, 10) === today && (!v.endDateTime || now < v.endDateTime))
    .sort((a, b) => (b.type === PLENARY) - (a.type === PLENARY));
  const ahead = byStart.filter((v) => v.startDateTime > now);
  const next = ahead[0] || null;
  const nextPlenary = next && next.type !== PLENARY ? ahead.find((v) => v.type === PLENARY) || null : null;
  return { current, next, nextPlenary };
};

// Is there video in a stream? Its playlist names the variants; a variant's
// playlist lists segments (#EXTINF) once there is something to play.
const hasSegments = (text) => /#EXTINF/.test(text || "");
const firstVariant = (text) => (text || "").split("\n").map((l) => l.trim()).find((l) => l && !l.startsWith("#")) || null;

const streamIsOn = async (url, fetchFn = fetch, timeoutMs = 8000) => {
  const get = async (u) => {
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl && setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const r = await fetchFn(u, { cache: "no-store", signal: ctrl?.signal });
      if (!r.ok) return null;
      return { text: await r.text(), url: r.url || u };
    } finally {
      if (timer) clearTimeout(timer);
    }
  };
  try {
    const master = await get(url);
    if (!master) return false;
    if (hasSegments(master.text)) return true;
    const variant = firstVariant(master.text);
    if (!variant) return false;
    const media = await get(new URL(variant, master.url).href);
    return !!media && hasSegments(media.text);
  } catch {
    return false;
  }
};

// What the box says: "live" (confirmed), "scheduled" (its time has come but no
// video yet, or it cannot be checked from here), "next", "none" or "error".
const broadcastState = (picked, liveIndex) => {
  if (!picked) return { state: "error" };
  const { current, next, nextPlenary } = picked;
  if (liveIndex !== -1 && current[liveIndex]) {
    return { state: "live", video: current[liveIndex], others: current.filter((_, i) => i !== liveIndex) };
  }
  if (current.length) return { state: "scheduled", video: current[0], next, nextPlenary };
  if (next) return { state: "next", video: next, nextPlenary };
  return { state: "none" };
};

// ---- interests
const readInterests = (storage) => {
  try {
    const s = JSON.parse(storage.getItem(INTERESTS_KEY) || "null");
    return s && typeof s === "object" ? s : null;
  } catch {
    return null;
  }
};
const writeInterests = (storage, value) => {
  try {
    storage.setItem(INTERESTS_KEY, JSON.stringify(value));
  } catch {
    // storage unavailable: the choice lasts for this page only
  }
  return value;
};
// saving (or confirming) starts a new 30-day period; skipping keeps nothing but the skip
const saveInterests = (ids, today) => ({ ids: [...new Set(ids)], saved: today, asked: today });
const confirmInterests = (state, today) => ({ ...state, asked: today });
const skipInterests = (today) => ({ ids: [], skipped: today });
const reminderDue = (state, today) =>
  !!(state && state.ids?.length && state.asked && daysBetween(state.asked, today) >= REMIND_DAYS);

// ---- events in the reader's topics
const IMPORTANT_STAGES = new Set(["Uchwalono", "Odrzucono", "Prezydent podpisał ustawę", "Wniosek Prezydenta (weto)",
  "Prezydent skierował ustawę do Trybunału Konstytucyjnego", "nie uchwalona ponownie po wecie Prezydenta"]);

const matchesFor = (event, ids) => Object.fromEntries(Object.entries(event.m || {}).filter(([id]) => ids.includes(id)));

// Events in the chosen topics, newest first.
const eventsFor = (events, ids) => events
  .map((e) => ({ ...e, mine: matchesFor(e, ids) }))
  .filter((e) => Object.keys(e.mine).length)
  .sort((a, b) => b.d.localeCompare(a.d));

// A few to start with: one per bill, the weightier kinds first (a decision
// over a step on the way, a bill passed over a motion to reject it), then the
// newer, taken from the reader's topics in turn so that one busy topic does not
// fill them all. This is an order for reading, not a judgement of what matters most.
const weight = (e) => (e.k === "vote" ? (e.mo === "final" ? 3 : 2.5) : IMPORTANT_STAGES.has(e.s) ? 3 : e.k === "agenda" ? 2 : 1);
const highlights = (events, today, n = 4, ids = null) => {
  const scored = events.filter((e) => e.k !== "amend")
    .map((e) => ({ e, score: weight(e) * 10 - Math.max(0, daysBetween(e.d, today)) / 3 }))
    .sort((x, y) => y.score - x.score || y.e.d.localeCompare(x.e.d))
    .map(({ e }) => e);
  const topics = ids || [...new Set(scored.flatMap((e) => Object.keys(e.mine || e.m || {})))];
  const seen = new Set();
  const out = [];
  const take = (e) => {
    seen.add(e.root);
    out.push(e);
  };
  for (let round = 0; out.length < n && round < n; round++) {
    for (const id of topics) {
      const e = scored.find((x) => !seen.has(x.root) && id in (x.mine || x.m || {}));
      if (e) take(e);
      if (out.length === n) break;
    }
  }
  // topics with too little: the rest by score
  for (const e of scored) {
    if (out.length === n) break;
    if (!seen.has(e.root)) take(e);
  }
  return out;
};

// The feed in groups: one per sitting (an event on a sitting's day names it),
// and what happened between two sittings in a group of its own. Events come
// newest first; a group is a run of events with the same sitting.
const feedGroups = (events) => {
  const groups = [];
  for (const e of events) {
    const key = e.p ?? null;
    const last = groups[groups.length - 1];
    if (last && last.p === key) last.events.push(e);
    else groups.push({ p: key, events: [e] });
  }
  return groups;
};

// ---- MPs: their scores in the chosen topics added up, reasons merged; then the
// best of each club (independents together), so the suggestions are not one side's
const suggestMps = (data, ids, n = Infinity) => {
  const total = new Map();
  for (const id of ids) {
    for (const row of data.suggested?.[id] || []) {
      const t = total.get(row.id) || { id: row.id, score: 0, topics: [], why: [] };
      t.score += row.score;
      t.topics.push(id);
      for (const w of row.why) {
        const key = w.k === "committee" ? `c:${w.code}` : w.k === "questions" ? `q:${w.to.join("|")}` : `b:${w.root}:${id}`;
        if (!t.why.some((x) => x.key === key)) t.why.push({ ...w, key, topic: id });
      }
      total.set(row.id, t);
    }
  }
  const clubs = new Set();
  return [...total.values()].sort((a, b) => b.score - a.score || a.id - b.id)
    .filter((r) => {
      const club = data.mps?.[r.id] ? data.mps[r.id].club || "niez." : `#${r.id}`;
      if (clubs.has(club)) return false;
      clubs.add(club);
      return true;
    })
    .slice(0, n);
};

// The same, every club's best few (up to `k`), for a pick that changes on each visit:
// {club: [rows best first]}, clubs in no particular order.
const mpPools = (data, ids, k = 3) => {
  const total = new Map();
  for (const id of ids) {
    for (const row of data.suggested?.[id] || []) {
      const t = total.get(row.id) || { id: row.id, score: 0, topics: [], why: [] };
      t.score += row.score;
      t.topics.push(id);
      for (const w of row.why) {
        const key = w.k === "committee" ? `c:${w.code}` : w.k === "questions" ? `q:${w.to.join("|")}` : `b:${w.root}:${id}`;
        if (!t.why.some((x) => x.key === key)) t.why.push({ ...w, key, topic: id });
      }
      total.set(row.id, t);
    }
  }
  const pools = {};
  for (const r of [...total.values()].sort((a, b) => b.score - a.score || a.id - b.id)) {
    const club = data.mps?.[r.id] ? data.mps[r.id].club || "niez." : `#${r.id}`;
    (pools[club] ||= []);
    if (pools[club].length < k) pools[club].push(r);
  }
  return pools;
};
// One MP from each club's pool, at random, and the clubs in a random order (no side
// first): a different set on every visit. rand: () => [0, 1), Math.random by default.
const shuffle = (list, rand = Math.random) => {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
};
const rotate = (pools, rand = Math.random) =>
  shuffle(Object.values(pools).filter((p) => p.length).map((p) => p[Math.floor(rand() * p.length)]), rand);

if (typeof module !== "undefined") {
  module.exports = {
    warsawNow, formatWhen, formatDay, dateRange, plural, daysBetween, pickBroadcasts, hasSegments, firstVariant, streamIsOn, broadcastState,
    readInterests, writeInterests, saveInterests, confirmInterests, skipInterests, reminderDue,
    eventsFor, highlights, feedGroups, suggestMps, mpPools, rotate, shuffle, INTERESTS_KEY, REMIND_DAYS,
  };
}

if (typeof document !== "undefined") (() => {
  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  };
  const LANG = document.documentElement.lang === "en" ? "en" : "pl";
  const link = (href, text, external = false, props = {}) => el("a", {
    href, textContent: text, ...(external ? { target: "_blank", rel: "noopener" } : {}), ...props,
  });
  // icons drawn from fixed markup (no data in them)
  const svg = (paths, size = 16, width = 2) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("width", size);
    s.setAttribute("height", size);
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", width);
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    s.setAttribute("class", "ico");
    s.innerHTML = paths;
    return s;
  };
  const ICON = {
    tv: '<rect x="2" y="7" width="20" height="13" rx="2"/><path d="M17 2l-5 5-5-5"/>',
    warn: '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    check: '<path d="M20 6L9 17l-5-5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    close: '<path d="M18 6L6 18M6 6l12 12"/>',
    left: '<path d="M15 18l-6-6 6-6"/>',
    right: '<path d="M9 18l6-6-6-6"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    committee: '<path d="M3 21h18"/><path d="M5 21V10M19 21V10M9 21V10M15 21V10"/><path d="M2 10 12 3l10 7z"/>',
    question: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    bill: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/>',
  };

  // ---- was / now / next: the broadcast in the middle column
  const box = document.getElementById("transmisja");
  if (box) {
    const L = JSON.parse(box.dataset.labels);
    const wg = box.closest(".wg");
    const plenaryDates = (box.dataset.sittingDates || "").split(",").filter(Boolean);
    const sitting = box.dataset.sitting;
    const nextDay = box.dataset.nextDay;
    const nextNumber = box.dataset.nextNumber;
    const sittingN = (n) => (LANG === "en" ? `Sitting ${n}` : `${n}. posiedzenie`);
    const newTab = (text) => ({ ariaLabel: `${text} (${L.newTab})` });
    const kicker = (icon, text) => el("p", { className: "wg-kicker" }, svg(icon), el("span", { className: "k", textContent: text }));
    const hour = (iso) => iso.slice(11, 16);
    let checking = false;

    // the player below opens only when asked for (static/live.js, data-on-request): this
    // button asks, and the link then scrolls to it
    const watchHere = () => {
      const a = link("#na-zywo", L.watch, false, { className: "btn" });
      a.addEventListener("click", () => document.dispatchEvent(new CustomEvent("sejmomat:watch")));
      return a;
    };
    // Folded by default to a slim bar across the strip: what is on (or when the next broadcast
    // is) in one line, a button to unfold the column; the choice is kept like the theme.
    const NOW_KEY = "sejmomat-transmisja";
    let nowOpen = false;
    try { nowOpen = localStorage.getItem(NOW_KEY) === "open"; } catch { /* folded */ }
    const render = (s, checkedAt) => {
      renderFull(s, checkedAt);
      const live = s.state === "live" || s.state === "ours";
      const title = box.querySelector(".wg-title")?.textContent || box.querySelector(".wg-sub")?.textContent || "";
      const sub = box.querySelector(".wg-title") ? box.querySelector(".wg-sub")?.textContent : "";
      const full = el("div", { className: "wg-now-body", id: "wg-now-body" }, [...box.childNodes]);
      const btn = el("button", { type: "button", className: "lnk wg-now-toggle" });
      btn.setAttribute("aria-controls", "wg-now-body");
      const bar = el("div", { className: "wg-now-bar" },
        live ? el("span", { className: "live-badge" }, el("span", { className: "live-dot", ariaHidden: "true" }), L.liveBadge)
          : el("span", { className: "wg-now-icon", ariaHidden: "true" }, svg(ICON.tv, 16)),
        el("span", { className: "wg-now-line" }, el("strong", { textContent: title }), sub ? el("span", { className: "muted", textContent: ` · ${sub}` }) : null),
        btn);
      const set = (open) => {
        nowOpen = open;
        full.hidden = !open;
        box.classList.toggle("folded", !open);
        wg?.classList.toggle("now-folded", !open);
        btn.setAttribute("aria-expanded", String(open));
        btn.textContent = open ? L.fold : L.unfold;
      };
      btn.addEventListener("click", () => {
        set(!nowOpen);
        try { localStorage.setItem(NOW_KEY, nowOpen ? "open" : "closed"); } catch { /* lasts for this page */ }
      });
      box.replaceChildren(bar, full);
      set(nowOpen);
    };
    const renderFull = (s, checkedAt) => {
      const v = s.video;
      const official = v?.playerLink || box.dataset.itv;
      const parts = [];
      box.className = `wg-now broadcast ${s.state === "error" ? "error" : s.state === "none" && !nextDay ? "none" : ""}`.trim();
      wg?.classList.toggle("live", s.state === "live" || s.state === "ours");
      if (s.state === "ours") {
        // Sejmomat's own coverage on YouTube (static/yt.js): played in the live box when the page has one
        box.classList.add("live");
        parts.push(el("p", { className: "wg-kicker wg-livehead" },
          el("span", { className: "live-badge" }, el("span", { className: "live-dot", ariaHidden: "true" }), L.liveBadge),
          el("span", { className: "k", textContent: L.ours })));
        parts.push(el("p", { className: "wg-title", lang: "pl", textContent: s.yt.title || L.ours }));
        parts.push(el("p", { className: "wg-sub", textContent: L.oursSub }));
        const here = document.getElementById("na-zywo");
        parts.push(el("div", { className: "wg-actions" }, here
          ? watchHere()
          : link(`${box.dataset.schedule}#teraz`, L.watch, false, { className: "btn" })));
        box.replaceChildren(...parts);
        return;
      }
      if (s.state === "live") {
        box.classList.add("live");
        parts.push(el("p", { className: "wg-kicker wg-livehead" },
          el("span", { className: "live-badge" }, el("span", { className: "live-dot", ariaHidden: "true" }), L.liveBadge),
          el("span", { className: "k", textContent: L.live })));
        parts.push(el("p", { className: "wg-title", lang: "pl", textContent: v.title }));
        const today = warsawNow().slice(0, 10);
        const day = plenaryDates.indexOf(today);
        if (v.type === PLENARY && sitting && day !== -1) {
          parts.push(el("p", { className: "wg-sub" }, `${sittingN(sitting)} · ${L.day.replace("{n}", day + 1)} · `,
            box.dataset.timetable ? link(box.dataset.timetable, L.timetable) : link(box.dataset.upcoming, L.agenda)));
        }
        // our own player, when the page has it (static/live.js), else the Sejm's
        const ours = v.type === PLENARY && document.getElementById("na-zywo");
        const actions = el("div", { className: "wg-actions" }, ours
          ? watchHere()
          : link(`${box.dataset.schedule}#teraz`, L.watch, false, { className: "btn" }));
        if (s.others.length) {
          const n = s.others.length;
          const label = n === 1 ? L.othersOne : plural(n, ["", L.others, L.othersMany]).replace("{n}", n);
          actions.append(el("details", { className: "wg-others" }, el("summary", { textContent: label }),
            el("ul", {}, s.others.map((o) => el("li", {}, el("span", { className: "live-dot", ariaHidden: "true" }),
              el("a", { href: `${box.dataset.schedule}#teraz`, lang: "pl", textContent: o.title }))))));
        }
        parts.push(actions);
      } else {
        if (s.state === "error") {
          parts.push(kicker(ICON.warn, L.kicker));
          parts.push(el("p", { className: "wg-title plain", role: "status", textContent: L.error }));
          parts.push(el("p", { className: "wg-sub", textContent: L.errorNote }));
          const retry = el("button", { type: "button", className: "btn2", textContent: L.retry });
          retry.addEventListener("click", check);
          parts.push(el("div", { className: "wg-actions" }, retry,
            el("a", { className: "btn2", href: box.dataset.itv, target: "_blank", rel: "noopener", ...newTab("sejm.gov.pl") }, "sejm.gov.pl ↗")));
        } else if (s.state === "scheduled") {
          parts.push(kicker(ICON.tv, L.kicker));
          parts.push(el("p", { className: "wg-title", textContent: L.scheduled }));
          parts.push(el("p", { className: "wg-sub" }, el("span", { lang: "pl", textContent: v.title }),
            ` · ${L.from} ${hour(v.startDateTime)}. ${L.unconfirmed}`));
          parts.push(el("div", { className: "wg-actions" }, link(box.dataset.schedule, `${L.schedule} →`, false, { className: "btn2" })));
        } else if (s.state === "next" || nextDay) {
          parts.push(kicker(ICON.tv, L.kicker));
          parts.push(el("p", { className: "wg-title", textContent: L.noneNow }));
          if (s.state === "next") {
            parts.push(el("p", { className: "wg-sub" }, `${L.nextIs}: ${formatDay(v.startDateTime, LANG)}, ${L.at} ${hour(v.startDateTime)}: `,
              el("span", { lang: "pl", textContent: v.title }), "."));
            const np = s.nextPlenary;
            if (np) {
              parts.push(el("p", { className: "wg-sub" }, `${L.nextPlenary}: ${formatDay(np.startDateTime, LANG)}, ${L.at} ${hour(np.startDateTime)}.`));
            } else if (v.type !== PLENARY && nextDay) {
              parts.push(el("p", { className: "wg-sub", textContent: `${L.nextPlenary}: ${formatDay(nextDay, LANG)}.` }));
            }
          } else {
            // known only from the calendar of sittings, which gives no hour
            const name = nextNumber ? (LANG === "en" ? `Sejm sitting ${nextNumber}` : `${nextNumber}. posiedzenie Sejmu`) : L.sittingPlain;
            parts.push(el("p", { className: "wg-sub", textContent: `${L.nextIs}: ${formatDay(nextDay, LANG)}: ${name}. ${L.hourLater}` }));
          }
          parts.push(el("div", { className: "wg-actions" }, link(box.dataset.schedule, `${L.schedule} →`, false, { className: "btn2" })));
        } else {
          parts.push(kicker(ICON.tv, L.kicker));
          parts.push(el("p", { className: "wg-title plain", textContent: L.none }));
          parts.push(el("div", { className: "wg-actions" }, link(box.dataset.schedule, `${L.schedule} →`, false, { className: "btn2" })));
        }
      }
      box.replaceChildren(...parts);
    };

    async function check() {
      if (checking) return;
      checking = true;
      try {
        const now = warsawNow();
        const till = new Date(Date.parse(`${now.slice(0, 10)}T12:00:00Z`) + 60 * 86400000).toISOString().slice(0, 10);
        let picked = null;
        try {
          const r = await fetch(`${box.dataset.api}?since=${now.slice(0, 10)}&till=${till}&limit=500`);
          if (r.ok) picked = pickBroadcasts(await r.json(), now);
        } catch {
          picked = null;
        }
        let liveIndex = -1;
        if (picked) {
          for (const [i, v] of picked.current.entries()) {
            if (v.videoLink && await streamIsOn(v.videoLink)) {
              liveIndex = i;
              break;
            }
          }
        }
        // ours first: when Sejmomat is live on YouTube, that is what the box offers
        const yt = await window.SejmomatYT?.check(box.dataset.yt, true);
        render(yt ? { state: "ours", yt } : broadcastState(picked, liveIndex), now);
      } finally {
        checking = false;
      }
    }
    check();
    // a broadcast that starts or ends while the page is open
    setInterval(() => document.visibilityState === "visible" && check(), 2 * 60 * 1000);
  }

  // ---- interests
  const home = document.getElementById("dla-ciebie");
  if (!home) return;
  // "home": what matters to the reader and MPs to know (the home page); "feed": every
  // event in their topics (wydarzenia.html); "mps": every suggested MP (poslowie-dla-ciebie.html)
  const PAGE = home.dataset.page || "home";
  const L = JSON.parse(home.dataset.labels);
  const ROOT = home.dataset.root || "";
  const today = warsawNow().slice(0, 10);
  let state = readInterests(localStorage);
  let data = null;      // the parsed file, once loaded
  let loading = null;   // the request under way; forgotten if it fails, so a retry asks again
  const load = () => loading ??= fetch(home.dataset.src).then((r) => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then((json) => (data = json)).catch((e) => { loading = null; throw e; });
  const names = JSON.parse(home.dataset.interests);   // [{id, pl, en}], in the page so the form needs no request
  const nameOf = (id) => (names.find((i) => i.id === id) || {})[LANG] || id;
  const href = (url) => (/^https?:/.test(url) ? url : `${ROOT}${url}`);
  const listOf = (ids) => ids.map(nameOf).join(", ");
  const sittingN = (n) => (LANG === "en" ? `Sitting ${n}` : `${n}. posiedzenie`);
  const votesN = (n) => plural(n, [L.votesOne, L.votesFew, L.votesMany]).replace("{n}", n);
  const topicTags = (ids, inherited = false) => el("span", { className: "tags" }, ids.map((id) => el("span", {
    className: `tag ${inherited ? "inh" : "on"}`, textContent: nameOf(id), ...(inherited ? { title: L.inherited } : {}),
  })));
  const section = (id, title, ...body) => {
    const s = el("section", { className: "home-section" }, el("h2", { id, textContent: title }), ...body);
    s.setAttribute("aria-labelledby", id);
    return s;
  };
  const focusSoon = (node) => {
    if (!node) return;
    if (!node.hasAttribute("tabindex") && !/^(A|BUTTON|INPUT)$/.test(node.tagName)) node.tabIndex = -1;
    node.focus({ preventScroll: false });
  };

  // a box in place of a section the reader has not filled yet, leading to the survey
  const placeholder = (id, title, text) => {
    const a = el("a", { className: "btn2", href: "#ankieta", textContent: `${L.pick} ↑` });
    a.addEventListener("click", (e) => {
      e.preventDefault();
      if (!document.getElementById("ankieta")) showForm([]);
      const form = document.getElementById("ankieta");
      form.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      focusSoon(form.querySelector(".toggle-chip"));
    });
    return section(id, title, el("div", { className: "placeholder" }, el("p", { textContent: text }), a));
  };
  const placeholders = () => (PAGE === "feed"
    ? [placeholder("twoje-tematy", L.feedTitle, L.feedEmpty)]
    : PAGE === "mps" ? [] : [placeholder("poslowie-tematy", L.mpsTitle, L.mpsStart)]);

  // the survey: first visit, "Zmień tematy", or "Tak, chcę je zmienić"
  function showForm(selected, focus = true) {
    const picked = new Set(selected);
    const editing = !!state?.ids?.length;
    const count = el("span", { className: "interests-count", ariaLive: "polite" });
    const save = el("button", { type: "button", className: "btn", textContent: L.save });
    const update = () => {
      const n = picked.size;
      save.disabled = n === 0;
      count.textContent = n === 0 ? L.count0 : n === 1 ? L.count1 : plural(n, ["", L.countFew, L.countMany]).replace("{n}", n);
    };
    const chips = names.map((i) => {
      const b = el("button", { type: "button", className: "toggle-chip" }, el("span", { textContent: i[LANG] }));
      b.setAttribute("aria-pressed", String(picked.has(i.id)));
      b.addEventListener("click", () => {
        if (picked.has(i.id)) picked.delete(i.id);
        else picked.add(i.id);
        b.setAttribute("aria-pressed", String(picked.has(i.id)));
        update();
      });
      return b;
    });
    const skip = el("button", { type: "button", className: "lnk", textContent: editing ? L.cancel : L.skip });
    const form = el("section", { className: "card interests-form", id: "ankieta" },
      el("h2", { id: "ankieta-h", textContent: L.askTitle }),
      el("p", { textContent: L.askText }),
      el("fieldset", {}, el("legend", { textContent: L.askHint }), el("div", { className: "interest-chips" }, chips)),
      el("p", { className: "interests-actions" }, save, skip, count),
      el("p", { className: "muted small", textContent: L.privacy }));
    form.setAttribute("aria-labelledby", "ankieta-h");
    save.addEventListener("click", () => {
      if (!picked.size) return;
      // in the order of the list, not of the clicks
      state = writeInterests(localStorage, saveInterests(names.map((i) => i.id).filter((id) => picked.has(id)), today));
      show({ saved: true });
    });
    skip.addEventListener("click", () => {
      if (!editing) state = writeInterests(localStorage, skipInterests(today));
      show({ focus: true });
    });
    update();
    home.replaceChildren(form, ...(editing ? [] : [...(PAGE === "home" ? [hallBox()] : []), ...placeholders()]));
    home.hidden = false;
    if (focus) focusSoon(chips[0]);
  }

  const reminder = () => {
    const yes = el("button", { type: "button", className: "btn", textContent: L.remindYes });
    const no = el("button", { type: "button", className: "btn2", textContent: L.remindNo });
    const close = el("button", { type: "button", className: "reminder-close", ariaLabel: L.close }, svg(ICON.close, 18));
    const card = el("aside", { className: "reminder" }, close,
      el("h2", { id: "przypomnienie-h", textContent: L.remindTitle }),
      el("p", { textContent: `${L.remindLast}: ${listOf(state.ids)}.` }),
      el("p", { className: "interests-actions" }, yes, no));
    card.setAttribute("aria-labelledby", "przypomnienie-h");
    yes.addEventListener("click", () => showForm(state.ids));
    no.addEventListener("click", () => {
      state = writeInterests(localStorage, confirmInterests(state, today));
      card.remove();
    });
    // closed without an answer: asked again on the next visit
    close.addEventListener("click", () => card.remove());
    return card;
  };

  const editButton = (cls = "lnk") => {
    const b = el("button", { type: "button", className: cls, textContent: L.edit });
    b.addEventListener("click", () => showForm(state?.ids || []));
    return b;
  };
  // the same, as a pencil beside the topics followed
  const editIcon = () => {
    const b = el("button", { type: "button", className: "icon-btn", title: L.edit, ariaLabel: L.edit }, svg(ICON.edit, 16));
    b.addEventListener("click", () => showForm(state?.ids || []));
    return b;
  };

  const statusOf = (e) => (LANG === "en" ? e.se : e.s);
  const badgeOf = (e, text = statusOf(e)) => (text
    ? el("span", { className: `badge ${e.o === "adopted" ? "adopted" : e.o === "rejected" ? "rejected" : "neutral"}`, textContent: text })
    : null);
  const countsOf = (e) => {
    const [y, n, a] = e.c;
    const c = el("span", { className: "counts" }, el("span", { className: "y", textContent: y }), " / ",
      el("span", { className: "n", textContent: n }), " / ", el("span", { className: "a", textContent: a }));
    c.setAttribute("aria-label", `${y} ${L.yes}, ${n} ${L.no}, ${a} ${L.abstain}`);
    return c;
  };
  const whenOf = (e) => [e.p ? sittingN(e.p) : null, formatWhen(e.d, LANG, true)].filter(Boolean).join(" · ");
  const titleLink = (e) => {
    const url = e.k === "vote" && e.bill ? `ustawa/${e.root}.html` : e.url;
    return url ? link(href(url), e.t, /^https?:/.test(url)) : e.t;
  };

  // "Ważne dla Ciebie": a card per bill
  const card = (e) => {
    // a wide, low tile: what happened on the left; the result, its numbers and the link on the right
    const ids = Object.keys(e.mine);
    const kind = e.k === "vote" ? L.motions[e.mo] || L.kinds.vote : L.kinds[e.k];
    const main = el("div", { className: "vcard-main" }, el("span", { className: "k", textContent: kind }),
      el("h3", { lang: "pl" }, titleLink(e)),
      el("div", { className: "vcard-meta" }, topicTags(ids), el("span", { textContent: whenOf(e) })));
    const side = el("div", { className: "vcard-side" }, e.k === "agenda" && e.p ? badgeOf(e, sittingN(e.p)) : badgeOf(e));
    if (e.k === "vote") {
      const total = e.c.reduce((x, y) => x + y, 0) || 1;
      const bar = el("div", { className: "bar", ariaHidden: "true" }, ["Y", "N", "A"].map((c, i) => {
        const sp = el("span", { className: c });
        sp.style.width = `${(e.c[i] / total) * 100}%`;
        return sp;
      }));
      side.append(el("div", { className: "vcard-bar" }, bar, countsOf(e)));
      const [n, k] = e.a || [0, 0];
      if (n) side.append(el("p", { className: "vcard-sum", textContent: L.amendBefore.replace("{n}", votesN(n)).replace("{k}", k) }));
      side.append(link(href(e.url), `${L.voteDetails} →`));
    } else if (e.k === "agenda") {
      side.append(link(href(e.url), `${L.agendaDetails} →`));
    } else if (e.k === "stage" && e.bill) {
      side.append(link(href(`ustawa/${e.root}.html`), `${L.billDetails} →`));
    }
    return el("li", { className: "card vcard" }, main, side);
  };

  // the latest events: a table per sitting (a list on phones, by the stylesheet)
  const row = (e) => {
    const ids = Object.keys(e.mine);
    let ev, res = null;
    if (e.k === "vote") {
      ev = e.mo === "final" ? `${L.voteNo.replace("{n}", e.n)} · ${L.whole}` : `${L.voteNo.replace("{n}", e.n)} · ${L.motions[e.mo] || ""}`;
      res = [badgeOf(e), el("br"), countsOf(e)];
    } else if (e.k === "amend") {
      ev = L.kinds.amend;
      res = link(href(e.url), `${votesN(e.a[0])} →`);
    } else if (e.k === "stage") {
      ev = `${L.kinds.stage} · ${formatWhen(e.d, LANG)}`;
      res = badgeOf(e);
    } else {
      ev = `${e.n ? L.agendaItem.replace("{n}", e.n) : L.kinds.agenda} · ${formatWhen(e.d, LANG)}`;
    }
    const title = e.k === "amend" ? link(href(e.url), `${L.amendTitle}: ${e.t}`) : e.url ? link(href(e.url), e.t, /^https?:/.test(e.url)) : e.t;
    return el("tr", { className: "frow" },
      el("td", { className: "ev", textContent: ev }),
      el("td", { className: "what", lang: "pl" }, title),
      el("td", {}, topicTags(ids, e.k === "amend")),
      el("td", { className: "res" }, res));
  };
  const caption = (g) => {
    if (g.p) {
      const days = data.sittings?.[g.p];
      const up = g.p === data.upcoming ? ` (${L.sittingUpcoming})` : "";
      return `${sittingN(g.p)}${up}${days ? ` · ${dateRange(days[0], days[1], LANG)}` : ""}`;
    }
    const ds = g.events.map((e) => e.d).sort();
    return `${L.between} · ${dateRange(ds[0], ds[ds.length - 1], LANG)}`;
  };
  const feedTable = (g) => el("div", { className: "card feed-card feed-group" }, el("table", { className: "feed" },
    el("caption", { textContent: caption(g) }),
    el("thead", {}, el("tr", {}, L.cols.map((c, i) => {
      const th = el("th", { scope: "col", textContent: c });
      if (i === 3) th.style.textAlign = "right";
      return th;
    }))),
    el("tbody", {}, g.events.map(row))));

  const personal = async ({ saved = false, focus = false } = {}) => {
    const parts = [];
    if (reminderDue(state, today)) parts.push(reminder());
    let note;
    if (saved) {
      note = el("div", { className: "card interests-note", role: "status" },
        el("span", { className: "ok-icon" }, svg(ICON.check, 18, 2.5)),
        el("div", {}, el("p", {}, el("strong", { textContent: L.savedTitle })),
          el("p", { className: "muted", textContent: `${L.following}: ${listOf(state.ids)}` })),
        editButton("btn2"));
    } else {
      note = el("div", { className: "following" }, el("span", { textContent: `${L.following}:` }),
        topicTags(state.ids), editIcon());
    }
    parts.push(note);
    // the seating plan first, where the reader lands (the home page only)
    if (PAGE === "home") parts.push(hallBox());
    const lead = el("div", { className: "home-lead" }, el("h2", { id: "wazne-dla-ciebie", textContent: L.forYou }),
      el("p", { textContent: L.forYouText }));
    const top = el("section", {}, lead);
    top.setAttribute("aria-labelledby", "wazne-dla-ciebie");
    parts.push(top);
    home.replaceChildren(...parts);
    home.hidden = false;
    if (saved || focus) focusSoon(note);
    try {
      await load();
    } catch {
      const retry = el("button", { type: "button", className: "lnk", textContent: L.retry });
      retry.addEventListener("click", () => personal());
      top.append(el("p", { className: "muted", role: "alert" }, `${L.failed} `, retry));
      return;
    }
    const mine = eventsFor(data.events, state.ids);
    if (PAGE === "mps") {
      top.remove();
      home.append(...mpsAll());
      return;
    }
    if (PAGE === "feed") {
      top.remove();
      if (!mine.length) {
        home.append(el("p", { textContent: L.empty }), el("p", {}, editButton()));
        return;
      }
      const groups = el("div");
      const more = el("button", { type: "button", className: "lnk feed-more", textContent: L.more });
      const step = 15;
      let shown = 0;
      const page = () => {
        shown += step;
        groups.replaceChildren(...feedGroups(mine.slice(0, shown)).map(feedTable));
        if (shown >= mine.length) more.remove();
      };
      more.addEventListener("click", page);
      home.append(el("p", { className: "muted", textContent: L.feedText.replace("{n}", data.days) }), groups, more);
      page();
      return;
    }
    if (!mine.length) {
      top.append(el("p", { textContent: L.empty }),
        el("p", {}, editButton(), " · ", link(`${ROOT}ostatnie-posiedzenie.html`, `${L.general} →`)));
    } else {
      top.append(el("ul", { className: "vcards" }, highlights(mine, today, 4, state.ids).map(card)),
        el("p", { className: "vcards-all" }, link(`${ROOT}wydarzenia.html`,
          `${L.feedAll.replace("{n}", data.days)} (${mine.length}) →`, false, { className: "btn2" })));
    }
    home.append(mps());
  };

  // ---- suggested MPs: a card each, all the same size: who, the topics, up to three lines
  // on their work (the weightiest of each kind), and a link to their page on these topics
  const roleRank = (fn) => (/^przewodnicz/.test(fn) ? 0 : /przewodnicz/.test(fn) ? 1 : 2);
  const mpCard = (r) => {
    const m = data.mps[r.id] || { name: `#${r.id}`, club: "" };
    const lines = [];
    const comms = r.why.filter((w) => w.k === "committee").sort((x, y) => roleRank(x.fn || "") - roleRank(y.fn || ""));
    // [icon, the line, its full text on hover]
    if (comms.length) {
      const c = comms[0], name = data.committees[c.code] || c.code;
      const more = comms.length > 1 ? ` +${comms.length - 1}` : "";
      lines.push([ICON.committee, `${name}${more}`, `${c.fn ? `${c.fn[0].toUpperCase()}${c.fn.slice(1)} · ` : ""}${name}${more}`]);
    }
    const qs = r.why.filter((w) => w.k === "questions").sort((x, y) => y.n - x.n);
    if (qs.length) {
      const line = plural(qs[0].n, L.questionsShort).replace("{n}", qs[0].n);
      lines.push([ICON.question, line, `${line} (${qs[0].to.join(", ")})`]);
    }
    const bills = r.why.filter((w) => w.k === "bills").sort((x, y) => y.n - x.n);
    if (bills.length) {
      const line = `${plural(bills[0].n, L.billsShort).replace("{n}", bills[0].n)} · ${nameOf(bills[0].topic)}`;
      lines.push([ICON.bill, line, line]);
    }
    const where = [m.club && m.club !== "niez." ? m.clubName || m.club : L.independent, m.districtNum && `${L.district} ${m.districtNum}`].filter(Boolean).join(" · ");
    const photo = el("img", { className: "mp-thumb", src: home.dataset.photo.replace("{id}", r.id), alt: "", loading: "lazy",
      width: 56, height: 70, decoding: "async" });
    photo.addEventListener("error", () => photo.remove(), { once: true });
    const page = `${ROOT}posel/${r.id}.html?tematy=${state.ids.filter((id) => r.topics.includes(id)).join(",")}#w-twoich-tematach`;
    return el("li", { className: "card mp-card" },
      el("div", { className: "mp-card-head" }, photo, el("div", {},
        el("h3", {}, link(`${ROOT}posel/${r.id}.html`, m.name)),
        el("p", { className: "muted small", textContent: where }))),
      topicTags(r.topics),
      el("ul", { className: "mp-facts" }, lines.map(([icon, text, full]) =>
        el("li", { title: full }, svg(icon, 15), el("span", { textContent: text })))),
      link(page, `${L.profile} →`, false, { className: "mp-more" }));
  };

  // ---- the Sejm's seating plan (dane/sala.json, from the Chancellery's plan): every seat, in
  // views to cycle through: the reader's topics (MPs who work on them marked, stronger the more
  // they do), the clubs, and the MPs' figures (turnout, speeches, questions, breaks of the club
  // line, terms) in five steps from the lowest fifth to the highest, the same colour for all.
  // A search marks the seats of the MPs it finds. A card with the MP's photo on hover (on a
  // touch screen a tap, with the link); a click opens the MP's page. Folding and the view are
  // kept in this browser (a setting, like the theme).
  let sala = null;
  const loadSala = () => sala ??= fetch(home.dataset.sala).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const FOTO = (home.dataset.sala || "").replace(/dane\/sala\.json$/, "static/foto/");
  const SALA_KEY = "sejmomat-sala";
  const readSala = () => {
    try {
      const v = localStorage.getItem(SALA_KEY);
      return v && v.startsWith("{") ? JSON.parse(v) : { open: v !== "closed" };
    } catch { return { open: true }; }
  };
  const saveSala = (x) => { try { localStorage.setItem(SALA_KEY, JSON.stringify(x)); } catch { /* lasts for this page */ } };
  const hallBox = () => {
    const box = el("div", { className: "sala" });
    loadSala().then((plan) => { if (plan) drawHall(box, plan); else box.remove(); });
    return box;
  };
  const SAME_CLUB = { "Polska2050-TD": "Polska2050", "niez.": "other" };  // "niez." is no valid property name
  const iconSvg = svg;   // the icon helper, by a name the plan's own svg does not hide
  const fold = (t) => t.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ł/g, "l");
  const drawHall = (box, plan) => {
    const mine = state?.ids?.length ? state.ids : [];
    const on = new Set(mine);
    const fmtPct = (x) => `${(x * 100).toFixed(1).replace(".", LANG === "pl" ? "," : ".")}%`;
    // [id, tab label, the MP's figure (index in plan.mps), how to show it]
    const VIEWS = [
      ...(mine.length ? [["topics", L.salaTopics]] : []),
      ["clubs", L.salaClubs],
      ["turnout", L.salaTurnout, 4, fmtPct],
      ["speeches", L.salaSpeeches, 5, String],
      ["questions", L.salaQuestions, 6, String],
      // breaks of the club line as a share of the MP's votes where the club had a line (the count beside it)
      ["rebels", L.salaRebels, 16, fmtPct],
      ["terms", L.salaTerms, 8, String],
      ...(plan.fields ? [["professions", L.salaProfessions]] : []),
      ...(plan.education ? [["education", L.salaEducation]] : []),
      ...(plan.education ? [["age", L.salaAge, 13, (x) => `${x} ${L.salaYears}`]] : []),
    ];
    // education levels (sejmomat/professions.py EDUCATION, highest first): higher education in the
    // accent, the secondary ones in steps, anything not given grey
    const EDU_COLOURS = ["#2a78d6", "#eda100", "#d0453b", "#7f6fd1", "#3f8f2f", "#b0682a", "#6e6e6e"];
    const eduColour = (k) => EDU_COLOURS[k] || "#a3a3a3";
    const eduName = (k) => plan.education[k] ? (L.salaLevels?.[plan.education[k]] || plan.education[k]) : L.salaNoProfession;
    // the education view's three switches: level (the API), degree and field of study (the Sejm's
    // "Ukończona szkoła", sejmomat/schools.py); the choice kept with the view
    const EDU_MODES = [["level", L.salaEduLevel], ...(plan.degrees ? [["degree", L.salaEduDegree], ["field", L.salaEduField]] : [])];
    let eduMode = EDU_MODES.some((m) => m[0] === readSala().edu) ? readSala().edu : "level";
    const STUDY_COLOURS = ["#2a78d6", "#d0453b", "#eda100", "#7f6fd1", "#3f8f2f", "#1baf7a", "#c2185b", "#b0682a", "#4f8fb0", "#1f4fa0", "#9a8a2a", "#a3a3a3"];
    const eduOf = (mp) => eduMode === "level" ? figure(mp, 12) : eduMode === "degree" ? figure(mp, 14) : figure(mp, 15);
    const eduNameOf = (k) => k < 0 || k === undefined ? L.salaNoProfession
      : eduMode === "level" ? eduName(k)
      : eduMode === "degree" ? (L.salaDegrees?.[plan.degrees[k]] || plan.degrees[k])
      : (L.salaStudy?.[plan.study_fields[k]] || plan.study_fields[k]);
    const eduColourOf = (k) => k < 0 || k === undefined ? "#d6d6d6" : eduMode === "level" ? eduColour(k) : STUDY_COLOURS[k] || "#a3a3a3";
    // the professions' fields (sejmomat/professions.py), a colour each; "Inne" and "Brak danych" grey
    const FIELD_COLOURS = ["#6e6e6e", "#2a78d6", "#d0453b", "#7f6fd1", "#eda100", "#3f8f2f", "#1baf7a",
                           "#4f8fb0", "#b0682a", "#c2185b", "#d07ac0", "#1f4fa0", "#9a8a2a", "#a3a3a3", "#d6d6d6"];
    const fieldColour = (k) => FIELD_COLOURS[k] || "#a3a3a3";
    const fieldName = (k) => L.salaFields?.[plan.fields[k]] || plan.fields[k];
    const saved = readSala();
    let view = VIEWS.some((v) => v[0] === saved.view) ? saved.view : VIEWS[0][0];

    const xs = plan.seats.map((p) => p[0]), ys = plan.seats.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const W = 1000, pad = 16, unit = (W - 2 * pad) / (x1 - x0);
    const H = Math.round((y1 - y0) * unit / plan.aspect + 2 * pad + 34);
    const X = (x) => pad + (x - x0) * unit, Y = (y) => pad + (y - y0) * unit / plan.aspect;
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("class", "sala-plan");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", L.salaLabel);
    const size = 13;
    const rects = plan.seats.map(([x, y, mp]) => {
      const r = document.createElementNS(NS, "rect");
      r.setAttribute("x", (X(x) - size / 2).toFixed(1));
      r.setAttribute("y", (Y(y) - size / 2).toFixed(1));
      r.setAttribute("width", size);
      r.setAttribute("height", size);
      r.setAttribute("rx", 3);
      if (mp && plan.mps[mp]) r.dataset.mp = mp;
      svg.append(r);
      return r;
    });
    // the rostrum, in front of the front rows' middle
    const front = Math.max(...plan.seats.filter((p) => Math.abs(p[0] - (x0 + x1) / 2) < (x1 - x0) * 0.08).map((p) => p[1]));
    const cx = W / 2, cy = Y(front) + 26;
    const rost = document.createElementNS(NS, "path");
    rost.setAttribute("d", `M ${cx - 70} ${cy + 8} Q ${cx} ${cy - 22} ${cx + 70} ${cy + 8}`);
    rost.setAttribute("class", "sala-rostrum");
    const rl = document.createElementNS(NS, "text");
    rl.setAttribute("x", cx);
    rl.setAttribute("y", cy + 26);
    rl.setAttribute("class", "sala-rostrum-label");
    rl.textContent = L.rostrum;
    svg.append(rost, rl);

    const MARK = 4;   // a topic score this high or more is marked (lower ones named on hover only)
    const topicScore = (mp) => Math.max(0, ...[...on].map((id) => plan.active[id]?.[mp] || 0));
    const figure = (mp, i) => plan.mps[mp][i];
    // the five steps of a figure: by rank among the MPs in office (fifths)
    const steps = {};
    for (const [id, , i] of VIEWS) {
      if (i === undefined) continue;
      const vals = Object.keys(plan.mps).map((mp) => figure(mp, i)).sort((a, b) => a - b);
      const cut = [0.2, 0.4, 0.6, 0.8].map((q) => vals[Math.floor(q * (vals.length - 1))]);
      steps[id] = { cut, min: vals[0], max: vals[vals.length - 1], median: vals[Math.floor(vals.length / 2)] };
    }
    // turnout: most MPs are above 95%, so fifths would put 50% and 80% in one step; fixed steps instead
    steps.turnout.cut = [0.6, 0.75, 0.9, 0.95];
    steps.turnout.labels = ["< 60%", "60–75%", "75–90%", "90–95%", "> 95%"];
    const stepOf = (id, v) => 1 + steps[id].cut.filter((c) => v > c).length;

    const count = el("p", { className: "sala-count", ariaLive: "polite" });
    const legend = el("div", { className: "sala-legend muted small" });
    const chipsRow = el("div", { className: "sala-chips" });
    const tip = el("div", { className: "sala-tip", hidden: true, role: "status" });

    const paint = () => {
      svg.dataset.view = view;
      const v = VIEWS.find((x) => x[0] === view);
      let n = 0;
      rects.forEach((r) => {
        const mp = r.dataset.mp;
        r.removeAttribute("style");
        if (!mp) { r.setAttribute("class", "free"); return; }
        if (view === "topics") {
          const sc = topicScore(mp);
          r.setAttribute("class", sc >= MARK ? `on t${sc >= MARK + 2 ? 3 : sc >= MARK + 1 ? 2 : 1}` : "");
          if (sc >= MARK) n++;
        } else if (view === "professions") {
          r.setAttribute("class", "club");
          r.style.fill = fieldColour(figure(mp, 11));
        } else if (view === "education") {
          r.setAttribute("class", "club");
          r.style.fill = eduColourOf(eduOf(mp));
        } else if (view === "clubs") {
          const c = figure(mp, 1);
          r.setAttribute("class", "club");
          r.style.fill = `var(--c-${SAME_CLUB[c] || c}, var(--c-other))`;
        } else {
          r.setAttribute("class", `q q${stepOf(view, figure(mp, v[2]))}`);
        }
      });
      chipsRow.hidden = view !== "topics";
      eduRow.hidden = view !== "education" || EDU_MODES.length < 2;
      eduRow.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === eduMode)));
      if (view === "topics") {
        count.textContent = n ? plural(n, L.salaCount).replace("{n}", n) : L.salaNone;
        legend.replaceChildren(
          el("span", { className: "sala-key" }, el("span", { className: "sala-sw sala-sw-on" }), L.salaOn),
          el("span", { className: "sala-key" }, el("span", { className: "sala-sw" }), L.salaOff));
      } else if (view === "clubs") {
        const sizes = {};
        for (const r of rects) if (r.dataset.mp) { const c = figure(r.dataset.mp, 1); sizes[c] = (sizes[c] || 0) + 1; }
        count.textContent = L.salaSeats.replace("{n}", rects.filter((r) => r.dataset.mp).length);
        // by size, largest first: the same order for every club, whoever they are
        legend.replaceChildren(...Object.entries(sizes).sort((a, b) => b[1] - a[1]).map(([c, k]) => {
          const sw = el("span", { className: "sala-sw" });
          sw.style.background = `var(--c-${SAME_CLUB[c] || c}, var(--c-other))`;
          return el("span", { className: "sala-key" }, sw, `${c === "niez." ? L.independents : plan.mps[Object.keys(plan.mps).find((m) => plan.mps[m][1] === c)][2]} ${k}`);
        }));
      } else if (view === "professions") {
        const sizes = {};
        for (const r of rects) if (r.dataset.mp) { const k = figure(r.dataset.mp, 11); sizes[k] = (sizes[k] || 0) + 1; }
        count.textContent = L.salaFieldsNote;
        // largest first; "Inne" and "Brak danych" last
        const last = new Set([plan.fields.length - 2, plan.fields.length - 1]);
        legend.replaceChildren(...Object.entries(sizes).map(([k, n]) => [Number(k), n])
          .sort((a, b) => (last.has(a[0]) - last.has(b[0])) || b[1] - a[1]).map(([k, n]) => {
            const sw = el("span", { className: "sala-sw" });
            sw.style.background = fieldColour(k);
            return el("span", { className: "sala-key" }, sw, `${fieldName(k)} ${n}`);
          }));
      } else if (view === "education") {
        const sizes = {};
        for (const r of rects) if (r.dataset.mp) { const k = eduOf(r.dataset.mp); sizes[k] = (sizes[k] || 0) + 1; }
        count.textContent = eduMode === "level" ? L.salaEducationNote : L.salaStudyNote;
        // the degrees highest first; the fields largest first; not known last
        const order = ([a, x], [b, y]) => (a < 0) - (b < 0) || (eduMode === "field" ? y - x : a - b);
        legend.replaceChildren(...Object.entries(sizes).map(([k, n]) => [Number(k), n]).sort(order).map(([k, n]) => {
          const sw = el("span", { className: "sala-sw" });
          sw.style.background = eduColourOf(k);
          return el("span", { className: "sala-key" }, sw, `${eduNameOf(k)} ${n}`);
        }));
      } else {
        const st = steps[view], show = v[3];
        count.textContent = L.salaRange.replace("{min}", show(st.min)).replace("{max}", show(st.max)).replace("{med}", show(st.median));
        legend.replaceChildren(st.labels
          ? el("span", { className: "sala-key" }, ...st.labels.map((t, k) => el("span", { className: "sala-step" },
            el("span", { className: `sala-sw q q${k + 1}` }), t)))
          : el("span", { className: "sala-key" }, L.salaLess,
            ...[1, 2, 3, 4, 5].map((k) => el("span", { className: `sala-sw q q${k}` })), L.salaMore));
      }
      legend.append(el("span", { className: "sala-src", textContent: L.salaSource }));
      tabs.forEach((t) => t.setAttribute("aria-selected", String(t.dataset.view === view)));
      search.dispatchEvent(new Event("input"));
    };
    const setView = (id) => {
      view = id;
      saveSala({ ...readSala(), view });
      paint();
    };

    // the views as tabs, with arrows to go round them
    const tabs = VIEWS.map(([id, label]) => {
      const t = el("button", { type: "button", className: "sala-tab", role: "tab", textContent: label });
      t.dataset.view = id;
      t.addEventListener("click", () => setView(id));
      return t;
    });
    const turn = (d) => {
      const i = VIEWS.findIndex((x) => x[0] === view);
      setView(VIEWS[(i + d + VIEWS.length) % VIEWS.length][0]);
    };
    const prev = el("button", { type: "button", className: "icon-btn sala-cycle", ariaLabel: L.prev, title: L.prev }, iconSvg(ICON.left, 18));
    const next = el("button", { type: "button", className: "icon-btn sala-cycle", ariaLabel: L.next, title: L.next }, iconSvg(ICON.right, 18));
    prev.addEventListener("click", () => turn(-1));
    next.addEventListener("click", () => turn(1));
    const tabRow = el("div", { className: "sala-tabs", role: "tablist", ariaLabel: L.salaViews }, prev, el("div", { className: "sala-tab-list" }, tabs), next);

    // the education view's switches: level, degree, field of study
    const eduRow = el("div", { className: "sala-chips" });
    eduRow.append(...EDU_MODES.map(([mode, label]) => {
      const b = el("button", { type: "button", className: "toggle-chip sala-chip", textContent: label });
      b.dataset.mode = mode;
      b.addEventListener("click", () => { eduMode = mode; saveSala({ ...readSala(), edu: mode }); paint(); });
      return b;
    }));

    // the reader's topics as switches, in the topics view
    chipsRow.append(...mine.map((id) => {
      const b = el("button", { type: "button", className: "toggle-chip sala-chip", textContent: nameOf(id) });
      b.setAttribute("aria-pressed", "true");
      b.addEventListener("click", () => {
        if (on.has(id) && on.size === 1) return;   // at least one topic stays on
        if (on.has(id)) on.delete(id); else on.add(id);
        b.setAttribute("aria-pressed", String(on.has(id)));
        paint();
      });
      return b;
    }));

    // search: the seats of the MPs whose name matches, or who sit for the town, constituency or
    // voivodeship typed (a town from its first 4 letters), marked; one found: their card
    const search = el("input", { type: "search", className: "sala-search", placeholder: L.salaSearch, ariaLabel: L.salaSearch, autocomplete: "off" });
    const found = el("span", { className: "muted small", ariaLive: "polite" });
    const towns = Object.entries(plan.places || {}).flatMap(([num, names]) => names.map((name) => ({ num: Number(num), name, full: fold(name), words: fold(name).split(/[\s-]+/) })));
    const districtName = Object.fromEntries(Object.values(plan.mps).map((m) => [m[9], m[3]]));
    const placeText = (num) => fold(`${districtName[num] || ""} ${plan.voivodeships?.[num] || ""}`);
    search.addEventListener("input", () => {
      const q = fold(search.value.trim());
      // a whole town's name ("szczecin") is that town only, not the ones it begins (Szczecinek)
      const townsFor = (w) => {
        if (w.length < 4) return [];
        const whole = towns.filter((t) => t.words.includes(w));
        return whole.length ? whole : towns.filter((t) => t.words.some((x) => x.startsWith(w)));
      };
      const words = q.split(/\s+/).filter(Boolean).map((w) => [w, new Set(townsFor(w).map((t) => t.num))]);
      const fits = (m) => words.every(([w, nums]) => fold(m[0]).includes(w) || nums.has(m[9]) || (w.length >= 4 && placeText(m[9]).includes(w)));
      const hits = q.length >= 2 ? rects.filter((r) => r.dataset.mp && fits(plan.mps[r.dataset.mp])) : [];
      svg.classList.toggle("searching", hits.length > 0);
      rects.forEach((r) => r.classList.toggle("match", hits.includes(r)));
      // the town the query names, or else those it begins (as on the MP list)
      const whole = q.length >= 4 ? towns.filter((t) => t.full === q) : [];
      const people = (t) => plan.population?.[t.name] || 0;   // the biggest town first
      const named = (whole.length ? whole : q.length >= 4 ? towns.filter((t) => t.full.startsWith(q))
        .sort((a, b) => people(b) - people(a) || a.name.localeCompare(b.name, "pl")) : []).slice(0, 3);
      found.textContent = q.length >= 2 ? [
        ...named.map((t) => L.salaPlace.replace("{place}", t.name).replace("{n}", t.num).replace("{name}", districtName[t.num] || "")),
        hits.length ? plural(hits.length, L.salaFound).replace("{n}", hits.length) : L.salaNotFound].filter(Boolean).join(" · ") : "";
      if (hits.length === 1) show(hits[0], true);
      else if (pinned) unpin();
    });

    const pageOf = (mp) => {
      const tm = mine.filter((id) => plan.active[id]?.[mp]);
      return `${ROOT}posel/${mp}.html${tm.length ? `?tematy=${tm.join(",")}#w-twoich-tematach` : ""}`;
    };
    let pinned = false;
    const show = (r, pin) => {
      const mp = r.dataset.mp;
      if (!mp) { tip.hidden = true; return; }
      const m = plan.mps[mp];
      const tm = mine.filter((id) => plan.active[id]?.[mp]);
      const v = VIEWS.find((x) => x[0] === view);
      const photo = el("img", { className: "sala-tip-photo", src: `${FOTO}${mp}.jpg`, alt: "", width: 55, height: 68 });
      photo.addEventListener("error", () => { if (!photo.dataset.api) { photo.dataset.api = "1"; photo.src = home.dataset.photo.replace("{id}", mp); } else photo.remove(); });
      const lines = [el("strong", { textContent: m[0] }),
        el("span", { className: "muted", textContent: [m[1] === "niez." ? L.independent : m[2], m[3] && `${L.district} ${m[3]}`].filter(Boolean).join(" · ") })];
      if (v[2] !== undefined) lines.push(el("span", { className: "sala-tip-fig", textContent: `${v[1]}: ${v[3](m[v[2]])}${view === "rebels" ? ` (${m[7]})` : ""}` }));
      if (view === "professions") lines.push(el("span", { className: "sala-tip-fig", textContent: `${L.salaProfession}: ${m[10] || L.salaNoProfession}` }));
      if (view === "education") {
        lines.push(el("span", { className: "sala-tip-fig", textContent: `${L.salaEducation}: ${eduName(m[12])}` }));
        if (m[14] >= 0) lines.push(el("span", { className: "sala-tip-fig", textContent: [L.salaDegrees?.[plan.degrees[m[14]]] || plan.degrees[m[14]],
          m[15] >= 0 ? (L.salaStudy?.[plan.study_fields[m[15]]] || plan.study_fields[m[15]]) : null].filter(Boolean).join(" · ") }));
      }
      if (tm.length) lines.push(el("span", { className: "sala-tip-topics", textContent: `${L.salaWorks}: ${tm.map(nameOf).join(", ")}` }));
      if (pin) lines.push(link(pageOf(mp), `${L.profile} →`));
      // a card opened by a tap or the search has its own close button
      const close = pin && el("button", { type: "button", className: "icon-btn sala-tip-close", ariaLabel: L.salaClose, title: L.salaClose }, iconSvg(ICON.close, 16));
      if (close) close.addEventListener("click", (e) => { e.stopPropagation(); unpin(); });
      tip.replaceChildren(photo, el("div", { className: "sala-tip-text" }, lines), ...(close ? [close] : []));
      tip.classList.toggle("pinned", pin);
      const b = r.getBoundingClientRect(), host = wrap.getBoundingClientRect();
      tip.hidden = false;
      const left = Math.min(Math.max(8 + wrap.scrollLeft, b.left - host.left + wrap.scrollLeft + b.width / 2 - tip.offsetWidth / 2),
        wrap.scrollLeft + host.width - tip.offsetWidth - 8);
      tip.style.left = `${left}px`;
      // above the seat, or below it when the front rows leave no room above
      const above = b.top - host.top - tip.offsetHeight - 10;
      tip.style.top = `${above >= 0 ? above : b.bottom - host.top + 10}px`;
      rects.forEach((x) => x.classList.toggle("hover", x === r));
      pinned = pin;
      shown = r;
    };
    let shown = null;
    const unpin = () => {
      tip.hidden = true;
      pinned = false;
      shown = null;
      rects.forEach((x) => x.classList.remove("hover"));
    };
    let touch = false;
    // with a mouse the card follows the pointer: on a seat it shows, anywhere else (between the
    // seats, off the plan) it goes; a card opened by a tap or the search stays until dismissed
    const hide = () => {
      if (pinned) return;
      tip.hidden = true;
      rects.forEach((x) => x.classList.remove("hover"));
    };
    // the whole page watches the pointer (not only the plan, whose leave events some browsers
    // and touchpads do not send reliably): over a seat its card, over anything else none
    let over = null;
    document.addEventListener("pointermove", (e) => {
      if (e.pointerType === "touch") return;
      const seat = e.target?.closest?.(".sala-plan rect[data-mp]") || null;
      if (seat === over) return;
      over = seat;
      if (seat) show(seat, false);
      else hide();
    }, { passive: true });
    document.addEventListener("mouseleave", () => { over = null; hide(); });
    window.addEventListener("scroll", () => { over = null; hide(); }, { passive: true });
    svg.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; });
    // a tap on a seat opens its card; on the same seat again, between the seats or anywhere
    // else on the page it closes (as does the card's × and Escape)
    svg.addEventListener("click", (e) => {
      const mp = e.target.dataset?.mp;
      if (!mp) { if (pinned) unpin(); return; }
      if (!touch) location.href = pageOf(mp);
      else if (pinned && shown === e.target) unpin();
      else show(e.target, true);
    });
    document.addEventListener("click", (e) => { if (pinned && !wrap.contains(e.target) && !search.contains(e.target)) unpin(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pinned) unpin(); });

    const wrap = el("div", { className: "sala-wrap" }, svg, tip);
    const body = el("div", { className: "sala-body", id: "sala-body" }, tabRow,
      el("div", { className: "sala-head" }, chipsRow, eduRow, count),
      el("div", { className: "sala-find" }, search, found),
      wrap, legend);
    const toggle = el("button", { type: "button", className: "sala-toggle" },
      el("span", { textContent: L.salaTitle }), el("span", { className: "sala-toggle-count" }));
    toggle.setAttribute("aria-controls", "sala-body");
    let open = saved.open !== false;
    const set = (vOpen) => {
      open = vOpen;
      body.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.lastChild.textContent = open ? "" : count.textContent;
    };
    toggle.addEventListener("click", () => {
      set(!open);
      saveSala({ ...readSala(), open });
      if (open) requestAnimationFrame(() => { wrap.scrollLeft = (wrap.scrollWidth - wrap.clientWidth) / 2; });
    });
    paint();
    set(open);
    box.replaceChildren(toggle, body);
    // on a phone the plan is wider than the screen (seats big enough to tap): start at the middle
    requestAnimationFrame(() => { wrap.scrollLeft = (wrap.scrollWidth - wrap.clientWidth) / 2; });
  };

  // the home page: one MP from each club (a different one on each visit, clubs in a new
  // order), three at a time in a row that scrolls, and a link to all of them
  const mps = () => {
    const picked = rotate(mpPools(data, state.ids));
    const body = [el("p", { className: "muted", textContent: L.mpsText })];
    if (!picked.length) {
      body.push(el("p", { textContent: L.mpsNone }));
      return section("poslowie-tematy", L.mpsTitle, body);
    }
    const track = el("ul", { className: "mp-cards mp-track", tabIndex: 0 }, picked.map(mpCard));
    track.setAttribute("aria-label", L.mpsTitle);
    const prev = el("button", { type: "button", className: "icon-btn mp-nav", ariaLabel: L.prev, title: L.prev }, svg(ICON.left, 18));
    const next = el("button", { type: "button", className: "icon-btn mp-nav", ariaLabel: L.next, title: L.next }, svg(ICON.right, 18));
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const step = (dir) => track.scrollBy({ left: dir * track.clientWidth, behavior: reduced ? "auto" : "smooth" });
    prev.addEventListener("click", () => step(-1));
    next.addEventListener("click", () => step(1));
    const ends = () => {
      prev.disabled = track.scrollLeft <= 2;
      next.disabled = track.scrollLeft + track.clientWidth >= track.scrollWidth - 2;
    };
    track.addEventListener("scroll", ends, { passive: true });
    new ResizeObserver(ends).observe(track);
    body.push(el("div", { className: "mp-carousel" }, track),
      el("div", { className: "mp-carousel-foot" }, el("span", { className: "mp-navs" }, prev, next),
        link(`${ROOT}poslowie-dla-ciebie.html`, `${L.allMps} (${Object.values(mpPools(data, state.ids)).flat().length}) →`, false, { className: "btn2" })));
    requestAnimationFrame(ends);
    return section("poslowie-tematy", L.mpsTitle, body);
  };

  // poslowie-dla-ciebie.html: every club's best three in the reader's topics, three to a row,
  // the clubs and each club's three in a new order on every visit
  const mpsAll = () => {
    const pools = mpPools(data, state.ids);
    const rows = shuffle(Object.values(pools)).flatMap((p) => shuffle(p));
    if (!rows.length) return [el("p", { textContent: L.mpsNone })];
    return [el("p", { className: "muted", textContent: L.mpsAllText }), el("ul", { className: "mp-cards mp-grid" }, rows.map(mpCard))];
  };

  const skipped = (focus) => {
    const b = el("button", { type: "button", className: "btn2", textContent: L.pick });
    b.addEventListener("click", () => showForm([]));
    const note = el("div", { className: "card interests-note skipped" }, el("p", { textContent: L.skippedText }), b);
    home.replaceChildren(note, ...(PAGE === "home" ? [hallBox()] : []), ...placeholders());
    home.hidden = false;
    if (focus) focusSoon(note);
  };

  function show({ saved = false, focus = false } = {}) {
    if (state?.ids?.length) personal({ saved, focus });
    else if (state?.skipped) skipped(focus);
    else showForm([], false);
  }
  show();
})();
