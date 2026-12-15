// Click a <th data-sort> to sort its table; numeric cells use data-v. The
// header's text goes into a button so the keyboard can sort too, and
// aria-sort tells screen readers which column the rows follow. Text in Polish
// alphabetical order (comparing codes put Ł, Ś and Ż after Z), numbers in it by value.
const sortText = new Intl.Collator("pl", { sensitivity: "base", numeric: true }).compare;
document.querySelectorAll("th[data-sort]").forEach((th) => {
  const btn = Object.assign(document.createElement("button"), { type: "button", className: "sort-btn" });
  btn.append(...th.childNodes);
  th.append(btn);
  btn.addEventListener("click", () => {
    const table = th.closest("table");
    const idx = [...th.parentNode.children].indexOf(th);
    const body = table.tBodies[0];
    const asc = th.dataset.dir !== "asc";
    th.dataset.dir = asc ? "asc" : "desc";
    for (const other of th.parentNode.querySelectorAll("th[aria-sort]")) other.removeAttribute("aria-sort");
    th.setAttribute("aria-sort", asc ? "ascending" : "descending");
    const key = (tr) => {
      const td = tr.children[idx];
      const v = td.dataset.v ?? td.textContent.trim();
      return th.dataset.sort === "num" ? parseFloat(v) || 0 : v;
    };
    const rows = [...body.rows].sort((a, b) => {
      const x = key(a), y = key(b);
      return (typeof x === "number" ? x - y : sortText(x, y)) * (asc ? 1 : -1);
    });
    rows.forEach((r) => body.appendChild(r));
  });
});

// Club rows on a voting page expand to the named votes of that club. The
// ballots live in one JSON file per sitting (shared by both languages) and
// are loaded on first use; the whole row is clickable.
const clubsTable = document.querySelector(".clubs-table");
if (clubsTable) {
  const { ballots, mps, vote, root } = clubsTable.dataset;
  const labels = JSON.parse(clubsTable.dataset.labels);
  let data = null;
  const json = (url) => fetch(url).then((r) => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  });
  // a failed load is forgotten, so the next try fetches again
  const load = () =>
    data ??= Promise.all([json(ballots), json(mps)]).catch((e) => { data = null; throw e; });

  const el = (tag, props = {}, children = []) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };

  const fill = async (tr, cell) => {
    const [byVote, names] = await load();
    const groups = byVote[vote]?.[tr.dataset.club] ?? {};
    const rebels = new Set(tr.dataset.rebels.split(",").filter(Boolean).map(Number));
    // those who did not vote, split: away ("nieobecni") and in the hall without voting, the first also
    // when a club has none in the hall (data-hall, from the build; a page built before it has no such
    // attribute and lists them together as before)
    const split = "hall" in tr.dataset && labels.absent;
    const set = (k) => new Set((tr.dataset[k] || "").split(",").filter(Boolean).map(Number));
    const hall = set("hall"), left = set("left");   // left: voted earlier in the block, then no more
    const lists = [];
    for (const code of ["Y", "N", "A", "X"]) {
      const ids = groups[code];
      if (!ids?.length) continue;
      if (code === "X" && split) {
        const away = ids.filter((id) => !hall.has(id) && !left.has(id)), there = ids.filter((id) => hall.has(id));
        const gone = ids.filter((id) => left.has(id));
        if (away.length) lists.push([code, labels.absent, away, {}]);
        if (gone.length && labels.left) lists.push([code, labels.left, gone, { className: "left-hall", title: labels.leftTip }]);
        if (there.length) lists.push([code, labels.hall, there, { className: "in-hall", title: labels.hallTip }]);
      } else lists.push([code, labels[code], ids, {}]);
    }
    for (const [code, label, ids, extra] of lists) {
      const items = ids.map((id) => el("li", rebels.has(id) ? { className: "rebel", title: labels.rebel } : extra, [
        el("a", { href: `${root}posel/${id}.html`, textContent: names[id] ?? `#${id}` }),
      ]));
      cell.append(el("div", {}, [
        el("p", { className: `v-${code}` }, [el("strong", { textContent: label }), ` (${ids.length})`]),
        el("ul", {}, items),
      ]));
    }
  };

  // Fill a club's names once; while loading the cell holds a note, so a
  // quick close and reopen does not start a second fill. On failure the note
  // says so and offers another try.
  const show = (tr, cell) => {
    cell.replaceChildren(el("p", { className: "muted", textContent: T.loading }));
    fill(tr, cell).then(() => cell.firstChild.remove(), () => {
      const retry = el("button", { type: "button", className: "link-btn", textContent: T.retry });
      retry.addEventListener("click", () => show(tr, cell));
      cell.replaceChildren(el("p", { className: "muted", role: "alert" }, [`${T.namesFailed} `, retry]));
    });
  };

  clubsTable.querySelectorAll(".club-row").forEach((tr) => {
    const btn = tr.querySelector(".club-toggle");
    const row = document.getElementById(btn.getAttribute("aria-controls"));
    const cell = row.querySelector(".name-cols");
    tr.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", String(open));
      row.hidden = !open;
      if (open && !cell.childElementCount) show(tr, cell);
    });
  });
}

