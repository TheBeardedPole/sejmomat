"""Factions within clubs: groups of a club's MPs by party membership, present or past (data/parties.json,
hand-checked, a source per faction): in Lewica ex-SLD, ex-Wiosna and Wspólne Jutro; in KO ex-Nowoczesna,
ex-Inicjatywa Polska and Zieloni; in PiS ex-Suwerenna Polska; in Konfederacja Nowa Nadzieja and Ruch
Narodowy. Every other member is in the club's rest ("PO", "PiS", "pozostali").

A faction counts only in votes where its MP voted as a member of that club (an MP who left the club is
not counted with it afterwards).

How a faction votes against the rest of its club (cohesion): in each vote that decided something
(absences.counts), the faction's choice (for, against or abstaining: whichever most of its members who
voted chose) against that of everyone else in the club, other factions included (in Lewica nearly every
member is in a faction); a vote counts when at least MIN_VOTERS of each voted. Ties within a side
have no choice and the vote is left out.
"""
import json
from collections import Counter
from pathlib import Path

from . import absences

FILE = Path(__file__).resolve().parent.parent / "data" / "parties.json"
MIN_VOTERS = 2
EXAMPLES = 8


def load(path=FILE):
    """{"clubs": {club: {"rest", "factions": [...]}}, "of": {mp: (club, faction)}}; empty without the file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"clubs": {}, "of": {}, "checked": None}
    of = {}
    for club, c in data["clubs"].items():
        for f in c["factions"]:
            for mp in f["members"]:
                of[mp] = (club, f["key"])
    return {"clubs": data["clubs"], "of": of, "checked": data.get("checked")}


def faction(data, mp, club):
    """The faction key of an MP voting as a member of club, or None (the club's rest, or no factions)."""
    got = data["of"].get(mp)
    return got[1] if got and got[0] == club else None


def _choice(counter):
    top = counter.most_common(2)
    if not top or (len(top) == 2 and top[0][1] == top[1][1]):
        return None
    return top[0][0]


def cohesion(votes, data):
    """Per faction: {"club", "key", "name", "about", "source", "members", "votes", "apart", "rate",
    "examples": the latest votes it chose otherwise than the rest [{sitting, votingNumber, date, title,
    faction, rest, factionCounts, restCounts}]}, largest club first."""
    out = {}
    for club, c in data["clubs"].items():
        for f in c["factions"]:
            out[f["key"]] = {"club": club, "key": f["key"], "name": f["name"], "about": f["about"],
                             "source": f["source"], "members": f["members"], "rest": c["rest"],
                             "notes": f.get("notes", {}), "votes": 0, "apart": 0, "examples": []}
    for v in sorted(votes, key=lambda v: (v["date"], v["votingNumber"])):
        if not absences.counts(v):
            continue
        for club, ballots in v["ballots"].items():
            if club not in data["clubs"]:
                continue
            sides = {}   # faction key or None (the rest) -> Counter of choices
            for k in "YNA":
                for mp in ballots.get(k, []):
                    sides.setdefault(faction(data, mp, club), Counter())[k] += 1
            whole = sum(sides.values(), Counter())
            for key, got in sides.items():
                if key is None or sum(got.values()) < MIN_VOTERS:
                    continue
                rest = whole - got   # everyone else in the club, other factions included
                rest_choice = _choice(rest) if sum(rest.values()) >= MIN_VOTERS else None
                mine = _choice(got)
                if not mine or not rest_choice:
                    continue
                r = out[key]
                r["votes"] += 1
                if mine != rest_choice:
                    r["apart"] += 1
                    r["examples"].append({"sitting": v["sitting"], "votingNumber": v["votingNumber"], "date": v["date"][:10],
                                          "title": v.get("agenda") or v["title"], "topic": (v.get("topic") or "").strip(),
                                          "faction": mine, "rest": rest_choice,
                                          "factionCounts": dict(got), "restCounts": dict(rest)})
    for r in out.values():
        r["rate"] = r["apart"] / r["votes"] if r["votes"] else 0
        r["examples"] = r["examples"][-EXAMPLES:][::-1]
    return list(out.values())
