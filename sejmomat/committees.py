"""Committee meetings: agenda, the bills discussed, the recording and the
transcript.

One request per committee lists all its meetings of the term, with the agenda
(lines of HTML with an indent level), the committees it met jointly with and
the video, cut to the meeting. The transcript is a PDF the Sejm publishes
days or weeks later, and not at all for some closed meetings, so whether it
is out is checked (a HEAD request, nothing downloaded): once for every past
meeting, then only for recent ones still without it. Kept (store
document "committee_sittings") as {committee code: [meeting, ...]}.
"""
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html import unescape

from . import api
from . import store
from .config import TERM
from .i18n import N_

RECHECK_DAYS = 60   # how long to keep looking for a transcript that is not out yet
WORKERS = 6
_LINE_RE = re.compile(r'<div class="agenda-indent-(\d)">(.*?)</div>', re.S)
# "druk nr 1964", "druki 1604 i 1669", "(druki nr: 270, 271 i 273)"; never "nr 1313/2013/UE"
_PRINTS_RE = re.compile(r"druk(?:i|ów)?\s+(?:sejmow[ye]\s+)?(?:nr\s*)?:?\s*((?:\d+(?:-[A-Z])?(?:\s*(?:,|i|oraz)\s*)?)+)")


# Our short names of the extraordinary and investigative committees, whose official names run to a paragraph
# (December 2026 series: the list in three groups). Each is made of words of the official name, naming the
# subject and no judgment of it; the full name stays the page's title and the list's tooltip. A committee not
# here (a standing one, or a new one) is named by short_name() from its official name.
SHORT = {
    "NKK": "Zmiany w kodyfikacjach",
    "NON": "Status osoby najbliższej i umowa o wspólnym pożyciu",
    "NOZ": "Ochrona zwierząt",
    "NPC": "Prawo do przerywania ciąży",
    "NSP": "Działania przeciwpowodziowe i powódź z 2024 r.",
    "NZC": "Rynek pracy i cudzoziemcy",
    "SKGK": "Wybory korespondencyjne 2020",
    "SKPC": "Legalizacja pobytu cudzoziemców 2019–2023",
    "SKPG": "Czynności operacyjno-rozpoznawcze, w tym Pegasus",
}


def short_name(code, name):
    """A committee's name without "Komisja" ("Komisja do Spraw Deregulacji" -> "Deregulacji", as the list's
    heading "Stałe" supplies the word), or our short name (SHORT)."""
    if code in SHORT:
        return SHORT[code]
    n = re.sub(r"^Komisja\s+(?:Nadzwyczajna\s+|Śledcza\s+)?(?:do\s+[Ss]praw\s+)?", "", name or "").strip()
    return n[:1].upper() + n[1:] if n else name


# What a meeting's first agenda item is, by how it begins (December 2026 series sejmomat-komisja-ux, round 2: "Rodzaj
# obrad"): (id, label, pattern on the item, pattern to cut from its start to make the subject). The first rule that
# matches wins, so the narrower ones come first; an item no rule knows is "other" and shows no label.
KINDS = [
    ("first_reading", N_("I czytanie"), r"Pierwsze czytanie", None),
    ("senate", N_("Uchwała Senatu"), r"Rozpatrzenie uchwały Senatu", None),
    ("amendments", N_("Poprawki"), r"Rozpatrzenie (?:wniosk\w* i )?popraw|Rozpatrzenie wniosk\w* (?:i poprawk\w* )?zgłoszon", None),
    ("report", N_("Sprawozdanie"), r"Rozpatrzenie (?:sprawozdania|opinii komisji)", None),
    ("opinion", N_("Opinia"), r"(?:Rozpatrzenie i )?[Zz]aopiniowanie", None),
    ("bill", N_("Projekt"), r"Rozpatrzenie (?:\w+ )?projektu (?:ustawy|uchwały)", None),
    ("desideratum", N_("Dezyderat"), r"Rozpatrzenie (?:projektu dezyderatu|odpowiedzi .* na dezyderat)", None),
    ("petition", N_("Petycje"), r"Rozpatrzenie petycji", None),
    ("information", N_("Informacja"), r"\"?(?:Rozpatrzenie (?:\(w trybie[^)]*\)\s+)?[Ii]nformacji|Informacj[ae]|Przedstawienie .*informacji|Zapoznanie się z)", r"^\"?(?:Rozpatrzenie\s+)?[Ii]nformacj[ai]\s+"),
    ("hearing", N_("Przesłuchanie"), r"\"?Przesłuchanie", None),
    ("presidium", N_("Prezydium i prace komisji"), r"(?:Wybór|Zmian[ay] w składzie|Uzupełnienie składu) Prezydium|Zmiany w składach osobowych podkomisji|Sprawy bieżące|Rozpatrzenie projektu [Pp]lanu pracy|Powołanie stałego doradcy|Rozpatrzenie wniosku o powołanie podkomisji", None),
]
KIND_LABEL = {k: label for k, label, _, _ in KINDS}
KIND_LABEL["other"] = N_("Inne obrady")
_KIND_RE = [(k, re.compile(p), re.compile(cut) if cut else None) for k, _, p, cut in KINDS]
_BILL_KIND_RE = re.compile(r"^(Poselski|Rządowy|Senacki|Komisyjny|Prezydencki|Obywatelski)\s+projekt\b")
_DRUK_RE = re.compile(r"druk(?:i|ów)?\s+(?:sejmow[ye]\s+)?(?:nr\s*)?:?\s*(\d+(?:-[A-Z])?)")


