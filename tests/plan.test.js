// The plan page's rules (static/plan.js): which votes make a block of votes, the delay, which slot is on now. Run: node --test tests/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../static/plan.js");

const vote = (n, date, title = "Pkt. 5 Głosowanie") => ({ votingNumber: n, date: `2026-12-18T${date}:00`, title });

test("pointOf reads the item from the vote's title", () => {
  assert.equal(P.pointOf(vote(1, "10:00", "Pkt. 18 Wniosek")), "18");
  assert.equal(P.pointOf(vote(1, "10:00", "Pkt.7 x")), "7");
  assert.equal(P.pointOf(vote(1, "10:00", "Wybór Marszałka")), undefined);
});

test("byPoint counts a point's votes and keeps the last one", () => {
  const m = P.byPoint([vote(3, "15:55", "Pkt. 5 b"), vote(1, "15:49", "Pkt. 5 a"), vote(2, "15:50", "Pkt. 7 c")]);
  assert.equal(m.get("5").n, 2);
  assert.equal(m.get("5").first, "2026-12-18T15:49:00");
  assert.equal(m.get("5").lastVote.votingNumber, 3);
  assert.equal(m.get("7").n, 1);
});

test("blockRun: the run that follows a planned block, and how late it began", () => {
  const votes = [vote(1, "15:49"), vote(2, "15:52"), vote(3, "15:58"), vote(4, "17:30")];
  assert.deepEqual(P.blockRun(votes, "2026-12-18", "15:30", "17:00"), { first: "15:49", last: "15:58", n: 3, late: 19 });
  // a gap of over half an hour ends the run
  assert.equal(P.blockRun(votes, "2026-12-18", "17:00", "17:30").n, 1);
  // none within an hour after the block's planned end
  assert.equal(P.blockRun([vote(1, "19:00")], "2026-12-18", "15:30", "17:00"), null);
  // another day's votes are not this day's block
  assert.equal(P.blockRun(votes, "2026-12-17", "15:30", "17:00"), null);
});

test("phaseOf and daysBetween", () => {
  assert.equal(P.phaseOf("2026-12-18T09:00", "2026-12-18T10:00", "2026-12-18T09:30"), "now");
  assert.equal(P.phaseOf("2026-12-18T09:00", "2026-12-18T10:00", "2026-12-18T10:00"), "past");
  assert.equal(P.phaseOf("2026-12-18T09:00", "2026-12-18T10:00", "2026-12-18T08:00"), "next");
  assert.equal(P.daysBetween("2026-12-24", "2027-01-13"), 20);
});

test("icsFile is one event with escaped text and CRLF lines", () => {
  const t = P.icsFile("u@x", "20261218T083000Z", "20261218T093000Z", "Punkt 1, a; b", "https://x/y", "20261218T000000Z");
  assert.ok(t.startsWith("BEGIN:VCALENDAR\r\n") && t.endsWith("END:VCALENDAR\r\n"));
  assert.ok(t.includes("SUMMARY:Punkt 1\\, a\\; b\r\n"));
  assert.ok(t.includes("DTSTART:20261218T083000Z"));
});
