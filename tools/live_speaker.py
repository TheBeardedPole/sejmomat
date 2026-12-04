"""Who is speaking, from the broadcast's own name caption: when the camera
cuts to a close-up of a speaker (about 10-15 s into a speech) the Sejm's
picture carries, for a few seconds, their name in white (the surname in
capitals) and their club below, centred low in the frame. ffmpeg saves that
band of the picture every 2 seconds (tools/livestream.py); Tesseract reads
it; the surname in capitals is matched to an MP, allowing for OCR slips, and
the first name or the club confirms it. Speakers who are not MPs (ministers,
guests) are not shown.
"""
import difflib
import json
import os
import re
import subprocess
import unicodedata
import urllib.request
from pathlib import Path

from PIL import Image

MPS_URL = "https://sejmomat.pl/api/v1/mps.json"
# the caption's band in the 1280x720 picture: (x, y, width, height)
BAND = (192, 518, 896, 144)


def load_mps(root):
    """The site's MP list (api/v1/mps.json): from a local build if there is one, else the site."""
    local = Path(root) / "site" / "api" / "v1" / "mps.json"
    try:
        if local.exists():
            return json.loads(local.read_text(encoding="utf-8"))
        with urllib.request.urlopen(MPS_URL, timeout=30) as r:
            return json.load(r)
    except Exception:
        return []


def _fold(s):
    s = unicodedata.normalize("NFD", s.upper().replace("Ł", "L"))
    return re.sub(r"[^A-Z\- ]", "", "".join(c for c in s if not unicodedata.combining(c))).strip()


WHITE_MIN, WHITE_MAX = 0.002, 0.35   # share of near-white pixels with letters worth reading (below: none; above: a white picture)
_last = [None, ""]                   # the latest band read: its thresholded outline and its text


def read(path):
    """The caption band's text: bright letters kept, the rest dropped, read by Tesseract. Tesseract runs
    only when there may be a caption: some near-white letters, not a white picture (the Sejm's full-screen
    vote board, during votes), and not the same band as last time (its text again). It used to run on
    every snapshot, once a second all day (4 December 2026)."""
    try:
        im = Image.open(path).convert("L")
    except Exception:
        return ""
    white = sum(im.point(lambda p: 1 if p > 245 else 0).histogram()[1:]) / (im.width * im.height)
    if white < WHITE_MIN or white > WHITE_MAX:
        return ""
    outline = im.resize((48, 8)).point(lambda p: 1 if p > 200 else 0).tobytes()
    if outline == _last[0]:
        return _last[1]
    # only near-white kept: the caption's letters; at 190 a white shirt or papers behind the
    # chair's caption (the Marshal at the desk) came through too and buried it
    bw = im.point(lambda p: 0 if p > 245 else 255).resize((im.width * 2, im.height * 2), Image.LANCZOS)
    out = Path(path).with_suffix(".ocr.png")
    bw.save(out)
    try:
        # one thread, below the stream: by itself Tesseract spreads one small picture over every
        # core, at the stream's priority, taking turns from the encoder once a second
        text = subprocess.run(["nice", "-n", "10", "tesseract", str(out), "-", "-l", "pol", "--psm", "6"],
                              capture_output=True, text=True, timeout=20,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    _last[:] = [outline, text]
    return text


# who may chair a sitting (the Marshal and deputy marshals in this term): a chair's caption
# ("Wicemarszałek Sejmu Krzysztof BOSAK") is matched among them first, which tells Krzysztof Bosak
# from Karina Bosak and Szymon from Bożenna Hołownia; anyone not listed is still found by the
# ordinary match, so the list only has to be right, not complete
PRESIDIUM = {"Szymon Hołownia", "Włodzimierz Czarzasty", "Krzysztof Bosak", "Dorota Niedziela",
             "Monika Wielichowska", "Piotr Zgorzelski"}


# a club's name as its caption spells it out: whole words, to confirm a short surname
CLUB_WORDS = {"KO": ("KOALICJA", "OBYWATELSKA"), "PiS": ("PRAWO", "SPRAWIEDLIWOSC"), "Lewica": ("LEWICA", "LEWICY"),
              "PSL-TD": ("STRONNICTWO", "LUDOWE", "TRZECIA"), "Polska2050": ("POLSKA",), "Konfederacja": ("KONFEDERACJA",),
              "Konfederacja_KP": ("KONFEDERACJA", "KORONY"), "Razem": ("RAZEM",), "Centrum": ("CENTRUM",),
              "Demokracja": ("DEMOKRACJA",), "RozwojPlus": ("ROZWOJ",)}
# a government role in a caption ("Prezes Rady Ministrów", "Minister Finansów", "Sekretarz Stanu")
ROLE_WORDS = re.compile(r"\b(?:PREZES RADY|PREMIER|WICEPREMIER|MINISTER|SEKRETARZ STANU|PODSEKRETARZ)")


def _club_word(club, words):
    """Whether a whole word of the club's name is among the caption's words."""
    return any(w in words for w in CLUB_WORDS.get(club or "", ()))


class Recogniser:
    def __init__(self, mps):
        self.mps = [m for m in mps if m.get("active")]

    def match(self, text, only=None):
        """The MP the caption names, or None; among the MPs named in `only` if given."""
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return None
        caps = [w for w in re.findall(r"[A-ZĄĆĘŁŃÓŚŹŻ][A-ZĄĆĘŁŃÓŚŹŻ\-]{2,}", text)]
        if not caps:
            return None
        folded = _fold(text)
        words = [w for w in folded.replace("-", " ").split() if len(w) >= 3]
        scored = []
        for m in (self.mps if only is None else [m for m in self.mps if m["name"] in only]):
            parts = m["name"].split()
            surname, first = _fold(parts[-1]), _fold(parts[0])
            s = max(difflib.SequenceMatcher(None, surname, _fold(w)).ratio() for w in caps)
            if s < 0.8:
                continue
            # the first name (allowing for an OCR slip: "KRZYSZTOT") or the club seen too
            bonus = 0.0
            first_seen = bool(first and (first in folded or any(difflib.SequenceMatcher(None, first, w).ratio() >= 0.75 for w in words)))
            if first_seen:
                bonus += 0.15
            # a short surname ("RAK") comes close to any short word the OCR makes of the picture
            # ("DRAK", "KRAK" scored 0.86, and a stray "KO" added the club): only the exact word, and
            # something else of theirs read too: the first name, a whole word of the club's name
            # ("KOALICJA", not "KO"), or a government role ("PREZES RADY MINISTRÓW" over Donald Tusk)
            if len(surname) <= 4 and not (s == 1.0 and (first_seen or _club_word(m.get("club"), words) or
                                                          (m.get("gov") or m.get("role")) and ROLE_WORDS.search(folded))):
                continue
            club = _fold(m.get("club") or "").replace("-", " ")
            if club and club.split()[0] in set(folded.replace("-", " ").split()):
                bonus += 0.1
            scored.append((s + bonus, m))
        if not scored:
            return None
        scored.sort(key=lambda x: -x[0])
        score, best = scored[0]
        # two MPs as likely (the same surname, the first name unread: Krzysztof and Karina Bosak,
        # both Konfederacja): nobody rather than the wrong one
        if len(scored) > 1 and scored[1][0] >= score - 0.01:
            return None
        # a near-exact surname, or a close one confirmed by first name or club
        return best if score >= 0.95 else None
