// Rules of the topics' pages (static/topics.js): a bill once on its line, the filters, the link with topics.
// Run: node --test tests/
const test = require("node:test");
const assert = require("node:assert/strict");
const T = require("../static/topics.js");

const ev = (k, root, d, extra = {}) => ({ k, root, d, t: `Ustawa ${root}`, url: `x/${root}`, bill: true, s: "", o: "", m: { zdrowie: [] }, ...extra });

test("each bill once, its steps oldest first, the newest bills first, its latest vote as a whole", () => {
  const lines = T.byBill([
    ev("stage", "10", "2026-12-01", { s: "Projekt wpłynął do Sejmu" }),
    ev("vote", "10", "2026-12-10", { s: "Ustawa przyjęta", c: [230, 200, 5] }),
    ev("agenda", "20", "2026-12-20", { t: "Sprawozdanie komisji o czymś", bill: false, url: "nadchodzace-posiedzenie.html#punkt-3" }),
    ev("stage", "20", "2026-12-02", { s: "I czytanie w komisjach", bill: false, url: "https://www.sejm.gov.pl/x" }),
    ev("stage", "10", "2026-12-10", { s: "Uchwalono" }),
  ]);
  assert.deepEqual(lines.map((b) => b.root), ["20", "10"]);
  assert.deepEqual(lines[1].stops.map((e) => e.k), ["stage", "stage", "vote"]);
  assert.equal(lines[1].vote.c[0], 230);
  assert.equal(lines[1].url, "ustawa/10.html");
  // no page here: the bill's title and the Sejm's process, not the agenda item
  assert.equal(lines[0].t, "Ustawa 20");
  assert.equal(lines[0].url, "https://www.sejm.gov.pl/x");
  assert.equal(lines[0].vote, null);
});

test("decisive: votes as a whole and the steps that settle a bill", () => {
  assert.equal(T.decisive(ev("vote", "1", "2026-12-01")), true);
  assert.equal(T.decisive(ev("stage", "1", "2026-12-01", { s: "Prezydent podpisał ustawę" })), true);
  assert.equal(T.decisive(ev("stage", "1", "2026-12-01", { s: "I czytanie w komisjach" })), false);
  assert.equal(T.decisive(ev("agenda", "1", "2026-12-01")), false);
});

test("filters: a topic switched off hides only what is in no other topic on; kinds; decisive only", () => {
  const both = ev("stage", "1", "2026-12-01", { s: "Uchwalono", mine: { zdrowie: [], edukacja: [] } });
  const health = ev("agenda", "2", "2026-12-02", { mine: { zdrowie: [] } });
  const school = ev("amend", "3", "2026-12-03", { mine: { edukacja: [] }, a: [4, 1] });
  const all = [both, health, school];
  assert.deepEqual(T.filterEvents(all, { hidden: ["zdrowie"] }), [both, school]);
  assert.deepEqual(T.filterEvents(all, { kinds: ["agenda", "amend"] }), [health, school]);
  assert.deepEqual(T.filterEvents(all, { decisiveOnly: true }), [both]);
  const t = T.tally(all, ["edukacja"]);
  assert.deepEqual(t.topics, { zdrowie: 2, edukacja: 2 });
  assert.deepEqual(t.kinds, { vote: 0, stage: 1, agenda: 1, amend: 0 });
  assert.equal(t.decisive, 1);
  assert.equal(t.all, 2);
});

test("a link carries the topics: only known ones, in the site's order", () => {
  const known = ["zdrowie", "edukacja", "rolnictwo"];
  assert.deepEqual(T.topicsFromUrl("?tematy=rolnictwo,nie-ma,zdrowie", known), ["zdrowie", "rolnictwo"]);
  assert.equal(T.topicsFromUrl("?tematy=nie-ma", known), null);
  assert.equal(T.topicsFromUrl("", known), null);
  assert.equal(T.topicsUrl("wydarzenia.html", ["zdrowie", "rolnictwo"]), "wydarzenia.html?tematy=zdrowie,rolnictwo");
});

test("clubs largest first, independents last, never shuffled", () => {
  assert.deepEqual(T.clubOrder({ "niez.": 9, PSL: 32, KO: 154, PiS: 147 }), ["KO", "PiS", "PSL", "niez."]);
});

test("a seat's shade grows with the score", () => {
  assert.deepEqual([3, 5, 7, 10, 20].map(T.shade), [1, 2, 3, 4, 4]);
});
