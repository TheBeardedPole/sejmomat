// Opens a page of every kind (and every Sejmdle game) on the built site (site/) in headless Chrome and fails on what axe-core finds against
// WCAG 2.0 to 2.2, levels A and AA; also on a page wider than a 320px window. Run it on the built site before a release.
// axe finds only part of the barriers: a pass is not a statement of conformance.
//
//   npm install --prefix /tmp/pp puppeteer-core@23 axe-core@4
//   NODE_PATH=/tmp/pp/node_modules node tools/check_a11y.js [site]
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const puppeteer = require("puppeteer-core");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");

const SITE = path.resolve(process.argv[2] || "site");
const TABS = Number(process.env.CHECK_PAGES_TABS) || 4;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2" };
const MODES = {
  desktop: { width: 1440, height: 900, theme: "light" },
  dark: { width: 1440, height: 900, theme: "dark" },
  phone: { width: 390, height: 844, theme: "light" },
  opened: { width: 1440, height: 900, theme: "light" },   // folds and tabs open, the Kompas at its first question
  narrow: { width: 320, height: 640, theme: "light" },
};

const chrome = () => {
  const found = [process.env.CHROME_PATH, "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find((p) => p && fs.existsSync(p));
  if (!found) throw new Error("no Chrome found: set CHROME_PATH");
  return found;
};

// the folder the site is published under (SITE_URL, as /sejm-beta/): 404.html links its files from the domain's root
const BASE = (/<link[^>]+href="(\/[^"]*?)static\//.exec(fs.existsSync(path.join(SITE, "404.html"))
  ? fs.readFileSync(path.join(SITE, "404.html"), "utf8") : "") || [])[1] || "/";
const local = (p) => (p.startsWith(BASE) ? `/${p.slice(BASE.length)}` : p);

const serve = () => {
  const server = http.createServer((req, res) => {
    let file = path.join(SITE, local(decodeURIComponent(new URL(req.url, "http://x").pathname)));
    if (!file.startsWith(SITE)) { res.writeHead(403); res.end(); return; }
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    fs.readFile(file, (err, body) => {
      res.writeHead(err ? 404 : 200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
      res.end(err ? "" : body);
    });
  });
  return new Promise((ok) => server.listen(0, "127.0.0.1", () => ok(server)));
};

// the latest page of a folder, in number order (sittings, votes, bills), or the first (MPs)
const pick = (dir, last = true) => {
  const all = fs.readdirSync(path.join(SITE, dir)).filter((f) => f.endsWith(".html"))
    .sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  return `${dir}/${all[last ? all.length - 1 : 0]}`;
};

const visit = async (browser, origin, { url, mode }) => {
  const { width, height, theme } = MODES[mode];
  const tab = await browser.newPage();
  const errors = [];
  try {
    await tab.setViewport({ width, height });
    await tab.setBypassCSP(true);
    await tab.setRequestInterception(true);
    tab.on("request", (r) => (/^(data|blob):/.test(r.url()) || r.url().startsWith(origin) ? r.continue() : r.abort("blockedbyclient")));
    await tab.evaluateOnNewDocument((t) => localStorage.setItem("sejmomat-theme", t), theme);
    await tab.goto(`${origin}/${url}`, { waitUntil: "load", timeout: 30000 });
    await new Promise((ok) => setTimeout(ok, 1500));
    if (mode === "opened") {
      await tab.evaluate(() => {
        for (const d of [...document.querySelectorAll("main details")].slice(0, 60)) {
          d.open = true;
          // a menu laid over the page is read by itself, not with everything under it
          if ([...d.children].some((c) => getComputedStyle(c).position === "absolute")) d.open = false;
        }
        for (const p of document.querySelectorAll(".tab-panel")) { p.hidden = false; p.classList.add("active"); }
        document.querySelector(".kp-body button:not([role])")?.click();
      });
      await new Promise((ok) => setTimeout(ok, 900));
    }
    if (mode === "narrow") {
      // the elements that make the page wide: without them it is narrower (the innermost last)
      const [wide, by] = await tab.evaluate((limit) => {
        const root = document.documentElement, full = root.scrollWidth, found = [];
        if (full > limit) {
          for (const e of document.querySelectorAll("body *")) {
            const was = e.style.display;
            e.style.display = "none";
            if (root.scrollWidth < full) found.push(`${e.tagName.toLowerCase()}.${e.getAttribute("class") || ""}`);
            e.style.display = was;
          }
        }
        return [full, found.slice(-3).join(" > ")];
      }, width);
      if (wide > width) errors.push(`${wide}px wide in a ${width}px window: ${by}`);
    } else {
      await tab.evaluate(AXE);
      const found = await tab.evaluate((tags) => window.axe.run(document, { runOnly: tags, resultTypes: ["violations"],
        rules: { "target-size": { enabled: true } } }).then((r) => r.violations.map((v) =>
        `${v.id} (${v.nodes.length}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`)), TAGS);
      errors.push(...found);
    }
  } catch (e) {
    errors.push(`did not load: ${e.message}`);
  }
  await tab.close();
  return errors;
};

(async () => {
  // everything at the top, the latest page of every folder (an MP: the first), every Sejmdle game, two English pages
  const top = fs.readdirSync(SITE).filter((f) => f.endsWith(".html")).sort();
  const dirs = fs.readdirSync(SITE).filter((d) => !["en", "static", "dane", "api", "srv", "pagefind"].includes(d)
    && fs.statSync(path.join(SITE, d)).isDirectory() && fs.readdirSync(path.join(SITE, d)).some((f) => f.endsWith(".html"))).sort();
  const urls = [...top, "en/index.html", `en/${pick("posel", false)}`, ...dirs.flatMap((d) => (d === "sejmdle"
    ? fs.readdirSync(path.join(SITE, d)).filter((f) => f.endsWith(".html")).map((f) => `${d}/${f}`) : [pick(d, d !== "posel")]))]
    .filter((u) => fs.existsSync(path.join(SITE, u)));
  const list = Object.keys(MODES).flatMap((mode) => urls.map((url) => ({ url, mode })));
  const server = await serve();
  const browser = await puppeteer.launch({ executablePath: chrome(), headless: true, args: ["--no-sandbox"] });
  const results = new Array(list.length);
  let next = 0;
  await Promise.all(Array.from({ length: TABS }, async () => {
    while (next < list.length) { const i = next++; results[i] = await visit(browser, `http://127.0.0.1:${server.address().port}`, list[i]); }
  }));
  await browser.close();
  server.close();
  const failed = list.filter((_, i) => results[i].length);
  list.forEach((p, i) => { if (results[i].length) console.error(`${p.url} (${p.mode})\n  ${results[i].join("\n  ")}`); });
  if (failed.length) { console.error(`${failed.length} of ${list.length} page views with accessibility errors`); process.exit(1); }
  console.log(`${list.length} page views of ${urls.length} pages: axe found nothing (WCAG 2.2 A and AA)`);
})();
