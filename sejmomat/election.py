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
from .i18n import polish_key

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


def display_name(surname, given):
    """"KOWALSKA-NOWAK", "Anna Maria" -> "Anna Maria Kowalska-Nowak" (PKW writes surnames in capitals)."""
    def word(w):
        return "-".join(p[:1] + p[1:].lower() for p in w.split("-"))
    return f"{given} {' '.join(word(w) for w in surname.split())}".strip()


def clubs_now(mps):
    """[(club, MPs)] of the given MPs by the club they sit in today, most first; those whose seat has
    ended last, as (None, n). A list is not a club: its MPs went to several (the Nowa Lewica list to
    Lewica and Razem, Trzecia Droga's to PSL, Polska 2050 and Centrum), so a list is linked to clubs
    only through its MPs."""
    now, gone = {}, 0
    for mp in mps:
        if mp.get("active"):
            now[mp["club"]] = now.get(mp["club"], 0) + 1
        else:
            gone += 1
    # clubs first, then the independents, then the seats that ended
    return sorted(now.items(), key=lambda kv: (kv[0] in ("niez.", "?"), -kv[1], kv[0])) + ([(None, gone)] if gone else [])


def lists(mps):
    """The committees nationwide, most votes first: votes, share of the valid votes, whether over the
    threshold, seats won, and the clubs their MPs sit in today (see clubs_now). [] without the file."""
    data = load()
    if not data:
        return []
    won = {}
    for w in seats(data).values():
        for key, n in w.items():
            won[key] = won.get(key, 0) + n
    by_list = {}
    for mp in mps:
        c = candidacy(data, mp)
        if c:
            by_list.setdefault(c[0], []).append(mp)
    return [{"key": key, "name": data["committees"][key]["name"], "votes": votes, "share": share, "passed": ok,
             "seats": won.get(key, 0), "clubs": clubs_now(by_list.get(key, []))}
            for key, (votes, share, ok) in sorted(national(data).items(), key=lambda kv: -kv[1][0])]


def districts(mps, towns=None):
    """The constituency pages (okreg/N.html): for each of the 41, sorted by number, its seats and count,
    its lists (votes, share, seats; most votes first) with their candidates in ballot order (votes, a seat
    won on the night, the MP they are if they sat in this Sejm), and the MPs elected there.
    mps: the MP records; towns: {number: [town, ...]} (sejmomat/places.py). [] without the file."""
    data = load()
    if not data:
        return []
    won_seats, won = seats(data), elected(data)
    mps = list(mps)
    # (constituency, committee, place) -> MP, for the candidates who sat in this Sejm
    sat = {}
    for mp in mps:
        c = candidacy(data, mp)
        if c:
            sat[(str(mp["districtNum"]), c[0], c[1])] = mp
    out = []
    for num, d in data["districts"].items():
        lists = []
        for key, votes in sorted(d["lists"].items(), key=lambda kv: -kv[1]):
            cands = []
            for c in data["candidates"][num]:
                if c[0] != key:
                    continue
                mp = sat.get((num, key, c[1]))
                cands.append({"place": c[1], "votes": c[4], "mp": mp,
                              "name": mp["firstLastName"] if mp else display_name(c[2], c[3]),
                              "elected": (num, key, c[1]) in won})
            ranked = sorted(cands, key=lambda c: (-c["votes"], c["place"]))
            for i, c in enumerate(ranked):
                c["rank"] = i + 1
            lists.append({"key": key, "name": data["committees"][key]["name"], "votes": votes,
                          "share": votes / d["validVotes"] if d["validVotes"] else 0,
                          "seats": won_seats[num].get(key, 0), "candidates": cands,
                          "clubs": clubs_now(c["mp"] for c in cands if c["mp"])})
        members = sorted((m for m in mps if str(m.get("districtNum")) == num),
                         key=lambda m: (not m.get("active"), polish_key(m.get("lastName") or m["firstLastName"]), polish_key(m["firstLastName"])))
        name = next((m["districtName"] for m in members if m.get("districtName")), d["seat"])
        out.append({
            "num": int(num), "name": name, "voivodeship": next((m["voivodeship"] for m in members if m.get("voivodeship")), ""),
            "seats": d["seats"], "electorate": d["electorate"], "ballots": d["ballots"],
            "turnout": d["ballots"] / d["electorate"] if d["electorate"] else 0,
            "validVotes": d["validVotes"], "invalidVotes": d["invalidVotes"],
            "lists": lists, "candidates": sum(len(x["candidates"]) for x in lists),
            "mps": members, "towns": (towns or {}).get(int(num), []),
        })
    return out
