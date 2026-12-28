// The captions and chapters of the recordings (static/captions.js). Run: node --test tests/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../static/captions.js");

const LONG = "Panie Marszałku! Wysoka Izbo! Informuję, że dziś odbędą się posiedzenia Komisji: do Spraw Petycji, Samorządu Terytorialnego i Polityki Regionalnej oraz Zdrowia. Dziękuję bardzo.";

test("chunks: a line or two each, whole words, and the text unchanged", () => {
  const out = C.chunks(LONG);
  assert.ok(out.length > 1);
  assert.ok(out.every((c) => c.length <= 84));
  assert.equal(out.join(" "), LONG);
});

test("chunks: a sentence's end closes a piece once it has some length; paragraphs stay apart", () => {
  assert.deepEqual(C.chunks("Szanowni Państwo, dziękuję za uwagę, jestem wdzięczny. Kolejne zdanie."),
    ["Szanowni Państwo, dziękuję za uwagę, jestem wdzięczny.", "Kolejne zdanie."]);
  assert.deepEqual(C.chunks("Pierwszy.\n\nDrugi."), ["Pierwszy.", "Drugi."]);
  assert.deepEqual(C.chunks(""), []);
});

test("cues: a statement's time shared by length, from the recording's start, in order, end to end", () => {
  const list = C.cues([[1000, 1060, "A", 1, "KO", "Poseł", LONG]], 990);
  assert.equal(list[0].start, 10);
  assert.ok(Math.abs(list.at(-1).end - 70) < 1e-9);
  list.slice(1).forEach((c, i) => assert.ok(Math.abs(c.start - list[i].end) < 1e-9));
  // the longer a piece the longer it is shown
  const [long, short] = C.cues([[0, 10, "", 0, "", "", "To pierwsze zdanie jest zdecydowanie dłuższe od drugiego. Krótko."]], 0);
  assert.ok(long.end - long.start > short.end - short.start);
});

test("cues: nothing before the start of the recording", () => {
  const list = C.cues([[100, 110, "", 0, "", "", "Przed nagraniem."]], 120);
  assert.deepEqual(list, []);
  const cut = C.cues([[100, 140, "", 0, "", "", "Zaczyna się. Kończy się wiele później niż początek nagrania."]], 120);
  assert.equal(cut[0].start, 0);
});

test("vtt: the format's header, times and escaping", () => {
  const out = C.vtt([{ start: 3725.5, end: 3727, text: "a < b & c" }]);
  assert.equal(out, "WEBVTT\n\n01:02:05.500 --> 01:02:07.000\na &lt; b &amp; c\n");
});

test("span: start and stop of a recording from its address, in seconds", () => {
  assert.deepEqual(C.span("https://x/playlist.m3u8?start=1797582734000&stop=1797582881000"), { start: 1797582734, stop: 1797582881 });
});

test("clock: a time in the recording", () => {
  assert.equal(C.clock(5), "0:05");
  assert.equal(C.clock(125), "2:05");
  assert.equal(C.clock(3725), "1:02:05");
});
