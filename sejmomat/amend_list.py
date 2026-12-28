"""The amendments list (poprawki.html and its sister pages): every amendment vote as a compact row.

The rows are written to dane/poprawki.json (static/amend-list.js reads them: filters, sorting, grouping and the
list drawn in steps) and the first ones are also written into the page's HTML (templates/_amend_list.html), so the
page works without the script. Everything shown is counted from the votes; the only words not from the Sejm are the
short names of the bills (data/ai/bill_titles.json: an agenda title cut short by a model, nothing added; where one is
missing `fallback_title` cuts the title by rule).

A row (short keys keep the file small):
  s sitting, n voting number, d day, k kind (a amendment, m minority motion, s Senate amendment),
  c proposers (club ids, the site's fixed order), g index into `bills`, p place ("art. 40"), x start of the text,
  r committee's recommendation (1 przyjąć, 2 odrzucić; absent when none or when the items differ),
  w 1 when the Sejm decided against it, o 1 when adopted (a Senate amendment stands when the Sejm does not reject it),
  y/no/ab/nv votes for, against, abstaining, not voting; q votes "za" the vote needed; mg how far the vote was from
  turning, in votes; m number of amendments voted at once (only when above 1); b the change in brief (up to two of
  [op, where, old, new]); u the print and anchor of the amendment's text ("3440-A#poprawka-22") when that print has a page.
"""
import json
import re
from collections import defaultdict

from . import changes
from .feeds import FEED_ITEMS as feeds_items
from .clubs import order as club_order
from .config import ROOT
from .model import anchor
from .votes import margin

TITLES_FILE = ROOT / "data" / "ai" / "bill_titles.json"
TEXT_CUT = 200       # characters of an amendment's text kept in the row
TITLE_CUT = 75       # the longest short name of a bill
KIND_ORDER = ("a", "m", "s")


def agenda_key(agenda):
    """What bills are matched by: the vote's agenda title, spaces and line breaks made single spaces."""
    return " ".join((agenda or "").split())