// Amendment lists (adopted-amendments page, per-proposer pages): filter rows
// by proposer, outcome, committee recommendation and free text.
const amendTable = document.querySelector("#adopted-table, #amend-table");
if (amendTable) {
  const by = (id) => document.getElementById(id);
  const proposer = by("proposer-filter"), status = by("status-filter");
  const against = by("against-filter"), text = by("text-filter"), count = by("filter-count");
  const rows = [...amendTable.rows];
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l");
  const apply = () => {
    const who = proposer?.value, outcome = status?.value, q = text ? fold(text.value.trim()) : "";
    let shown = 0;
    for (const tr of rows) {
      tr._text ??= q ? fold(tr.textContent) : undefined;
      const hide =
        (who && !(tr.dataset.proposer || "").split("|").includes(who)) ||
        (outcome && tr.dataset.outcome !== outcome) ||
        (against?.checked && tr.dataset.against !== "1") ||
        (q && !tr._text.includes(q));
      tr.hidden = Boolean(hide);
      if (!hide) shown++;
    }
    if (count) count.textContent = `${shown} / ${rows.length}`;
  };
  for (const el of [proposer, status, against]) el?.addEventListener("change", apply);
  text?.addEventListener("input", apply);
  apply();
}

// Towns by constituency (sejmomat/places.py): which constituencies a typed word names, from
// its first 4 letters on ("toru" for Toruń, "sacz" for Nowy Sącz), and the places it names.
const placeIndex = (places, fold, population) => {
  const entries = Object.entries(places || {}).flatMap(([num, names]) => names.map((name) => ({ num, name, words: fold(name).split(/[\s-]+/), full: fold(name) })));
  const people = (e) => (population || {})[e.name] || 0;
  return {
    // a whole town's name ("szczecin") is that town only, not the ones it begins (Szczecinek)
    districts: (w) => {
      if (w.length < 4) return new Set();
      const whole = entries.filter((e) => e.words.includes(w));
      return new Set((whole.length ? whole : entries.filter((e) => e.words.some((x) => x.startsWith(w)))).map((e) => e.num));
    },
    // the town the whole query names, or else those it begins, the biggest first
    named: (q) => {
      if (q.length < 4) return [];
      const whole = entries.filter((e) => e.full === q);
      return whole.length ? whole : entries.filter((e) => e.full.startsWith(q))
        .sort((a, b) => people(b) - people(a) || a.name.localeCompare(b.name, "pl"));
    },
  };
};

