"""The Sejm's agenda board (Camera 4 of the plenary broadcast, ENC32 among the video's
`otherVideoLinks`): black on white, the agenda item under way ("Pkt 13. porz. dzien."), who has
the floor (in bold), who speaks next and how many are left ("(pozostało 34)"), and the speaking
time (red, below zero, when it runs over). Between speeches it names the item about to start, with
its prints, or the sitting's title card (before it opens, in a break).

Layouts seen on 3 December 2026 (every 5 min, 09:00-17:30):
  - the title card: "70. posiedzenie / Sejmu Rzeczypospolitej Polskiej / w dniach 1, 2 i 3 grudnia"
  - a list: "Pkt 13. porz. dzien. (pozostało 34)", maybe a label ("Przemawia poseł:",
    "Pytanie zadaje poseł:"), the speaker in bold, the next up to five, the clock; no line in
    bold: nobody has the floor yet, the first named is next
  - one speaker: "Przemawia / sprawozdawca Komisji poseł / Michał Wawer" (a role, then the name)
  - question time: "Pytanie zadaje poseł: / Anna X (KO) / Odpowiada: / Sekretarz Stanu … / Jan Y"
  - an item: "Pkt 18. / Sprawozdanie Komisji o … (druki nr 3353 i 3384)"
  - a point alone: "Pkt 12. / Pytania w sprawach bieżących"

Read from the smallest picture (682x384, as well read as 720p): one frame every BOARD_EVERY seconds,
Tesseract only when the picture has changed. Used by tools/livestream.py.
"""
import difflib
import re
import subprocess
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from live_speaker import _fold

BOARD_EVERY = 5          # seconds of the stream between frames read
SAME = 0.5               # mean difference (0-255) of the text part below which a frame is the one before: not read
                         # again (3 December 2026: a still board 0.00-0.02, a name turning bold 3.7, a new speaker 27)
SCALE = 3                # the 384p picture enlarged this much for Tesseract (its letters ~12 px high)
INK = 110                # a pixel this dark or darker is ink (the red clock too: red is dark in grey)

POINT = re.compile(r"^\s*Pkt\.?\s*(\d{1,3})\b")
LEFT = re.compile(r"\(\s*pozosta[łl]o\s*(\d+)\s*\)", re.I)
CLOCK = re.compile(r"^\s*(-?)\s*(\d{1,2})\s*[:.]\s*(\d{2})\s*[:.]\s*(\d{2})\s*$")
NAMED = re.compile(r"^(.+?)\s*\(\s*([^()]+?)\s*\)\s*$")          # "Anna Maria Nowak (KO)"
PRINTS = re.compile(r"druk(?:i|u|ów)?\s+nr\s+([\d\s,ia-]+)", re.I)
LABEL = re.compile(r"^(przemawia|pytanie zadaje|odpowiada)\b.*:?\s*$", re.I)
TITLE = re.compile(r"posiedzenie\b|Rzeczypospolitej|w dniach?\b", re.I)


