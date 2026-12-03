"""Gdyby wszyscy byli: votes whose result the MPs who did not vote would have turned.

The Sejm's data does not say why an MP did not vote: every one of them is "ABSENT" (the API's
"present" is always 0). So it is told from the votes around it: an MP who voted both before and
after this vote, each within NEAR of it on the same day, was in the hall and did not vote (took
out the card, or did not press); any other was away. Both sides are needed: one who voted at
12:10 and then left is not "in the hall" for a vote at 12:15. The two are counted apart, for
every vote (classify, presence) and for the votes they turned (decided): "absent" (away) and
"hall" (in the hall, not voting).

Each MP who did not vote is then added as voting with their club in that vote: in the club's
proportions of for, against and abstaining among those who voted (a club voting as one gives all
to its side). Independents follow no club: a result counts as turned only if it turns whichever
way they would have voted. The result is worked out again under the vote's own rule (simple
majority: more for than against; absolute: more for than against and abstaining together; the
statutory majority: at least the number of votes it needs, 231), which reproduces the Sejm's own
result for every vote of the term (5,321 on 3 December 2026).

An MP counts as having decided a vote by not voting only when their club's choice in it went
against the result that won: an MP whose club voted for a bill that passed would only have made
it pass by more.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

NEAR = timedelta(minutes=10)
RULES = ("SIMPLE_MAJORITY", "ABSOLUTE_MAJORITY", "STATUTORY_MAJORITY")
NO_CLUB = {"niez."}


def passed(y, n, a, kind, need):
    """Whether a vote passes with these numbers under its rule (see the module's note)."""
    if kind == "SIMPLE_MAJORITY":
        return y > n
    if kind == "ABSOLUTE_MAJORITY":
        return y > n + a
    return y >= need


def _against(choice, actual, kind):
    """Whether a vote of `choice` (Y/N/A) pulls against the result that won: for a vote that
    passed, against it (and abstaining, where abstentions count against: absolute majority);
    for one that failed, for it."""
    if actual:
        return choice == "N" or (choice == "A" and kind == "ABSOLUTE_MAJORITY")
    return choice == "Y"


def classify(votes):
    """Every MP who did not vote, in every vote: {(sitting, votingNumber): {mp: "absent" | "hall"}}."""
    by_day = defaultdict(list)
    for v in votes:
        if v.get("ballots"):
            by_day[v["date"][:10]].append(v)
    out = {}
    for day_votes in by_day.values():
        when = {id(v): datetime.fromisoformat(v["date"]) for v in day_votes}
        voted_at = defaultdict(list)
        for v in day_votes:
            for ids in v["ballots"].values():
                for k in "YNA":
                    for mp in ids.get(k, []):
                        voted_at[mp].append(when[id(v)])
        for v in day_votes:
            t = when[id(v)]
            got = out[(v["sitting"], v["votingNumber"])] = {}
            for ids in v["ballots"].values():
                for mp in ids.get("X", []):
                    times = voted_at[mp]
                    before = any(t - NEAR <= s < t for s in times)
                    after = any(t < s <= t + NEAR for s in times)
                    got[mp] = "hall" if before and after else "absent"
    return out


def presence(votes, classes):
    """Per MP over all the votes: {mp: {"absent": n, "hall": n}}, and per club the same, from
    each vote's own club (an MP who changed clubs counts with the club of the day)."""
    mps, clubs = defaultdict(Counter), defaultdict(Counter)
    for v in votes:
        got = classes.get((v["sitting"], v["votingNumber"]), {})
        for club, ids in (v.get("ballots") or {}).items():
            for mp in ids.get("X", []):
                kind = got.get(mp, "absent")
                mps[mp][kind] += 1
                clubs[club][kind] += 1
    return mps, clubs


def decided(votes, classes=None):
    """The votes the MPs who did not vote would have turned: [{"vote", "kind": "absent" | "hall",
    "actual", "if": (yes, no, abstain) with them (rounded), "unknown": independents among them,
    "clubs": {club: count among them}, "mps": [ids of those whose club went against the result]}],
    in date order. A vote can be in both kinds (turned by the absent, and by those in the hall)."""
    classes = classes if classes is not None else classify(votes)
    out = []
    for v in votes:
        if not v.get("ballots") or v["majorityType"] not in RULES:
            continue
        kind = v["majorityType"]
        actual = passed(v["yes"], v["no"], v["abstain"], kind, v["majorityVotes"])
        got = classes.get((v["sitting"], v["votingNumber"]), {})
        groups = {"absent": defaultdict(list), "hall": defaultdict(list)}
        for club, ids in v["ballots"].items():
            for mp in ids.get("X", []):
                groups[got.get(mp, "absent")][club].append(mp)
        for name, missing in groups.items():
            add, unknown, decisive = Counter(), 0, []
            for club, mps in missing.items():
                cast = {k: len(v["ballots"][club].get(k, [])) for k in "YNA"}
                total = sum(cast.values())
                if club in NO_CLUB or not total:
                    unknown += len(mps)
                    continue
                for k in "YNA":
                    add[k] += len(mps) * cast[k] / total
                if _against(max("YNA", key=lambda k: cast[k]), actual, kind):
                    decisive += mps
            y, n, a = v["yes"] + add["Y"], v["no"] + add["N"], v["abstain"] + add["A"]
            outcomes = {passed(y + unknown, n, a, kind, v["majorityVotes"]),
                        passed(y, n + unknown, a, kind, v["majorityVotes"])}
            if len(outcomes) == 1 and outcomes != {actual}:
                out.append({"vote": v, "kind": name, "actual": actual, "if": (round(y), round(n), round(a)),
                            "unknown": unknown, "clubs": {c: len(m) for c, m in missing.items()},
                            "mps": sorted(decisive)})
    return sorted(out, key=lambda d: (d["vote"]["date"], d["vote"]["votingNumber"], d["kind"]))


def tally(found):
    """Per MP and per club, how many such votes their not voting went against the result in:
    ({mp: {"absent": n, "hall": n}}, {club: {"absent": n, "hall": n}}) (a club's: its MPs' together)."""
    mps, clubs = defaultdict(Counter), defaultdict(Counter)
    for d in found:
        club_of = {mp: c for c, ids in d["vote"]["ballots"].items() for mp in ids.get("X", [])}
        for mp in d["mps"]:
            mps[mp][d["kind"]] += 1
            clubs[club_of[mp]][d["kind"]] += 1
    return mps, clubs