// MP list: search by name, town, constituency or club, and filters. The choice is
// kept in the address (?q=…&klub=…), so a filtered list can be linked to.
const mpTable = document.getElementById("mp-table");
if (mpTable) {
  const form = document.getElementById("mp-filters");
  const fields = [...form.querySelectorAll("[name]")];
  const count = document.getElementById("mp-count");
  const rows = [...mpTable.tBodies[0].rows];
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l");
  // names and clubs match anywhere; the constituency and voivodeship from a word's start ("opol": not małopolskie)
  for (const tr of rows) {
    tr._text = fold(tr.dataset.text);
    tr._place = fold(`${tr.dataset.place || ""} ${tr.dataset.voiv || ""}`).split(/[\s-]+/).filter(Boolean);
  }
  const voivodeships = [...new Set(rows.map((tr) => tr.dataset.voiv).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pl"));
  const places = placeIndex(JSON.parse(form.dataset.places || "{}"), fold, JSON.parse(form.dataset.population || "{}"));
  const districtNames = JSON.parse(form.dataset.districtNames || "{}");
  const placeNote = document.getElementById("mp-place");
  const value = (name) => {
    const el = form.querySelector(`[name="${name}"]`);
    return el.type === "checkbox" ? (el.checked ? el.value : "") : el.value.trim();
  };
  const apply = () => {
    const q = fold(value("q")), club = value("klub"), district = value("okreg"), active = value("mandat"), moved = value("zmiany");
    // a word matches an MP by name, constituency, voivodeship or club, or by a town of their constituency
    const words = q.split(/\s+/).filter(Boolean).map((w) => [w, places.districts(w)]);
    let shown = 0;
    for (const tr of rows) {
      const d = tr.dataset;
      const hide = (words.length && !words.every(([w, nums]) => tr._text.includes(w) || tr._place.some((x) => x.startsWith(w)) || nums.has(d.num))) || (club && d.club !== club) ||
        (district && d.district !== district) || (active && d.active !== active) || (moved && d.switch !== "1");
      tr.hidden = Boolean(hide);
      if (!hide) shown++;
    }
    count.textContent = `${shown} / ${rows.length}`;
    // the town typed, and its constituency: "Grudziądz: okręg nr 5 (Toruń)"
    const named = places.named(q).slice(0, 3);
    // a voivodeship the query names (from a word's start), said too, as its MPs are among those shown
    const voivs = voivodeships.filter((v) => words.some(([w]) => w.length >= 4 && fold(v).split(/[\s-]+/).some((x) => x.startsWith(w))));
    if (placeNote) {
      placeNote.hidden = !named.length && !voivs.length;
      // "Opole: okręg nr 21 (Opole)", the constituency linked to its page
      const town = (e) => {
        const [before, after = ""] = form.dataset.placeLabel.replace("{n}", e.num).replace("{name}", districtNames[e.num] || "").split("{place}");
        const sep = after.match(/^[\s:,]*/)[0];
        const a = document.createElement("a");
        a.href = `${form.dataset.root || ""}okreg/${e.num}.html`;
        a.textContent = after.slice(sep.length);
        return [before + e.name + sep, a];
      };
      const parts = [...named.map(town), ...voivs.map((v) => [form.dataset.voivLabel.replace("{name}", v)])];
      placeNote.replaceChildren(...parts.flatMap((p, i) => (i ? [" · ", ...p] : p)));
    }
    const params = new URLSearchParams();
    for (const el of fields) if (value(el.name)) params.set(el.name, value(el.name));
    history.replaceState(null, "", `${location.pathname}${params.size ? `?${params}` : ""}${location.hash}`);
  };
  const params = new URLSearchParams(location.search);
  for (const el of fields) {
    const v = params.get(el.name);
    if (v !== null) {
      if (el.type === "checkbox") el.checked = v === el.value;
      else if (el.tagName !== "SELECT" || [...el.options].some((o) => o.value === v)) el.value = v;
    }
    el.addEventListener(el.type === "search" ? "input" : "change", apply);
  }
  apply();
}

// A search box over a list of items (committee meetings): <input data-filter=".item">
// hides the items in its section whose data-text does not have every word typed.
// Items added later (a list loaded on request) are picked up at the next search.
for (const input of document.querySelectorAll("input[data-filter]")) {
  const scope = input.closest("section") || document;
  const count = scope.querySelector("[data-filter-count]");
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l");
  input.addEventListener("input", () => {
    const items = [...scope.querySelectorAll(input.dataset.filter)];
    for (const el of items) el._text ??= fold(el.dataset.text || el.textContent);
    const words = fold(input.value.trim()).split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const el of items) {
      el.hidden = !words.every((w) => el._text.includes(w));
      if (!el.hidden) shown++;
    }
    if (count) count.textContent = words.length ? `${shown} / ${items.length}` : "";
  });
}

// Committee membership changes (templates/committee_changes.html): search and a
// club filter. With a club picked, only that club's MPs stay in each motion, and
// motions without any are hidden. The club is kept in the address (?klub=…).
const mchangeForm = document.getElementById("mchange-filters");
if (mchangeForm) {
  const text = document.getElementById("mchange-text");
  const club = document.getElementById("mchange-club");
  const count = document.getElementById("mchange-count");
  const scope = mchangeForm.closest("section") || document;
  const items = [...scope.querySelectorAll(".mchange")];
  const fold = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ł/g, "l");
  for (const el of items) el._text = fold(el.dataset.text || el.textContent);
  const apply = () => {
    const words = fold(text.value.trim()).split(/\s+/).filter(Boolean);
    const c = club.value;
    let shown = 0;
    for (const el of items) {
      let any = !c;
      for (const li of el.querySelectorAll("li[data-club]")) {
        li.hidden = !!c && li.dataset.club !== c;
        if (!li.hidden) any = true;
      }
      for (const row of el.querySelectorAll(".mpart .row")) {
        const n = row.querySelectorAll("li:not([hidden])").length, label = row.querySelector("[data-one]");
        row.hidden = !n;
        if (label && n) label.textContent = n > 1 ? label.dataset.many : label.dataset.one;
      }
      for (const part of el.querySelectorAll(".mpart")) part.hidden = !!c && !part.querySelector(".row:not([hidden])");
      el.hidden = !any || !words.every((w) => el._text.includes(w));
      if (!el.hidden) shown++;
    }
    count.textContent = words.length || c ? `${shown} / ${items.length}` : "";
  };
  const fromUrl = new URLSearchParams(location.search).get("klub");
  if (fromUrl && [...club.options].some((o) => o.value === fromUrl)) club.value = fromUrl;
  text.addEventListener("input", apply);
  club.addEventListener("change", () => {
    const url = new URL(location.href);
    if (club.value) url.searchParams.set("klub", club.value); else url.searchParams.delete("klub");
    history.replaceState(null, "", url);
    apply();
  });
  if (club.value) apply();
}

