// @ts-check
// The plan page (templates/timetable.html, sejmomat/plan.py): the sitting's rows with what changes by the hour. On the
// sitting's days the votes come from the Sejm's API (votings/<sitting>; a vote's title starts "Pkt. N"): per point their
// number, hours and the last one's result as a small bar; per block of votes when it began against the plan and how many
// votes it held; the delay (from 10 minutes) as one sentence; the slot planned for now (Warsaw time) and the item of the
// last vote. Only what the data says: the API names no item under discussion now, so "now" is the plan's, never a fact.
// Besides: the stage of the sitting, the countdown, the reader's topics (localStorage "sejmomat-interests", matched with
// dane/zainteresowania.json), the filters, the day tabs on a phone, a point's link and calendar file. The rules are plain
// functions, exported for Node at the end (tests/plan.test.js).

/** @typedef {{ votingNumber: number, date: string, title?: string, yes?: number, no?: number, abstain?: number }} Vote */
/** @typedef {{ n: number, first: string, last: string, lastVote: Vote }} PointVotes */

const LATE_FROM = 10;       // minutes after the plan from which a block's delay is said
const RUN_GAP = 30;         // minutes between votes that still belong to one block
const BLOCK_WINDOW = 60;    // minutes after a block's planned end in which its first vote may come

/** @param {string} hm "09:30" */
const mins = (hm) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3, 5));

/** @param {Vote} v the point a vote is on, from its title ("Pkt. 18 …") */
const pointOf = (v) => (v.title || "").match(/^\s*Pkt\.?\s*(\d+)/)?.[1];

/** @param {Vote[]} votes @returns {Map<string, PointVotes>} */
const byPoint = (votes) => {
  /** @type {Map<string, PointVotes>} */
  const out = new Map();
  for (const v of [...votes].sort((a, b) => a.votingNumber - b.votingNumber)) {
    const p = pointOf(v);
    if (!p) continue;
    const row = out.get(p) || { n: 0, first: v.date, last: v.date, lastVote: v };
    row.n += 1;
    row.last = v.date;
    row.lastVote = v;
    out.set(p, row);
  }
  return out;
};

/**
 * The run of votes a planned block of votes began with: the first vote of the day at or after its planned start (and no
 * later than an hour after its planned end), then those that follow within RUN_GAP minutes of each other.
 * @param {Vote[]} votes @param {string} day "2026-12-18" @param {string} from "15:30" @param {string} to "17:00"
 * @returns {{ first: string, last: string, n: number, late: number } | null}
 */
const blockRun = (votes, day, from, to) => {
  const vs = votes.filter((v) => v.date.slice(0, 10) === day && v.date.slice(11, 16) >= from).sort((a, b) => a.date.localeCompare(b.date));
  if (!vs.length || mins(vs[0].date.slice(11, 16)) > mins(to) + BLOCK_WINDOW) return null;
  const run = [vs[0]];
  for (const v of vs.slice(1)) {
    if (mins(v.date.slice(11, 16)) - mins(run[run.length - 1].date.slice(11, 16)) > RUN_GAP) break;
    run.push(v);
  }
  const first = run[0].date.slice(11, 16);
  return { first, last: run[run.length - 1].date.slice(11, 16), n: run.length, late: mins(first) - mins(from) };
};

/**
 * "past", "now" or "next" for a slot against a Warsaw time (ISO to the minute)
 * @param {string} start @param {string} end @param {string} now
 */
const phaseOf = (start, end, now) => (end <= now ? "past" : start <= now ? "now" : "next");

/** days from one Warsaw day to another */
const daysBetween = (/** @type {string} */ a, /** @type {string} */ b) => Math.round((Date.parse(`${b}T12:00:00Z`) - Date.parse(`${a}T12:00:00Z`)) / 86400000);

/** @param {string} s a calendar TEXT value */
const icsText = (s) => s.replace(/[\x00-\x09\x0b-\x1f\x7f]/g, "").replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");

/**
 * One event as an iCalendar file; start and end already UTC ("20261218T143000Z").
 * @param {string} uid @param {string} start @param {string} end @param {string} summary @param {string} url @param {string} stamp
 */
