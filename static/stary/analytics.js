// Sejmomat measurement. Loaded after optional consent in app.js and independently
// on Sejmdle pages. GTM maps the allowlisted fields below to a single GA4 event tag.
// Never send answers, personalisation choices, form values, raw errors or query strings.
(() => {
  if (window.smTrack && !window.smPending) return;
  const readConsent = () => {
    try { return JSON.parse(localStorage.getItem("sejmomat-consent") || "null") || {}; } catch { return {}; }
  };
  const GA_ID = document.querySelector('meta[name="sejmomat-ga"]')?.content || readConsent().ga || "";
  if (!/^G-[A-Z0-9]{4,20}$/.test(GA_ID)) return;
  const consented = () => {
    if (window.sejmomatConsented) return window.sejmomatConsented();
    const c = readConsent();
    return c.v === 5 && c.optional === true;
  };
  if (!consented() && !window.smPending) return;

  let debug = false;
  try {
    if (/[?&]sm_debug=1/.test(location.search)) sessionStorage.setItem("sm-debug", "1");
    debug = sessionStorage.getItem("sm-debug") === "1";
  } catch { /* no storage: no debugging */ }

  const GAME = document.querySelector('meta[name="sejmdle-game"]')?.content || "";
  const LANG = document.documentElement.lang === "en" ? "en" : "pl";
  const folders = { posel: "mp", klub: "club", glosowanie: "vote", posiedzenie: "sitting",
    ustawa: "bill", druk: "print", poprawki: "amendment", komisja: "committee", temat: "topic",
    weto: "veto", ai: "ai_summaries", sejmdle: "sejmdle", okreg: "district" };
  const pageOf = (path) => {
    const [page, sub] = path.replace(/^\/(?:stary\/)?(?:en\/|pl\/)?/, "").split("/");
    const slug = page.replace(/\.html$/, "");
    if (slug === "sejmdle") return "sejmdle";
    if (sub) return folders[slug] || "other";
    if (!slug || slug === "index") return "home";
    return /^[a-z][a-z-]{0,40}$/.test(slug) ? slug : "other";
  };
  const page = pageOf(location.pathname);
  const PAGE_TYPE = document.querySelector(".not-found") ? "404" : GAME ? `sejmdle_${GAME}` : page;
  const cleanLocation = location.origin + (PAGE_TYPE === "404" ? "/404.html" : location.pathname);
  let referrer = "";
  try { referrer = new URL(document.referrer).origin + "/"; } catch { /* direct */ }
  const referrer_type = !referrer ? "direct" : referrer === location.origin + "/" ? "internal" : "external";

  window.dataLayer = window.dataLayer || [];
  // Initialization tags run before the first event/command: expose their settings first.
  window.dataLayer.push({
    sm_ga_id: GA_ID, sm_content_group: PAGE_TYPE, sm_debug: debug ? true : undefined,
    sm_page_location: cleanLocation, sm_page_referrer: referrer, sm_page_lang: LANG,
  });
  // Only consent commands remain on the page. GA configuration and event sending live in GTM.
  // Basic consent mode: even the container is not requested until the reader agrees.
  const consentCommand = function () { window.dataLayer.push(arguments); };
  const consentState = (granted) => ({
    analytics_storage: granted ? "granted" : "denied",
    ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied",
  });
  let granted = consented();
  window[`ga-disable-${GA_ID}`] = !granted;
  consentCommand("consent", "default", consentState(granted));
  window.smConsentChanged = (next) => {
    window[`ga-disable-${GA_ID}`] = !next;
    if (next === granted) return;
    granted = next;
    consentCommand("consent", "update", consentState(next));
    if (next) loadTag();
  };
  // Sejmdle also observes withdrawal in another tab, even without the site's consent bar.
  window.addEventListener("storage", (e) => {
    if (e.key === "sejmomat-consent" || e.key === null) window.smConsentChanged(consented());
  });
  let loaded = false;
  function loadTag() {
    if (loaded || !consented()) return;
    loaded = true;
    window.dataLayer.push({ "gtm.start": Date.now(), event: "gtm.js" });
    const tag = document.createElement("script");
    tag.async = true;
    tag.src = "https://www.googletagmanager.com/gtm.js?id=GTM-K2WGG5LR";
    document.head.append(tag);
  }
  loadTag();

  // Per page view, each event name is capped so a loop or a broken page cannot flood the property.
  const dimensions = new Set("page_lang page_type action_id ui_kind ui_region ui_action ui_value feature status method entry_point placement destination_type item_type quiz_variant completion_type result_source milestone game_type mode outcome error_type stage section_type list_type filter_type module_type media_type provider graphic_type theme save_type subscription_type view_mode time_bucket change_type new_variant status_code perf_rating referrer_type input_type changes_bucket captain_set was_filtered request_host error_source".split(" "));
  const metrics = new Set("answered_count total_count results_count position placed tiers items_count attempts max_attempts score max_score correct_count wrong_count squad_size duration_ms lcp_ms cls_x1000 inp_ms ttfb_ms load_ms".split(" "));
  const sent = Object.create(null);
  const CAP = { kompas_account_result: 120, ui_click: 60, js_error: 5, request_failed: 5, request_slow: 3, resource_error: 5, rage_click: 3, dead_click: 5 };
  const track = (name, params = {}) => {
    if (!/^[a-z][a-z0-9_]{0,39}$/.test(name)) return;
    const allowed = consented();
    window.smConsentChanged(allowed);
    if (!allowed) return;
    sent[name] = (sent[name] || 0) + 1;
    if (sent[name] > (CAP[name] || 20)) return;
    const fields = {};
    for (const [key, value] of Object.entries(params)) {
      if (dimensions.has(key) && /^[a-z0-9][a-z0-9_.-]{0,59}$/i.test(String(value)) && value != null) fields[key] = value;
      if (metrics.has(key) && Number.isFinite(value)) fields[key] = value;
    }
    if (debug) console.log("[sejmomat analytics]", name, fields);
    // Clear the previous payload so GTM's nested variables never inherit another event's fields.
    window.dataLayer.push({ sm_event_params: null });
    window.dataLayer.push({ event: "sejmomat_event", sm_event_name: name, sm_event_params: fields });
  };
  window.smTrack = track;
  for (const args of window.smPending || []) track(...args);
  delete window.smPending;

  // Stable controls instead of visible text. Do not infer choices from a button, row or URL.
  const EXCLUDE = "#kompas, #liga, #pred, #tierlist, #ankieta, #dla-ciebie, .interest-chips, .interests-form, .interests-note, .feed-card, .sim-chamber, #sim, #game, #grafiki, .sm-choice, .share, .pagefind-ui__result";
  const regionOf = (el) => el?.closest?.("header") ? "header" : el?.closest?.("footer") ? "footer"
    : el?.closest?.("dialog") ? "popup" : el?.closest?.(".tab-panel") ? "panel" : "page";
  const kindOf = (el) => el.closest(".tab-bar") ? "tab" : el.getAttribute("role") || el.tagName.toLowerCase();
  const control = (el) => {
    if (el.matches("a[href]")) {
      try { return pageOf(new URL(el.href, location.href).pathname); } catch { return "link"; }
    }
    const id = el?.getAttribute("data-action") || el?.id || el?.classList?.[0] || "";
    return /^[a-z][a-z_-]{1,39}$/i.test(id) ? id.toLowerCase() : kindOf(el);
  };
  const INTERACTIVE = "button, summary, a[href], [role=button], [role=tab], select, label, input[type=checkbox], input[type=radio]";
  const LOOKS_CLICKABLE = "img, svg, canvas, th, td, .pill, .card, .tile, .stat, .mark, .seat, figure, h2, h3";
  const modules = { ".wg-was": "recent", ".wg-now": "live", ".wg-next": "upcoming", "#sala-body": "tools" };
  const moduleFor = (el) => Object.keys(modules).find((key) => el.closest(key));
  const moduleData = (key) => ({ module_type: modules[key], position: Object.keys(modules).indexOf(key) + 1 });
  const support = (el) => ({ placement: el.closest("dialog") ? "modal" : el.closest("footer") ? "footer" : el.closest(".support-pill") ? "banner" : "inline" });
  const lawTypes = new Set(["bill", "print", "amendment", "vote", "veto"]);
  let filtered = false;
  const sourceType = (host) => /(^|\.)sejm\.gov\.pl$/.test(host) ? "sejm" : /(^|\.)senat\.gov\.pl$/.test(host) ? "senat"
    : /(^|\.)rcl\.gov\.pl$/.test(host) ? "rcl" : "other";
  const linkClick = (el) => {
    let url;
    try { url = new URL(el.href, location.href); } catch { return; }
    if (!/^https?:$/.test(url.protocol)) return;
    const external = url.origin !== location.origin;
    const destination_type = external ? "external" : pageOf(url.pathname);
    if (url.hostname === "buycoffee.to") {
      track("support_click", { ...support(el), destination_type });
      return;
    }
    const source = sourceType(url.hostname);
    if (source !== "other" || /\.pdf$/i.test(url.pathname)) {
      track("source_open", { provider: source, item_type: /\.pdf$/i.test(url.pathname) ? "pdf" : "html", placement: regionOf(el) });
    }
    if (el.closest(".questions")) track("detail_expand", { item_type: "question", feature: "interpellation" });
    if (el.closest(".sched-row, .agenda")) schedule(el);
    if (external) return;
    if (destination_type === "glosowanie-na-zywo" || (destination_type === "vote" && el.closest(".live-votes, #live-vote"))) {
      track("live_vote_open", { entry_point: el.closest(".live-votes") ? "stream" : "live_page", status: destination_type === "vote" ? "final" : "live" });
    }
    if (el.closest(".nav-lang, .lang, [hreflang]") && (/^\/en\//.test(url.pathname) !== (LANG === "en"))) {
      track("language_switch", { destination_type, mode: LANG === "en" ? "en_pl" : "pl_en" });
    }
    if (el.closest("header, footer, nav, .side-toc-list, .subnav")) {
      const placement = el.closest(".sub") ? "menu" : el.closest("header") ? "header" : el.closest("footer") ? "footer" : "section";
      track("navigation_select", { placement, destination_type, action_id: destination_type });
    }
    if (lawTypes.has(page) && lawTypes.has(destination_type) && url.pathname !== location.pathname) {
      track("legislation_step_open", { feature: page, destination_type, placement: el.closest(".agenda, .timeline") ? "timeline" : "related" });
    }
    const row = el.closest("tbody tr, .meetings > li, .card-list > li");
    if (row && !el.closest(".clubs-table, .by-sitting") && url.pathname !== location.pathname) {
      const siblings = [...row.parentElement.children].filter((r) => !r.hidden && !r.classList.contains("names-row"));
      track("list_item_select", { list_type: page, item_type: destination_type, position: siblings.indexOf(row) + 1, was_filtered: filtered ? "yes" : "no" });
    }
  };
  function schedule(el) {
    const when = el.closest(".sched-row")?.querySelector("time")?.dateTime?.slice(0, 10);
    const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
    track("schedule_item_open", { entry_point: when ? "calendar" : "agenda", item_type: el.closest(".sched-act") ? "stream" : "item",
      time_bucket: !when ? "unknown" : when === today ? "today" : when < today ? "past" : "future" });
  }
  let lastClick = { x: 0, y: 0, t: 0, n: 0 };
  document.addEventListener("click", (e) => {
    const target = e.target;
    if (!target.closest || !consented()) return;
    if (target.closest(".sala-plan rect[data-mp], .kp-hall-plan a, .sim-chamber rect[data-mp], #pred rect[data-mp]")) {
      track("hall_interaction", { placement: page, action_id: "seat_open" });
      return;
    }
    const el = target.closest(INTERACTIVE);
    const hit = el?.closest(".pagefind-ui__result");
    if (hit && el.matches("a[href]")) {
      reportSearch();
      track("search_result_click", { position: [...document.querySelectorAll(".pagefind-ui__result")].indexOf(hit) + 1 });
      return;
    }
    if (target.closest(EXCLUDE)) return;
    if (el?.matches("a[download]") && !el.matches(".share-download")) {
      track("export_result", { feature: page, method: "download", status: "initiated" });
    }
    if (el && page === "home") {
      const key = moduleFor(el);
      if (key) track("home_module_select", { ...moduleData(key), destination_type: el.href ? control(el) : "control" });
    }
    if (el?.matches(".sched-act button[aria-expanded=false]")) schedule(el);
    if (el?.matches("a[href]")) linkClick(el);
    const near = Math.abs(e.clientX - lastClick.x) < 30 && Math.abs(e.clientY - lastClick.y) < 30;
    lastClick = near && e.timeStamp - lastClick.t < 1000 ? { ...lastClick, t: e.timeStamp, n: lastClick.n + 1 } : { x: e.clientX, y: e.clientY, t: e.timeStamp, n: 1 };
    if (lastClick.n === 3) track("rage_click", { action_id: control(el || target), ui_region: regionOf(target) });
    if (!el) {
      const look = target.closest(LOOKS_CLICKABLE);
      if (look && getComputedStyle(look).cursor !== "pointer") watchDeadClick(look);
      return;
    }
    if (el.matches("select, input, label") || (el.matches("a[href]") && !el.closest("nav, header, footer, .tab-bar") && !el.hash)) return;
    const params = { action_id: control(el), ui_kind: kindOf(el), ui_region: regionOf(el) };
    if (el.matches("summary")) params.ui_action = el.parentElement?.open ? "close" : "open";
    track("ui_click", params);
  }, true);

  // A dead click: nothing in the page changes within a second of it.
  let deadWatch = null;
  const watchDeadClick = (el) => {
    if (deadWatch) return;
    const before = location.href;
    let changed = false;
    // the header's script rewrites its menus' state on every click on the page, mostly to the same
    // values: neither counts as the page answering the click
    const obs = new MutationObserver((list) => {
      if (list.some((m) => !m.target.closest?.("header, .site-header")
        && !(m.type === "attributes" && m.oldValue === m.target.getAttribute(m.attributeName)))) changed = true;
    });
    obs.observe(document.body, { subtree: true, childList: true, attributes: true, attributeOldValue: true, characterData: true });
    deadWatch = setTimeout(() => {
      obs.disconnect();
      deadWatch = null;
      if (!changed && location.href === before) track("dead_click", { action_id: control(el), ui_kind: el.tagName.toLowerCase(), ui_region: regionOf(el) });
    }, 1000);
  };

  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!el.matches?.("select, input[type=checkbox], input[type=radio]") || el.closest(EXCLUDE)) return;
    track("ui_change", { action_id: control(el), ui_region: regionOf(el), ui_kind: kindOf(el) });
  }, true);
  document.addEventListener("copy", () => {
    const selection = getSelection(), n = String(selection || "").length;
    if (n && !selection.anchorNode?.parentElement?.closest(EXCLUDE)) {
      track("content_copy", { ui_region: regionOf(selection.anchorNode?.parentElement), mode: n < 50 ? "short" : n < 500 ? "medium" : "long" });
    }
  });

  // Let the page's own filtering/sorting handlers finish before counting visible rows.
  let refineTimer;
  const refine = (el, filter_type) => {
    if (!el || el.closest(EXCLUDE)) return;
    clearTimeout(refineTimer);
    const scope = el.closest("section, table, main") || document;
    refineTimer = setTimeout(() => {
      const rows = scope.querySelectorAll(el.dataset.filter || "tbody tr, .sched-row, .mchange, .meeting");
      const results_count = [...rows].filter((r) => !r.hidden && r.getClientRects().length && !r.matches(".names-row")).length;
      filtered = filter_type === "filter" || (filter_type === "sort" && filtered);
      track("list_refine", { list_type: page, filter_type, results_count });
    }, filter_type === "sort" ? 0 : 300);
  };
  document.addEventListener("input", ({target}) => {
    if (target.matches?.("input[data-filter], .filters input, .filters select, #mchange-filters input, #mchange-filters select")) {
      refine(target, target.value ? "filter" : "reset");
    }
  }, true);
  document.addEventListener("click", ({target}) => {
    const el = target.closest?.(".sort-btn, .sched-filters button, .filters button, [type=reset]");
    if (el) refine(el, el.matches(".sort-btn") ? "sort" : el.matches("[type=reset], .reset") ? "reset" : "filter");
  }, true);
  document.addEventListener("toggle", ({ target }) => {
    if (target.matches?.(".ai-summary") && !target.open) target.removeAttribute("data-initially-open");
    if (!target.matches?.("details[open]") || target.closest(EXCLUDE)) return;
    if (target.matches(".sched-agenda")) schedule(target);
    else if (target.closest(".meeting, .questions, .memberships, #interpelacje, #komisje, .sitting-votes")) {
      track("detail_expand", { feature: page, item_type: target.closest(".meeting") ? "agenda" : "history" });
    }
  }, true);

  // Dynamic content and nested disclosures. Exposure requires one continuous visible second.
  if (typeof IntersectionObserver !== "undefined" && document.body) {
    const seen = new Set(), seenElements = new WeakSet(), observed = new WeakSet(), active = new Map(), pending = new Map();
    const rules = [
      [".tab-panel > .tab-title, .tab-panel > h2:first-child", (el) => {
        if (page !== "mp" && page !== "club") return;
        const id = el.closest(".tab-panel").id;
        const section_type = ({ posiedzenia:"votes", wystapienia:"speeches", kluby:"clubs", poprawki:"amendments",
          wylamania:"dissent", interpelacje:"questions", komisje:"committees", wybory:"election", zgodnosc:"agreement",
          czlonkowie:"members", podzialy:"divisions" })[id] || "other";
        return ["profile_section_view", { feature: page, section_type }, "profile/" + section_type];
      }],
      [".clubs-table thead", () => ["vote_breakdown_view", { item_type: "club", entry_point: "default" }, "clubs"]],
      [".clubs-table .name-cols ul", () => ["vote_breakdown_view", { item_type: "mp", entry_point: "manual" }, "names"]],
      [".diff .where", (el) => ["law_diff_view", { item_type: page, view_mode: el.closest(".bill-diff") ? "diff" : "added_text",
        entry_point: el.closest("details") ? "manual" : "default" }, "diff/" + !!el.closest(".bill-diff")]],
      [".liga-table thead", () => ["league_ranking_view", { view_mode: "overall" }, "league"]],
      [".ai-summary > div > p:first-of-type, .pred-ai > p, .kp-ai > p:first-of-type", (el) => {
        const parent = el.closest("details");
        if (parent && !parent.open) return;
        return ["ai_summary_view", { item_type: page, entry_point: parent && !parent.hasAttribute("data-initially-open") ? "manual" : "default" }, parent || el];
      }],
      [".speech-text > p:first-child, .speech-video", (el) => ["speech_view", {
        view_mode: el.tagName === "VIDEO" ? "video" : "transcript", entry_point: page === "mp" || page === "club" ? "profile" : "sitting",
      }, el.closest(".speech-text") || el]],
      ['a[href^="https://buycoffee.to/"]', (el) => ["support_prompt_view", support(el), "support/" + support(el).placement]],
    ];
    if (page === "home") for (const key of Object.keys(modules)) rules.push([key, () => ["home_module_view", moduleData(key), key]]);
    const selectors = rules.map(([selector]) => selector).join(",");
    const cancel = (el) => { clearTimeout(pending.get(el)); pending.delete(el); };
    const start = (el, rule) => {
      if (document.visibilityState !== "visible" || pending.has(el)) return;
      pending.set(el, setTimeout(() => {
        pending.delete(el);
        if (!el.isConnected || document.visibilityState !== "visible" || !el.getClientRects().length || !consented()) return;
        const hit = rule(el);
        if (!hit) return;
        const [name, params, key] = hit;
        const history = typeof key === "string" ? seen : seenElements;
        if (!history.has(key)) { history.add(key); track(name, params); }
        observer.unobserve(el);
        active.delete(el);
      }, 1000));
    };
    const observer = new IntersectionObserver((entries) => {
      for (const { target, intersectionRatio } of entries) {
        if (intersectionRatio < 0.5) { cancel(target); active.delete(target); continue; }
        const rule = rules.find(([selector]) => target.matches(selector))?.[1];
        if (rule) { active.set(target, rule); start(target, rule); }
      }
    }, { threshold: [0, 0.5] });
    document.addEventListener("visibilitychange", () => {
      for (const [el, rule] of active) document.visibilityState === "visible" ? start(el, rule) : cancel(el);
    });
    const observe = (el) => {
      if (observed.has(el)) return;
      observed.add(el);
      if (el.closest(".ai-summary[open]")) el.closest(".ai-summary").setAttribute("data-initially-open", "");
      observer.observe(el);
    };
    const scan = (node) => {
      if (node.nodeType !== 1) return;
      if (node.matches(selectors)) observe(node);
      if (node.childElementCount) node.querySelectorAll(selectors).forEach(observe);
    };
    scan(document.body);
    new MutationObserver((mutations) => {
      for (const m of mutations) for (const node of m.addedNodes) scan(node);
    }).observe(document.body, { childList: true, subtree: true });
  }

  // Scroll depth on pages at least one and a half screens long.
  const marks = [25, 50, 75, 100];
  addEventListener("scroll", () => {
    const doc = document.documentElement;
    if (doc.scrollHeight < innerHeight * 1.5) return;
    const pct = (scrollY / (doc.scrollHeight - innerHeight)) * 100;   // of the distance there is to scroll
    while (marks.length && pct >= marks[0] - 1) track("scroll_depth", { milestone: marks.shift() });
  }, { passive: true });

  // Check Pagefind's rendered state. Keep terms and result titles local.
  const box = document.getElementById("search");
  let searchTimer, reported = "", lastMessage = null, searchFailed = false;
  function reportSearch() {
    if (!box || searchFailed) return;
    const term = box.querySelector("input")?.value?.trim();
    const message = box.querySelector(".pagefind-ui__message")?.textContent?.trim() || "";
    if (!term || term === reported || !message || /searching|szukam|wyszukiw|ładowanie|loading/i.test(message)) return;
    const hits = box.querySelectorAll(".pagefind-ui__result").length;
    if (!hits && !/no results|brak wynik|nie znaleziono|0 wynik|0 results/i.test(message)) return;
    const number = message.replace(/(\d)\s+(?=\d)/g, "$1").match(/\d+/);
    const results_count = hits ? Math.max(hits, Number(number?.[0] || 0)) : 0;
    reported = term;
    track("search", { results_count });
    if (!results_count) track("search_no_results", { results_count });
  }
  document.addEventListener("focusin", ({target}) => {
    if (target.matches?.("#site-q, #search input")) track("search_open", { entry_point: target.id === "site-q" ? "header" : "search_page" });
  });
  const searchError = (stage) => {
    if (searchFailed) return;
    searchFailed = true;
    track("search_error", { stage, error_type: "data" });
  };
  if (box && page === "szukaj") {
    box.addEventListener("input", () => {
      clearTimeout(searchTimer);
      if (!box.querySelector("input")?.value) reported = "";
      lastMessage = box.querySelector(".pagefind-ui__message")?.textContent;
      searchFailed = false;
    });
    const update = () => {
      clearTimeout(searchTimer);
      if (box.querySelector(".pagefind-ui__error")) return searchError("query");
      const message = box.querySelector(".pagefind-ui__message")?.textContent;
      if (message && message !== lastMessage) {
        lastMessage = message;
        searchTimer = setTimeout(reportSearch, 350);
      }
    };
    new MutationObserver(update).observe(box, { subtree: true, childList: true, characterData: true });
    if (!window.PagefindUI) searchError("index");
    else update();
  }

  if (PAGE_TYPE === "404") track("page_not_found", { referrer_type, item_type: folders[location.pathname.split("/")[1]] || "unknown" });

  // Group failures by source. Never include a raw URL, stack, rejection or form field.
  const hostOf = (url) => url.origin === location.origin ? "site" : sourceType(url.hostname);
  const errorType = (error) => ["TypeError", "RangeError", "ReferenceError", "SyntaxError"].includes(error?.name) ? error.name : "other";
  addEventListener("error", (e) => {
    const t = e.target;
    if (t?.tagName === "IMG") {
      try { track("resource_error", { request_host: hostOf(new URL(t.currentSrc || t.src, location.href)), page_type: PAGE_TYPE }); }
      catch { /* malformed URL */ }
    } else if (e.filename && e.filename.startsWith(location.origin + "/")) {
      track("js_error", { error_type: errorType(e.error), error_source: "script" });
    }
  }, true);
  addEventListener("unhandledrejection", ({reason}) => {
    if (reason?.name !== "AbortError" && (!reason?.stack || String(reason.stack).includes(location.origin))) {
      track("js_error", { error_type: errorType(reason), error_source: "promise" });
    }
  });

  // Observe only the app's own data requests and the Sejm API. Never instrument GA/GTM, opaque or aborted calls.
  const fetch0 = window.fetch;
  if (fetch0) window.fetch = function (input, init) {
    let url;
    try { url = new URL(input?.url || input, location.href); } catch { return fetch0.apply(this, arguments); }
    if (url.origin !== location.origin && url.hostname !== "api.sejm.gov.pl") return fetch0.apply(this, arguments);
    const start = performance.now();
    const feature = url.pathname.includes("/pagefind/") ? "search" : url.pathname.startsWith("/srv/") ? "server"
      : url.pathname.startsWith("/dane/") ? "data" : "api";
    const failed = (status_code) => {
      track("request_failed", { request_host: hostOf(url), feature, status_code });
      if (feature === "search" && box) searchError("index");
    };
    return fetch0.apply(this, arguments).then((res) => {
      const ms = Math.round(performance.now() - start);
      if (!res.ok && res.type !== "opaque" && res.type !== "opaqueredirect") failed(res.status);
      else if (res.ok && ms > 5000) track("request_slow", { request_host: hostOf(url), feature, duration_ms: ms });
      return res;
    }, (err) => {
      if (err?.name !== "AbortError" && !init?.signal?.aborted && !input?.signal?.aborted) failed(0);
      throw err;
    });
  };

  // HTML media only. Enhanced measurement owns YouTube embeds. Track actual playback rather than autoplay attempts.
  const playback = new WeakMap();
  const media = ({type, target: video}) => {
    if (video.tagName !== "VIDEO" || !consented()) return;
    if (!playback.has(video) || type === "emptied") playback.set(video, { marks: new Set(), seconds: 0 });
    const run = playback.get(video);
    const live = video.dataset.live === "yes" || video.classList.contains("live-video") || video.closest(".sched-row.is-live") || video.duration === Infinity;
    const info = { media_type: live ? "live" : "vod", provider: "sejm" };
    if (type === "error") {
      if (!run.failed) track("media_error", { ...info, stage: run.started ? "playback" : "startup", error_type: "player" });
      run.failed = true;
      return;
    }
    if (type === "playing") {
      if (!run.started) track("media_start", { ...info, mode: video.autoplay ? "auto" : "manual" });
      run.started = true;
      run.last = video.currentTime;
    }
    if (!run.started) return;
    if (type === "pause" || type === "seeking" || type === "waiting") run.last = null;
    if (type === "timeupdate" && !video.seeking && !video.paused) {
      const delta = run.last == null ? 0 : video.currentTime - run.last;
      if (delta > 0 && delta < 3) run.seconds += delta;
      run.last = video.currentTime;
    }
    const value = live ? run.seconds : video.duration > 0 ? 100 * run.seconds / video.duration : 0;
    for (const milestone of (live ? [30, 300] : [25, 50, 75, 100])) {
      if ((milestone === 100 ? type === "ended" : value >= milestone) && !run.marks.has(milestone)) {
        run.marks.add(milestone);
        track("media_progress", { ...info, milestone, mode: live ? "seconds" : "percent" });
      }
    }
    if (type === "ended") playback.delete(video);
  };
  for (const type of ["playing","pause","waiting","timeupdate","seeking","ended","emptied","error"]) document.addEventListener(type, media, true);

  // Local web-vitals distribution, including INP grouping and CLS session windows.
  const vitals = {};
  const src = document.currentScript?.src;
  if (src && typeof PerformanceObserver !== "undefined" && consented()) {
    import(new URL("vendor/web-vitals-5.1.0.js", src).href).then(({ onLCP, onINP, onCLS }) => {
      const opts = { reportAllChanges: true };
      onLCP(({value}) => { vitals.lcp_ms = Math.round(value); }, opts);
      onINP(({value}) => { vitals.inp_ms = Math.round(value); }, opts);
      onCLS(({value}) => { vitals.cls_x1000 = Math.round(value * 1000); }, opts);
    }).catch(() => { /* unsupported or blocked, do not report fabricated zeroes */ });
  }
  let perfSent = false;
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "hidden" || perfSent) return;
    perfSent = true;
    const nav = window.performance?.getEntriesByType?.("navigation")?.[0];
    if (nav?.responseStart) vitals.ttfb_ms = Math.round(nav.responseStart);
    if (nav?.loadEventEnd) vitals.load_ms = Math.round(nav.loadEventEnd);
    const ratings = [["lcp_ms",2500,4000], ["cls_x1000",100,250], ["inp_ms",200,500]]
      .filter(([key]) => key in vitals).map(([key,good,poor]) => vitals[key] <= good ? 0 : vitals[key] <= poor ? 1 : 2);
    if (ratings.length) vitals.perf_rating = ["good","needs_improvement","poor"][Math.max(...ratings)];
    if (Object.keys(vitals).length) track("page_perf", vitals);
  });
})();
