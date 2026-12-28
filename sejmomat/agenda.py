"""The Sejm's calendar and the agenda of the next sitting.

The API lists every sitting of the term with its dates, past and planned;
planned ones have number 0 and no agenda until it is published, about a week
before. The agenda is HTML: numbered lists of items (a second list for
possible Senate resolutions), each with the prints it concerns and a line on
who presents it. `fetch()` keeps the calendar in data/proceedings.json with
the agenda of every numbered sitting (fetched again until REFRESH_DAYS after
the sitting, as items are added while it runs); `parse()` turns an agenda
into items. Item numbers are the "punkt porządku dziennego" of the speeches.

Beside the agenda the API has the planned timetable, "Przybliżony czas rozpatrywania
punktów porządku dziennego" (`schedule`): kept with it here, as the API keeps it only
while the sitting is current; `timetable()` turns it into time slots (the stream's caption
and its break screen, tools/livestream.py).
"""
import difflib
import re
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser

from . import api
from . import store

REFRESH_DAYS = 3


def fetch(today=None, period=None):
    """The whole calendar; agendas not held yet or still changing, of a `period` only its own."""
    today = today or date.today()
    lacks, raw = store.lacks_raw("proceeding"), {}
    stored = {p["number"]: p.get("agenda") for p in _stored() if p.get("number")}
    stored_schedule = {p["number"]: p.get("schedule") for p in _stored() if p.get("number") and p.get("schedule")}
    fresh = (today - timedelta(days=REFRESH_DAYS)).isoformat()
    out, fetched = [], 0
    for p in api.get("proceedings") or []:
        keep = {k: p.get(k) for k in ("number", "title", "dates", "current")}
        n = p.get("number")
        if n and p.get("dates"):
            if (n in period.sittings and (p["dates"][-1] >= fresh or not stored.get(n) or lacks(n)) if period
                    else p["dates"][-1] >= fresh or not stored.get(n)):
                full = api.get(f"proceedings/{n}") or {}
                if full:
                    raw[n] = full
                keep["agenda"] = full.get("agenda") or stored.get(n) or ""
                # the API drops the timetable once the sitting is over: the last one seen is kept
                if full.get("schedule") or stored_schedule.get(n):
                    keep["schedule"] = full.get("schedule") or stored_schedule[n]
                fetched += 1
            elif n in stored:
                if stored[n] is not None:
                    keep["agenda"] = stored[n]
                if stored_schedule.get(n):
                    keep["schedule"] = stored_schedule[n]
        out.append(keep)
    store.write_raw("proceeding", raw)
    store.write_document("proceedings", out)
    print(f"proceedings: {len(out)} sittings in the calendar, {fetched} agendas fetched")


def _stored():
    return store.document("proceedings", [])