// Sections of MP and club pages as tabs (templates/_tabs.html): one shown
// at a time, picked by a click or by the address, which a click updates
// without jumping; arrow keys move between tabs.
const tabBar = document.querySelector(".tab-bar");
const tabPanels = document.querySelector(".tab-panels");
const tabs = tabBar ? [...tabBar.querySelectorAll("a")] : [];
let tabSelect = null;   // the drop-down that stands in for the bar when its tabs do not fit (fitTabs)
const showTab = (id, focus = false) => {
  const tab = tabs.find((t) => t.getAttribute("aria-controls") === id);
  if (!tab) return;
  for (const t of tabs) {
    const on = t === tab;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls"))?.classList.toggle("active", on);
  }
  // bring the tab into view in a bar that scrolls sideways, without moving the page
  if (tab.offsetLeft < tabBar.scrollLeft || tab.offsetLeft + tab.offsetWidth > tabBar.scrollLeft + tabBar.clientWidth) {
    tabBar.scrollLeft = tab.offsetLeft - 16;
  }
  if (tabSelect) tabSelect.value = id;
  if (focus) tab.focus();
};
if (tabBar && tabPanels && tabs.length) {
  tabBar.setAttribute("role", "tablist");
  for (const t of tabs) {
    t.setAttribute("role", "tab");
    const panel = document.getElementById(t.getAttribute("aria-controls"));
    panel?.setAttribute("role", "tabpanel");
    panel?.setAttribute("aria-labelledby", t.id);
    t.addEventListener("click", (e) => {
      e.preventDefault();
      showTab(t.getAttribute("aria-controls"));
      history.replaceState(null, "", t.getAttribute("href"));
    });
    t.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const next = tabs[(tabs.indexOf(t) + step + tabs.length) % tabs.length];
      showTab(next.getAttribute("aria-controls"), true);
      history.replaceState(null, "", next.getAttribute("href"));
    });
  }
  // When the tabs do not fit in one row (phones, pages with many sections), a drop-down takes the
  // bar's place rather than a row that scrolls sideways with nothing to show there is more.
  tabSelect = document.createElement("select");
  tabSelect.className = "tab-select";
  tabSelect.setAttribute("aria-label", tabBar.getAttribute("aria-label") || "");
  for (const t of tabs) {
    const label = [...t.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent).join("").trim();
    const count = t.querySelector(".tab-count")?.textContent.trim();
    tabSelect.add(new Option(count ? `${label} (${count})` : label, t.getAttribute("aria-controls")));
  }
  tabSelect.addEventListener("change", () => {
    showTab(tabSelect.value);
    history.replaceState(null, "", `#${tabSelect.value}`);
  });
  tabBar.after(tabSelect);
  const fitTabs = () => {
    tabBar.classList.remove("compact");   // measured shown: a hidden bar has no width
    tabBar.classList.toggle("compact", tabBar.scrollWidth > tabBar.clientWidth + 1);
  };
  let fitting = 0;
  window.addEventListener("resize", () => { cancelAnimationFrame(fitting); fitting = requestAnimationFrame(fitTabs); });
  document.fonts?.ready.then(fitTabs);
  fitTabs();
  showTab(tabs[0].getAttribute("aria-controls"));
  tabPanels.classList.add("ready");
}

// Jumping to an anchor inside a collapsed <details> (the index of law
// changes on bill pages) or a tab that is not shown: open the sections
// around the target first. A tab's own address scrolls to the tab bar.
const revealTarget = () => {
  const target = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (!target) return;
  const panel = target.closest(".tab-panels > .tab-panel");
  if (panel) showTab(panel.id);
  for (let d = target.closest("details"); d; d = d.parentElement?.closest("details")) d.open = true;
  const nav = tabBar?.classList.contains("compact") ? tabSelect : tabBar;
  (target === panel ? nav : target).scrollIntoView({ block: "start" });
};
window.addEventListener("hashchange", revealTarget);
revealTarget();

// ---------------------------------------------------------------------------
// Site-wide extras: footer links, consent bar, support pill and support note.
// They are added here rather than in the page template on purpose: the site
// is ~18,000 static HTML files, and anything in the shared template forces
// every one of them to be re-uploaded. Changing this file uploads one file.
window.gettext ||= (s) => s;   // pages built before templates/base.html defined it: Polish until the rebuild
const LANG = document.documentElement.lang === "en" ? "en" : "pl";
const ROOT = (document.querySelector(".brand")?.getAttribute("href") || "index.html").replace(/index\.html$/, "");
const COFFEE_URL = "https://buycoffee.to/sejmomat?tab=subs";
// ROOT is the language root ("" or "en/" level); the games live at the site root.
const SITE_ROOT = LANG === "en" ? `${ROOT}../` : ROOT;

