"""The constituency pages' data (sejmomat/districts.py): every gmina and locality in one constituency, the one order of
clubs, the vote matrix (laws only, the latest vote per bill) and the files the browser's search loads."""
import pytest

from sejmomat import districts, geo


@pytest.fixture(scope="module")
def data():
    d = districts.localities()
    if not d:
        pytest.skip("no data/localities.json (python tools/localities.py)")
    return d


def test_every_gmina_in_its_powiats_constituency(data):
    g = geo.load()
    for code, gm in data["gminas"].items():
        assert 1 <= gm["district"] <= 41, code
        assert g["powiats"][code[:4]]["district"] == gm["district"], (code, gm["name"])
    assert {gm["district"] for gm in data["gminas"].values()} == set(range(1, 42))


def test_localities_belong_to_gminas(data):
    assert set(data["localities"]) <= set(data["gminas"])
    assert sum(len(r) for r in data["localities"].values()) > 90_000


def test_coverage(data):
    krakow = districts.coverage(13)
    assert krakow["cities"] == ["Kraków"] and krakow["powiats"] == 3
    assert districts.coverage(19)["cities"] == ["Warszawa"]


def test_club_order():
    rows = [{"mp": {"club": c, "active": True}} for c in ["KO"] * 3 + ["PiS"] * 2 + [None] * 4 + ["Razem"]] + \
           [{"mp": {"club": "Lewica", "active": False}}]
    assert districts.club_order(rows) == ["KO", "PiS", "Razem", "niez."]
    mps = [{"club": "PiS", "active": True}, {"club": None, "active": True}, {"club": "KO", "active": False}]
    assert districts.seat_clubs(mps, ["KO", "PiS", "niez."]) == [("PiS", 1), ("niez.", 1)]


def _vote(n, bill, ballots, kind="final"):
    return {"sitting": 1, "votingNumber": n, "date": "2026-12-01", "bill": bill, "agenda": f"pkt {n}",
            "motion": [kind], "ballots": ballots}


def test_vote_matrix_laws_latest_first():
    mps = [{"id": 1}, {"id": 2}, {"id": 3}]
    bills = {"10": {"title": "Rządowy projekt ustawy o drogach publicznych"},
             "11": {"title": "Poselski projekt uchwały w sprawie upamiętnienia"},
             "12": {"title": "Rządowy projekt ustawy o zmianie ustawy o podatku"}}
    votes = [_vote(1, "10", {"KO": {"Y": [1, 2], "N": [3]}}),
             _vote(2, "11", {"KO": {"Y": [1, 2, 3]}}),
             _vote(3, "12", {"KO": {"Y": [1], "N": [2]}}),
             _vote(4, "12", {"KO": {"N": [1, 2, 3]}}, kind="amendment"),
             _vote(5, "10", {"KO": {"Y": [1, 2, 3]}})]
    rows = districts.vote_matrix(mps, votes, bills)
    assert [r["v"]["votingNumber"] for r in rows] == [5, 3]   # the latest vote on each law; the resolution left out
    assert rows[0]["codes"] == ["Y", "Y", "Y"] and not rows[0]["split"]
    assert rows[1]["codes"] == ["Y", "N", None] and rows[1]["split"]
    assert rows[1]["odd"] == [False, False, False]   # a tie: nobody is the odd one out


def test_browser_files(data):
    ds = [{"num": n, "name": f"Okręg {n}", "voivodeship": "x", "mps": [{"id": n, "firstLastName": "A B", "club": "KO", "active": True}]}
          for n in range(1, 42)]
    files = districts.browser_files(ds)
    head = files["okregi.json"]
    assert len(head["g"]) == len(data["gminas"]) and len(head["p"]) == 380
    for letter in head["letters"]:
        rows = files[f"m-{letter}.json"]
        assert all(districts.fold(r[0]).startswith(letter) or letter == "_" for r in rows)
    zak = [r for r in files["m-z.json"] if r[0] == "Zakopane"]
    assert zak and head["p"][head["g"][zak[0][2]][2]][2] == 14
    assert "projection" in files["ksztalty.json"] and len(files["ksztalty.json"]["d"]) == 41


def test_dominant_clubs():
    seats = {1: [("KO", 5), ("PiS", 5), ("niez.", 2)], 2: [("PiS", 3), ("KO", 1)], 3: [("niez.", 2)]}
    got = districts.dominant_clubs(seats, lambda c: c.lower(), lambda c: c.upper())
    assert got == {1: {"key": "ko", "name": "KO", "n": 5, "of": 12},   # a tie goes to the club listed first (the larger)
                   2: {"key": "pis", "name": "PIS", "n": 3, "of": 4}}   # independents are no club; a constituency of them has none
