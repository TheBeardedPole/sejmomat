"""Gdyby wszyscy byli: votes whose result the MPs who did not vote would have turned.

The Sejm's data does not say why an MP did not vote: every one of them is "ABSENT" (the API's
"present" is always 0). So it is told from the votes around it: an MP who voted both before and
after this vote, each within NEAR of it on the same day, was in the hall and did not vote (took
out the card, or did not press); any other was away. Both sides are needed: one who voted at
12:10 and then left is not "in the hall" for a vote at 12:15. The two are counted apart, for
every vote (classify, presence) and for the votes they turned (decided): "absent" (away) and
"hall" (in the hall, not voting). A third: "left" (opuścił salę), an MP who voted earlier in a voting
block (votes no more than BLOCK_GAP apart) and then missed all of its remaining votes, at least
LEFT_AFTER of them; counted with the absent wherever a vote is worked out again.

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

MPs who could not vote (data/cannot_vote.json: in custody, or out of the country to avoid it, from
the day after their last vote) are left out from that date: neither absent nor added.

Three kinds of turned votes: "absent" (everyone away added), "hall" (everyone in the hall added),
"losers" (only the absent of the side that lost: it lost through its own absences, the winners'
absent could have come too). A turned result whose new margin is under one whole vote (it comes
from splitting a divided club in its proportions) is marked "fractional": na granicy.

How close any vote was: the fewest MPs voting the other way that would have turned it (swaps),
and the fewest absent MPs of the losing side that would have, voting with it (absent_needed).
"""
import json
import math
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timedelta

NEAR = timedelta(minutes=10)
BLOCK_GAP = timedelta(minutes=30)   # votes further apart than this are separate voting blocks
LEFT_AFTER = 5                      # missing at least this many of a block's last votes after voting in it: left the hall
RULES = ("SIMPLE_MAJORITY", "ABSOLUTE_MAJORITY", "STATUTORY_MAJORITY")


def counts(v):
    """Whether a vote decided anything: not a quorum check ("Głosowanie kworum", nobody for or against)."""
    return v.get("ballots") and v["majorityType"] in RULES and v["yes"] + v["no"] + v["abstain"] > 0 \
        and "kworum" not in (v.get("topic") or "").lower()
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


CANNOT_FILE = Path(__file__).resolve().parent.parent / "data" / "cannot_vote.json"