// ---- a notice across the site, e.g. while the Sejm's API is down: static/komunikat.json, edited by hand (a push
// publishes it in a minute, no rebuild): {"pl": "…", "en": "…", "until": "YYYY-MM-DD"}, shown at the top of every
// page to the end of "until"; empty texts show nothing
(async () => {
  try {
    const r = await fetch(`${SITE_ROOT}static/komunikat.json`, { cache: "no-cache" });
    if (!r.ok) return;
    const n = await r.json();
    const text = n[LANG] || n.pl;
    const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Warsaw" }).format(new Date());
    if (!text || (n.until && today > n.until)) return;
    const box = Object.assign(document.createElement("p"), { className: "site-notice", textContent: text });
    box.setAttribute("role", "status");
    document.querySelector("main.wrap")?.prepend(box);
  } catch { /* no notice */ }
})();
// The interface's own words: Polish as written, English from the catalog (gettext, templates/base.html)
const T = {
  privacy: gettext("Prywatność"), consentSettings: gettext("Ustawienia zgody"), stats: gettext("Statystyki"),
  contents: gettext("Spis treści"), articles: gettext("Artykuły"),
  consentText: gettext("Ta strona Cię nie śledzi. Za Twoją zgodą zapisze w przeglądarce, ile czasu dziś tu spędzasz, " +
    "wyłącznie po to, by najwyżej raz dziennie przypomnieć o możliwości wsparcia projektu, i sama włączy odtwarzacz " +
    "YouTube, gdy nadajemy na żywo (Google otrzymuje wtedy Twój adres IP)."),
  consentTextGa: gettext("Za Twoją zgodą strona użyje Google Analytics (pliki cookie Google), by liczyć odwiedziny i sprawdzać, jakie funkcjonalności " +
    "są popularne i gdzie są potencjalne problemy, oraz sama włączy odtwarzacz YouTube, gdy nadajemy na żywo. Bez zgody nic z tego się nie dzieje."),
  essential: gettext("Tylko niezbędne"), agree: gettext("Zgadzam się"),
  support: gettext("Wesprzyj"), close: gettext("Zamknij"),
  fundTitle: gettext("Wesprzyj Sejmomat"), fundGoal: gettext("Cel"),
  fundText: gettext("Sejmomat jest i będzie darmowy, ale żeby się rozwijać potrzebuje funduszy."),
  fundNow: gettext("Teraz: {x} zł miesięcznie"), fundGo: gettext("Wesprzyj na buycoffee.to"), fundLater: gettext("Może później"),
  fundTiers: [[150, gettext("pełne samodzielne finansowanie serwisu")], [200, gettext("lepszy serwer: wyższa jakość transmisji")],
    [550, gettext("fact-checking na żywo i nakładki z posiedzeń komisji")]],
  skip: gettext("Przejdź do treści"), loading: gettext("Wczytywanie…"),
  namesFailed: gettext("Nie udało się wczytać listy posłów."), retry: gettext("Spróbuj ponownie"),
};
const h = (tag, props = {}, children = []) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
// "Skip to content", the first stop for the keyboard; shown only when focused.
const mainEl = document.querySelector("main");
if (mainEl) {
  mainEl.id ||= "tresc";
  mainEl.tabIndex = -1;
  document.body.prepend(h("a", { className: "skip-link", href: `#${mainEl.id}`, textContent: T.skip }));
}
const privacyLink = () => h("a", { href: `${ROOT}prywatnosc.html`, textContent: T.privacy });

