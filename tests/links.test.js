// The share links' form (static/links.js). A link shared once must keep opening the same way, so each kind has fixed
// examples written out in full: a change that reads or writes them differently fails here. Run: node --test tests/*.test.js
// tools/check_pages.js opens a link of each kind in the built site; this file holds the form itself.
const test = require("node:test");
const assert = require("node:assert/strict");
const LINKS = require("../static/links.js");

// ---- Kompas: #k=<set length><one letter a question>, lower case = important ----

const SET = { 1: ["q1", "q2", "q3", "q4"], 70: ["s1", "s2"] };
const idsFor = (len) => SET[len] || null;

test("kompas: a fixed link reads as it always has", () => {
  assert.deepEqual(LINKS.kompas.decode("1YnA-", idsFor),
    { len: 1, answers: { q1: "Y", q2: "N", q3: "A" }, imp: { q2: 1 } });
  // a sitting's set: its number is the length
  assert.deepEqual(LINKS.kompas.decode("70Sy", idsFor), { len: 70, answers: { s1: "S", s2: "Y" }, imp: { s2: 1 } });
});

test("kompas: answers write the same link", () => {
  assert.equal(LINKS.kompas.encode(1, SET[1], { q1: "Y", q2: "N", q3: "A" }, { q2: 1 }), "1YnA-");
  // importance without an answer is not written
  assert.equal(LINKS.kompas.encode(1, SET[1], { q1: "Y" }, { q4: 1 }), "1Y---");
  assert.equal(LINKS.kompas.encode(70, SET[70], { s1: "S", s2: "Y" }, { s2: 1 }), "70Sy");
});

test("kompas: written and read back", () => {
  const answers = { q1: "A", q3: "S", q4: "N" }, imp = { q1: 1, q4: 1 };
  assert.deepEqual(LINKS.kompas.decode(LINKS.kompas.encode(1, SET[1], answers, imp), idsFor), { len: 1, answers, imp });
});

test("kompas: what a link cannot hold", () => {
  assert.equal(LINKS.kompas.decode("5YYY", idsFor), null, "a set this page does not have");
  assert.equal(LINKS.kompas.decode("YN", idsFor), null, "no length");
  // a short link leaves the rest unanswered, letters past the set's end and unknown ones are ignored
  assert.deepEqual(LINKS.kompas.decode("1Y", idsFor).answers, { q1: "Y" });
  assert.deepEqual(LINKS.kompas.decode("1YNANYYY", idsFor).answers, { q1: "Y", q2: "N", q3: "A", q4: "N" });
  assert.deepEqual(LINKS.kompas.decode("1YxN", idsFor).answers, { q1: "Y", q3: "N" });
});

test("kompas: an empty place (a question no longer asked) keeps its letter, which is ignored", () => {
  const long = (len) => (len === 8 ? ["v1", null, "v3"] : null);
  assert.equal(LINKS.kompas.encode(8, ["v1", null, "v3"], { v1: "Y", v3: "N" }, { v3: 1 }), "8Y-n");
  // an old link answered the place before it was emptied: that answer is dropped, the next one still reads right
  assert.deepEqual(LINKS.kompas.decode("8YAn", long), { len: 8, answers: { v1: "Y", v3: "N" }, imp: { v3: 1 } });
});

test("kompas: the page takes only a set length and answer letters", () => {
  const m = (h) => (h.match(LINKS.kompas.HASH) || [])[1];
  assert.equal(m("#k=1YnA-"), "1YnA-");
  assert.equal(m("#k=70Sy"), "70Sy");
  assert.equal(m("#k=0YN"), undefined);
  assert.equal(m("#k=1Y&x"), undefined);
  assert.equal(m("#t=1Y"), undefined);
});

// ---- tier list: #t=<base64url of the list as JSON> ----

// a list with Polish letters, written by the site on 17 December 2026
const TIER_LINK = "eyJ0aXRsZSI6IsWBw7NkxbogaSBva29saWNlIiwidGllcnMiOltbIsWad2lldG5pIiwiI2ZmN2Y3ZiIsWzIsMV1dLFsixbthZG5pIiwiIzdmYmZmZiIsWzRdXV19";
const TIER_LIST = { title: "Łódź i okolice", tiers: [["Świetni", "#ff7f7f", [2, 1]], ["Żadni", "#7fbfff", [4]]] };