class _Agenda(HTMLParser):
    """Collects the items of every <ol>, each list with the italic heading
    before it, and the closing note ("Uwaga: …")."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.groups, self.note = [], ""
        self.item = None      # the <li> being read
        self.depth = 0        # nesting of <ol>
        self.em = None        # italic text outside items: a heading or the note
        self.in_strong = self.in_a = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "ol":
            self.depth += 1
            if self.depth == 1:
                heading = re.sub(r"\s+", " ", (self.em or "").replace("\xa0", " ")).strip(" :")
                # "oraz o ewentualne uchwały Senatu…" continues the sentence above the list
                heading = re.sub(r"^oraz (o )?", "", heading)
                heading = heading[:1].upper() + heading[1:] or None
                start = a.get("start") or ""
                self.groups.append({"heading": heading, "items": [], "start": int(start) if start.isdigit() else None})
                self.em = None
        elif tag == "li" and self.depth == 1:
            self.item = {"n": a.get("value"), "lines": [""], "kind": "", "prints": [], "eu": False}
        elif self.item is not None:
            if tag == "br":
                self.item["lines"].append("")
            elif tag == "strong":
                self.in_strong = True
            elif tag == "a":
                self.in_a = True
            elif tag == "span" and "icon-ue" in (a.get("class") or ""):
                self.item["eu"] = True
        elif tag == "em":
            self.em = ""

    def handle_endtag(self, tag):
        if tag == "ol":
            self.depth -= 1
        elif tag == "li" and self.item is not None and self.depth == 1:
            self.groups[-1]["items"].append(self._finish(self.item))
            self.item = None
        elif tag == "strong":
            self.in_strong = False
        elif tag == "a":
            self.in_a = False

    def handle_data(self, data):
        if self.item is not None:
            self.item["lines"][-1] += data
            if self.in_strong and not self.item["kind"]:
                self.item["kind"] = data.strip()
            # a link's text is one print or several ("3030, 3080 i 3080-A")
            if self.in_a and re.fullmatch(r"\s*\d+(-[A-Za-z0-9]+)?((\s*,\s*|\s+i\s+)\d+(-[A-Za-z0-9]+)?)*\s*", data):
                self.item["prints"] += re.findall(r"\d+(?:-[A-Za-z0-9]+)?", data)
        elif self.em is not None:
            self.em += data
            if "Uwaga" in self.em:
                self.note = self.em

    @staticmethod
    def _finish(item):
        lines = [re.sub(r"\s+", " ", unescape(l).replace("\xa0", " ")).strip() for l in item["lines"]]
        lines = [l for l in lines if l]
        # the prints are listed apart, as links; "(druki nr 611 i )" and
        # "(druk nr ...)" only say a print is not out yet
        text = re.sub(r"\s*\(druki? nr[^()]*\)", "", lines[0] if lines else "")
        notes = [l.lstrip("- ").strip() for l in lines[1:]]
        # "sprawozdawca poseł" with no name yet
        notes = [n for n in notes if not re.fullmatch(r"(sprawozdawca|uzasadnia)( pose[łl]| posłanka)?\.?", n)]
        return {"n": item["n"], "kind": item["kind"], "text": text,
                "rest": text[len(item["kind"]):].strip() if text.startswith(item["kind"]) else text,
                "notes": notes,
                "prints": list(dict.fromkeys(item["prints"])), "eu": item["eu"]}


def parse(html):
    """{"groups": [{"heading", "start" (the list's first number, if given),
    "items": [{"n", "kind", "text", "rest", "notes", "prints", "eu"}]}],
    "note", "start" (the hour the sitting begins, "10:00", or None)} from the agenda's HTML."""
    p = _Agenda()
    p.feed(html or "")
    note = re.sub(r"\s+", " ", p.note.replace("\xa0", " ")).strip()
    # the hour the sitting begins, from the heading ("Początek obrad 13 stycznia 2027 r. o godz. 10:00")
    start = re.search(r"Początek obrad[^<]*?o godz\.\s*(\d{1,2})[:.](\d{2})", html or "")
    return {"groups": [g for g in p.groups if g["items"]], "note": note, "start": f"{int(start[1])}:{start[2]}" if start else None}


_MONTHS = {m: i + 1 for i, m in enumerate(["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
                                              "sierpnia", "września", "października", "listopada", "grudnia"])}
_DAY_RE = re.compile(r"w dniu (\d{1,2}) (\w+) (\d{4})")
_SLOT_RE = re.compile(r"godz\.\s*(\d{1,2})[:.](\d{2})\s*[–-]\s*(\d{1,2})[:.](\d{2})")


def timetable(html):
    """The planned timetable as slots in order: [{"start", "end" (ISO, Warsaw time; a slot ending
    after midnight ends the next day), "points": item numbers in it, "vote": a block of votes,
    "text": what is on, short, "prints": its print numbers, the bill's first}]. Items in a block of votes ("Głosowania, w tym: … (pkt 23)") are
    the ones to be voted there; "cd pkt 15" goes on with item 15."""
    from datetime import datetime
    text = unescape(re.sub(r"<[^>]+>", "\n", html or "")).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    marks = sorted([(m.start(), m.end(), "day", m) for m in _DAY_RE.finditer(text)] +
                   [(m.start(), m.end(), "slot", m) for m in _SLOT_RE.finditer(text)], key=lambda x: x[0])
    out, day = [], None
    for i, (a, b, kind, m) in enumerate(marks):
        if kind == "day":
            month = _MONTHS.get(m[2].lower())
            day = datetime(int(m[3]), month, int(m[1])) if month else None
            continue
        if not day:
            continue
        body = text[b:marks[i + 1][0] if i + 1 < len(marks) else len(text)]
        start = day.replace(hour=int(m[1]), minute=int(m[2]))
        end = day.replace(hour=int(m[3]), minute=int(m[4]))
        if end <= start:
            end += timedelta(days=1)
        if out and start < datetime.fromisoformat(out[-1]["start"]) and start.hour < 6:
            start += timedelta(days=1)   # "godz. 0:00 – 1:00" after the evening: the night after
            end += timedelta(days=1)
        flat = re.sub(r"\s+", " ", body).strip(" -")
        points = sorted({int(x) for x in re.findall(r"\(pkt\.? ?(\d+)\)|\bcd\.? pkt\.? ?(\d+)", flat) for x in x if x})
        vote = bool(re.match(r"głosowani", flat, re.I))
        # what is on, short: the first entry without the speaking times and item numbers
        first = re.split(r"\s-\s(?=[A-ZŁŚŻŹĆ])|\s-\s*$", flat)[0]
        # its prints ("druki nr 3263 i 3291"): the bill's first, then the committee's report
        dm = re.search(r"\(druk(?:i|ów)?\s+nr\s+([^)]*)\)", first)
        prints = re.findall(r"\d+(?:-[A-Z])?", dm[1]) if dm else []
        short = re.sub(r"\((?:\d+-minutowe|pkt)[^)]*\)", "", first)
        short = re.sub(r"\s*\(druk[^)]*\)", "", short)
        short = re.sub(r",? w tym:?$", "", re.sub(r"\s+", " ", short)).strip(" -,")
        if re.match(r"cd\.? pkt", short, re.I):
            short = f"cd. pkt {points[0]}" if points else short
        out.append({"start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"),
                    "points": points, "vote": vote, "text": short, "prints": [] if vote else prints})
    return out