def cannot_vote(path=CANNOT_FILE):
    """{mp: the first day they could not vote} (data/cannot_vote.json), or {} without the file."""
    try:
        return {r["mp"]: r["from"] for r in json.loads(Path(path).read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError):
        return {}


def margin(y, n, a, kind, need):
    """How far a result is from turning, in votes: positive passes, zero or less fails."""
    if kind == "SIMPLE_MAJORITY":
        return y - n
    if kind == "ABSOLUTE_MAJORITY":
        return y - n - a
    return y - need + 1


def swaps(v):
    """The fewest MPs voting the other way that would have turned the vote (each moves the margin by
    two under a simple or absolute majority, by one under the fixed statutory one)."""
    m = margin(v["yes"], v["no"], v["abstain"], v["majorityType"], v["majorityVotes"])
    if v["majorityType"] == "STATUTORY_MAJORITY":
        return m if m > 0 else 1 - m
    return math.ceil(m / 2) if m > 0 else (-m) // 2 + 1


def classify(votes, cannot=None):
    """Every MP who did not vote, in every vote: {(sitting, votingNumber): {mp: "absent" | "hall" |
    "left" | "cannot"}} ("cannot": on data/cannot_vote.json from that day)."""
    cannot = cannot or {}
    by_day = defaultdict(list)
    for v in votes:
        if v.get("ballots"):
            by_day[v["date"][:10]].append(v)
    out = {}
    for day_votes in by_day.values():
        day_votes = sorted(day_votes, key=lambda v: (v["date"], v["votingNumber"]))
        when = {id(v): datetime.fromisoformat(v["date"]) for v in day_votes}
        # the voting blocks, and in each, the MPs who voted and then left: {id(vote): {mp}}
        blocks, left = [], defaultdict(set)
        for v in day_votes:
            if blocks and when[id(v)] - when[id(blocks[-1][-1])] <= BLOCK_GAP:
                blocks[-1].append(v)
            else:
                blocks.append([v])
        for block in blocks:
            last = {}
            for i, v in enumerate(block):
                for ids in v["ballots"].values():
                    for k in "YNA":
                        for mp in ids.get(k, []):
                            last[mp] = i
            for mp, i in last.items():
                after = [v for v in block[i + 1:] if any(mp in ids.get("X", []) for ids in v["ballots"].values())]
                if len(after) >= LEFT_AFTER and len(after) == len(block) - i - 1:
                    for v in after:
                        left[id(v)].add(mp)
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
                    if mp in cannot and v["date"][:10] >= cannot[mp]:
                        got[mp] = "cannot"
                        continue
                    times = voted_at[mp]
                    before = any(t - NEAR <= s < t for s in times)
                    after = any(t < s <= t + NEAR for s in times)
                    got[mp] = "hall" if before and after else "left" if mp in left[id(v)] else "absent"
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
                if kind == "cannot":
                    continue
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
        if not counts(v):
            continue
        kind = v["majorityType"]
        actual = passed(v["yes"], v["no"], v["abstain"], kind, v["majorityVotes"])
        got = classes.get((v["sitting"], v["votingNumber"]), {})
        groups = {"absent": defaultdict(list), "hall": defaultdict(list)}
        for club, ids in v["ballots"].items():
            for mp in ids.get("X", []):
                where = got.get(mp, "absent")
                if where == "left":      # left the hall: an absence like any other here
                    where = "absent"
                if where != "cannot":
                    groups[where][club].append(mp)
        # the losing side's absent alone: those whose club voted against the result
        losers = defaultdict(list)
        for club, mps in groups["absent"].items():
            cast = {k: len(v["ballots"][club].get(k, [])) for k in "YNA"}
            if club not in NO_CLUB and sum(cast.values()) and _against(max("YNA", key=lambda k: cast[k]), actual, kind):
                losers[club] = mps
        groups["losers"] = losers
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
                left = margin(y, n, a, kind, v["majorityVotes"])
                out.append({"vote": v, "kind": name, "actual": actual, "if": (round(y), round(n), round(a)),
                            "ifExact": (round(y, 1), round(n, 1), round(a, 1)),
                            # under one whole vote either way: the turn comes from a divided club's fractions
                            # (an exact tie is not: whole votes, and a tie fails)
                            "fractional": kind != "STATUTORY_MAJORITY" and abs(left) < 1 and abs(left - round(left)) > 1e-9,
                            "unknown": unknown, "clubs": {c: len(m) for c, m in missing.items()},
                            "mps": sorted(decisive)})
    return sorted(out, key=lambda d: (d["vote"]["date"], d["vote"]["votingNumber"], d["kind"]))


def tally(found):
    """Per MP and per club, how many such votes their not voting went against the result in:
    ({mp: {"absent": n, "hall": n}}, {club: {"absent": n, "hall": n}}) (a club's: its MPs' together)."""
    mps, clubs = defaultdict(Counter), defaultdict(Counter)
    for d in found:
        if d["kind"] == "losers":   # the same absent MPs as in "absent": counted once
            continue
        club_of = {mp: c for c, ids in d["vote"]["ballots"].items() for mp in ids.get("X", [])}
        for mp in d["mps"]:
            mps[mp][d["kind"]] += 1
            clubs[club_of[mp]][d["kind"]] += 1
    return mps, clubs


def close(votes, classes, limit=3, short=2):
    """Votes that a few MPs would have turned: [{"vote", "swaps", "absentNeeded", "losersAbsent"}],
    newest first: every vote with `swaps` at most `limit`, or that its losing side's absent would
    have turned, or come within `short` votes of it (70-25, 3 December 2026: one short, and one MP
    in the hall who had voted against the bill before). absentNeeded: the losing side's absent MPs
    it would have taken, voting with it; losersAbsent: how many of them there were."""
    out = []
    for v in votes:
        if not counts(v):
            continue
        kind, actual = v["majorityType"], passed(v["yes"], v["no"], v["abstain"], v["majorityType"], v["majorityVotes"])
        m = margin(v["yes"], v["no"], v["abstain"], kind, v["majorityVotes"])
        need = m if actual else 1 - m    # each absent MP of the losing side moves the margin by one
        got = classes.get((v["sitting"], v["votingNumber"]), {})
        losing = 0
        for club, ids in v["ballots"].items():
            cast = {k: len(ids.get(k, [])) for k in "YNA"}
            if club in NO_CLUB or not sum(cast.values()) or not _against(max("YNA", key=lambda k: cast[k]), actual, kind):
                continue
            losing += sum(1 for mp in ids.get("X", []) if got.get(mp) in ("absent", "left"))
        k = swaps(v)
        if k <= limit or need <= losing + short:
            out.append({"vote": v, "swaps": k, "absentNeeded": need, "losersAbsent": losing})
    return sorted(out, key=lambda c: (c["vote"]["date"], c["vote"]["votingNumber"]), reverse=True)
