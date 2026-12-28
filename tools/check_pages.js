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
// page and an MP's page again in each layout (Dziennik, Pulpit: static/frame.css) and in the dark theme. The site is served here; requests
// to other hosts are cut off (as with the Sejm's API or YouTube down), and /srv/ (PHP on the host) answers 404:
// a page must cope with both. So does pagefind/, the search index update.yml makes after the build. Run by .github/workflows/tests.yml after its build.
// Then the previous look and the switch to and from it (stary/, sejmomat/stary.py).
// Then a share link of each kind (static/links.js), made from the built site's own data, opened as a reader would: the
// page must show what the link holds and keep nothing of it in the reader's storage.
"use strict";
const fs = require("fs");
const http = require("http");
const path = require("path");
const puppeteer = require("puppeteer-core");
const LINKS = require("../static/links.js");

const SITE = path.resolve(process.argv[2] || "site");
const WAIT = 1500;   // ms after "load" for scripts that fetch their data and draw
const LINK_WAIT = 5000;   // ms more a share link's page may take to show what the link holds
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

// the folder the site is published under (SITE_URL, as /sejm-beta/): 404.html links its files from the domain's root
const BASE = (/<link[^>]+href="(\/[^"]*?)static\//.exec(fs.existsSync(path.join(SITE, "404.html"))
  ? fs.readFileSync(path.join(SITE, "404.html"), "utf8") : "") || [])[1] || "/";
const local = (p) => (p.startsWith(BASE) ? `/${p.slice(BASE.length)}` : p);

