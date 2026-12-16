// Consent and the site's GTM data-layer contract. Run: node --test tests/analytics.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const analytics = fs.readFileSync(path.join(__dirname, "../static/analytics.js"), "utf8");
const app = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
const sm = fs.readFileSync(path.join(__dirname, "../static/sm.js"), "utf8");   // window.SM, which app.js uses
const ID = "G-134T088FZ4";
const KEY = "sejmomat-consent";
const granted = { v: 5, optional: true, ga: ID };

function browser({ fetch, consent = null, game = false, blockedStorage = false, url = "https://sejmomat.pl/" } = {}) {
  const store = new Map(consent ? [[KEY, JSON.stringify(consent)]] : []);
  const listeners = new Map();
  const nodes = [], scripts = [], cookieWrites = [];
  let context;
  const node = (tagName) => {
    const el = { tagName: tagName.toUpperCase(), children: [], dataset: {}, style: {},
      append(...children) {
        this.children.push(...children);
        if (this.tagName !== "HEAD") return;
        for (const child of children) {
          scripts.push(child.src);
          if (child.src?.includes("static/analytics.js")) vm.runInContext(analytics, context);
        }
      },
      setAttribute(key, value) { this[key] = value; },
      getAttribute(key) { return this[key] ?? null; },
      querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
    };
    nodes.push(el);
    return el;
  };
  const document = { body: node("body"), head: node("head"), documentElement: { lang: "pl" },
    querySelector(selector) {
      if (selector === 'meta[name="sejmomat-ga"]') return game ? null : { content: ID };
      if (selector === 'meta[name="sejmdle-game"]') return game ? { content: "twarze" } : null;
      if (selector === 'script[src*="static/app.js"]') return { getAttribute: () => "static/app.js?v=test" };
      return null;
    },
    querySelectorAll: () => [], getElementById: () => null, createElement: node,
    addEventListener(name, fn) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(fn);
    }, visibilityState: "visible",
    get cookie() { return "_ga=one; _ga_134T088FZ4=two; theme=dark"; },
    set cookie(value) { cookieWrites.push(value); },
  };
  const storage = {
    getItem(key) { if (blockedStorage) throw Error("storage denied"); return store.get(key) ?? null; },
    setItem(key, value) { if (blockedStorage) throw Error("storage denied"); store.set(key, value); },
    removeItem(key) { store.delete(key); },
  };
  const globals = { document, fetch, localStorage: storage, sessionStorage: storage, location: new URL(url),
    URL, URLSearchParams, console, performance: { now: () => 0 },
    setTimeout() {}, setInterval() {}, clearTimeout() {},
    addEventListener(name, fn) { if (!listeners.has(name)) listeners.set(name, []); listeners.get(name).push(fn); },
  };
  globals.window = globals;
  context = vm.createContext(globals);
  if (!game) vm.runInContext(sm, context);   // before app.js, as on every page (templates/base.html)
  vm.runInContext(game ? analytics : app, context);
  const choose = (label) => nodes.find((n) => n.textContent === label).onclick();
  return { context, scripts, cookieWrites, store,
    dispatch(type, target) {
      for (const fn of listeners.get(type) || []) fn({ type, target });
    },
    agree: () => choose("Zgadzam się"), deny: () => choose("Tylko niezbędne"),
    reloadAnalytics: () => vm.runInContext(analytics, context),
    events: () => (context.dataLayer || []).filter((x) => x.event === "sejmomat_event"),
    storageChange(value) {
      if (value) store.set(KEY, JSON.stringify(value)); else store.delete(KEY);
      for (const fn of listeners.get("storage") || []) fn({ key: KEY });
    },
  };
}

test("no optional scripts or events before consent or after rejection", () => {
  const b = browser();
  assert.deepEqual(b.scripts, []);
  b.deny();
  assert.deepEqual(b.scripts, []);
  assert.equal(b.context.smTrack, undefined);
  assert.equal(b.context[`ga-disable-${ID}`], true);
});

