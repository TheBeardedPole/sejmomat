"""The 2023 Sejm election (15 October 2023) from PKW's results: data/election_2023.json, read once by
tools/pkw.py. Matches each MP to their candidacy and gives the figures an MP page shows: their votes,
their place on the list, how they ranked on it by votes, the list's votes and seats in the constituency.

Seats are worked out as the Electoral Code does (art. 196, 232): committees under the national threshold
(5%, 8% for a coalition, none for a national minority) win none; each constituency's seats go to the
rest by the D'Hondt method on their lists' votes, and within a list to its candidates with the most
votes (equal votes: the earlier place on the list here; the Code looks first at the polling stations
won, then draws lots, which the data does not allow, and no such tie decided a seat in 2023). This
reproduces the result (PiS 194, KO 157, Trzecia Droga 65, Nowa Lewica 26, Konfederacja 18); tested in
tests/test_election.py.
"""
import json
import unicodedata
from functools import lru_cache

from .config import DATA

THRESHOLD = {"party": 0.05, "coalition": 0.08, "minority": 0.0}


@lru_cache(maxsize=1)
def load():
    """The file as written by tools/pkw.py, or None without it."""
    path = DATA / "election_2023.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def national(data):
    """{committee: (votes, share of the valid votes, passed the threshold)}."""
    votes = {}
    for d in data["districts"].values():
        for key, n in d["lists"].items():
            votes[key] = votes.get(key, 0) + n
    total = sum(votes.values())
    return {key: (n, n / total, n / total >= THRESHOLD[data["committees"][key]["kind"]]) for key, n in votes.items()}


def seats(data):
    """{constituency: {committee: seats}} by D'Hondt among the committees over the threshold."""
    passed = {key for key, (_, _, ok) in national(data).items() if ok}
    out = {}
    for num, d in data["districts"].items():
        lists = {key: n for key, n in d["lists"].items() if key in passed}
        quotients = sorted(((n / k, n, key) for key, n in lists.items() for k in range(1, d["seats"] + 1)), reverse=True)
        won = {}
        for _, _, key in quotients[: d["seats"]]:
            won[key] = won.get(key, 0) + 1
        out[num] = won
    return out


def elected(data):
    """{(constituency, committee, place on the list)} of the candidates who won a seat on 15 October 2023
    (not those who took one up later in place of an MP who left)."""
    out = set()
    for num, won in seats(data).items():
        for key, n in won.items():
            on_list = sorted((c for c in data["candidates"][num] if c[0] == key), key=lambda c: (-c[4], c[1]))
            out.update((num, key, c[1]) for c in on_list[:n])
    return out


def _fold(s):
    # Ł has no decomposition, so it becomes L before the accents are dropped (else it would vanish)
    return unicodedata.normalize("NFD", s.upper().replace("Ł", "L")).encode("ascii", "ignore").decode()


def _surnames_meet(candidate, mp):
    """"WIŚNIEWSKA" ran for the MP now "Uznańska-Wiśniewska": the same surname, or one a part of the other's
    double-barrelled form (a name changed after the election)."""
    a, b = _fold(candidate), _fold(mp)
    return a == b or a in b.split("-") or b in a.split("-")


def candidacy(data, mp):
    """The candidate row [committee, place, surname, given names, votes] of an MP in their constituency,
    or None: by surname (see _surnames_meet) and given names, all of them where the first is shared
    (two Tomasz Nowaks in constituency 37)."""
    num = str(mp.get("districtNum") or "")
    last = mp.get("lastName") or ""
    given = _fold(mp["firstLastName"][: len(mp["firstLastName"]) - len(last)].strip()).split()
    if not given or num not in data["candidates"]:
        return None
    rows = [c for c in data["candidates"][num] if _surnames_meet(c[2], last) and _fold(c[3]).split()[:1] == given[:1]]
    if len(rows) > 1:
        rows = [c for c in rows if _fold(c[3]).split() == given]
    return rows[0] if len(rows) == 1 else None


def figures(mps):
    """{mp id: {...}} for the MPs found among the candidates: committee (key and name), place on the list
    and its length, votes, rank on the list by votes, the list's votes and seats in the constituency, the
    MP's share of the list's votes and of the constituency's valid votes, whether they won a seat on the
    night (else they took one up later), and the constituency's turnout."""
    data = load()
    if not data:
        return {}
    won_seats, won = seats(data), elected(data)
    out = {}
    for mp in mps:
        c = candidacy(data, mp)
        if not c:
            continue
        num = str(mp["districtNum"])
        d = data["districts"][num]
        key, place, _, _, votes = c
        on_list = [x for x in data["candidates"][num] if x[0] == key]
        list_votes = d["lists"].get(key, 0)
        out[mp["id"]] = {
            "committee": key, "committeeName": data["committees"][key]["name"],
            "place": place, "listSize": len(on_list), "votes": votes,
            "rank": 1 + sum(1 for x in on_list if x[4] > votes),
            "listVotes": list_votes, "listSeats": won_seats[num].get(key, 0),
            "shareOfList": votes / list_votes if list_votes else 0,
            "shareOfDistrict": votes / d["validVotes"] if d["validVotes"] else 0,
            "electedOnNight": (num, key, place) in won,
            "turnout": d["ballots"] / d["electorate"] if d["electorate"] else 0,
        }
    return out