def kind_of(first):
    """The kind id of a meeting from its first agenda item ("other" for one no rule knows), and the item
    without the opening words that only name the kind (the subject)."""
    text = first or ""
    for k, pattern, cut in _KIND_RE:
        if pattern.match(text):
            subject = cut.sub("", text, count=1) if cut else text
            return k, (subject[:1].upper() + subject[1:]) if subject else text
    return "other", text


def bill_kind(title):
    """"Poselski", "Rządowy"…: who a bill comes from, as its official title opens ("" for a title that does not)."""
    m = _BILL_KIND_RE.match(title or "")
    return m.group(1) if m else ""


def first_print(text):
    """The first print number an agenda item names ("druk nr 2675" -> "2675"), else an empty string."""
    m = _DRUK_RE.search(text or "")
    return m.group(1) if m else ""


def transcript_url(code, num):
    return f"https://api.sejm.gov.pl/sejm/term{TERM}/committees/{code}/sittings/{num}/pdf"


def _plain(fragment):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\xa0", " ")).strip()


def compact(s):
    """A meeting as kept: agenda lines as [indent, text], prints, video link."""
    lines = [[int(i), _plain(t)] for i, t in _LINE_RE.findall(s.get("agenda") or "")]
    lines = [l for l in lines if l[1]]
    prints = []
    for _, text in lines:
        for group in _PRINTS_RE.findall(text):
            prints += re.findall(r"\d+(?:-[A-Z])?", group)
    video = next((v for v in s.get("video") or [] if v and (v.get("videoLink") or v.get("playerLink"))), None)
    return {
        "num": s["num"], "date": s["date"], "start": s.get("startDateTime"), "end": s.get("endDateTime"),
        "status": s.get("status"), "closed": bool(s.get("closed")), "remote": bool(s.get("remote")),
        "joint": [j["code"] for j in s.get("jointWith") or [] if j.get("code")],
        "agenda": lines, "prints": list(dict.fromkeys(prints)),
        # the Sejm's player page, and the stream itself (HLS), which starts
        # and stops with the meeting
        "video": video.get("playerLink") if video else None,
        "stream": video.get("videoLink") if video else None,
    }


def _has_transcript(code, num):
    req = urllib.request.Request(transcript_url(code, num), method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def fetch(today=None, period=None):
    """Every meeting of the term, or those in a `period` (the others stay as stored)."""
    today = today or date.today()
    codes = [c["code"] for c in store.document("committees")]
    old = load()
    known = {(code, m["num"]): m.get("transcript") for code, ms in old.items() for m in ms}
    with ThreadPoolExecutor(WORKERS) as pool:
        lists = dict(zip(codes, pool.map(lambda c: api.get(f"committees/{c}/sittings") or [], codes)))
    if period:
        lists = {code: [s for s in ms if period.holds(s["date"])] for code, ms in lists.items()}
    store.write_raw("committee_meeting", {f"{code}/{s['num']}": s for code, ms in lists.items() for s in ms})
    out = {code: [compact(s) for s in sorted(lists[code], key=lambda s: s["num"])] for code in codes}
    listed = out
    if period:
        out = {code: sorted({m["num"]: m for m in [*old.get(code, []), *listed.get(code, [])]}.values(), key=lambda m: m["num"])
               for code in dict.fromkeys([*codes, *old])}

    recent = (today - timedelta(days=RECHECK_DAYS)).isoformat()
    todo = []
    for code, meetings in listed.items():
        for m in meetings:
            had = known.get((code, m["num"]))
            m["transcript"] = had
            if m["status"] == "FINISHED" and not had and (had is None or m["date"] >= recent):
                todo.append((code, m))

    def check(item):
        code, m = item
        try:
            m["transcript"] = _has_transcript(code, m["num"])
        except Exception:  # left unknown, tried again next time
            m["transcript"] = None

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(check, todo))
    store.write_document("committee_sittings", out)
    n = sum(len(ms) for ms in out.values())
    print(f"committees: {n} meetings of {len(out)} committees, {len(todo)} transcripts checked")


def load():
    return store.document("committee_sittings", {})
