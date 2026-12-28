"""The stats page's filter by year (sejmomat/stats.py "years", statystyki/2025.html): each year counted from its own
votes, checked against counts made here straight from the ballots."""
from collections import Counter, defaultdict

import pytest
from conftest import SAMPLE

from sejmomat import analysis, build, stats, store


@pytest.fixture(scope="module")
def data():
    """The sample's votes with their clubs' lines, and the figures made from them."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(store, "DATABASE", "")
        mp.setattr(store, "DATA", SAMPLE)
        mps = {m["id"]: m for m in store.document("mps")}
        clubs = {c["id"]: c["name"] for c in store.document("clubs")}
        sittings = {d["sitting"]: d["votings"] for d in store.sittings()}
    by_id = {}
    for s, vs in sittings.items():
        for v in vs:
            v["sitting"], v["clubs"], v["passed"] = s, analysis.club_breakdown(v), stats.surplus(v) >= 0
            by_id[s, v["votingNumber"]] = v
    rows = build.build_clubs(clubs, mps, by_id, [])
    return {"sittings": sittings, "mps": mps, "club_rows": rows, "stats": stats.compute(sittings, mps, rows)}


def _votes(data, year):
    return [v for vs in data["sittings"].values() for v in vs if v["date"][:4] == year]


def test_the_years_share_out_the_terms_votes(data):
    years = data["stats"]["years"]
    assert sum(y["json"]["term"]["votes"] for y in years.values()) == data["stats"]["json"]["term"]["votes"]
    for year, y in years.items():
        assert y["json"]["term"]["votes"] == len(_votes(data, year))
        assert sum(p["votes"] for p in y["panels"]) == len(_votes(data, year))
        assert all(p["key"].startswith(year) for p in y["panels"])   # 2023 is not folded into 2024 here
        assert all(v["date"].startswith(year) for v in y["close"])


def test_a_years_turnout_is_counted_from_its_ballots(data):
    for year, y in data["stats"]["years"].items():
        cast, could = Counter(), Counter()
        for v in _votes(data, year):
            for b in v["ballots"].values():
                for code, ids in b.items():
                    could.update(ids)
                    if code != "X":
                        cast.update(ids)
        assert {r["mp"]["id"]: (r["cast"], r["eligible"]) for r in stats.year_rows(data["sittings"], data["mps"], year)} == {m: (cast[m], n) for m, n in could.items()}


def test_a_years_agreement_is_counted_from_its_votes(data):
    for year, y in data["stats"]["years"].items():
        both, same = Counter(), defaultdict(int)
        for v in _votes(data, year):
            line = {c: d["line"] for c, d in v["clubs"].items() if d["line"] and c != "niez."}
            for a in line:
                for b in line:
                    both[a, b] += 1
                    same[a, b] += line[a] == line[b]
        for a, row in y["agreement"].items():
            for b, share in row.items():
                assert share == pytest.approx(same[a, b] / both[a, b])


def test_club_agreement_is_the_clubs_pages_figure(data):
    votes = [v for vs in data["sittings"].values() for v in vs]
    ours = stats.club_agreement(votes)
    for c in data["club_rows"]:
        assert ours.get(c["id"], {}) == pytest.approx({o["club"]: o["rate"] for o in c["agreement"]})


def test_half_years():
    assert stats._period("2023-11-13") == "2024-1" and stats._period("2023-11-13", whole_term=False) == "2023-2"
    assert stats._period("2025-07-01") == stats._period("2025-07-01", whole_term=False) == "2025-2"
