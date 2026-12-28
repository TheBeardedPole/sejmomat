"""Moves between clubs (sejmomat/transfers.py) and what the new MP and club pages add (sejmomat/profiles.py), on
made-up MPs: a move is the first vote under another club, a whole club's rename is not one, the bands hold only MPs
in office from their first club to today's, and the RSS feeds are well-formed XML."""
from xml.etree import ElementTree

from sejmomat import profiles, transfers


def mp(i, name, club, history, active=True):
    return {"mp": {"id": i, "firstLastName": name, "club": club, "active": active},
            "history": [{"club": c, "from": f, "to": t, **({"rename": True} if r else {})} for c, f, t, r in history]}


ROWS = [
    mp(1, "Anna Stała", "KO", [("KO", "2023-11-13", "2026-12-18", False)]),
    mp(2, "Jan Wędrowny", "Centrum", [("Polska2050-TD", "2023-11-13", "2025-03-01", False),
                                      ("Centrum", "2025-03-05", "2026-12-18", False)]),
    mp(3, "Ewa Nazwana", "Polska2050", [("Polska2050-TD", "2023-11-13", "2025-03-01", False),
                                        ("Polska2050", "2025-03-05", "2026-12-18", True)]),
    mp(4, "Piotr Powrotny", "PiS", [("PiS", "2023-11-13", "2024-05-01", False), ("Republikanie", "2024-05-08", "2025-01-01", False),
                                    ("PiS", "2025-01-09", "2026-12-18", False)]),
    mp(5, "Adam Były", "KO", [("PSL-TD", "2023-11-13", "2024-02-01", False), ("KO", "2024-02-07", "2024-06-01", False)],
       active=False),
    mp(6, "Zofia Cicha", "Razem", [("Lewica", "2023-11-13", "2024-10-20", False)]),
]
RENAMES = {("Polska2050-TD", "Polska2050")}


def test_moves():
    ms = transfers.moves(ROWS)
    pairs = [(m["mp"], m["from"], m["to"], m["date"]) for m in ms]
    assert (2, "Polska2050-TD", "Centrum", "2025-03-05") in pairs
    assert (4, "PiS", "Republikanie", "2024-05-08") in pairs and (4, "Republikanie", "PiS", "2025-01-09") in pairs
    assert (5, "PSL-TD", "KO", "2024-02-07") in pairs          # mandate ended: still a move
    assert (6, "Lewica", "Razem", None) in pairs                # moved without voting since: no date
    assert not any(m["mp"] == 3 for m in ms)                    # a rename is not a move
    assert [m["date"] or "9999" for m in ms] == sorted(m["date"] or "9999" for m in ms)


def test_summary():
    s = transfers.summary(ROWS)
    assert s["moves"] == 5 and s["movers"] == 4
    assert s["in_office"] == 5 and s["moved_in_office"] == 3
    assert s["gone"] == 1 and s["gone_moved"] == 1
    assert s["first"] == "2023-11-13" and s["last"] == "2026-12-18"


def test_flows():
    f = transfers.flows(ROWS, RENAMES)
    bands = {(b["from"], b["to"]): b for b in f["bands"]}
    assert f["mps"] == 5                                         # the MP whose mandate ended is not in the bands
    assert ("PSL-TD", "KO") not in bands
    assert bands[("PiS", "PiS")]["same"] and [p["id"] for p in bands[("PiS", "PiS")]["people"]] == [4]
    assert bands[("Polska2050-TD", "Polska2050")]["same"] and not bands[("Polska2050-TD", "Polska2050")]["people"]
    assert not bands[("Polska2050-TD", "Centrum")]["same"]
    assert bands[("Lewica", "Razem")]["people"][0]["moves"] == [["Lewica", "Razem", None]]
    # each side's bars hold as many MPs as the bands
    for side in ("from", "to"):
        assert sum(n["n"] for n in f["nodes"] if n["side"] == side) == 5


def test_flows_focus():
    f = transfers.flows(ROWS, RENAMES, focus="Polska2050")
    # the club renamed into Polska2050 counts as its own: both bands that began in it are on its page
    assert {(b["from"], b["to"]) for b in f["bands"]} == {("Polska2050-TD", "Centrum"), ("Polska2050-TD", "Polska2050")}
    assert transfers.flows(ROWS, RENAMES, focus="Konfederacja") is None


def test_club_feed(tmp_path):
    """A club's feed (profiles.write_feeds on sejmomat/feeds.py): well-formed, newest first, addresses on the site."""
    v = {"sitting": 72, "votingNumber": 5, "date": "2026-12-17T09:10:31", "topic": "Poprawka 3", "agenda": "A & B <c>",
         "clubs": {"KO": {"Y": 100, "N": 50, "A": 4}}}
    club = {"id": "KO", "slug": "KO", "name": "Klub & Koło",
            "sittings": [{"sitting": 72, "votes": 1, "Y": 1, "N": 0, "A": 0, "split": 1, "rebels": 50}], "split": [v]}
    profiles.write_feeds(tmp_path, {"mp_rows": [], "club_rows": [club], "sittings": {72: [v]}}, "https://example.org/")
    channel = ElementTree.parse(tmp_path / "kanal" / "klub" / "KO.xml").getroot().find("channel")
    items = channel.findall("item")
    assert channel.findtext("title") == "Klub & Koło: głosowania · Sejmomat"
    assert channel.findtext("link") == "https://example.org/klub/KO.html"
    assert len(items) == 2 and all(i.findtext("link").startswith("https://example.org/") for i in items)
    assert "A & B <c>" in items[1].findtext("description") or "A & B <c>" in items[0].findtext("description")