def load_titles():
    """{agenda key: short name} from data/ai/bill_titles.json (written by model passes run by hand, never at build)."""
    try:
        return json.loads(TITLES_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _cut(text, n):
    text = " ".join(text.split())
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def fallback_title(agenda):
    """A bill's name by rule, for an agenda without a short name from the model: the title without its opening
    ("Sprawozdanie Komisji o rządowym projekcie…"), "(poprawki Senatu)" for the Senate's resolution on a law."""
    a = agenda_key(agenda)
    senate = "uchwale Senatu" in a
    a = re.sub(r"^Sprawozdanie Komisji (?:o|w sprawie)\s*[:\-]?\s*", "", a)
    a = re.sub(r"^uchwale Senatu w sprawie\s+", "", a)
    a = re.sub(r"^(?:(?:rządowym|poselskim|senackim|komisyjnym|obywatelskim|prezydenckim)\s+)?(?:projekcie|projektach)\s+", "", a)
    a = re.sub(r"^(?:\w+ich\s+)projektach\s+uchwał\s*[:\-\s]*(?:w sprawie\s+)?", "Uchwała w sprawie ", a)
    a = re.sub(r"^ustawy\s+o zmianie\s+(ustawy|ustaw)\s+", r"Zmiana \1 ", a)
    a = re.sub(r"^ustawy\s+", "Ustawa ", a)
    a = re.sub(r"^ustawie\s+", "Ustawa ", a)
    a = a[:1].upper() + a[1:]
    suffix = " (poprawki Senatu)" if senate else ""
    return _cut(a, TITLE_CUT - len(suffix)) + suffix


def bill_title(key, titles):
    return titles.get(key) or fallback_title(key)


_PLACE = re.compile(r"art\.\s*\d+\w*(?:\s+ust\.\s*\d+\w*)?")


def place(v):
    """Where an amendment acts ("art. 40", "art. 12 ust. 2"): from the comparison with the bill when there is one,
    else from its text; empty when neither names a provision."""
    item = v["amendments"][0].get("item") or {}
    for c in ((item.get("bill_diff") or {}).get("changes") or []):
        if m := _PLACE.search(c.get("where") or ""):
            return " ".join(m.group(0).split())
    if m := _PLACE.search(item.get("text") or ""):
        return " ".join(m.group(0).split())
    return ""


def brief(v):
    """The first two changes the amendment's text spells out, as [op, where, old, new] (op: "replace", "delete",
    "insert"); [] when the text only gives a new wording."""
    text = (v["amendments"][0].get("item") or {}).get("text") or ""
    return [[op, _cut(changes.where(text, start), 80), _cut(a, 80), _cut(b, 80)] for start, op, a, b in changes.pieces(text)[:2]]


def recommendation(v):
    """1 (przyjąć), 2 (odrzucić) or 0: what the committee recommended when all the vote's items agree."""
    recs = {a["item"]["recommendation"] for a in v["amendments"] if a.get("item") and a["item"].get("recommendation")}
    return {"przyjąć": 1, "odrzucić": 2}.get(next(iter(recs)), 0) if len(recs) == 1 else 0


def kind_of(v):
    if v["senate"]:
        return "s"
    return "m" if all(a["kind"] == "minority" for a in v["amendments"]) else "a"


def build(votes, bill_by_root, printed):
    """(bills, rows): the amendment votes newest first. `bills`: [{"t" short name, "f" the agenda title, "p" the
    bill's print, "u" 1 when the bill has a page}]; `votes`: every vote of the term."""
    titles = load_titles()
    bills, index, rows = [], {}, []
    for v in sorted(votes, key=lambda v: (v["date"], v["votingNumber"]), reverse=True):
        if not v["amendments"]:
            continue
        key = agenda_key(v["agenda"])
        if key not in index:
            index[key] = len(bills)
            root = v["bill"]
            bills.append({"t": bill_title(key, titles), "f": key, "p": root or "", "u": 1 if root in bill_by_root else 0,
                          "ai": 1 if key in titles else 0})
        a0 = v["amendments"][0]
        item = a0.get("item") or {}
        src = a0.get("source")
        need = v.get("majorityVotes") or 0
        row = {
            "s": v["sitting"], "n": v["votingNumber"], "d": v["date"][:10], "k": kind_of(v),
            "c": sorted(v["proposer"]["clubs"], key=club_order), "g": index[key], "p": place(v),
            "x": _cut((item.get("text") or "").lstrip("–—- "), TEXT_CUT),
            "y": v["yes"], "no": v["no"], "ab": v["abstain"], "nv": v["notParticipating"], "q": need,
            "o": 1 if v["outcome_class"] == "adopted" else 0,
            "mg": abs(margin(v["yes"], v["no"], v["abstain"], v.get("majorityType"), need)),
        }
        if rec := recommendation(v):
            row["r"] = rec
        if v["against_rec"]:
            row["w"] = 1
        if len(v["amendments"]) > 1:
            row["m"] = len(v["amendments"])
        if b := brief(v):
            row["b"] = b
        if src and str(src) in printed and a0.get("number") is not None:
            row["u"] = f"{src}#{anchor(a0['kind'], a0['number'])}"
        rows.append(row)
    return bills, rows


def figures(rows, pending):
    """What the page's summary shows, all counted from the rows. `pending`: the build's groups of amendments still
    waiting for a vote."""
    def tally(rs):
        return {"n": len(rs), "adopted": sum(r["o"] for r in rs)}
    by_kind = {k: tally([r for r in rows if r["k"] == k]) for k in KIND_ORDER}
    by_rec = {name: tally([r for r in rows if r.get("r", 0) == code]) for name, code in (("accept", 1), ("reject", 2), ("none", 0))}
    sittings = defaultdict(list)
    for r in rows:
        sittings[r["s"]].append(r)
    by_sitting = [{"sitting": s, **tally(rs), "day": max(r["d"] for r in rs)} for s, rs in sorted(sittings.items())]
    against = [r for r in rows if r.get("w")]
    return {
        "total": tally(rows), "by_kind": by_kind, "by_rec": by_rec, "by_sitting": by_sitting,
        "top_sitting": max(by_sitting, key=lambda s: (s["n"], s["sitting"])) if by_sitting else None,
        "against": {"n": len(against), "adopted_despite_reject": sum(1 for r in against if r["o"] and r.get("r") == 2),
                    "rejected_despite_accept": sum(1 for r in against if not r["o"] and r.get("r") == 1)},
        "pending": {"n": sum(len(g["items"]) for g in pending),
                    "on_agenda": sum(len(g["items"]) for g in pending if g["on_agenda"])},
        "multi": sum(1 for r in rows if r.get("m")),
    }


def result_label(r):
    """The result in words, as sejmomat/votes.py outcome words it (Polish: for the feeds, which are Polish only)."""
    word = {"a": ("Poprawka przyjęta", "Poprawka odrzucona"), "m": ("Wniosek mniejszości przyjęty", "Wniosek mniejszości odrzucony"),
            "s": ("Poprawka Senatu przyjęta", "Poprawka Senatu odrzucona")}[r["k"]]
    return word[0 if r["o"] else 1]


def votes_words(r):
    """The counts in a sentence; for the Senate's amendments "za" is for rejecting the amendment."""
    if r["k"] == "s":
        return f"Za odrzuceniem poprawki Senatu: {r['y']} (potrzeba {r['q']}), przeciw: {r['no']}, wstrzymało się: {r['ab']}."
    return f"Za: {r['y']}, przeciw: {r['no']}, wstrzymało się: {r['ab']}; wymagane {r['q']} głosów za."


def feed_items(rows, bills):
    """RSS items (sejmomat/feeds.py) for the newest votes."""
    out = []
    for r in rows[:feeds_items]:
        title = bills[r["g"]]["t"] + (f" ({r['p']})" if r["p"] else "")
        out.append({"title": f"{result_label(r)}: {title}", "link": f"glosowanie/{r['s']}-{r['n']}.html", "date": r["d"],
                    "description": f"{bills[r['g']]['f']}. {votes_words(r)}"})
    return out
