// What is said to the site by voice (static/voice-words.js). Run: node --test tests/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const W = require("../static/voice-words.js");

const MPS = JSON.parse(fs.readFileSync(path.join(__dirname, "sample/data/mps.json"), "utf8"))
  .map((m) => ({ id: m.id, name: m.firstLastName, active: m.active }));
const PAGES = [["Posiedzenia", "posiedzenia.html"], ["Ostatnie posiedzenie", "ostatnie-posiedzenie.html"], ["Ustawy", "ustawy.html"],
  ["Poprawki", "poprawki.html"], ["Posłowie", "poslowie.html"], ["Kluby", "kluby.html"], ["Okręgi wyborcze", "okregi.html"], ["Komisje", "komisje.html"],
  ["Harmonogram obrad", "harmonogram-obrad.html"], ["Harmonogram transmisji", "transmisje.html"]].map(([label, p]) => ({ label, path: p }));

test("commands in their natural variants", () => {
  const cases = {
    Y: ["Tak", "tak.", "Tak, tak", "no tak", "zdecydowanie tak", "Jestem za", "moja odpowiedź to tak"],
    N: ["Nie", "nie, nie", "no nie", "jestem przeciw", "głosuję nie"],
    A: ["Wstrzymuję się", "wstrzymuje się", "wstrzymuję się od głosu", "wstrzymałabym się", "Wstrzymam się"],
    S: ["Pomiń", "pomiń to pytanie", "pomijam"], next: ["Dalej", "następne pytanie", "idź dalej", "Kolejne"],
    back: ["wstecz", "wróć", "poprzednie pytanie"], repeat: ["powtórz", "powtórz pytanie", "jeszcze raz"],
    stop: ["stop", "Koniec.", "wyłącz mikrofon"], change: ["zmień odpowiedź"], clubs: ["jak głosowały kluby"],
  };
  for (const [cmd, said] of Object.entries(cases)) for (const s of said) assert.equal(W.command(s), cmd, s);
});

test("what only contains an answer is not one", () => {
  for (const s of ["nie wstrzymuję się", "nie wiem", "chyba tak", "raczej nie", "tak ale nie", "tak nie", "taki", "mnie", "", "nie dalej", "nie tak"]) {
    assert.equal(W.command(s), null, s);
  }
});

test("English", () => {
  assert.equal(W.command("Yes.", "en"), "Y");
  assert.equal(W.command("no", "en"), "N");
  assert.equal(W.command("I abstain", "en"), "A");
  assert.equal(W.command("no idea", "en"), null);
});

test("sure only when no other reading is another command and the browser does not doubt it", () => {
  const h = (...a) => W.hear(a.map(([text, confidence]) => ({ text, confidence })));
  assert.deepEqual(h(["tak", 0.9], ["taki", 0.1]), { cmd: "Y", sure: true, text: "tak" });
  assert.equal(h(["tak", 0], ["tak tak", 0]).sure, true);        // Safari gives no figure
  assert.equal(h(["tak", 0.6], ["nie", 0.3]).sure, false);
  assert.equal(h(["tak", 0.2]).sure, false);
  assert.deepEqual(h(["ptak", 0.8], ["tak", 0.2]), { cmd: "Y", sure: false, text: "ptak" });
  assert.deepEqual(W.hear([]), { cmd: null, sure: false, text: "" });
});

test("the Kompas saves only a sure answer, and changes one only when told to", () => {
  const sure = (cmd) => ({ cmd, sure: true, text: "" });
  const open = { mode: "open", answer: null }, done = { mode: "done", answer: "N" };
  assert.deepEqual(W.kompasStep(open, sure("Y")), { act: "answer", value: "Y" });
  assert.deepEqual(W.kompasStep(open, { cmd: "Y", sure: false, text: "" }), { act: "unsure" });
  assert.deepEqual(W.kompasStep(open, { cmd: null, sure: false, text: "ptak" }), { act: "unknown" });
  assert.deepEqual(W.kompasStep(open, sure("next")), { act: "answer-first" });
  assert.deepEqual(W.kompasStep(open, sure("clubs")), { act: "clubs-later" });
  assert.deepEqual(W.kompasStep(open, sure("S")), { act: "skip" });
  // "tak" said to "powiedz dalej" does not overwrite the "nie" already saved
  assert.deepEqual(W.kompasStep(done, sure("Y")), { act: "ask-change", value: "Y" });
  assert.deepEqual(W.kompasStep({ mode: "change", answer: "N", pending: "Y" }, sure("change")), { act: "answer", value: "Y" });
  assert.deepEqual(W.kompasStep({ mode: "change", answer: "N", pending: "Y" }, sure("N")), { act: "unsure-change" });
  assert.deepEqual(W.kompasStep(done, sure("S")), { act: "next" });   // skipping would drop the answer
  assert.deepEqual(W.kompasStep(done, { cmd: "stop", sure: false, text: "" }), { act: "stop" });
});