def subject(t):
    """What an item is about, short, from its (already shortened) title: the law it changes or
    makes ("zmiana ustawy o systemie oświaty oraz …" -> "o systemie oświaty", "zmiana ustawy –
    Karta Nauczyciela" -> "Karta Nauczyciela"), the first one where several are named; a motion
    by what it asks ("Wotum nieufności wobec …", "Zgoda na …"); anything else as it is."""
    s = re.sub(r"^(?:projekt ustawy zmieniającej ustawę o zmianie ustawy|projekt ustawy zmieniającej ustawę|"
               r"zmiana ustawy|ustawa)\s*[–-]?\s*", "", t, flags=re.I)
    if s != t:
        s = re.split(r",\s+ustaw[yę]\b|\s+oraz\s+(?:ustaw[yę]|niektórych innych ustaw)\b|\s+w celu\s", s)[0]
        return s.strip(" ,")
    m = re.match(r"wniosek o wyrażenie (wotum (?:nie)?ufności.*)", t, re.I)
    if m:
        return m[1][0].upper() + m[1][1:]
    m = re.match(r"rozpatrzenie wniosku .*?o wyrażenie przez Sejm .*?zgody (na .*)", t, re.I)
    if m:
        return "Zgoda " + m[1]
    return t


def slot_label(slot):
    """A timetable slot as a reader sees it: \"Punkt 5 · o systemie oświaty\", \"Głosowania\", \"Przerwa\"."""
    from .social import short_title
    if slot["vote"]:
        return "Głosowania"
    text = subject(short_title(slot["text"]))
    text = text if text.startswith("o ") else text[:1].upper() + text[1:]
    pts = slot["points"]
    if not pts:
        return text
    head = f"Punkt {pts[0]}" if len(pts) == 1 else f"Punkty {pts[0]}–{pts[-1]}"
    return f"{head} (cd.)" if text.lower().startswith("cd. pkt") else f"{head} · {text}"


def timetable_days(number):
    """The kept timetable of a sitting by day: [(day, [slot, …])]; a slot after midnight goes
    with the day before (the sitting runs on), as the stream counts it (tools/live_plan.py)."""
    from datetime import datetime
    days = {}
    for s in timetables().get(number, []):
        start = datetime.fromisoformat(s["start"])
        day = (start - timedelta(hours=6)).date().isoformat()
        days.setdefault(day, []).append({**s, "label": slot_label(s), "from": s["start"][11:16], "to": s["end"][11:16]})
    return sorted(days.items())


def timetables():
    """{sitting number: timetable()} for every sitting whose timetable is kept."""
    return {p["number"]: timetable(p["schedule"]) for p in _stored() if p.get("number") and p.get("schedule")}


def upcoming(today=None):
    """(the next sitting or the one under way with its parsed agenda, the
    planned sittings after it), or (None, planned) when no agenda is out."""
    today = (today or date.today()).isoformat()
    ahead = [p for p in _stored() if p.get("dates") and p["dates"][-1] >= today]
    ahead.sort(key=lambda p: p["dates"][0])
    nxt = next((p for p in ahead if p.get("number") and p.get("agenda")), None)
    if nxt:
        nxt = {**nxt, **number(parse(nxt["agenda"])), "under_way": nxt["dates"][0] <= today}
        del nxt["agenda"]
    later = [p for p in ahead if p is not None and (not nxt or p["dates"][0] > nxt["dates"][-1])]
    return nxt, later


def by_sitting():
    """{sitting number: parsed agenda} for every sitting with an agenda; items
    without a number in the HTML get their place in the list, which is how
    the transcripts number them ("punkt 29. porządku dziennego")."""
    out = {}
    for p in _stored():
        if p.get("number") and p.get("agenda"):
            out[p["number"]] = number(parse(p["agenda"]))
    return out