def ocr(path):
    """The board's lines, top to bottom: [{"text", "box": (x0, y0, x1, y1) in the picture's pixels,
    "ink": the share of the line's word boxes that is ink}], from one Tesseract run."""
    im = Image.open(path).convert("L")
    big = im.resize((im.width * SCALE, im.height * SCALE), Image.LANCZOS)
    tmp = Path(path).with_suffix(".big.png")
    big.save(tmp)
    try:
        tsv = subprocess.run(["nice", "-n", "10", "tesseract", str(tmp), "-", "-l", "pol", "--psm", "6", "tsv"],
                             capture_output=True, text=True, timeout=20,
                             env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    finally:
        tmp.unlink(missing_ok=True)
    lines = {}
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) < 12 or not f[11].strip() or f[0] != "5":
            continue
        key = (int(f[2]), int(f[3]), int(f[4]))
        x, y, w, h = (int(v) // SCALE for v in f[6:10])
        lines.setdefault(key, []).append((f[11], (x, y, x + w, y + h)))
    out = []
    for words in lines.values():
        boxes = [b for _, b in words]
        # bold is told by how much of the words is ink: a name in bold ~0.39, in regular ~0.24
        # (3 December 2026); the club in brackets after it left out, its brackets thin it
        named = [b for w, b in words if "(" not in w and ")" not in w] or boxes
        ink = area = 0
        for x0, y0, x1, y1 in named:
            if x1 <= x0 or y1 <= y0:
                continue
            hist = im.crop((x0, y0, x1, y1)).histogram()
            ink += sum(hist[:INK + 1])
            area += (x1 - x0) * (y1 - y0)
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        out.append({"text": " ".join(w for w, _ in words), "box": box, "ink": ink / area if area else 0.0})
    out.sort(key=lambda l: (l["box"][1], l["box"][0]))
    return out


BOLD = 0.31              # a name line with this share of ink or more is in bold: the speaker


def seconds(m):
    """A clock's match as signed seconds: "-00:01:20" is -80 (the speaker over their time)."""
    s = int(m[2]) * 3600 + int(m[3]) * 60 + int(m[4])
    return -s if m[1] else s


class Matcher:
    """Names on the board ("Józefa Szczurek-Żelazko (PiS)", "Tadeusz lomaszewski" with an OCR
    slip) to MPs: the surname close, the first name close, the club the same when it is given.
    Nobody rather than a guess: a name read wrong must not go on air."""

    def __init__(self, mps):
        self.mps = []
        for m in mps:
            if not m.get("active"):
                continue
            parts = _fold(m["name"]).split()
            if parts:
                self.mps.append((parts[0], parts[-1], m))

    def match(self, name, club=None):
        parts = _fold(name).split()
        if len(parts) < 2:
            return None
        first, last = parts[0], parts[-1]
        best = []
        for f, l, m in self.mps:
            s_last = difflib.SequenceMatcher(None, l, last).ratio()
            if s_last < 0.8:
                continue
            s_first = difflib.SequenceMatcher(None, f, first).ratio()
            if s_first < 0.7:
                continue
            same_club = club and (m.get("club") or "").lower() == club.lower()
            if club and not same_club and s_last < 1.0:
                continue
            best.append((s_last + s_first + (0.2 if same_club else 0), m))
        if not best:
            return None
        best.sort(key=lambda x: -x[0])
        if len(best) > 1 and best[1][0] >= best[0][0] - 0.05:
            return None
        return best[0][1] if best[0][0] >= 1.7 else None


def _person(text, matcher):
    """{"name", "club", "mp"} from a line "Anna Nowak (KO)" or "Adam Nowak"; the name as the MP
    list spells it when matched (the board's middle names and OCR slips dropped)."""
    m = NAMED.match(text)
    name, club = (m[1], m[2]) if m else (text, None)
    name = re.sub(r"\s+", " ", name).strip(" .,:;")
    mp = matcher.match(name, club) if matcher else None
    return {"name": mp["name"] if mp else name, "club": (mp.get("club") if mp else club), "mp": mp["id"] if mp else None}


def parse(lines, matcher=None):
    """What the board says, from ocr()'s lines: {"kind": "title" | "list" | "single" | "questions" |
    "item" | "point" | None, "point": the item's number, "left": speakers still to come, "label":
    "Przemawia poseł:"…, "speaker": who has the floor or None, "queue": who comes next, in order,
    "role": what the one speaking is ("sprawozdawca Komisji poseł"), "answer": question time's
    answering member, "clock": seconds of speaking time left (negative: over), "prints": the item's
    prints, "text": the item's words, "listed": how many the board names after the speaker}. Speakers and queue: {"name", "club", "mp"}; queue entries an
    MP could not be matched for are left out."""
    out = {"kind": None, "point": None, "left": None, "label": None, "speaker": None, "queue": [], "listed": 0,
           "role": None, "answer": None, "clock": None, "prints": [], "text": None}
    body = []
    for l in lines:
        t = l["text"].strip()
        if not t:
            continue
        m = LEFT.search(t)
        if m:
            out["left"] = int(m[1])
            t = LEFT.sub("", t).strip()
        m = POINT.match(t)
        if m and out["point"] is None and not body:
            out["point"] = int(m[1])
            continue
        m = CLOCK.match(t)
        if m:
            out["clock"] = seconds(m)
            continue
        if t:
            body.append({**l, "text": t})
    texts = [b["text"] for b in body]
    joined = " ".join(texts)
    if out["point"] is None and TITLE.search(joined):
        out["kind"] = "title"
        return out
    if any(re.match(r"odpowiada", t, re.I) for t in texts):
        # question time: who asks (with their club), then the answering member (role lines, then name)
        out["kind"] = "questions"
        ask = next((i for i, t in enumerate(texts) if re.match(r"pytanie zadaje", t, re.I)), None)
        ans = next(i for i, t in enumerate(texts) if re.match(r"odpowiada", t, re.I))
        if ask is not None and ask + 1 < ans:
            out["speaker"] = _person(texts[ask + 1], matcher)
        rest = texts[ans + 1:]
        if rest:
            out["answer"] = {**_person(rest[-1], matcher), "role": " ".join(rest[:-1]) or None}
        return out
    if texts and re.fullmatch(r"przemawia", texts[0], re.I):
        # one speaker: their role, then their name (no club)
        out["kind"] = "single"
        rest = texts[1:]
        if rest:
            out["speaker"] = _person(rest[-1], matcher)
            out["role"] = " ".join(rest[:-1]) or None
        return out
    named = [b for b in body if NAMED.match(b["text"])]
    if named:
        out["kind"] = "list"
        if body and LABEL.match(body[0]["text"]):
            out["label"] = body[0]["text"]
        people = [(b, _person(b["text"], matcher)) for b in named]
        if people and people[0][0]["ink"] >= BOLD:
            out["speaker"] = people[0][1]
            people = people[1:]
        out["listed"] = len(people)   # the queue as the board lists it, before names not matched are dropped
        out["queue"] = [p for _, p in people if p["mp"] or not matcher]
        return out
    if body:
        out["text"] = joined
        found = PRINTS.search(joined)
        if found:
            out["prints"] = re.findall(r"\d+", found[1])
        out["kind"] = "item" if found or len(joined) > 60 else "point"
        return out
    out["kind"] = "point" if out["point"] else None
    return out


TEXT_PART = 0.86          # the board's text above this share of its height; the clock below (y 340-374 of 384)


def read_clock(path):
    """The speaking clock alone (the strip below TEXT_PART), as signed seconds, or None: a small
    picture and Tesseract told to read one line of digits, read every frame (the full board only when
    its text changes), so the stream's timer stays in step with the hall's."""
    try:
        im = Image.open(path).convert("L")
    except OSError:
        return None
    strip = im.crop((0, int(im.height * TEXT_PART), im.width, im.height))
    big = strip.resize((strip.width * SCALE, strip.height * SCALE), Image.LANCZOS)
    tmp = Path(path).with_suffix(".clock.png")
    big.save(tmp)
    try:
        out = subprocess.run(["nice", "-n", "10", "tesseract", str(tmp), "-", "--psm", "7",
                              "-c", "tessedit_char_whitelist=0123456789:-"],
                             capture_output=True, text=True, timeout=10, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    finally:
        tmp.unlink(missing_ok=True)
    m = CLOCK.match(out.strip())
    return seconds(m) if m else None


def changed(a, b):
    """Whether picture `b` differs from picture `a` (paths or None) enough to be read again: the
    text only, as the clock below it changes every second."""
    if a is None:
        return True
    try:
        ia, ib = Image.open(a).convert("L"), Image.open(b).convert("L")
    except OSError:
        return True
    if ia.size != ib.size:
        return True
    top = (0, 0, ia.width, int(ia.height * TEXT_PART))
    return ImageStat.Stat(ImageChops.difference(ia.crop(top), ib.crop(top))).mean[0] >= SAME
