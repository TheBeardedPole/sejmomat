// The search on an MP's page (static/mpsearch.js): which votes a query finds, and what each filter picks.
// Run: node --test tests/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const S = require("../static/mpsearch.js");

// [sitting, number, day, short name, agenda, passed, substantive, prints, name of the law or motion]
const INDEX = [
  [1, 1, "2026-01-10", "Całość projektu", "Pkt. 1", 1, 1, "druk 101", "Kodeks karny"],
  [1, 2, "2026-01-10", "Wniosek o przerwę", "Pkt. 1", 0, 0, "", ""],
  [2, 1, "2026-02-01", "Poprawka 4", "Pkt. 3", 1, 1, "druk 202", "Budżet 2027: poprawka 4"],
  [2, 2, "2026-02-01", "Całość projektu", "Pkt. 4", 1, 1, "druk 203", "Ustawa o łączności, Zażółć"],
];
const EXTRA = { c: ["KO", "PiS"], k: "0001", l: "YNYN" };
const all = S.rows(INDEX, "YAN.", EXTRA);

test("rows: newest first, votes from before the MP's seat left out, the club then and the line", () => {
  assert.deepEqual(all.map((r) => [r.s, r.n]), [[2, 1], [1, 2], [1, 1]]);
  assert.equal(all[0].club, "KO");
  assert.equal(all[0].line, "Y");
});

test("rows: a vote against the club's line is one where a ballot cast differs from a line", () => {
  assert.deepEqual(all.filter((r) => r.rebel).map((r) => [r.s, r.n]), [[2, 1], [1, 2]]);
  // an absence is not a break, nor is a split club
  const none = S.rows(INDEX, "XXXX", { c: ["KO"], k: "0000", l: "YYsN" });
  assert.equal(none.filter((r) => r.rebel).length, 0);
});

test("search: only substantive votes, every word, folded text, a print number", () => {
  assert.deepEqual(S.search(all, "kodeks").map((r) => r.n), [1]);   // found by the law's name, which the short name lacks
  assert.equal(all.find((r) => r.s === 1 && r.n === 1).label, "Kodeks karny");
  assert.deepEqual(S.search(all, "przerwę"), []);       // a procedural motion is not searched
  assert.deepEqual(S.search(all, "budzet poprawka").map((r) => r.s), [2]);
  assert.deepEqual(S.search(all, "druk 101").map((r) => r.s), [1]);
  assert.deepEqual(S.search(all, "zazolc lacznosci").length, 0);  // not in the MP's votes: "." at that place
  assert.deepEqual(S.search(all, "   "), []);
});

test("search: other forms of a word are found (podatek, podatku), a print number whole", () => {
  const more = S.rows([...INDEX, [3, 1, "2026-03-01", "Całość projektu", "Pkt. 2", 1, 1, "druk 1011", "O podatku od towarów"]], "YAN.Y", { c: ["KO"], k: "00000", l: "YYYYY" });
  assert.deepEqual(S.search(more, "podatek").map((r) => r.s), [3]);
  assert.deepEqual(S.search(more, "podatków towar").map((r) => r.s), [3]);
  assert.equal(S.stem("druk"), "druk");
  assert.equal(S.stem("1011"), "1011");
  assert.deepEqual(S.search(more, "druk 101").map((r) => r.s), [1]);   // a print number matches whole only
  assert.deepEqual(S.search(more, "druk 1011").map((r) => r.s), [3]);
});

test("filter: all, against the line, not voted, against, abstained", () => {
  const f = (k) => S.filter(all, k).map((r) => `${r.s}-${r.n}`);
  assert.deepEqual(f("all"), ["2-1", "1-2", "1-1"]);
  assert.deepEqual(f("rebel"), ["2-1", "1-2"]);
  assert.deepEqual(f("N"), ["2-1"]);
  assert.deepEqual(f("A"), ["1-2"]);
  assert.deepEqual(f("X"), []);
});