// Consent for optional browser storage and, when the site has a Google
// Analytics id (<meta name="sejmomat-ga">, set by the build from the
// GA_MEASUREMENT_ID variable), for analytics. The choice itself is kept in
// localStorage (needed to remember the answer); nothing optional runs before
// "agree". With analytics the text and the privacy page say so, and the
// consent version is new, so everyone is asked again.
const GA_ID = document.querySelector('meta[name="sejmomat-ga"]')?.content || "";
// 3 and 4 (were 1 and 2): consent also starts Sejmomat's YouTube player (static/yt.js), so it is asked again;
// 5 (was 4): analytics also measure which features are used and where pages fail (static/analytics.js)
const CONSENT_VERSION = GA_ID ? 5 : 3;
if (GA_ID) T.consentText = T.consentTextGa;
const CONSENT_KEY = "sejmomat-consent";
const SUPPORT_KEY = "sejmomat-support";
let memoryConsent = null;
const readConsent = () => {
  if (memoryConsent) return memoryConsent;
  try {
    const c = JSON.parse(localStorage.getItem(CONSENT_KEY) || "null");
    return c && c.v === CONSENT_VERSION ? c : null;
  } catch {
    return null;
  }
};
const onConsent = [];
let consentApplied = false;
const applyConsent = (granted) => {
  // Stop automatic GA events too, before deleting cookies; re-granting resumes the same tag.
  if (GA_ID) window[`ga-disable-${GA_ID}`] = !granted;
  window.smConsentChanged?.(granted);
  if (!granted || consentApplied) return;
  consentApplied = true;
  onConsent.forEach((fn) => fn());
};
// Google Analytics' cookies (_ga, _ga_<id>), removed when consent is withdrawn;
// they are set for the site's domain, with or without "www."
const dropAnalyticsCookies = () => {
  const host = location.hostname.replace(/^www\./, "");
  for (const name of document.cookie.split(";").map((c) => c.split("=")[0].trim()).filter((n) => /^_ga(_|$)/.test(n))) {
    for (const domain of ["", `; domain=${host}`, `; domain=.${host}`]) {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${domain}`;
    }
  }
};
const choose = (optional) => {
  memoryConsent = { v: CONSENT_VERSION, optional, at: Date.now(), ...(GA_ID && optional ? { ga: GA_ID } : {}) };
  try {
    // "ga": Sejmdle's pages have no id of their own and read it here (static/analytics.js)
    localStorage.setItem(CONSENT_KEY, JSON.stringify(memoryConsent));
    if (!optional) localStorage.removeItem(SUPPORT_KEY);
  } catch {
    // storage unavailable: the choice lasts for this page only
  }
  applyConsent(optional);
  if (!optional) dropAnalyticsCookies();
  consentBar.hidden = true;
};
// Class names are deliberately neutral: cookie-notice filter lists hide
// elements by class (EasyList Cookie has a generic rule for ".consent-bar"),
// which made this bar vanish a moment after it appeared.
const consentBar = h("div", { className: "sm-choice", hidden: true }, [
  h("p", {}, [T.consentText + " ", privacyLink()]),
  h("p", { className: "sm-choice-actions" }, [
    h("button", { type: "button", textContent: T.essential, onclick: () => choose(false) }),
    h("button", { type: "button", textContent: T.agree, onclick: () => choose(true) }),
  ]),
]);
consentBar.setAttribute("role", "region");
consentBar.setAttribute("aria-label", T.consentSettings);

// Google Analytics through GTM, only with consent and a GA id: static/analytics.js
// (page views and events: which features are used, errors, slow pages), same version as this file.
if (GA_ID) {
  onConsent.push(() => {
    const own = document.querySelector('script[src*="static/app.js"]')?.getAttribute("src") || "";
    document.head.append(h("script", { defer: true, src: own.replace("app.js", "analytics.js") || `${SITE_ROOT}static/analytics.js` }));
  });
}

// Support window: once a day for readers who spend a while on the site. With consent the time
// is added up across pages in localStorage (the counter the consent text names), and the window
// comes once a day after SUPPORT_AFTER_S seconds on the site that day; without consent nothing is
// stored, and it comes after that long on one page, once a page view. It shows the monthly
// support so far against what each tier makes possible (static/wsparcie.json, edited by hand;
// the figure counts only in the month of its "updated" date; each new month starts from "baseline").
const SUPPORT_AFTER_S = 180;
const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
let supportShown = false;
const showSupport = async () => {
  if (supportShown || document.querySelector("dialog[open]")) return false;
  supportShown = true;
  let fund = { monthly: 0 };
  try {
    fund = await (await fetch(`${SITE_ROOT}static/wsparcie.json`, { cache: "no-cache" })).json();
  } catch {
    // no figure: the tiers alone
  }
  // the month's support: a figure from an earlier month (Warsaw time) is not this month's, which
  // starts from the baseline (support known to come every month)
  const thisMonth = String(fund.updated || "").slice(0, 7) === today().slice(0, 7);
  const now = Math.max(0, Number(thisMonth ? fund.monthly : fund.baseline) || 0);
  const top = T.fundTiers[T.fundTiers.length - 1][0];
  // the tiers as steps of a bar that grows upwards (steps of one height, a milestone track, not
  // a scale: 150 and 200 would sit too close); each step fills from the tier before it to its own
  // amount, which is at the step's top with, beside it, what it makes possible. The last tier,
  // the goal, stands out. Listed bottom to top in the page's order, shown top down.
  let from = 0;
  const fills = [];
  // where the support stands: in the step it is filling (or at the top once the goal is reached)
  const at = T.fundTiers.findIndex(([amount]) => now < amount);
  const here = at === -1 ? T.fundTiers.length - 1 : at;
  const steps = T.fundTiers.map(([amount, what], i) => {
    const part = Math.max(0, Math.min(1, (now - from) / (amount - from)));
    from = amount;
    const fill = h("span", { className: "fund-seg-fill" });
    fills.push([fill, part]);
    const goal = i === T.fundTiers.length - 1;
    let mark = "";
    if (i === here) {
      mark = h("span", { className: "fund-now-mark", textContent: `${now} zł` });
      mark.style.bottom = `${(part * 100).toFixed(1)}%`;
    }
    return h("li", { className: `fund-step${part >= 1 ? " done" : part > 0 ? " current" : ""}${goal ? " goal" : ""}` }, [
      h("span", { className: "fund-rail" }, [h("span", { className: "fund-seg" }, [fill]), mark]),
      h("div", { className: "fund-bubble" }, [
        goal ? h("span", { className: "fund-goal", textContent: T.fundGoal }) : "",
        h("strong", { className: "fund-amount", textContent: `${amount} zł` }),
        h("span", { className: "fund-what", textContent: what }),
      ]),
    ]);
  });
  const dlg = h("dialog", { className: "fund-dialog" }, [
    h("button", { type: "button", className: "support-close", textContent: "×", ariaLabel: T.close, onclick: () => dlg.close() }),
    h("h2", { textContent: T.fundTitle }),
    h("p", { className: "fund-lead", textContent: T.fundText }),
    h("p", { className: "fund-now", textContent: T.fundNow.replace("{x}", now) }),
    h("ol", { className: "fund-meter", role: "meter" }, steps),
    h("p", { className: "fund-actions" }, [
      h("a", { className: "btn fund-go", href: COFFEE_URL, target: "_blank", rel: "noopener", textContent: T.fundGo, onclick: () => dlg.close() }),
      h("button", { type: "button", className: "lnk", textContent: T.fundLater, onclick: () => dlg.close() }),
    ]),
  ]);
  const meter = dlg.querySelector(".fund-meter");
  meter.setAttribute("aria-valuemin", "0");
  meter.setAttribute("aria-valuemax", String(top));
  meter.setAttribute("aria-valuenow", String(now));
  meter.setAttribute("aria-label", T.fundNow.replace("{x}", now));
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  // the bar rises once the window is up
  requestAnimationFrame(() => requestAnimationFrame(() => fills.forEach(([f, part]) => { f.style.height = `${(part * 100).toFixed(1)}%`; })));
  return true;
};
// time on the page while it is in view, a tick every 5 seconds
const watchTime = (onTick) => {
  let last = Date.now();
  setInterval(() => {
    const t = Date.now();
    if (document.visibilityState === "visible") onTick((t - last) / 1000);
    last = t;
  }, 5000);
};
onConsent.push(() => {
  try {
    const read = () => JSON.parse(localStorage.getItem(SUPPORT_KEY) || "{}");
    watchTime(async (dt) => {
      const state = read();
      if (state.day !== today()) Object.assign(state, { day: today(), seconds: 0, shown: false });
      state.seconds = (state.seconds || 0) + dt;
      if (!state.shown && state.seconds >= SUPPORT_AFTER_S && await showSupport()) state.shown = true;
      localStorage.setItem(SUPPORT_KEY, JSON.stringify(state));
    });
  } catch {
    // storage unavailable: as without consent
  }
});
// #wesprzyj in the address opens it at once (a link to it, or a look at it)
if (location.hash === "#wesprzyj") showSupport();
// without consent: this page's own time only, nothing kept
setTimeout(() => {
  if (readConsent()?.optional === true) return;
  let seconds = 0;
  watchTime((dt) => {
    seconds += dt;
    if (seconds >= SUPPORT_AFTER_S && !supportShown && readConsent()?.optional !== true) showSupport();
  });
}, 0);

// Always-visible support pill (no storage involved), footer links, consent bar.
document.body.append(
  h("a", { className: "support-pill", href: COFFEE_URL, target: "_blank", rel: "noopener", textContent: `☕ ${T.support}` }),
  consentBar,
);
// Side navigation for legal documents (print and bill pages): sections,
// amended acts, amendment numbers and the articles of the full text. A fixed
// column on wide screens, a button that opens the same panel otherwise.
(() => {
  const content = document.querySelector("main");
  if (!content || !content.querySelector(".print-text, main > details.law, .amendment[id]")) return;
  const list = h("div", { className: "side-toc-list" });
  const link = (target, text, cls = "") => h("a", { href: `#${target.id}`, textContent: text, className: cls });
  const chips = (items) => h("p", { className: "side-toc-chips" }, items);
  let n = 0;
  for (const h2 of content.querySelectorAll("h2")) {
    h2.id ||= `sekcja-${++n}`;
    list.append(link(h2, h2.textContent.trim(), "side-toc-h"));
    // what follows this heading, up to the next one
    const acts = [], amendments = [];
    for (let el = h2.nextElementSibling; el && el.tagName !== "H2"; el = el.nextElementSibling) {
      if (el.matches("details.law[id]")) acts.push(el);
      if (el.matches(".amendment[id]")) amendments.push(el);
      if (el.matches(".print-text")) {
        // The document's own articles only. A bill quotes articles of the
        // acts it changes („Art. 11a. …”), and those would otherwise be listed
        // between the bill's Art. 1 and Art. 2: skip everything inside quotes.
        const own = [], sequential = [];
        let depth = 0, next = 1;
        for (const p of el.children) {
          const t = p.textContent;
          const m = /^Art\.\s*(\d+[a-z]*)\./.exec(t);
          if (m && depth <= 0) own.push([m[1], p]);
          if (m && m[1] === String(next)) { sequential.push([m[1], p]); next++; }
          for (const ch of t) depth += ch === "„" ? 1 : ch === "”" ? -1 : 0;
          if (depth < 0) depth = 0;
        }
        // an unclosed quote would hide the rest: then trust plain 1, 2, 3 … order
        const seen = new Set(), arts = [];
        for (const [label, p] of (own.length >= sequential.length ? own : sequential)) {
          if (seen.has(label)) continue;
          seen.add(label);
          p.id = `art-${label}`;
          arts.push(link(p, label));
        }
        if (arts.length > 1) list.append(h("p", { className: "side-toc-sub", textContent: T.articles }), chips(arts));
      }
    }
    for (const act of acts) {
      list.append(link(act, act.querySelector("summary strong")?.textContent.trim() || act.id, "side-toc-sub"));
      // the articles changed in this act, as listed by the index above the changes
      const arts = [...content.querySelectorAll(`.law-index a.chip[href^="#${act.id}-"]`)]
        .map((a) => h("a", { href: a.getAttribute("href"), textContent: a.textContent.replace(/^art\.\s*/, "") }));
      if (arts.length) list.append(chips(arts));
    }
    if (amendments.length > 1) list.append(chips(amendments.map((a) => link(a, a.id.replace(/^\D+/, "")))));
  }
  if (list.querySelectorAll("a").length < 6) return;
  const toc = h("nav", { className: "side-toc" }, [h("strong", { textContent: T.contents }), list]);
  toc.setAttribute("aria-label", T.contents);
  const toggle = h("button", { type: "button", className: "side-toc-toggle", textContent: `☰ ${T.contents}` });
  toggle.addEventListener("click", () => toc.classList.toggle("open"));
  list.addEventListener("click", (e) => { if (e.target.closest("a")) toc.classList.remove("open"); });
  document.body.append(toggle, toc);
})();

// Link to the games (kept out of the page template for the same reason).

// "Show all" under a list cut short (the home page's bills): without scripts the whole list shows.
document.querySelectorAll("[data-show-all]").forEach((btn) => {
  const list = document.getElementById(btn.dataset.showAll);
  if (!list) return;
  btn.hidden = false;
  btn.addEventListener("click", () => {
    list.classList.add("show-all");
    btn.closest("p")?.remove();
    list.querySelector("tr.extra a")?.focus();
  });
});

const foot = document.querySelector("footer.foot");
if (foot) {
  const settings = h("a", { href: "#", textContent: T.consentSettings });
  settings.addEventListener("click", (e) => {
    e.preventDefault();
    consentBar.hidden = false;
  });
  // after the site's links, before the credit line at the end
  const links = [" · ", h("a", { href: `${ROOT}statystyki.html`, textContent: T.stats }), " · ", privacyLink(), " · ", settings];
  const credit = foot.querySelector(".foot-credit");
  if (credit) credit.before(...links);
  else foot.append(...links);
}
const consent = readConsent();
// for static/yt.js: the reader's current consent (of this version) to the optional services
window.sejmomatConsented = () => readConsent()?.optional === true;
window.addEventListener("storage", (e) => {
  if (e.key !== CONSENT_KEY && e.key !== null) return;
  memoryConsent = null;
  const current = readConsent();
  applyConsent(current?.optional === true);
  if (current?.optional !== true) dropAnalyticsCookies();
  consentBar.hidden = !!current;
});
if (consent) applyConsent(consent.optional);
else consentBar.hidden = false;

// Folded explanations ("Jak liczymy?", templates/_macros.html how) print opened.
window.addEventListener("beforeprint", () => {
  document.querySelectorAll("details.how:not([open])").forEach((d) => {
    d.open = true;
    d.dataset.printOpened = "1";
  });
});
window.addEventListener("afterprint", () => {
  document.querySelectorAll("details.how[data-print-opened]").forEach((d) => {
    d.open = false;
    delete d.dataset.printOpened;
  });
});