def number(a):
    """Give items without a number in the HTML their place in the list, which
    is how the transcripts and votes number them ("Pkt. 29"); a later list
    goes on from its "start", or from where the one before ended."""
    place = 1
    for g in a["groups"]:
        place = g["start"] or place
        for item in g["items"]:
            item["n"] = item["n"] or str(place)
            place = int(item["n"]) + 1 if item["n"].isdigit() else place + 1
    return a


def _plain(text):
    """Text to compare: lower case, without prints, punctuation and "- trzecie czytanie"."""
    text = re.sub(r"\((druk|druki)[^)]*\)?", " ", (text or "").lower())
    text = re.sub(r"-\s*(pierwsze|drugie|trzecie) czytanie", " ", text)
    return re.sub(r"[^\w]+", " ", text).strip()[:160]


def _prints(text):
    out = set()
    for m in re.finditer(r"druk(?:i|ów)?\s+nr\s+([\d\-A-Za-z ,i]+)", text or ""):
        out |= set(re.findall(r"\d+(?:-[A-Za-z0-9]+)?", m[1]))
    return out


def renumber(a, votes, statements):
    """The published agenda is often the planned one: several lists ("may be added",
    "possible Senate resolutions"), each numbered from 1, while at the sitting the items
    are renumbered, and votes ("Pkt. 2") and the transcripts ("2.") use the new numbers.
    When the agenda's numbers do not fit what the votes and speeches under them were
    about, each item takes the number whose votes and speeches share its prints (or,
    without prints, its wording); items with none are listed last. Returns the agenda,
    with "renumbered" set when it was changed."""
    evidence = {}   # number: {"prints": set, "texts": [plain text]}
    for v in votes:
        m = re.match(r"\s*Pkt\.?\s*(\d+)\.?\s*(.*)", v.get("title") or "")
        if m:
            e = evidence.setdefault(m[1], {"prints": set(), "texts": [], "raw": []})
            e["prints"] |= _prints(m[2])
            e["texts"].append(_plain(m[2]))
            e["raw"].append(m[2])
    for st in statements:
        for n in dict.fromkeys(re.findall(r"\d+", st.get("point") or "")):
            e = evidence.setdefault(n, {"prints": set(), "texts": [], "raw": []})
            e["prints"] |= set(st.get("prints") or [])
            e["texts"] += [_plain(t) for t in st.get("agenda") or []]
            e["raw"] += list(st.get("agenda") or [])
    items = [i for g in a["groups"] for i in g["items"]]

    def fits(item, n):
        e = evidence.get(n)
        if not e:
            return 0.0
        if item["prints"] and e["prints"]:
            return 1.0 + len(set(item["prints"]) & e["prints"]) if set(item["prints"]) & e["prints"] else 0.0
        mine = _plain(f"{item['kind']} {item['rest']}")
        return max((difflib.SequenceMatcher(None, mine, t).ratio() for t in e["texts"] if t), default=0.0)

    # does the agenda's own numbering fit? (items it can be checked for)
    checked = [i for i in items if i["n"] in evidence]
    if not checked or sum(1 for i in checked if fits(i, i["n"]) >= 0.75) >= 0.8 * len(checked):
        return a
    pairs = sorted(((fits(i, n), k, n) for k, i in enumerate(items) for n in evidence), reverse=True)
    taken, numbers = set(), {}
    for score, k, n in pairs:
        if score < 0.75:
            break
        if k not in numbers and n not in taken:
            numbers[k] = n
            taken.add(n)
    for k, i in enumerate(items):
        i["n"] = numbers.get(k)
        if i["n"] and not i["prints"]:
            # planned before its prints existed (a Senate resolution's report): the vote's
            i["prints"] = sorted(evidence[i["n"]]["prints"], key=lambda p: (int(p.split("-")[0]), p))
    # items added at the sitting: as the vote (or the transcript) names them
    for n, e in evidence.items():
        if n in taken or not e["raw"]:
            continue
        text = re.sub(r"\s*-\s*(pierwsze|drugie|trzecie) czytanie\s*$", "", e["raw"][0]).strip().rstrip(".")
        text = re.sub(r"\s*\((druk|druki)[^)]*\)?\s*$", "", text)
        kind, _, rest = text.partition(" ")
        items.append({"n": n, "kind": kind, "text": text, "rest": rest, "notes": [], "eu": False,
                      "prints": sorted(e["prints"], key=lambda p: (int(p.split("-")[0]), p))})
    held = sorted((i for i in items if i["n"]), key=lambda i: int(i["n"]))
    rest = [i for i in items if not i["n"]]
    a["groups"] = [{"heading": None, "items": held, "start": None}]
    if rest:
        a["groups"].append({"heading": "Pozostałe punkty planowanego porządku", "items": rest, "start": None, "unnumbered": True})
    a["renumbered"] = True
    return a