test("tier list: a fixed link reads as it always has", () => {
  assert.deepEqual(LINKS.tierlist.decode(TIER_LINK), TIER_LIST);
});

test("tier list: a list writes the same link, with no padding and no + or /", () => {
  assert.equal(LINKS.tierlist.encode(TIER_LIST), TIER_LINK);
  // an empty sign or theme is left out of the link
  assert.equal(LINKS.tierlist.encode({ ...TIER_LIST, sign: "", theme: "" }), TIER_LINK);
  for (let k = 0; k < 40; k++) {
    const link = LINKS.tierlist.encode({ title: "ąę?>".repeat(k), tiers: [["S", "#ffffff", [k]]] });
    assert.match(link, /^[A-Za-z0-9_-]+$/);
  }
});

test("tier list: written and read back, sign and theme kept", () => {
  const list = { title: "Moja lista", sign: "@ktoś", theme: "dark", tiers: [["S", "#ff7f7f", [1, 2, 3]], ["F", "#d4d4d4", []]] };
  assert.deepEqual(LINKS.tierlist.decode(LINKS.tierlist.encode(list)), list);
});

// ---- Przewiduj: #p=<sitting>:<root print>.<votes in MP id order, run-length coded> ----

test("predict: a fixed link reads as it always has", () => {
  assert.deepEqual(LINKS.predict.decode("Y3N?2AX", 8), ["Y", "Y", "Y", "N", "?", "?", "A", "X"]);
  const m = "#p=72%3A3308.Y230N230".match(LINKS.predict.HASH);
  assert.deepEqual([decodeURIComponent(m[1]), m[2]], ["72:3308", "Y230N230"]);
});

test("predict: votes write the same link", () => {
  assert.equal(LINKS.predict.encode(["Y", "Y", "Y", "N", "?", "?", "A", "X"]), "Y3N?2AX");
  assert.equal(LINKS.predict.encode(Array(460).fill("?")), "?460");
  assert.equal(LINKS.predict.key({ sitting: 72, root: 3308 }), "72:3308");
});

test("predict: written and read back", () => {
  const codes = Array.from({ length: 460 }, (_, k) => "YNAX?"[(k * 7 + (k >> 3)) % 5]);
  assert.deepEqual(LINKS.predict.decode(LINKS.predict.encode(codes), codes.length), codes);
});

test("predict: a link for another number of MPs is not read", () => {
  assert.equal(LINKS.predict.decode("Y460", 459), null);
  assert.equal(LINKS.predict.decode("Y459", 460), null);
});

// ---- two votes: ?a=<sitting>-<vote>&b=<sitting>-<vote>, &fa= / &fb= 1 or 0 for a flip set by hand ----

test("compare: a fixed address reads as it always has", () => {
  assert.deepEqual(LINKS.compare.parse("?a=67-48&b=67-50&fa=1&fb=0"), { a: [67, 48], b: [67, 50], fa: true, fb: false });
  assert.deepEqual(LINKS.compare.parse("?a=67-48"), { a: [67, 48], b: undefined, fa: null, fb: null });
  // what the vote pages and bill pages link to (templates/voting.html, bill.html)
  assert.deepEqual(LINKS.compare.parse("?a=12-3&b=12-4"), { a: [12, 3], b: [12, 4], fa: null, fb: null });
});

test("compare: a pick writes the same address", () => {
  assert.equal(LINKS.compare.query({ a: [67, 48], b: [67, 50], fa: true, fb: false }), "a=67-48&b=67-50&fa=1&fb=0");
  assert.equal(LINKS.compare.query({ a: [67, 48], fa: null, fb: null }), "a=67-48");
  assert.equal(LINKS.compare.query({ fa: null, fb: null }), "");
});

test("compare: what an address cannot hold", () => {
  assert.deepEqual(LINKS.compare.parse("?a=67&b=x-1&fa=yes"), { a: undefined, b: undefined, fa: false, fb: null });
  assert.deepEqual(LINKS.compare.parse(""), { a: undefined, b: undefined, fa: null, fb: null });
});