test("grant loads one GTM container; withdrawal stops events and removes GA cookies; re-grant resumes", () => {
  const b = browser();
  b.agree();
  assert.deepEqual(b.scripts, ["static/analytics.js?v=test", "https://www.googletagmanager.com/gtm.js?id=GTM-K2WGG5LR"]);
  const command = b.context.dataLayer.find((x) => x[0] === "consent");
  assert.equal(command[0], "consent");
  assert.equal(command[2].analytics_storage, "granted");
  assert.equal(command[2].ad_user_data, "denied");
  b.context.smTrack("ui_click", { ui_label: "test" });
  b.deny();
  assert.equal(b.context[`ga-disable-${ID}`], true);
  b.context.smTrack("ui_click", {});
  assert.equal(b.events().length, 1);
  assert.equal(b.cookieWrites.length, 6);
  b.agree();
  b.reloadAnalytics();
  b.context.smTrack("ui_click", {});
  assert.equal(b.context[`ga-disable-${ID}`], false);
  assert.equal(b.events().length, 2);
  assert.equal(b.scripts.length, 2);
});

test("stored consent initializes analytics once with page type and debug state", () => {
  const b = browser({ consent: granted, url: "https://sejmomat.pl/en/posel/1.html?sm_debug=1" });
  const boot = b.context.dataLayer[0];
  assert.equal(boot.sm_ga_id, ID);
  assert.equal(boot.sm_content_group, "mp");
  assert.equal(boot.sm_debug, true);
  assert.equal(b.scripts.length, 2);
});

test("page timing is optional, reported once and never fabricated", () => {
  for (const available of [false, true]) {
    const b = browser({ consent: granted });
    if (available) b.context.performance.getEntriesByType = (type) =>
      type === "navigation" ? [{ responseStart: 23.9, loadEventEnd: 121.1 }] : [];
    b.context.document.visibilityState = "hidden";
    b.dispatch("visibilitychange");
    b.dispatch("visibilitychange");
    const timing = b.events().filter((e) => e.sm_event_name === "page_perf");
    assert.equal(timing.length, available ? 1 : 0);
    if (available) {
      assert.equal(timing[0].sm_event_params.ttfb_ms, 24);
      assert.equal(timing[0].sm_event_params.load_ms, 121);
      assert.equal(timing[0].sm_event_params.inp_ms, undefined);
    }
  }
});

test("consent still works for this page when browser storage is unavailable", () => {
  const b = browser({ blockedStorage: true });
  b.agree();
  assert.equal(b.scripts.length, 2);
  b.context.smTrack("ui_click");
  b.deny();
  b.context.smTrack("ui_click");
  assert.equal(b.events().length, 1);
});

test("another tab's consent is applied on the main site, including first grant and withdrawal", () => {
  const b = browser();
  b.storageChange(granted);
  assert.equal(b.scripts.length, 2);
  b.storageChange(null);
  assert.equal(b.context[`ga-disable-${ID}`], true);
  b.context.smTrack("ui_click");
  assert.equal(b.events().length, 0);
});

test("Sejmdle rejects old consent and observes withdrawal and re-grant from another tab", () => {
  for (const consent of [null, { ...granted, v: 4 }, { ...granted, optional: false }]) {
    assert.deepEqual(browser({ game: true, consent }).scripts, []);
  }
  const b = browser({ game: true, consent: granted, url: "https://sejmomat.pl/sejmdle/twarze.html" });
  assert.equal(b.scripts.length, 1);
  b.context.smTrack("game_start", { game: "twarze" });
  b.storageChange({ v: 5, optional: false });
  b.context.smTrack("game_complete", { result: "win" });
  assert.equal(b.events().length, 1);
  assert.equal(b.context[`ga-disable-${ID}`], true);
  b.storageChange(granted);
  b.context.smTrack("game_complete", { result: "win" });
  assert.equal(b.events().length, 2);
});

test("event payloads retain values, do not inherit previous parameters, and retain rate limits", () => {
  const b = browser({ consent: granted });
  b.context.smTrack("search", { search_term: "ustawa", results_count: 7 });
  b.context.smTrack("tierlist_export", { placed: 12, tiers: 6, theme: "dark" });
  const data = b.context.dataLayer;
  const last = b.events().at(-1);
  assert.equal(last.sm_event_name, "tierlist_export");
  assert.equal(last.sm_event_params.placed, 12);
  assert.equal(last.sm_event_params.search_term, undefined);
  assert.equal(data[data.indexOf(last) - 1].sm_event_params, null);
  for (let i = 0; i < 80; i++) b.context.smTrack("ui_click", { ui_label: "test" });
  assert.equal(b.events().filter((x) => x.sm_event_name === "ui_click").length, 60);
});

