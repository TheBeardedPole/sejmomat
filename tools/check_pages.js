// Opens one page of every kind on the built site (site/, after `python -m sejmomat build`) in headless Chrome and
// fails on script errors: an uncaught exception or rejected promise, an error the page logs, a file of the site's own
// that does not load. The browser scripts have few tests of their own (sm.test.js, home.test.js, analytics.test.js);
// this catches one that breaks a page, as a change to a shared one (static/sm.js) could on any of them.
//
//   npm install --prefix /tmp/pp puppeteer-core@23
//   NODE_PATH=/tmp/pp/node_modules node tools/check_pages.js [site]
//
// Chrome: CHROME_PATH, else the usual places on Linux and macOS. The pages: every page at the top of the site and
// one in each folder (an MP, a vote, a club…), the English home page and one English MP, every Sejmdle game; the home
// page and an MP's page again in each look (Klasyczny, Neon) and in the dark theme. The site is served here; requests
// to other hosts are cut off (as with the Sejm's API or YouTube down), and /srv/ (PHP on the host) answers 404:
// a page must cope with both. So does pagefind/, the search index update.yml makes after the build. Run by .github/workflows/tests.yml after its build.
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const puppeteer = require("puppeteer-core");

const SITE = path.resolve(process.argv[2] || "site");
const WAIT = 1500;   // ms after "load" for scripts that fetch their data and draw
const TABS = Number(process.env.CHECK_PAGES_TABS) || 4;   // pages open at once (GitHub's runner has 4 cores)
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript",
  ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
  ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".txt": "text/plain", ".xml": "application/xml",
  ".mp3": "audio/mpeg", ".pdf": "application/pdf" };
// errors a page logs that are not the page's fault: the requests cut off above
const IGNORED = [/Failed to load resource: net::ERR_FAILED/, /Failed to load resource: net::ERR_BLOCKED/];

function chrome() {
  const found = [process.env.CHROME_PATH, "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium",
    "/usr/bin/chromium-browser", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium"].find((p) => p && fs.existsSync(p));
  if (!found) throw new Error("no Chrome found: set CHROME_PATH");
  return found;
}

function serve() {
  const server = http.createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
    // PHP on the host, and the search index update.yml makes after the build: as if not there
    if (p.startsWith("/srv/") || p.startsWith("/pagefind/")) { res.writeHead(404); res.end(); return; }
    let file = path.join(SITE, p);
    if (!file.startsWith(SITE)) { res.writeHead(403); res.end(); return; }
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    fs.readFile(file, (err, body) => {
      if (err) { res.writeHead(404); res.end(); return; }
      res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
      res.end(body);
    });
  });
  return new Promise((ok) => server.listen(0, "127.0.0.1", () => ok(server)));
}

// One page of every kind: everything at the top, the first page (in number order) of each folder.
function pages() {
  const list = [];
  const html = (dir) => fs.readdirSync(path.join(SITE, dir)).filter((f) => f.endsWith(".html"))
    .sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  for (const f of html(".")) list.push({ url: f });
  for (const d of fs.readdirSync(SITE).sort()) {
    const dir = path.join(SITE, d);
    if (!fs.statSync(dir).isDirectory() || ["en", "static", "dane", "api", "srv", "pagefind"].includes(d)) continue;
    const files = html(d);
    if (d === "sejmdle") files.forEach((f) => list.push({ url: `${d}/${f}` }));   // each game is its own page
    else if (files.length) list.push({ url: `${d}/${files[0]}` });
  }
  const mp = list.find((p) => p.url.startsWith("posel/")).url;
  list.push({ url: "en/index.html" }, { url: `en/${mp}` });
  for (const url of ["index.html", mp]) {
    for (const style of ["klasyczny", "neon"]) list.push({ url, storage: { "sejmomat-style": style }, label: style });
    list.push({ url, storage: { "sejmomat-theme": "dark" }, label: "dark" });
  }
  return list;
}

async function visit(browser, origin, page) {
  const tab = await browser.newPage();
  const errors = [];
  await tab.setRequestInterception(true);
  tab.on("request", (r) => (r.url().startsWith(origin) || r.url().startsWith("data:") || r.url().startsWith("blob:")
    ? r.continue() : r.abort("blockedbyclient")));
  tab.on("pageerror", (e) => errors.push(`script error: ${e.message.split("\n")[0]}`));
  tab.on("console", (m) => {
    if (m.type() === "error" && !IGNORED.some((re) => re.test(m.text()))) errors.push(`console: ${m.text().slice(0, 300)}`);
  });
  tab.on("response", (r) => {
    const u = r.url();
    if (u.startsWith(origin) && !/^\/(srv|pagefind)\//.test(u.slice(origin.length)) && r.status() >= 400) errors.push(`${r.status()}: ${u.slice(origin.length)}`);
  });
  if (page.storage) {
    await tab.evaluateOnNewDocument((s) => { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); }, page.storage);
  }
  try {
    await tab.goto(`${origin}/${page.url}`, { waitUntil: "load", timeout: 30000 });
    await new Promise((ok) => setTimeout(ok, WAIT));
  } catch (e) {
    errors.push(`did not load: ${e.message}`);
  }
  await tab.close();
  // a 404 is also logged as "Failed to load resource": keep the line with the address
  return errors.filter((e) => !/^console: Failed to load resource: the server responded with a status of 404/.test(e));
}

(async () => {
  if (!fs.existsSync(path.join(SITE, "index.html"))) { console.error(`${SITE}: no built site here`); process.exit(1); }
  const server = await serve();
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await puppeteer.launch({ executablePath: chrome(), headless: true, args: ["--no-sandbox"] });
  const list = pages();
  // TABS pages at a time, each still given its full WAIT; results kept in the list's order
  const results = new Array(list.length);
  let next = 0;
  const worker = async () => {
    while (next < list.length) {
      const i = next++;
      results[i] = await visit(browser, origin, list[i]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(TABS, list.length) }, worker));
  const failed = list.map((page, i) => [page, [...new Set(results[i])]]).filter(([, errors]) => errors.length);
  await browser.close();
  server.close();
  if (!failed.length) { console.log(`${list.length} pages opened: no script errors`); return; }
  console.error(`${failed.length} of ${list.length} pages have errors:`);
  for (const [page, errors] of failed) {
    console.error(`  ${page.url}${page.label ? ` (${page.label})` : ""}`);
    for (const e of errors.slice(0, 8)) console.error(`    ${e}`);
  }
  process.exit(1);
})().catch((e) => { console.error(e); process.exit(1); });
