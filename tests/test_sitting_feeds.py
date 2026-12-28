"""The sittings' calendar and feed (sejmomat/sitting_feeds.py) on made-up data."""
from datetime import datetime
from xml.etree import ElementTree

from sejmomat import feeds, sitting_feeds as sf

STORED = [
    {"number": 72, "title": "72. Posiedzenie Sejmu RP w dniach 17 i 18 grudnia 2026 r.", "dates": ["2026-12-17", "2026-12-18"]},
    {"number": 0, "title": "Zgromadzenie Narodowe w dniu 6 sierpnia 2025 r.", "dates": ["2025-08-06"]},
    {"number": 0, "title": "Planowane Posiedzenie Sejmu RP w dniach 27, 28 i 29 stycznia 2027 r.",
     "dates": ["2027-01-27", "2027-01-28", "2027-01-29"]},
    {"number": 70, "title": "70. Posiedzenie", "dates": ["2026-12-01", "2026-12-03"]},
]
STAMP = datetime(2026, 12, 23, 12, 0)


def test_calendar_leaves_out_joint_sittings():
    assert [s["number"] for s in sf.calendar_sittings(STORED)] == [70, 72, 0]


def test_ics_an_event_per_day(tmp_path):
    path = tmp_path / "p.ics"
    feeds.ics(path, "Posiedzenia Sejmu", sf.events(sf.calendar_sittings(STORED)), "https://example.org/sejm/", STAMP)
    text = path.read_bytes().decode()
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == 7
    assert "DTSTART;VALUE=DATE:20261217\r\nDTEND;VALUE=DATE:20261218" in text
    assert "SUMMARY:72. posiedzenie Sejmu\\, dzień 1 z 2" in text
    assert "SUMMARY:Posiedzenie Sejmu (planowane)\\, dzień 3 z 3" in text
    assert "URL:https://example.org/sejm/posiedzenie/72.html" in text
    later = sf.events(sf.calendar_sittings(STORED), voted=set())
    assert {e["url"] for e in later} == {"nadchodzace-posiedzenie.html", "posiedzenia.html"}
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_day_range():
    assert sf.day_range(["2026-12-17", "2026-12-18"]) == "17–18 grudnia 2026"
    assert sf.day_range(["2027-06-30", "2027-07-02"]) == "30 czerwca – 2 lipca 2027"
    assert sf.day_range(["2026-12-04"]) == "4 grudnia 2026"


def test_rss_is_valid_and_newest_first(tmp_path):
    vote = lambda n, d, final=False, passed=True: {"votingNumber": n, "date": d, "passed": passed,  # noqa: E731
                                                   "motion": ("final",) if final else None, "agenda": f"Ustawa {n}"}
    voted = {71: [vote(1, "2026-12-04T10:00:00", True)],
             72: [vote(1, "2026-12-17T10:00:00"), vote(2, "2026-12-18T17:01:00", True), vote(3, "2026-12-18T17:02:00", True, False)]}
    upcoming = {"number": 73, "dates": ["2027-01-13", "2027-01-15"], "under_way": False,
                "groups": [{"heading": "Porządek dzienny", "items": [AGENDA[0]]}, {"heading": "Uzupełnienie", "items": AGENDA[1:]}]}
    path = tmp_path / "p.xml"
    feeds.rss(path, "t", "posiedzenia.html", "d", sf.items(voted, upcoming), "https://example.org/sejm/", sf.RSS_PATH)
    got = ElementTree.fromstring(path.read_text()).findall("channel/item")
    assert [i.findtext("title")[:15] for i in got] == ["73. posiedzenie", "72. posiedzenie", "71. posiedzenie"]
    assert got[0].findtext("description").startswith("Porządek obrad: 3 punkty.\nPorządek dzienny:\nPkt 1. o systemie oświaty")
    assert "\nUzupełnienie:\nPkt 2. Karta Nauczyciela" in got[0].findtext("description")
    assert got[1].findtext("description").startswith("3 głosowania; uchwalone ustawy i uchwały: 1.")
    assert got[1].findtext("link") == "https://example.org/sejm/posiedzenie/72.html"


AGENDA = [
    {"n": "1", "text": "Sprawozdanie Komisji o rządowym projekcie ustawy o zmianie ustawy o systemie oświaty oraz niektórych innych ustaw",
     "prints": ["3278", "3290"]},
    {"n": "2", "text": "Pierwsze czytanie poselskiego projektu ustawy o zmianie ustawy – Karta Nauczyciela", "prints": ["3301"]},
    {"n": "3", "text": "Informacja bieżąca", "prints": []},
]


def test_agenda_items_in_order_with_print_links(tmp_path):
    upcoming = {"number": 73, "dates": ["2027-01-13"], "groups": [{"items": AGENDA}]}
    lines = sf.agenda_lines(upcoming, "https://example.org/sejm/", printed={"3278"})
    assert lines == [
        "Pkt 1. o systemie oświaty (druki nr 3278: https://example.org/sejm/druk/3278.html, "
        "3290: https://www.sejm.gov.pl/Sejm10.nsf/druk.xsp?nr=3290)",
        "Pkt 2. Karta Nauczyciela (druk nr 3301: https://www.sejm.gov.pl/Sejm10.nsf/druk.xsp?nr=3301)",
        "Pkt 3. Informacja bieżąca",
    ]
    # the item's guid changes with the agenda; the text reaches the feed escaped
    first = sf.items({}, upcoming, "https://example.org/sejm/")[0]
    changed = sf.items({}, {**upcoming, "groups": [{"items": AGENDA[:2]}]}, "https://example.org/sejm/")[0]
    assert first["guid"] != changed["guid"] and first["guid"] == sf.items({}, upcoming, "https://example.org/sejm/")[0]["guid"]
    path = tmp_path / "p.xml"
    feeds.rss(path, "t", "posiedzenia.html", "d", [{**first, "description": first["description"] + " <b>&"}],
              "https://example.org/sejm/", sf.RSS_PATH)
    assert "&lt;b&gt;&amp;" in path.read_text()
    item = ElementTree.fromstring(path.read_text()).find("channel/item")
    assert item.findtext("guid") == first["guid"] and "Pkt 2. Karta Nauczyciela" in item.findtext("description")