test("page context, arbitrary terms, error details and answers are stripped before GTM", () => {
  const b = browser({ consent: granted, url: "https://sejmomat.pl/en/kompas.html?q=private#k=1YNASS" });
  const boot = b.context.dataLayer[0];
  assert.equal(boot.sm_page_location, "https://sejmomat.pl/en/kompas.html");
  assert.equal(boot.sm_content_group, "kompas");
  b.context.smTrack("kompas_first_answer", {
    quiz_variant: "short", answered_count: 1, total_count: 30, answer: "Y", ui_label: "Yes",
    item_id: 234, search_term: "private", request_path: "private", error_message: "private", action_id: "a@b.pl",
  });
  assert.deepEqual({ ...b.events()[0].sm_event_params }, { quiz_variant: "short", answered_count: 1, total_count: 30 });
  assert.doesNotMatch(JSON.stringify(b.context.dataLayer), /private|1YNASS/);
});

test("private controls do not trigger generic click, change, dead or rage tracking", () => {
  const b = browser({ consent: granted });
  for (const section of ["#kompas", "#ankieta", "#liga", "#tierlist", "#pred", "#game", "#sim"]) {
    const target = { closest: (query) => query.split(", ").includes(section) ? target : null, matches: () => true };
    for (let i = 0; i < 4; i++) b.dispatch("click", target);
    b.dispatch("change", target);
  }
  assert.equal(b.events().length, 0);
});

test("only first-party and Sejm failures are observed, without identifiers or recursive GA errors", async () => {
  const b = browser({ consent: granted, fetch: async (url) => {
    if (url === "/abort") throw Object.assign(new Error(), { name: "AbortError" });
    return { status: 503, ok: false };
  } });
  for (const url of ["https://region1.google-analytics.com/g/collect", "https://www.googletagmanager.com/gtm.js", "/dane/private.json?token=something"]) {
    assert.equal((await b.context.fetch(url)).status, 503);
  }
  await assert.rejects(b.context.fetch("/abort"));
  assert.equal(b.events().length, 1);
  assert.deepEqual({ ...b.events()[0].sm_event_params }, { feature: "data", request_host: "site", status_code: 503 });
});

test("media starts once across pause and seek, and reports only reached milestones", () => {
  const b = browser({ consent: granted });
  const video = { tagName: "VIDEO", classList: { contains: () => false }, dataset: {}, closest: () => null, duration: 8, currentTime: 0 };
  b.dispatch("playing", video);
  video.currentTime = 2;
  b.dispatch("timeupdate", video);
  b.dispatch("pause", video);
  b.dispatch("seeking", video);
  video.currentTime = 7;
  b.dispatch("playing", video);
  b.dispatch("timeupdate", video);
  b.dispatch("ended", video);
  assert.deepEqual([...b.events()].map(e => e.sm_event_name), ["media_start", "media_progress", "media_progress"]);
  assert.deepEqual([...b.events()].slice(1).map(e => e.sm_event_params.milestone), [25, 100]);
});

test("every declared parameter resolves in the native GTM event or destination tag", () => {
  const c = JSON.parse(fs.readFileSync(path.join(__dirname, "../analytics/gtm-container.json"), "utf8")).containerVersion;
  const variables = new Map(c.variable.map(v => ["{{" + v.name + "}}", v.parameter.find(p => p.key === "name")?.value]));
  const keys = [...analytics.matchAll(/const (?:dimensions|metrics) = new Set\("([^"]+)"/g)].flatMap(m => m[1].split(" "));
  const mapping = (type) => new Map(c.tag.find(t => t.type === type).parameter.find(p => p.type === "LIST").list
    .map(row => [row.map[0].value, variables.get(row.map[1].value)]));
  const tag = mapping("gaawe"), config = mapping("dest_ga");
  assert.ok(keys.length > 50);
  for (const key of keys) assert.equal(tag.get(key), key === "page_lang" ? "sm_page_lang" : "sm_event_params." + key);
  for (const key of ["page_location", "page_referrer", "page_lang"]) assert.equal(config.get(key), "sm_" + key);
  for (const key of ["ui_label", "search_term", "error_message", "request_path", "missing_path"]) assert.equal(tag.has(key), false);
  assert.equal(c.tag.filter(t => t.type === "gaawe").length, 1);
});
