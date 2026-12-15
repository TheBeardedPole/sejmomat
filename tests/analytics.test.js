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

function browser({ consent = null, game = false, blockedStorage = false, url = "https://sejmomat.pl/" } = {}) {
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
    addEventListener() {}, visibilityState: "visible",
    get cookie() { return "_ga=one; _ga_134T088FZ4=two; theme=dark"; },
    set cookie(value) { cookieWrites.push(value); },
  };
  const storage = {
    getItem(key) { if (blockedStorage) throw Error("storage denied"); return store.get(key) ?? null; },
    setItem(key, value) { if (blockedStorage) throw Error("storage denied"); store.set(key, value); },
    removeItem(key) { store.delete(key); },
  };
  const globals = { document, localStorage: storage, sessionStorage: storage, location: new URL(url),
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