const icsFile = (uid, start, end, summary, url, stamp) => [
  "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sejmomat//sejmomat.pl//PL", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "BEGIN:VEVENT",
  `UID:${uid}`, `DTSTAMP:${stamp}`, `DTSTART:${start}`, `DTEND:${end}`, `SUMMARY:${icsText(summary)}`, `URL:${url}`,
  "LOCATION:Sejm RP\\, Warszawa", "END:VEVENT", "END:VCALENDAR", ""].join("\r\n");

if (typeof module !== "undefined" && module.exports) {
  module.exports = { mins, pointOf, byPoint, blockRun, phaseOf, daysBetween, icsText, icsFile, LATE_FROM };
} else if (typeof document !== "undefined") {
  (() => {
    const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-plan]"));
    if (!box) return;
    const el = SM.el;   // static/sm.js
    /** @type {Record<string, any>} */
    const L = JSON.parse(box.dataset.labels || "{}");
    const dates = (box.dataset.dates || "").split(",").filter(Boolean);
    const first = box.dataset.first || "";
    const last = box.dataset.last || "";
    const total = Number(box.dataset.total) || 0;
    const lang = document.documentElement.lang === "en" ? "en" : "pl";
    const warsaw = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date()).replace(" ", "T");
    const $ = (/** @type {string} */ sel, /** @type {ParentNode} */ root = box) => /** @type {HTMLElement | null} */ (root.querySelector(sel));
    const $$ = (/** @type {string} */ sel, /** @type {ParentNode} */ root = box) => /** @type {HTMLElement[]} */ ([...root.querySelectorAll(sel)]);
    const rows = $$(".pl-row");
    const days = $$(".pl-day");
    /** @type {Vote[]} */
    let votes = [];

    // ---- the page keeps the header's height for what sticks under it
    const top = $(".top", document.body);
    const sync = () => document.documentElement.style.setProperty("--plan-top", `${top ? Math.round(top.getBoundingClientRect().height) : 0}px`);
    sync();
    addEventListener("resize", sync);

    // ---- stage, sentence and the slot planned for now
    const stages = $$("[data-plan-stages] li");
    const when = $("[data-plan-when]");
    const staticWhen = when ? when.textContent || "" : "";
    const tbar = $("[data-plan-tbar]");
    /** @type {HTMLElement | null} */
    let nowRow = null;

    const refreshClock = () => {
      const now = warsaw();
      const day = now.slice(0, 10);
      const sittingDay = dates.includes(day);
      const ended = day > dates[dates.length - 1] || (day === dates[dates.length - 1] && !!last && now >= last);
      nowRow = null;
      for (const r of rows) {
        const s = r.dataset.start, e = r.dataset.end;
        if (!s || !e) continue;
        const ph = sittingDay ? phaseOf(s, e, now) : "";
        r.classList.toggle("is-now", ph === "now");
        r.classList.toggle("is-past", ph === "past");
        const tag = $(".pl-now-tag", r);
        if (tag) tag.hidden = ph !== "now";
        if (ph === "now" && !nowRow) nowRow = r;
      }
      for (const d of days) {
        const ds = $$(".pl-row[data-end]", d);
        const done = sittingDay && ds.length > 0 && ds.every((r) => (r.dataset.end || "") <= now);
        if (done !== d.classList.contains("is-done")) {
          d.classList.toggle("is-done", done);
          if (done) d.classList.remove("is-open");
        }
        const h = $("h2", d);
        if (h) {
          h.tabIndex = done ? 0 : -1;
          h.setAttribute("aria-expanded", done ? String(d.classList.contains("is-open")) : "true");
        }
      }
      const started = sittingDay && (!first || now >= first);
      const cur = ended ? 3 : started ? 2 : first ? 1 : 0;
      stages.forEach((li, i) => {
        li.classList.toggle("done", i < cur);
        li.classList.toggle("on", i === cur);
      });
      const live = $(".plan-live");
      if (live) live.classList.toggle("is-live", started && !ended && (!last || now <= last));
      return { now, day, sittingDay, started, ended };
    };

    /** the sentence under the title; the countdown before the start, the day and the last vote during it */
    const renderWhen = (/** @type {ReturnType<typeof refreshClock>} */ c, /** @type {Map<string, PointVotes>} */ by) => {
      if (!when) return;
      if (c.ended) {
        when.textContent = L.ended;
        return;
      }
      if (!c.started) {
        const d = daysBetween(c.day, dates[0]);
        const cd = d <= 0 ? L.today : d === 1 ? L.tomorrow : SM.fill(SM.plural(d, L.inDays), { n: d });
        when.textContent = d >= 0 ? `${staticWhen.replace(/\.$/, "")}, ${cd}.` : staticWhen;
        return;
      }
      const parts = [SM.fill(L.under, { d: dates.indexOf(c.day) + 1, n: dates.length, hour: c.now.slice(11, 16) })];
      if (votes.length) {
        const lv = votes[votes.length - 1];
        const lp = pointOf(lv);
        parts.push(SM.fill(lp ? L.lastVote : L.lastVoteHour, { hour: lv.date.slice(11, 16), p: lp || "" }));
      } else if (by.size === 0) {
        parts.push(L.noVote);
      }
      const p = nowRow && (nowRow.dataset.points || "").split(",")[0];
      parts.push(p && !nowRow?.hasAttribute("data-vote") ? SM.fill(L.byPlan, { p }) : L.byPlanNone);
      when.textContent = parts.join(" ");
    };

    // ---- votes
    const hh = (/** @type {string} */ d) => d.slice(11, 16);
    const renderVotes = (/** @type {ReturnType<typeof refreshClock>} */ c) => {
      const by = byPoint(votes);
      const lastV = votes.length ? votes[votes.length - 1] : null;
      const lastPoint = lastV ? pointOf(lastV) : undefined;
      // the points the page names
      const points = new Set(rows.flatMap((r) => (r.dataset.points || "").split(",").filter(Boolean)));
      const k = [...points].filter((p) => by.has(p)).length;
      const sum = $("[data-plan-summary]");
      if (sum) {
        sum.hidden = !c.sittingDay;
        const t = $("[data-plan-summary-text]", sum);
        if (t) t.textContent = votes.length ? SM.fill(L.summary, { k, n: total }) : L.noVote;
        const bar = $("[data-plan-bar]", sum);
        if (bar) bar.style.width = `${(k / Math.max(total, 1)) * 100}%`;
      }
      /** @type {ReturnType<typeof blockRun>} */
      let latest = null;
      let latestPlan = "";
      for (const r of rows) {
        const cell = $("[data-pl-votes]", r);
        if (!cell) continue;
        cell.replaceChildren();
        const lastTag = $(".pl-last-tag", r);
        if (lastTag) lastTag.hidden = true;
        if (!c.sittingDay) continue;
        if (r.hasAttribute("data-vote")) {
          const s = r.dataset.start || "", e = r.dataset.end || "";
          const run = blockRun(votes, s.slice(0, 10), s.slice(11, 16), e.slice(11, 16));
          if (!run) continue;
          if (!latest || run.last >= latest.last) { latest = run; latestPlan = s.slice(11, 16); }
          cell.append(el("span", {}, SM.fill(L.from, { hour: run.first, plan: s.slice(11, 16) })),
            run.late >= LATE_FROM ? el("b", { className: "pl-late" }, SM.fill(L.lateMin, { min: run.late })) : "",
            el("span", { className: "muted" }, `${SM.count(run.n, L.votes)}, ${SM.fill(L.last, { hour: run.last })}`));
          continue;
        }
        if (r.hasAttribute("data-cd")) continue;
        const ps = (r.dataset.points || "").split(",").filter(Boolean);
        const got = ps.length === 1 && r.id ? by.get(ps[0]) : null;
        if (!got) continue;
        const v = got.lastVote;
        const y = v.yes || 0, n = v.no || 0, a = v.abstain || 0, all = Math.max(y + n + a, 1);
        cell.append(el("span", {}, SM.count(got.n, L.votes), el("span", { className: "muted" }, ` · ${hh(got.first)}${hh(got.last) !== hh(got.first) ? `–${hh(got.last)}` : ""}`)),
          el("span", { className: "pl-rb", title: SM.fill(L.voteTitle, { y, n, a }) },
            ...[["y", y], ["a", a], ["n", n]].map(([k, c]) => {
              const seg = el("i", { className: String(k) });
              seg.style.width = `${(Number(c) * 100) / all}%`;
              return seg;
            })),
          el("span", { className: "muted pl-rbn" }, SM.fill(L.counts, { y, n, a })));
        if (lastTag && ps[0] === lastPoint) lastTag.hidden = false;
      }
      // the delay of the latest block of votes
      const delay = $("[data-plan-delay]");
      if (delay) {
        const l = /** @type {NonNullable<ReturnType<typeof blockRun>>} */ (latest);
        const show = !!latest && l.late >= LATE_FROM;
        delay.hidden = !show;
        if (show) {
          const gone = mins(warsaw().slice(11, 16)) - mins(l.last);
          delay.textContent = `${SM.fill(L.late, { hour: l.first, min: l.late, plan: latestPlan })} ${gone <= 20 ? L.lateOn : SM.fill(L.lateOff, { hour: l.last })}`;
        }
      }
      // the bar: the slot planned for now and the last vote
      if (tbar) {
        const on = c.sittingDay && c.started && !c.ended;
        tbar.hidden = !on;
        const t = $("[data-plan-tbar-text]", tbar);
        const p = nowRow && !nowRow.hasAttribute("data-vote") && !nowRow.hasAttribute("data-brk") ? (nowRow.dataset.points || "").split(",")[0] : "";
        if (t) t.textContent = !p ? L.tbarBreak : lastV ? SM.fill(lastPoint ? L.tbar : L.tbarHour, { p, hour: hh(lastV.date), v: lastPoint || "" }) : SM.fill(L.tbarNoVote, { p });
      }
      renderWhen(c, by);
    };

    const update = async () => {
      const c = refreshClock();
      if (!c.sittingDay) {
        renderVotes(c);
        return;
      }
      try {
        const r = await fetch(box.dataset.api || "", { cache: "no-store" });
        if (r.ok) votes = (await r.json()).sort((/** @type {Vote} */ a, /** @type {Vote} */ b) => a.votingNumber - b.votingNumber);
      } catch {
        // offline: what the page has
      }
      renderVotes(refreshClock());
    };
    update();
    setInterval(() => document.visibilityState === "visible" && update(), 60 * 1000);
    $("[data-plan-tonow]")?.addEventListener("click", (e) => {
      e.preventDefault();
      if (nowRow) nowRow.scrollIntoView({ block: "center", behavior: "smooth" });
    });

    // ---- a day that is over folds to its heading
    for (const d of days) {
      const h = $("h2", d);
      if (!h) continue;
      const toggle = () => {
        if (!d.classList.contains("is-done")) return;
        d.classList.toggle("is-open");
        h.setAttribute("aria-expanded", String(d.classList.contains("is-open")));
      };
      h.addEventListener("click", toggle);
      h.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggle();
        }
      });
    }

    // ---- the filters
    const filters = $("[data-plan-filters]");
    const st = { group: "", q: "", nobreak: false };
    const apply = () => {
      const q = SM.fold(st.q.trim());
      let shown = 0;
      for (const r of rows) {
        const g = r.dataset.group || "";
        const ok = (!st.group || g === st.group) && !(st.nobreak && g === "przerwa") && (!q || SM.fold(r.dataset.text || "").includes(q));
        r.hidden = !ok;
        if (ok) shown += 1;
      }
      for (const d of days) d.hidden = !$$(".pl-row", d).some((r) => !r.hidden);
      const empty = $("[data-plan-empty]");
      if (empty) empty.hidden = shown > 0;
    };
    if (filters) {
      filters.hidden = false;
      for (const b of $$("[data-pl-group]", filters)) {
        b.addEventListener("click", () => {
          st.group = b.dataset.plGroup || "";
          $$("[data-pl-group]", filters).forEach((x) => x.classList.toggle("is-on", x === b));
          apply();
        });
      }
      $("[data-pl-search]", filters)?.addEventListener("input", (e) => {
        st.q = /** @type {HTMLInputElement} */ (e.target).value;
        apply();
      });
      $("[data-pl-nobreak]", filters)?.addEventListener("change", (e) => {
        st.nobreak = /** @type {HTMLInputElement} */ (e.target).checked;
        apply();
      });
    }

    // ---- the reader's topics (home page's choice, kept in this browser)
    (async () => {
      let ids = [];
      try {
        ids = JSON.parse(localStorage.getItem("sejmomat-interests") || "null")?.ids || [];
      } catch {
        return;
      }
      if (!ids.length || !box.dataset.interests) return;
      let d;
      try {
        d = await SM.json(box.dataset.interests);
      } catch {
        return;
      }
      /** @type {Record<string, string>} */
      const names = Object.fromEntries((d.interests || []).map((/** @type {any} */ i) => [i.id, lang === "en" ? i.en || i.pl : i.pl]));
      /** @type {Map<string, string[]>} */
      const mine = new Map();
      for (const e of d.events || []) {
        if (e.k !== "agenda" || !e.root) continue;
        const hit = Object.keys(e.m || {}).filter((id) => ids.includes(id));
        if (hit.length) mine.set(String(e.root), hit);
      }
      let count = 0;
      for (const r of rows) {
        const hit = mine.get(r.dataset.root || "");
        if (!hit) continue;
        count += 1;
        r.classList.add("is-mine");
        const t = $(".pl-topic", r);
        if (t) {
          t.hidden = false;
          t.textContent = SM.fill(L.topic, { name: hit.map((id) => names[id] || id).join(", ") });
        }
      }
      const note = $("[data-plan-mine]");
      if (note && count) {
        note.hidden = false;
        note.textContent = SM.fill(SM.plural(count, L.mine), { n: count });
      }
    })();

    // ---- the days as tabs on a phone, one day at a time
    const tabs = $("[data-plan-tabs]");
    const mq = matchMedia("(max-width: 40em)");
    let tab = "";
    const applyTabs = () => {
      if (!tabs || days.length < 2) return;
      const on = mq.matches;
      tabs.hidden = !on;
      if (!tab) tab = days.find((d) => d.dataset.day === warsaw().slice(0, 10))?.dataset.day || days[0].dataset.day || "";
      for (const d of days) d.classList.toggle("is-off", on && d.dataset.day !== tab);
      for (const a of $$("[data-pl-tab]", tabs)) a.setAttribute("aria-current", String(a.dataset.plTab === tab));
    };
    tabs?.addEventListener("click", (e) => {
      const a = /** @type {HTMLElement} */ (e.target).closest("[data-pl-tab]");
      if (!a) return;
      e.preventDefault();
      tab = /** @type {HTMLElement} */ (a).dataset.plTab || tab;
      applyTabs();
    });
    mq.addEventListener("change", applyTabs);
    applyTabs();

    // ---- a point by its address opens
    const toHash = () => {
      const t = location.hash.length > 1 ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
      if (!t || !box.contains(t)) return;
      const day = t.closest(".pl-day");
      if (day instanceof HTMLElement && day.dataset.day && day.classList.contains("is-off")) {
        tab = day.dataset.day;
        applyTabs();
      }
      if (t instanceof HTMLDetailsElement) t.open = true;
      t.scrollIntoView({ block: "start" });
    };
    addEventListener("hashchange", toHash);
    toHash();

    // ---- a point's address and calendar file
    box.addEventListener("click", (e) => {
      const target = /** @type {HTMLElement} */ (e.target);
      const lk = target.closest("[data-pl-link]");
      if (lk instanceof HTMLElement) {
        const url = `${location.origin}${location.pathname}#${lk.dataset.plLink}`;
        const old = lk.textContent;
        const done = () => {
          lk.textContent = L.copied;
          setTimeout(() => { lk.textContent = old; }, 1600);
        };
        if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, () => { location.hash = lk.dataset.plLink || ""; });
        else location.hash = lk.dataset.plLink || "";
        return;
      }
      const ics = target.closest("[data-pl-ics]");
      if (ics) {
        const r = /** @type {HTMLElement} */ (ics.closest(".pl-row"));
        if (!r || !r.dataset.icsStart) return;
        const name = ($(".pl-name", r)?.textContent || "").trim();
        const p = (r.dataset.points || "").split(",")[0];
        const url = `${location.origin}${location.pathname}${r.id ? `#${r.id}` : ""}`;
        const stamp = new Date().toISOString().replace(/[-:]|\.\d+/g, "");
        const text = icsFile(`plan-${box.dataset.number}-${r.dataset.start}@sejmomat.pl`, r.dataset.icsStart, r.dataset.icsEnd || r.dataset.icsStart,
          SM.fill(L.icsSummary, { number: box.dataset.number || "", what: p ? `${p}. ${name}` : name }), url, stamp);
        const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/calendar" })), download: `punkt-${p || "plan"}.ics` });
        document.body.append(a);
        a.click();
        a.remove();
      }
    });
  })();
}
