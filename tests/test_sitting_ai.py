"""The check for AI summaries before a sitting (tools/discord/sitting_ai.py) and their tidying (summarize.py)."""
import sys
from datetime import date, datetime

from sejmomat.config import ROOT

sys.path.insert(0, str(ROOT / "tools" / "discord"))
import sitting_ai  # noqa: E402
import summarize  # noqa: E402


def at(day, hour=13):
    return datetime.fromisoformat(f"{day}T{hour:02}:00").replace(tzinfo=sitting_ai.WARSAW)


def test_checked_a_week_and_a_day_before():
    due = sitting_ai.due
    assert due("2027-01-13", at("2027-01-05"), {}) is None
    assert due("2027-01-13", at("2027-01-06", 9), {}) is None      # before the morning's data
    assert due("2027-01-13", at("2027-01-06"), {}) == 7
    assert due("2027-01-13", at("2027-01-09"), {}) == 7            # missed on its day
    assert due("2027-01-13", at("2027-01-09"), {"7": "2027-01-06"}) is None
    assert due("2027-01-13", at("2027-01-12"), {"7": "2027-01-06"}) == 1
    assert due("2027-01-13", at("2027-01-12"), {}) == 1            # one check, not both at once
    assert due("2027-01-13", at("2027-01-12"), {"1": "2027-01-12"}) is None
    assert due("2027-01-13", at("2027-01-13"), {}) is None


def test_next_sitting_is_one_not_begun():
    calendar = [{"number": 72, "dates": ["2026-12-17"]}, {"number": 0, "dates": ["2027-01-27"]}, {"number": 73, "dates": ["2027-01-13", "2027-01-14"]}, {"number": 0, "dates": []}]
    assert sitting_ai.next_sitting(calendar, date(2027, 1, 1))["number"] == 73
    assert sitting_ai.next_sitting(calendar, date(2027, 1, 13))["dates"] == ["2027-01-27"]
    assert sitting_ai.next_sitting(calendar, date(2027, 2, 1)) is None


def item(text, process, num):
    return f'<li><div>{text} (druk nr <a href="PrzebiegProc.xsp?nr={process}" title="x">{num}</a>)<br></div></li>'


def test_bills_and_motions_of_an_agenda():
    html = "<ol>" + "".join([
        item("<strong>Pierwsze czytanie</strong> rządowego projektu ustawy o lasach", "999001", "999001"),
        item("<strong>Sprawozdanie</strong> Komisji o uchwale Senatu w sprawie ustawy o kotach", "999002", "999050"),   # the bill, not the resolution
        item("<strong>Rozpatrzenie</strong> wniosku Rady Ministrów o wyrażenie zgody", "999003", "999003"),
        item("<strong>Sprawozdanie</strong> Komisji w sprawie wniosku Prokuratora o pociągnięcie posła do odpowiedzialności", "18270-z", "999004"),
        item("<strong>Sprawozdanie</strong> Komisji o poselskim projekcie uchwały w sprawie upamiętnienia", "999005", "999005"),
        item("<strong>Sprawozdanie</strong> Komisji o rządowym projekcie ustawy o lasach", "999001", "999001"),
    ]) + "<li><div><strong>Wybór</strong> sędziego (druki nr &nbsp; i &nbsp;)</div></li></ol>"
    assert [root for root, _ in sitting_ai.bills(html)] == ["999001", "999002", "999003"]


def test_split(monkeypatch):
    monkeypatch.setattr(summarize, "print_input", lambda root: "x" * (5000 if root != "3" else 10))
    found = [("1", ""), ("2", ""), ("3", ""), ("4", "")]
    assert sitting_ai.split(found, {"1": {}}, ["4"]) == {"have": ["1"], "missing": ["2"], "no_text": ["3"]}


def test_ranges_keep_their_dash():
    """ "w latach 2027–2036" once came out as "2027, 2036" (December 2026)."""
    assert summarize.tidy("w latach 2027–2036") == "w latach 2027–2036"
    assert summarize.tidy("od 5 — 10 zł") == "od 5–10 zł"
    assert summarize.tidy("Rząd — jak dotąd – płaci") == "Rząd, jak dotąd, płaci"