test("a request without its opening words", () => {
  assert.deepEqual(W.request("Pokaż Kukiza"), { rest: "Kukiza", law: false });
  assert.deepEqual(W.request("Pokaż mi posła Pawła Kukiza."), { rest: "Pawła Kukiza", law: false });
  assert.deepEqual(W.request("znajdź ustawę o cudzoziemcach"), { rest: "cudzoziemcach", law: true });
  assert.deepEqual(W.request("ustawy"), { rest: "ustawy", law: false });
});

test("numbers", () => {
  const cases = { "głosowanie 13 na 72 posiedzeniu": "72/13", "głosowanie 13 na 72. posiedzeniu": "72/13", "głosowanie 72 13": "72/13", "72/13": "72/13", "72 przez 13": "72/13",
    "druk numer 3444": "druk 3444", "pokaż druk 3 444": "druk 3444", "72. posiedzenie": "posiedzenie 72", "posiedzenie 72": "posiedzenie 72" };
  for (const [said, want] of Object.entries(cases)) assert.equal(W.numbered(said), want, said);
  assert.equal(W.numbered("ostatnie posiedzenie"), null);
  assert.equal(W.numbered("Kukiz 15"), null);
});

test("names in the forms a sentence gives them", () => {
  const top = (said) => { const r = W.people(W.request(said).rest, MPS); return r.length && r[0].score === 1 && (r.length < 2 || r[1].score < 1) ? r[0].who.name : r.map((x) => x.who.name); };
  const cases = { "Pokaż Kukiza": "Paweł Kukiz", "pokaż Pawła Kukiza": "Paweł Kukiz", "pokaż Donalda Tuska": "Donald Tusk", "Jarosława Kaczyńskiego": "Jarosław Kaczyński",
    "posłankę Barbarę Nowacką": "Barbara Nowacka", "Barbary Nowackiej": "Barbara Nowacka", "Przemysława Czarnka": "Przemysław Czarnek", "Zandberga": "Adrian Zandberg",
    "Władysława Kosiniaka-Kamysza": "Władysław Kosiniak-Kamysz", "Szymona Hołownię": "Szymon Hołownia", "Borysa Budkę": "Borys Budka",
    "Krzysztofa Bosaka": "Krzysztof Bosak", "Zbigniewa Ziobrę": "Zbigniew Ziobro" };
  for (const [said, want] of Object.entries(cases)) {
    if (MPS.some((m) => m.name === want)) assert.deepEqual(top(said), want, said);
    else assert.fail(`${want} is not in the sample`);
  }
});

test("every MP is found by their own name, and by its accusative", () => {
  for (const m of MPS) assert.ok(W.people(m.name, MPS).some((r) => r.who === m && r.score === 1), m.name);
  // men on -ski take -skiego; women on -ska take -ską, one text once diacritics are gone
  for (const m of MPS.filter((x) => /[sc]ki$/.test(x.name))) assert.ok(W.people(`${m.name.split(" ").pop()}ego`, MPS).some((r) => r.who === m && r.score === 1), m.name);
});

test("a name alone that many share, a first name alone and other words are no clear hit", () => {
  assert.deepEqual(W.people("Donalda", MPS), []);
  assert.deepEqual(W.people("podatek", MPS).filter((r) => r.score === 1), []);
  assert.deepEqual(W.people("Kukiz ustawa", MPS), []);
  const near = W.people("Kukisa", MPS);
  assert.ok(near.length && near[0].score < 1);   // misheard: found, but to be asked about
});

test("pages of the menu", () => {
  const at = (said) => W.place(W.request(said).rest, PAGES)?.path;
  assert.equal(at("ostatnie posiedzenie"), "ostatnie-posiedzenie.html");
  assert.equal(at("pokaż najnowsze posiedzenie"), "ostatnie-posiedzenie.html");
  assert.equal(at("przejdź do komisji"), "komisje.html");
  assert.equal(at("lista posłów"), undefined);
  assert.equal(at("pokaż posłów"), "poslowie.html");
  assert.equal(at("ustawy"), "ustawy.html");
  assert.equal(at("harmonogram transmisji"), "transmisje.html");
  assert.equal(at("strona główna"), "index.html");
  assert.equal(at("Kukiza"), undefined);
});

test("a law's title holds what was said", () => {
  assert.ok(W.inTitle("cudzoziemcach", "Ustawa o zmianie ustawy o cudzoziemcach"));
  assert.ok(W.inTitle("systemie oświaty", "o zmianie ustawy o systemie oświaty"));
  assert.ok(!W.inTitle("kryptoaktywach", "o zmianie ustawy o systemie oświaty"));
});