function serve() {
  const server = http.createServer((req, res) => {
    let p = local(decodeURIComponent(new URL(req.url, "http://x").pathname));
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
    if (!fs.statSync(dir).isDirectory() || ["en", "static", "dane", "api", "srv", "pagefind", "stary"].includes(d)) continue;
    const files = html(d);
    if (d === "sejmdle") files.forEach((f) => list.push({ url: `${d}/${f}` }));   // each game is its own page
    else if (files.length) list.push({ url: `${d}/${files[0]}` });
  }
  const mp = list.find((p) => p.url.startsWith("posel/")).url;
  list.push({ url: "en/index.html" }, { url: `en/${mp}` });
  for (const url of ["index.html", mp]) {
    for (const layout of ["dziennik", "pulpit"]) list.push({ url, storage: { "sejmomat-uklad": layout }, label: layout });
    list.push({ url, storage: { "sejmomat-theme": "dark" }, label: "dark" });
  }
  // an MP's year on the Wrapped page, opened by its own address
  const wrapped = html("wrapped").pop();
  if (wrapped) {
    const { mps } = readJson(`dane/wrapped-${wrapped.slice(0, 4)}.json`);
    list.push({ url: `wrapped/${wrapped}?posel=${mps[0].id}`, label: "an MP's year", want: mps[0].name,
      check: (name) => ((document.querySelector(".wr-year .wr-k")?.textContent || "").startsWith(name) ? "" : "the MP's card is not shown") });
  }
  return list.concat(linkPages(), oldLook());
}

// The previous look (stary/, sejmomat/stary.py): a page of every kind as a reader who chose it sees it, and the
// switch: the choice opens an address in the look chosen, query and #… kept, and the "Wygląd" menu changes it.
function oldLook() {
  const list = [], storage = { "sejmomat-wyglad": "stary" };
  const html = (dir) => fs.readdirSync(path.join(SITE, dir)).filter((f) => f.endsWith(".html"))
    .sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  const at = (/** @type {string} */ want) => {
    const got = location.pathname + location.search + location.hash;
    return got === want ? "" : `opened ${got}, should be ${want}`;
  };
  const urls = html("stary").map((f) => `stary/${f}`);
  for (const d of fs.readdirSync(path.join(SITE, "stary"))) {
    if (d === "en" || !fs.statSync(path.join(SITE, "stary", d)).isDirectory()) continue;
    const first = html(`stary/${d}`)[0];
    if (first) urls.push(`stary/${d}/${first}`);
  }
  urls.push("stary/en/index.html", "stary/en/statystyki/2025.html");
  for (const url of urls) list.push({ url, storage, label: "previous look", want: `/${url}`, check: at });
  for (const style of ["klasyczny", "neon"]) list.push({ url: "stary/index.html", storage: { ...storage, "sejmomat-style": style }, label: style });
  list.push({ url: "poslowie.html?klub=KO#x", storage, label: "chose the previous look", want: "/stary/poslowie.html?klub=KO#x", check: at });
  list.push({ url: "en/statystyki/2025.html", storage, label: "chose the previous look", want: "/stary/en/statystyki/2025.html", check: at });
  list.push({ url: "stary/poslowie.html?klub=KO#x", label: "a link to the previous look", want: "/poslowie.html?klub=KO#x", check: at });
  list.push({ url: "statystyki/2025.html", label: "switch to the previous look", click: '[data-version-pick="stary"]', want: "/stary/statystyki/2025.html", check: at });
  list.push({ url: "stary/statystyki/2025.html", once: storage, label: "switch to the new look", click: '[data-version-pick="nowy"]', want: "/statystyki/2025.html", check: at });
  return list;
}

const readJson = (f) => JSON.parse(fs.readFileSync(path.join(SITE, f), "utf8"));

// A share link of each kind, with a check run in the page once it has drawn: "" when the page shows what the link
// holds, else what is wrong. The checks are self-contained (they run in the browser); `want` is what they compare with.
function linkPages() {
  const list = [];
  // Kompas: the first set, answers in every form (lower case = important, "-" none, S skipped)
  const kompas = readJson("dane/kompas.json");
  const ids = kompas.questions.filter((q) => q.tier <= 1).map((q) => q.id);
  const letters = "YnASNa-";
  const answers = {}, imp = {};
  ids.forEach((id, k) => {
    const c = letters[k % letters.length];
    if (c === "-") return;
    answers[id] = c.toUpperCase();
    if (c !== c.toUpperCase()) imp[id] = 1;
  });
  list.push({ url: `kompas.html#k=${LINKS.kompas.encode(1, ids, answers, imp)}`, label: "share link", want: null, check: () => {
    const L = JSON.parse(document.getElementById("kompas").dataset.labels);
    if (localStorage.getItem("sejmomat-kompas")) return "the link's answers were saved as the reader's own";
    return (document.getElementById("kompas").textContent || "").includes(L.tryOwn) ? "" : "no result shown from the link";
  } });
  // tier list: two tiers, three MPs, a title with Polish letters
  const mps = readJson("dane/tierlista.json").mps.slice(0, 3).map((m) => m.i);
  const tiers = [["Świetni", "#ff7f7f", [mps[1], mps[0]]], ["Żadni", "#7fbfff", [mps[2]]]];
  list.push({ url: `tierlista.html#t=${LINKS.tierlist.encode({ title: "Łódź i okolice", tiers })}`, label: "share link", want: tiers,
    check: (want) => {
      if (localStorage.getItem("sejmomat-tierlista")) return "the shared list was saved as the reader's own";
      const rows = [...document.querySelectorAll(".tl-row")].map((r) => [r.querySelector(".tl-label").value,
        [...r.querySelectorAll(".tl-zone .tl-mp")].map((m) => Number(m.dataset.id))]);
      const got = JSON.stringify(rows), exp = JSON.stringify(want.map(([l, , ids]) => [l, ids]));
      return got === exp ? "" : `tiers ${got}, the link holds ${exp}`;
    } });
  // Przewiduj: the first bill, half the MPs for and the rest against (the MPs as predict.js counts them)
  const pred = JSON.parse(fs.readFileSync(path.join(SITE, "przewiduj.html"), "utf8").match(/id="pred-data"[^>]*>([\s\S]*?)<\/script>/)[1]);
  const sala = readJson("dane/sala.json");
  const order = Object.keys(sala.mps).map(Number).filter((mp) => sala.seats.some((s) => Number(s[2]) === mp)).sort((a, b) => a - b);
  const n = order.length, half = Math.floor(n / 2), key = LINKS.predict.key(pred.items[0]);
  const votes = LINKS.predict.encode([...Array(half).fill("Y"), ...Array(n - half).fill("N")]);
  list.push({ url: `przewiduj.html#p=${encodeURIComponent(key)}.${votes}`, label: "share link", want: { key, tally: `${half} : ${n - half} : 0`, first: order[0], last: order[n - 1] },
    check: (want) => {
      const pick = /** @type {HTMLSelectElement} */ (document.getElementById("pred-item"));
      if (pick && pick.value !== want.key) return `bill ${pick.value}, the link holds ${want.key}`;
      // votes go to MPs in id order: the first is for, the last against
      const seat = (mp) => document.querySelector(`rect[data-mp="${mp}"]`)?.getAttribute("class") || "none";
      if (!seat(want.first).startsWith("v-Y") || !seat(want.last).startsWith("v-N")) {
        return `MP ${want.first} ${seat(want.first)}, MP ${want.last} ${seat(want.last)}: the link has them for and against`;
      }
      const res = document.querySelector(".pred-result");
      return res && res.textContent.includes(want.tally) ? "" : `tally "${res ? res.textContent : "none"}", the link holds ${want.tally}`;
    } });
  // two votes compared, the first flipped by hand (the Sejm's API is cut off here: only what the page reads from the link)
  const [s, v] = fs.readdirSync(path.join(SITE, "glosowanie")).find((f) => /^\d+-\d+\.html$/.test(f)).slice(0, -5).split("-").map(Number);
  const query = LINKS.compare.query({ a: [s, v], b: [s, v + 1], fa: true, fb: null });
  list.push({ url: `porownaj-glosowania.html?${query}`, label: "share link", want: { s }, check: (want) => {
    const side = (k) => document.querySelector(`fieldset[data-side="${k}"]`);
    const sel = (k) => /** @type {HTMLSelectElement} */ (side(k).querySelector(".cmp-s")).value;
    const flip = (k) => /** @type {HTMLInputElement} */ (side(k).querySelector(".cmp-flip")).checked;
    if (sel("a") !== String(want.s) || sel("b") !== String(want.s)) return `sittings ${sel("a")} and ${sel("b")}, the link holds ${want.s}`;
    if (!flip("a")) return "the flip set in the link is not ticked";
    return flip("b") ? "a flip the link did not set is ticked" : "";
  } });
  return list;
}

async function visit(browser, origin, page) {
  // a context of its own: what one page keeps in the reader's storage does not reach those open beside it
  const context = await browser.createBrowserContext();
  const tab = await context.newPage();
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
    if (page.once) {   // storage a reader left with, which the page may then change
      await tab.goto(`${origin}/robots.txt`);
      await tab.evaluate((s) => { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); }, page.once);
    }
    await tab.goto(`${origin}/${page.url}`, { waitUntil: "load", timeout: 30000 });
    await new Promise((ok) => setTimeout(ok, WAIT));
    if (page.click) {
      await tab.click(".theme-switch");
      await tab.click(page.click);
      await new Promise((ok) => setTimeout(ok, WAIT));
    }
    // a page that loads a large file (Kompas) may draw later: asked again for up to LINK_WAIT
    for (let waited = 0, wrong; page.check; waited += 250) {
      wrong = await tab.evaluate(page.check, page.want);
      if (!wrong) break;
      if (waited >= LINK_WAIT) { errors.push(`link: ${wrong}`); break; }
      await new Promise((ok) => setTimeout(ok, 250));
    }
  } catch (e) {
    errors.push(`did not load: ${e.message}`);
  }
  await context.close();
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
