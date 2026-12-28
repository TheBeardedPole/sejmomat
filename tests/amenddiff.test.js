// The amendment viewer's views (static/amenddiff.js): the words taken out and put in come from the server's own
// <del> and <ins>, so the views agree with the page; phrases join changes a word or two apart.
// Run: node --test tests/
const test = require("node:test");
const assert = require("node:assert/strict");
const A = require("../static/amenddiff.js");

const row = "a) studia <del>oraz</del><ins>i</ins> x y <del>lub</del> z <ins>q</ins> koniec";
const t = (s) => s;

test("a row is read back as before and after", () => {
  const ps = A.rowPieces(row, "slowa");
  assert.equal(A.oldText(ps), "a) studia oraz x y lub z  koniec");
  assert.equal(A.newText(ps), "a) studia i x y  z q koniec");
  assert.equal(A.marked(ps), row);
});

test("phrases join changes at most two words apart, and only those", () => {
  const ps = A.rowPieces(row, "frazy");
  assert.deepEqual(ps.map((p) => ("eq" in p ? "eq" : "chg")), ["eq", "chg", "eq"]);
  assert.equal(A.oldText(ps), A.oldText(A.rowPieces(row, "slowa")));
  assert.equal(A.newText(ps), A.newText(A.rowPieces(row, "slowa")));
  const far = "<del>a</del><ins>b</ins> jeden dwa trzy <del>c</del><ins>d</ins>";
  assert.equal(A.rowPieces(far, "frazy").filter((p) => "old" in p).length, 2);
});

test("a whole replacement with a space between is one change", () => {
  const ps = A.rowPieces("<del>stary tekst</del> <ins>nowy tekst</ins>", "slowa");
  assert.equal(ps.length, 1);
  assert.deepEqual(ps[0], { old: "stary tekst", put: "nowy tekst" });
});

test("words counts words, not tags or entities", () => {
  assert.equal(A.words("<del>art. 5 &amp; 6</del> ust"), 4);
});

const ch = {
  w: "art. 5", a: "5", u: [[0, "Art. 4. x"]], d: [[0, "Art. 6. y"]],
  r: [[0, "parent", "5. …"], [1, "changed", row], [1, "added", "b) nowy"], [1, "removed", "c) stary"], [0, "gap", "…"]],
};

test("the text view keeps the server's classes and marks", () => {
  const h = A.render(ch, "tekst", "slowa", t);
  assert.match(h, /<div class="r r-changed" style="--d:1">a\) studia <del>oraz<\/del><ins>i<\/ins>/);
  assert.match(h, /r-added/);
  assert.match(h, /r-removed/);
});

test("side by side puts each row opposite itself, an empty cell where a row has no other side", () => {
  const h = A.render(ch, "obok", "slowa", t);
  assert.match(h, /st-added[^>]*><div class="av-cell xe"/);
  assert.match(h, /st-removed[^>]*><div class="av-cell" data-l="Przed">c\) stary<\/div><div class="av-cell xe"/);
  assert.match(h, /av-cell" data-l="Przed">a\) studia <del>oraz<\/del> x y <del>lub<\/del> z  koniec/);
  assert.match(h, /av-cell" data-l="Po poprawce">a\) studia <ins>i<\/ins> x y  z <ins>q<\/ins> koniec/);
});

test("after the amendment: the new text with the old beneath it", () => {
  const h = A.render(ch, "po", "slowa", t);
  assert.match(h, /a\) studia <ins>i<\/ins> x y  z <ins>q<\/ins> koniec<span class="av-was"><span class="av-was-l">poprzednio:<\/span>/);
});

test("the list says what was taken out, put in, added, struck", () => {
  const h = A.render(ch, "lista", "slowa", t);
  assert.match(h, /<del>oraz<\/del> → <ins>i<\/ins>/);
  assert.match(h, /usunięto <del>lub<\/del>/);
  assert.match(h, /dodano <ins>q<\/ins>/);
  assert.match(h, /nowy przepis: <ins>b\) nowy<\/ins>/);
  assert.match(h, /skreślony przepis: <del>c\) stary<\/del>/);
});

test("lines beyond the rows are escaped and, side by side, in pairs", () => {
  assert.match(A.farRows([[0, "Art. 4 <b>"]], false), /Art\. 4 &lt;b&gt;/);
  assert.match(A.farRows([[1, "x"]], true), /av-pair st-far/);
});

test("the whole article: the changed line is replaced by its rows, added rows follow", () => {
  const lines = [[0, "5. Rada wpisuje:"], [1, "a) studia oraz x y lub z  koniec"], [1, "d) inne"]];
  const h = A.article(lines, { ...ch, r: [[1, "changed", row], [1, "added", "b) nowy"]] }, "slowa");
  const at = (s) => h.indexOf(s);
  assert.ok(at("5. Rada wpisuje:") < at("r-changed") && at("r-changed") < at("r-added") && at("r-added") < at("d) inne"));
  assert.equal((h.match(/r-changed/g) || []).length, 1);
});
