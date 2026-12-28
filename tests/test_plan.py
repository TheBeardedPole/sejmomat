"""The plan page's data (sejmomat/plan.py) on made-up agenda and timetable."""
from datetime import datetime
from xml.etree import ElementTree

from sejmomat import feeds, plan

STAMP = datetime(2026, 12, 23, 12, 0)


def item(n, kind, rest, prints, root=None):
    return {"n": n, "kind": kind, "rest": rest, "prints": prints, "root": root or (prints[0] if prints else ""), "bill": None}


def slot(start, end, label, points=(), prints=(), vote=False):
    return {"start": f"2026-12-17T{start}", "end": f"2026-12-17T{end}", "from": start, "to": end, "label": label, "points": list(points),
            "prints": list(prints), "vote": vote, "text": label}


UPCOMING = {"number": 72, "dates": ["2026-12-17", "2026-12-18"], "note": "Uwaga.", "groups": [
    {"heading": None, "items": [
        item(1, "Pierwsze czytanie", "Pierwsze czytanie rządowego projektu ustawy o zmianie ustawy o ochronie zabytków (druk nr 3308)", ["3308"]),
        item(2, "Sprawozdanie", "Sprawozdanie Komisji o poselskim projekcie ustawy o zmianie ustawy o szkolnictwie (druki nr 3298 i 3299)", ["3298", "3299"]),
    ]},
    {"heading": "Uzupełnienie", "items": [
        item(1, "Sprawozdanie", "Sprawozdanie Komisji o uchwale Senatu w sprawie ustawy o rybołówstwie (druki nr 3400)", ["3400"]),
    ]},
]}
DAYS = [("2026-12-17", [
    slot("09:00", "09:30", "Głosowania", vote=True),
    slot("09:30", "10:30", "Punkt 1", [1], ["3308"]),
    slot("10:30", "11:00", "Przerwa"),
    slot("11:00", "12:00", "Punkt 2", [2], ["3298", "3299"]),
    slot("12:00", "12:30", "Punkt 2 (cd.)", [2], []),
])]


def test_slots_are_joined_to_items_by_prints_not_numbers():
    p = plan.build(UPCOMING, DAYS, {})
    rows = p["days"][0]["slots"]
    assert [r["group"] for r in rows] == ["glosowania", "czytanie", "przerwa", "sprawozdanie", "sprawozdanie"]
    assert rows[1]["who"] == "rządowy" and rows[3]["who"] == "poselski"
    assert rows[1]["id"] == "punkt-1" and rows[3]["id"] == "punkt-2" and rows[4]["id"] == ""
    assert rows[4]["short"] == rows[3]["short"]     # the rest of a point keeps its name
    assert p["total"] == 2 and p["has_plan"] and p["first"] == "2026-12-17T09:00" and p["last"] == "2026-12-17T12:30"


def test_without_a_timetable_the_agenda_lists_are_the_rows():
    p = plan.build(UPCOMING, [], {})
    assert not p["has_plan"] and p["days"] == []
    assert [len(g["items"]) for g in p["groups"]] == [2, 1]
    assert p["groups"][1]["items"][0]["short"].startswith("Uchwała Senatu: ")
    assert p["groups"][1]["items"][0]["id"] == ""   # only the first list's numbers are addresses


def test_ai_sentence_only_when_there_is_one():
    ai = {"3308": {"summary": "Projekt zmienia zasady ochrony. Drugie zdanie."}, "3298": {"summary": "x", "insufficient": True}}
    rows = plan.build(UPCOMING, DAYS, ai)["days"][0]["slots"]
    assert rows[1]["ai"] == "Projekt zmienia zasady ochrony." and rows[3]["ai"] == ""


def test_no_sitting_no_plan():
    assert plan.build(None, DAYS, {}) is None


def test_the_signature_changes_with_the_plan():
    a = plan.build(UPCOMING, DAYS, {})["signature"]
    moved = [(DAYS[0][0], DAYS[0][1][:1] + [slot("09:30", "11:30", "Punkt 1", [1], ["3308"])] + DAYS[0][1][2:])]
    assert plan.build(UPCOMING, moved, {})["signature"] != a


def test_calendar_and_feed(tmp_path):
    p = plan.build(UPCOMING, DAYS, {})
    plan.write(tmp_path, p, "https://example.org/sejm/", STAMP)
    text = (tmp_path / "kalendarz" / "harmonogram.ics").read_bytes().decode()
    assert text.count("BEGIN:VEVENT") == 4          # the break has none
    assert "DTSTART:20261217T080000Z" in text       # Warsaw 09:00 in December is 08:00 UTC
    assert "URL:https://example.org/sejm/harmonogram-obrad.html#punkt-1" in text
    root = ElementTree.parse(tmp_path / "kanal" / "harmonogram.xml").getroot()
    guid = root.find("channel/item/guid").text
    assert guid == f"sejmomat-plan-72-{p['signature']}"


def test_before_the_timetable_the_calendar_has_the_days():
    events = plan.ics_events(plan.build(UPCOMING, [], {}), "")
    assert [e["start"] for e in events] == ["2026-12-17", "2026-12-18"]
