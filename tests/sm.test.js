// The shared helpers of the page scripts (static/sm.js). Run: node --test tests/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const SM = require("../static/sm.js");

// just enough of a document for SM.el: elements that keep what is appended
global.document = { createElement: (tag) => ({ tag, kids: [], attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); } }) };

test("el: properties, and children one by one or in arrays, nested", () => {
  const a = SM.el("a", { href: "x.html", className: "c" }, "tekst");
  assert.equal(a.href, "x.html");
  assert.equal(a.className, "c");
  assert.deepEqual(a.kids, ["tekst"]);
  // a name with a hyphen is an attribute: assigned as a property it would be lost
  assert.deepEqual(SM.el("i", { "aria-label": "opis", "data-n": 0, "aria-hidden": undefined }).attrs, { "aria-label": "opis", "data-n": "0" });
  const li = (t) => SM.el("li", {}, t);
  const texts = (ul) => ul.kids.map((k) => k.kids.join(""));
  assert.deepEqual(texts(SM.el("ul", {}, [li(1), li(2)])), ["1", "2"]);
  assert.deepEqual(texts(SM.el("ul", {}, li(1), li(2))), ["1", "2"]);
  assert.equal(SM.el("p", {}, ["a", ["b", ["c"]]], "d").kids.join(""), "abcd");
  // other lists too (a NodeList, a Set), but not a node that can be iterated (a <select>, a <form>)
  assert.equal(SM.el("p", {}, new Set(["a", "b"]), (function* () { yield "c"; })()).kids.join(""), "abc");
  const select = { nodeType: 1, *[Symbol.iterator]() { yield "option"; } };
  assert.deepEqual(SM.el("p", {}, select).kids, [select]);
});

test("el leaves out null, undefined, false and empty text, keeps 0", () => {
  assert.deepEqual(SM.el("p", {}, null, undefined, false, "", 0, "x", [false, null]).kids, ["0", "x"]);
  assert.deepEqual(SM.el("p").kids, []);
});

test("fold: lower case, no diacritics, ł as l", () => {
  assert.equal(SM.fold("Łódź"), "lodz");
  assert.equal(SM.fold("ZAŻÓŁĆ GĘŚLĄ JAŹŃ"), "zazolc gesla jazn");
});

test("plural: the Polish forms", () => {
  const f = ["głos", "głosy", "głosów"];
  const got = [0, 1, 2, 4, 5, 11, 12, 14, 21, 22, 25, 102, 112, 122].map((n) => SM.plural(n, f));
  assert.deepEqual(got, ["głosów", "głos", "głosy", "głosy", "głosów", "głosów", "głosów", "głosów",
    "głosów", "głosy", "głosów", "głosy", "głosów", "głosy"]);
  assert.equal(SM.plural(3, ["vote", "votes", "votes"]), "votes");
});

test("fill and count", () => {
  assert.equal(SM.fill("{n} z {m}", { n: 3, m: 10 }), "3 z 10");
  assert.equal(SM.fill("{n} i {n}, {x}", { n: 2 }), "2 i 2, {x}");
  assert.equal(SM.fill("{n}", { n: 0 }), "0");
  assert.equal(SM.count(3, ["{n} głos", "{n} głosy", "{n} głosów"]), "3 głosy");
});

test("json: an HTTP error rejects with its status", async () => {
  global.fetch = async (url) => (url === "ok" ? { ok: true, json: async () => ({ a: 1 }) } : { ok: false, status: 404 });
  assert.deepEqual(await SM.json("ok"), { a: 1 });
  await assert.rejects(SM.json("missing"), { message: "404" });
});
