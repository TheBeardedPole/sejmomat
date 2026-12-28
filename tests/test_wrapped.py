"""Sejmomat Wrapped (sejmomat/wrapped.py): shared places, votes alike, which votes count as a law decided."""
from sejmomat import wrapped


def _rows(*values):
    return [{"name": f"MP {i:02}", "n": v} for i, v in enumerate(values)]


def _top(*values):
    return [(place, value) for place, value, _ in wrapped.top(_rows(*values), lambda r: r["n"])]


def test_places_are_shared():
    assert _top(9, 8, 8, 5, 4, 3) == [(1, 9), (2, 8), (2, 8), (4, 5), (5, 4)]
    assert _top(9, 8, 7, 6, 5, 5, 5) == [(1, 9), (2, 8), (3, 7), (4, 6), (5, 5), (5, 5), (5, 5)]   # level with the last: all on it
    assert _top(9, 8, *[5] * 9) == [(1, 9), (2, 8)]   # too many level: none of them
    assert _top(3, 0, 0) == [(1, 3)]


def _vote(**clubs):
    return {"ballots": {c: g for c, g in clubs.items()}}


def test_votes_alike_are_sought_outside_the_club():
    votes = [_vote(A={"Y": [1, 2]}, B={"Y": [3], "N": [4]}), _vote(A={"N": [1, 2]}, B={"N": [3], "Y": [4]}),
             _vote(A={"Y": [1, 2]}, B={"A": [3], "Y": [4]})]
    got = wrapped.soulmates(votes, {1: "A", 2: "A", 3: "B", 4: "B"})
    assert got[1] == (3, 2 / 3) or (got[1][0], round(got[1][1], 4)) == (3, 0.6667)


def test_former_club_mates_are_not_paired():
    # MP 2 left A for B during the year: 1 and 2 shared a club, so 1 is paired with 3
    votes = [_vote(A={"Y": [1, 2]}, B={"Y": [3]}), _vote(A={"Y": [1]}, B={"Y": [2], "N": [3]})]
    assert wrapped.soulmates(votes, {1: "A", 2: "B", 3: "B"})[1][0] == 3


def _final(s, n, day, passed=True, motion="final"):
    return {"sitting": s, "votingNumber": n, "date": f"{day}T10:00", "motion": (motion,), "passed": passed}


def test_laws_decided():
    bills = [{"title": "Rządowy projekt ustawy o A", "votings": [_final(1, 5, "2026-02-01"), _final(1, 4, "2026-02-01", motion="reject_bill")]},
             {"title": "Poselski projekt ustawy o A", "votings": [_final(1, 5, "2026-02-01")]},          # joint: the same vote
             {"title": "Rządowy projekt ustawy o B", "votings": [_final(2, 1, "2025-12-01")]},          # another year
             {"title": "Poselski projekt uchwały w sprawie C", "votings": [_final(1, 6, "2026-02-01")]}]   # a resolution
    assert [v["votingNumber"] for _, v in wrapped._decided(bills, "2026")] == [5]


def test_menu_links_the_latest_year():
    """The header is also put into Sejmdle's pages without the build, so its link to the year is written out there."""
    from sejmomat.config import TEMPLATES
    header = (TEMPLATES / "_header.html").read_text(encoding="utf-8")
    assert f'("wrapped/{wrapped.YEARS[-1]}.html", "Wrapped {wrapped.YEARS[-1]}"' in header
