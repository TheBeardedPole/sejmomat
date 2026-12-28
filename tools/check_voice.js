// The site by voice on the built site (site/) in headless Chrome, with a scripted SpeechRecognition and a silent
// speechSynthesis in place of the browser's: the Kompas from the keyboard to its result, the search, the consent, the
// errors, and axe on the panel and the consent box. A real microphone, voice or service is not tried here.
//
//   NODE_PATH=/tmp/pp/node_modules node tools/check_voice.js [site]
"use strict";
const assert = require("assert/strict");
const fs = require("fs");
const http = require("http");
const path = require("path");
const puppeteer = require("puppeteer-core");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const SITE = path.resolve(process.argv[2] || "site");
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml" };
const CHROME = [process.env.CHROME_PATH, "/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find((p) => p && fs.existsSync(p));

const server = http.createServer((req, res) => {
  let file = path.join(SITE, decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (!file.startsWith(SITE)) { res.writeHead(403); res.end(); return; }
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
  fs.readFile(file, (err, body) => { res.writeHead(err ? 404 : 200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" }); res.end(err ? "" : body); });
});

// in the page, before its scripts: `__say([[text, confidence], …])` is what the reader says once it listens
const fake = (mode) => {
  const log = window.__log = { spoken: [], starts: 0, listening: false, overlap: 0, installs: 0 };
  let live = null;
  let speaking = false;
  Object.defineProperty(window, "SpeechSynthesisUtterance", { value: class { constructor(t) { this.text = t; } } });
  const voices = [{ name: "Zosia", voiceURI: "zosia", lang: "pl-PL", localService: true, default: true }, { name: "Google polski", voiceURI: "google", lang: "pl-PL", localService: false },
    { name: "Samantha", voiceURI: "samantha", lang: "en-US", localService: true }];
  Object.defineProperty(window, "speechSynthesis", { value: {
    getVoices: () => voices, get speaking() { return speaking; }, pending: false, cancel() { speaking = false; }, addEventListener() {},
    speak(u) { if (u.text.trim()) { log.spoken.push(u.text); log.voice = u.voice?.name; } if (live) log.overlap += 1; speaking = true; setTimeout(() => { speaking = false; u.onend?.(); }, 1); },
  } });
  delete window.webkitSpeechRecognition;
  Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: mode === "none" ? undefined : class {
    static async available({ processLocally }) { return processLocally ? (mode === "local" ? "available" : "unavailable") : "available"; }
    static async install() { log.installs += 1; return true; }
    start() {
      log.starts += 1; live = this; log.local = this.processLocally === true;
      setTimeout(() => { if (live !== this) return; if (mode === "denied") { this.onerror({ error: "not-allowed" }); live = null; this.onend(); return; } log.listening = true; if (speaking) log.overlap += 1; this.onstart?.(); }, 1);
    }
    abort() { if (live === this) { live = null; log.listening = false; setTimeout(() => this.onend?.(), 1); } }
    stop() { this.abort(); }
  } });
  window.__say = (alts) => {
    const r = live;
    if (!r) throw new Error("said while nobody listens");
    live = null; log.listening = false;
    if (alts) { const res = alts.map(([transcript, confidence]) => ({ transcript, confidence })); res.isFinal = true; r.onresult({ results: [res] }); } else r.onerror({ error: "no-speech" });
    r.onend();
  };
};

(async () => {
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
  const open = async (url, mode = "cloud", size = { width: 1440, height: 900 }) => {
    const context = await browser.createBrowserContext(), tab = await context.newPage();
    tab.setDefaultTimeout(8000);
    await tab.setViewport(size);
    await tab.setBypassCSP(true);
    await tab.setRequestInterception(true);
    tab.on("request", (r) => (/^(data|blob):/.test(r.url()) || r.url().startsWith(origin) ? r.continue() : r.abort("blockedbyclient")));
    tab.errors = [];
    tab.on("pageerror", (e) => tab.errors.push(e.message));
    await tab.evaluateOnNewDocument(fake, mode);
    await tab.goto(`${origin}/${url}`, { waitUntil: "load" });
    if (mode !== "none") await tab.waitForSelector(".vc-skip");
    return tab;
  };
  const listens = (tab) => tab.waitForFunction(() => window.__log.listening);
  const spoken = (tab) => tab.evaluate(() => window.__log.spoken.splice(0).join(" "));
  // says it, and gives back what the page says before it listens again (or stops)
  const say = async (tab, ...alts) => {
    await listens(tab); await spoken(tab);
    await tab.evaluate((a) => window.__say(a), alts[0] === null ? null : alts.map((a) => (Array.isArray(a) ? a : [a, 0.9])));
    await tab.waitForFunction(() => window.__log.listening || document.querySelector(".vc-main[aria-pressed=true]") === null);
    return spoken(tab);
  };
  const axe = async (tab, where) => {
    await tab.evaluate(AXE);
    const bad = await tab.evaluate(() => window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"], resultTypes: ["violations"], rules: { "target-size": { enabled: true } } })
      .then((r) => r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)));
    assert.deepEqual(bad, [], where);
  };
  const kept = (tab) => tab.evaluate(() => JSON.parse(localStorage.getItem("sejmomat-kompas") || "{}"));
  const agree = async (tab) => { await tab.waitForSelector(".vc-consent[open]"); await tab.click(".vc-consent .btn"); };
  const fits = async (tab, where) => assert.ok(await tab.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where}: wider than the window`);

  const checks = {
    async "Kompas from the keyboard to the result"() {
      const tab = await open("kompas.html");
      await tab.waitForSelector(".kp-length");
      await tab.keyboard.press("Tab"); await tab.keyboard.press("Tab");
      assert.equal(await tab.evaluate(() => document.activeElement.className), "skip-link vc-skip", "second in the Tab order");
      await tab.keyboard.press("Enter");
      await tab.waitForSelector(".vc-consent[open]");
      assert.equal(await tab.evaluate(() => document.activeElement.id), "vc-h", "focus at the start of the consent");
      const text = await tab.$eval(".vc-consent", (d) => d.textContent);
      assert.match(text, /Google, Apple/); assert.match(text, /poglądy polityczne/);
      await axe(tab, "the consent box");
      assert.equal(await tab.evaluate(() => window.__log.starts), 0, "no microphone before the consent");
      await tab.keyboard.press("Tab"); await tab.keyboard.press("Enter");
      await listens(tab);
      assert.match(await spoken(tab), /Wybierz długość/);
      assert.equal(await tab.evaluate(() => window.__log.voice), "Google polski", "the better voice first");
      let heard = await say(tab, "krótki");
      assert.match(heard, /Pytanie 1 z \d+/); assert.match(heard, /Powiedz: tak, nie/);
      const names = await tab.evaluate(() => [...document.querySelectorAll(".kp-chip")].length);
      assert.equal(names, 0, "the clubs are not shown before the answer");
      assert.match(await say(tab, "kluby"), /po swojej odpowiedzi/);
      await axe(tab, "the question with the panel");
      for (const alts of [["ptak"], [["tak", 0.5], ["nie", 0.4]], [["tak", 0.2]], ["tak ale nie"], ["dalej"]]) {
        await say(tab, ...alts);
        assert.deepEqual((await kept(tab)).answers, {}, `nothing saved from ${JSON.stringify(alts)}`);
      }
      heard = await say(tab, "Nie.");
      assert.match(heard, /Zapisane: Nie/); assert.match(heard, /dalej/);
      assert.deepEqual(Object.values((await kept(tab)).answers), ["N"]);
      assert.ok(await tab.evaluate(() => document.activeElement.classList.contains("vc-main")), "the focus stays on the panel's button");
      assert.match(await say(tab, "tak"), /Zmienić na: Tak/);
      assert.deepEqual(Object.values((await kept(tab)).answers), ["N"], "not overwritten without „zmień”");
      assert.match(await say(tab, "zmień"), /Zapisane: Tak/);
      assert.deepEqual(Object.values((await kept(tab)).answers), ["Y"]);
      assert.match(await say(tab, "kluby"), /PiS|Prawo/);
      assert.match(await say(tab, "dalej"), /Pytanie 2 z/);
      assert.match(await say(tab, "pomiń"), /Pytanie 3 z/);
      assert.match(await say(tab, "wstecz"), /Pytanie 2 z/);
      assert.match(await say(tab, "pomiń"), /Pytanie 3 z/);
      assert.match(await say(tab, null), /Powiedz: tak, nie/, "reminded after a silence");
      // a tap or a key in between: the voice goes on from there
      await listens(tab); await tab.click(".kp-ab.kp-Y"); await listens(tab);
      assert.match(await spoken(tab), /Zapisane: Tak/);
      const total = await tab.evaluate(() => Number(document.querySelector(".kp-progress").getAttribute("aria-valuemax")));
      await say(tab, "dalej");
      for (let i = 4; i < total; i++) { await say(tab, i % 2 ? "tak" : "nie"); await say(tab, "dalej"); }
      assert.match(await say(tab, "wstrzymuję się"), /ostatnie pytanie/);
      heard = await say(tab, "dalej");
      assert.match(heard, /Twój wynik/); assert.match(heard, /Siedzisz obok/);
      await tab.waitForFunction(() => !window.__log.listening && document.querySelector(".kp-voice").hidden);
      const log = await tab.evaluate(() => window.__log);
      assert.equal(log.overlap, 0, "never listens while it speaks");
      assert.deepEqual(tab.errors, []);
    },
    async "Kompas: stop, silence, a phone"() {
      const tab = await open("kompas.html", "cloud", { width: 320, height: 640 });
      await tab.waitForSelector(".kp-length");
      await tab.click(".kp-voice .vc-main"); await agree(tab); await listens(tab);
      await fits(tab, "the start screen");
      await say(tab, "krótki"); await fits(tab, "a question");
      await tab.click(".kp-voice summary"); await tab.waitForSelector(".vc-opts select"); await fits(tab, "the settings");
      await axe(tab, "the phone with the settings");
      assert.match(await say(tab, "stop"), /Koniec/);
      const starts = await tab.evaluate(() => window.__log.starts);
      await tab.keyboard.down("Control"); await tab.keyboard.down("Shift"); await tab.keyboard.press("Enter"); await tab.keyboard.up("Shift"); await tab.keyboard.up("Control");
      await listens(tab);   // the consent is remembered
      assert.equal(await tab.evaluate(() => window.__log.starts), starts + 1);
      await say(tab, null); await say(tab, null);
      assert.match(await say(tab, null), /Nic nie słychać/);
      assert.equal(await tab.$eval(".kp-voice .vc-main", (b) => b.getAttribute("aria-pressed")), "false");
      assert.deepEqual(tab.errors, []);
    },
    async "search: a name, a page, a doubtful one"() {
      const tab = await open("index.html");
      const keys = async () => { await tab.keyboard.down("Control"); await tab.keyboard.down("Shift"); await tab.keyboard.press("Enter"); await tab.keyboard.up("Shift"); await tab.keyboard.up("Control"); };
      await keys();
      await tab.waitForSelector(".vc-consent[open]");
      assert.doesNotMatch(await tab.$eval(".vc-consent", (d) => d.textContent), /poglądy/);
      await agree(tab); await listens(tab);
      await axe(tab, "the search window with the panel");
      assert.match(await say(tab, "pokaż Kukisa"), /Czy chodzi o: Paweł Kukiz/);
      assert.match(await say(tab, "nie"), /Czego szukasz/);
      assert.match(await say(tab, "ble ble xyzq"), /Nic nie pasuje|Nie mam pewności|Czy chodzi/);
      assert.match(await say(tab, "pokaż Kukiza"), /^Paweł Kukiz, poseł.*Otworzyć\?/);
      assert.match(new URL(tab.url()).pathname, /index|^\/$/, "nothing opens before „tak”");
      await listens(tab);
      await Promise.all([tab.waitForNavigation(), tab.evaluate(() => window.__say([["tak", 0.9]]))]);
      assert.match(tab.url(), /\/posel\/\d+\.html$/);
      assert.match(await tab.$eval("h1", (h) => h.textContent), /Kukiz/);
      await tab.waitForSelector(".vc-skip");
      assert.equal(await tab.evaluate(() => window.__log.starts), 0, "the microphone is off on the new page");
      await keys(); await listens(tab);
      assert.match(await say(tab, "ostatnie posiedzenie"), /Ostatnie posiedzenie. Otworzyć/);
      await listens(tab);
      await Promise.all([tab.waitForNavigation(), tab.evaluate(() => window.__say([["tak", 0.9]]))]);
      assert.match(tab.url(), /\/ostatnie-posiedzenie\.html$/);
      await tab.waitForSelector(".vc-skip"); await keys(); await listens(tab);
      await tab.keyboard.press("Escape");
      await tab.waitForFunction(() => !window.__log.listening);   // the window closed: the microphone off
      assert.deepEqual(tab.errors, []);
    },
    async "English"() {
      const tab = await open("en/kompas.html");
      await tab.waitForSelector(".kp-length"); await tab.click(".kp-voice .vc-main"); await agree(tab);
      await listens(tab); await say(tab, "short");
      assert.match(await say(tab, "yes"), /Saved: Yes/);
      assert.deepEqual(tab.errors, []);
    },
    async "on the device, refused, cancelled, withdrawn, unsupported"() {
      const [local, denied, cancel, none] = await Promise.all([open("kompas.html", "local"), open("index.html", "denied"), open("index.html"), open("kompas.html", "none")]);
      await local.waitForSelector(".kp-length"); await local.click(".kp-voice .vc-main"); await local.waitForSelector(".vc-consent[open]");
      assert.match(await local.$eval(".vc-consent", (d) => d.textContent), /Nagranie głosu go nie opuszcza/);
      await agree(local); await listens(local);
      assert.deepEqual(await local.evaluate(() => [window.__log.local, window.__log.voice]), [true, "Zosia"], "device only: no voice over the internet either");
      // agreed to the browser's maker in the search, then on this device in the Kompas: the Kompas stays on the device
      await local.evaluate(() => localStorage.setItem("sejmomat-glos", JSON.stringify({ consent: { v: 1, at: 1, search: { cloud: true } } })));
      await local.reload({ waitUntil: "load" }); await local.waitForSelector(".kp-length"); await local.waitForSelector(".vc-skip");
      await local.click(".kp-voice .vc-main"); await agree(local); await listens(local);
      assert.equal(await local.evaluate(() => window.__log.voice), "Zosia", "the search's consent does not carry over to the Kompas");
      await local.goto(`${origin}/prywatnosc.html`, { waitUntil: "load" });
      await local.waitForSelector("[data-voice-withdraw]:not([hidden])"); await axe(local, "the privacy page");
      await local.click("[data-voice-withdraw]");
      assert.equal(await local.evaluate(() => JSON.parse(localStorage.getItem("sejmomat-glos")).consent), undefined);
      await denied.evaluate(() => document.querySelector(".vc-skip").click()); await agree(denied);
      await denied.waitForFunction(() => /nie ma zgody na mikrofon/.test(document.querySelector(".vc-line").textContent));
      await cancel.evaluate(() => document.querySelector(".vc-skip").click()); await cancel.waitForSelector(".vc-consent[open]"); await cancel.click(".vc-consent .btn2");
      await new Promise((r) => setTimeout(r, 200));
      assert.equal(await cancel.evaluate(() => window.__log.starts + (localStorage.getItem("sejmomat-glos") ? 1 : 0)), 0);
      await none.waitForSelector(".kp-length"); await new Promise((r) => setTimeout(r, 200));
      assert.deepEqual(await none.evaluate(() => [!!document.querySelector(".vc-skip"), document.querySelector(".vc").getBoundingClientRect().height]), [false, 0]);
      for (const t of [local, denied, cancel, none]) assert.deepEqual(t.errors, []);
    },
  };
  let failed = 0;
  await Promise.all(Object.entries(checks).map(async ([name, run]) => {
    try { await run(); console.log(`ok: ${name}`); } catch (e) { failed += 1; console.error(`FAILED: ${name}\n  ${e.stack.split("\n").slice(0, 12).join("\n  ")}`); }
  }));
  await browser.close();
  server.close();
  process.exit(failed ? 1 : 0);
})();