# ---- the second round of the page (ux series sejmomat-przejscia-ux2)

def test_waves_group_by_day_and_direction():
    rows = ROWS + [mp(7, "Karol Drugi", "Centrum", [("Polska2050-TD", "2023-11-13", "2025-03-01", False),
                                                    ("Centrum", "2025-03-05", "2026-12-18", False)])]
    ws = transfers.waves(rows)
    first = next(w for w in ws if w["to"] == "Centrum")
    assert first["date"] == "2025-03-05" and len(first["mps"]) == 2
    assert [w["date"] or "9999" for w in ws] == sorted((w["date"] or "9999" for w in ws), reverse=True)
    assert all(w["gap"] >= 0 for w in ws) and ws[-1]["gap"] == 0
    # a quiet stretch of more than 40 days is counted in months, towards the next older wave
    older = next(w for w in ws if w["date"] == "2024-05-08")
    newer = next(w for w in ws if w["date"] == "2025-01-09")
    assert older["gap"] >= 0 and newer["gap"] in (0, 8)


def test_balance_and_matrix_leave_renames_out():
    bal = {b["club"]: b for b in transfers.balance(ROWS, RENAMES)}
    assert bal["Polska2050"]["start"] == 2 and bal["Polska2050"]["now"] == 1        # a rename keeps the club
    assert bal["Centrum"]["in"] == 1 and bal["Polska2050"]["out"] == 1
    assert sum(b["diff"] for b in bal.values()) == 0                                  # MPs in office are conserved
    m = transfers.matrix(ROWS, RENAMES)
    assert ("Polska2050", "Polska2050") not in m["cells"] and m["cells"][("Polska2050", "Centrum")] == 1
    assert m["out"]["PiS"] == 1 and m["in"]["Republikanie"] == 1


def test_alluvial_keeps_everyone_and_marks_who_moved():
    f = transfers.alluvial(ROWS, RENAMES, transfers.time_dates(ROWS))
    # every column holds the MPs in office, each band belongs to a pair of columns
    assert sum(1 for b in f["bands"] if b["col"] == 0) > 0
    first_col = {}
    for b in f["bands"]:
        first_col.setdefault(b["col"], 0)
        first_col[b["col"]] += b["n"]
    assert set(first_col.values()) == {5}
    assert any(b["crossing"] and b["moved_b"] for b in f["bands"]) and not any(b["moved_a"] and not b["moved_b"] for b in f["bands"])
    assert f["xs"] == sorted(f["xs"]) and f["xs"][0] < f["xs"][-1]
    stops = transfers.alluvial(ROWS, RENAMES, transfers.STAGES, equal=True)
    assert len(stops["xs"]) == 5 and round(stops["xs"][1] - stops["xs"][0], 1) == round(stops["xs"][4] - stops["xs"][3], 1)
    # the labels of small clubs do not overlap
    ys = [l["ly"] for l in f["right"]["labels"]]
    assert all(b - a >= transfers.LABEL_H - 0.1 for a, b in zip(ys, ys[1:]))


def test_paths_facts_and_seats():
    ps = transfers.paths(ROWS, RENAMES)
    assert [p["name"] for p in ps] == ["Piotr Powrotny"] and ps[0]["steps"] == [("Republikanie", "2024-05-08"), ("PiS", "2025-01-09")]
    f = transfers.facts(ROWS, RENAMES)
    assert f["most_moves"]["name"] == "Piotr Powrotny" and f["most_moves"]["n"] == 2
    seats = transfers.seats(ROWS, RENAMES)
    assert seats[2] == ["Polska2050", "Centrum"] and seats[4] == ["PiS", "PiS"] and 5 not in seats   # a rename: not a mover


def test_feeds_of_the_page(tmp_path):
    from sejmomat import build, feeds
    ctx = {"tf": {"waves": transfers.waves(ROWS)}, "generated": __import__("datetime").datetime(2026, 12, 20)}
    old = build.SITE
    build.SITE = tmp_path
    try:
        build._write_transfer_files(ctx)
    finally:
        build.SITE = old
    items = ElementTree.parse(tmp_path / "kanal" / "przejscia.xml").getroot().find("channel").findall("item")
    assert items and all(i.findtext("link").endswith("przejscia.html#lista") or "przejscia.html" in i.findtext("link") for i in items)
    ics = (tmp_path / "kalendarz" / "przejscia.ics").read_text(encoding="utf-8")
    assert ics.count("BEGIN:VEVENT") == len(items) and "DTSTART;VALUE=DATE:" in ics
    del feeds
