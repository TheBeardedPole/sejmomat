"""Sejmomat Wrapped: a year in the Sejm in figures (wrapped/2026.html, templates/wrapped.html, static/wrapped.js).

Everything is counted from the Sejm's records of that calendar year; nothing is picked by hand or written by a model.
"Most debated" is by speeches in the chamber on the law's prints, "closest" by votes.surplus, as elsewhere on the site.
Each MP's own card is drawn in the browser from dane/wrapped-<year>.json (`mps`)."""
import math
from collections import Counter, defaultdict

import numpy as np

from . import speeches
from .clubs import NO_CLUB
from .social import LAW_RE
from .votes import surplus

YEARS = ("2026",)        # the years with a page
TOP = 5                  # places on a list; everyone level with the last is on it too, up to MOST
MOST = 10
LAWS = 6
SOUL_SHARE = 0.5         # two MPs are compared if both cast votes in at least this share of the year's votes
WORD_SPEECHES = 10       # an MP's word of the year: from at least this many speeches
# the chamber's words of the year: how many, said this many times as often as before, in as many speeches, by as many people
WORDS, WORD_RATIO, WORD_DOCS, WORD_SPEAKERS = 8, 3, 60, 40


def top(rows, value):
    """The rows with the highest value(row), places shared: TOP of them and those level with the last, unless that
    makes more than MOST: then the whole level is left out. [(place, value, row)]"""
    ranked = sorted((r for r in rows if value(r)), key=lambda r: (-value(r), r["name"]))
    if len(ranked) > TOP:
        last = value(ranked[TOP - 1])
        level = [r for r in ranked if value(r) >= last]
        ranked = level if len(level) <= MOST else [r for r in ranked if value(r) > last] or level[:MOST]
    values = [value(r) for r in ranked]
    return [(values.index(v) + 1, v, r) for v, r in zip(values, ranked)]


def words(days, by_mp, vocabulary, year, own):
    """The year's words: {"chamber": [(word, times said, times as often as before)], "mps": {id: word}}. The chamber's:
    said at least WORD_RATIO times as often as earlier in the term, those said most first; an MP's: the first of their
    word cloud (Vocabulary.cloud) from the year's speeches alone. `own`: {id: words left out} (names, clubs)."""
    now, docs, who = Counter(), Counter(), defaultdict(set)
    for d in days:
        if d["date"][:4] != year:
            continue
        for st in d["statements"]:
            keys = Counter(k for k in map(vocabulary.key.get, speeches.words(st["text"])) if k)
            now.update(keys)
            docs.update(keys.keys())
            for k in keys:
                who[k].add(st["name"])
    n, m = sum(now.values()), sum(vocabulary.counts.values()) - sum(now.values())
    chamber = []
    if n and m > n / 4:   # with too little before it, any word would be new
        # a word never said before counts as said once
        ratio = {k: (c / n) / ((vocabulary.counts[k] - c + 1) / m) for k, c in now.items()
                 if docs[k] >= WORD_DOCS and len(who[k]) >= WORD_SPEAKERS}
        best = sorted((k for k, r in ratio.items() if r >= WORD_RATIO), key=lambda k: (-now[k] * math.log(ratio[k]), k))
        chamber = [(vocabulary.form(k), now[k], ratio[k]) for k in best[:WORDS]]
    mine = {}
    for mp, items in by_mp.items():
        texts = [x["text"] for x in items if x["date"][:4] == year]
        cloud = vocabulary.cloud(texts, exclude=own.get(mp, ())) if len(texts) >= WORD_SPEECHES else []
        if cloud:
            mine[mp] = max(cloud, key=lambda w: (w[1], w[0]))[0]
    return {"chamber": chamber, "mps": mine}


def soulmates(votes, club_of):
    """{MP: (the MP they voted alike with most often, the share)}, of the votes both cast, among MPs of other clubs whom
    they shared no club with that year (a club that split would otherwise pair its own former members)."""
    ids = sorted(club_of)
    at = {mp: i for i, mp in enumerate(ids)}
    cast = {code: np.zeros((len(ids), len(votes)), dtype=np.float32) for code in "YNA"}
    been = defaultdict(set)
    for j, v in enumerate(votes):
        for club, groups in v["ballots"].items():
            for mps in groups.values():
                for mp in mps:
                    been[mp].add(club)
            for code in "YNA":
                for mp in groups.get(code, ()):
                    cast[code][at[mp], j] = 1
    same = sum(m @ m.T for m in cast.values())
    voted = sum(cast.values())
    both = voted @ voted.T
    enough = voted.sum(axis=1) >= SOUL_SHARE * len(votes)
    out = {}
    for mp, i in at.items():
        if not enough[i]:
            continue
        others = [j for o, j in at.items() if o != mp and enough[j] and both[i, j] and club_of[o] not in NO_CLUB
                  and not (been[mp] - set(NO_CLUB)) & been[o]]
        if others:
            j = max(others, key=lambda j: (same[i, j] / both[i, j], -ids[j]))
            out[mp] = (ids[j], float(same[i, j] / both[i, j]))
    return out


def _decided(bills, year):
    """The laws the Sejm voted on as a whole that year: [(bill, its last such vote)], one per vote (joint bills settled
    by one vote count once)."""
    out = {}
    for b in bills:
        final = [v for v in b["votings"] if v["date"][:4] == year and v["motion"] and v["motion"][0] == "final"]
        if final and LAW_RE.search(b["title"] or ""):
            v = max(final, key=lambda v: (v["date"], v["votingNumber"]))
            out.setdefault((v["sitting"], v["votingNumber"]), (b, v))
    return list(out.values())


def build(ctx, year):
    """The page's figures, and `mps`: each MP's year, for the card drawn in the browser."""
    ys = ctx["voting_stats"]["years"][year]
    votes = [v for v in ctx["by_id"].values() if v["date"][:4] == year]
    days = ys["page"]["days"]
    before = ctx["voting_stats"]["years"].get(str(int(year) - 1))

    # ---- laws
    decided = _decided(ctx["bills"], year)
    passed = [(b, v) for b, v in decided if v["passed"]]
    vetoes = [x for x in ctx["vetoes"]["vetoes"] if x["veto"][:4] == year]
    vetoed = {root: x for x in vetoes for root in map(str, x["processes"])}
    debate = {b["root"]: [s for s in ctx["speeches_by_bill"].get(b["root"], []) if s["date"][:4] == year and not s["unspoken"]]
              for b, _ in passed}
    laws, names = [], set()
    for b, v in sorted(passed, key=lambda x: (-len(debate[x[0]["root"]]), int(x[0]["root"]) if x[0]["root"].isdigit() else 0)):
        if b["name"] in names:   # bills debated together under one short name: the one debated most
            continue
        names.add(b["name"])
        laws.append({"bill": b, "vote": v, "speeches": len(debate[b["root"]]), "veto": vetoed.get(str(b["root"]))})
        if len(laws) == LAWS:
            break
    close = sorted(decided, key=lambda x: (abs(surplus(x[1]) + 0.5), x[1]["date"]))[:TOP]

    shown = {}   # laws of one name vetoed together (a law and the one introducing it): once
    for x in sorted((x for x in vetoes if x["bill"]),
                    key=lambda x: (-sum(s["date"][:4] == year for s in ctx["speeches_by_bill"].get(x["bill"]["root"], [])), x["veto"])):
        shown.setdefault(x["bill"]["name"], x)

    # ---- MPs
    people = {r["mp"]["id"]: r for r in ctx["mp_rows"]}
    club_of = {r["mp"]["id"]: r["mp"]["club"] for r in ys["mp_rows"]}
    mates = soulmates(votes, club_of)
    word = ctx["wrapped_words"].get(year) or {"chamber": [], "mps": {}}
    mps = []
    for r in ys["mp_rows"]:
        mp = r["mp"]["id"]
        spoken = [s for s in ctx["speeches_by_mp"].get(mp, []) if s["date"][:4] == year and not s["unspoken"]]
        mps.append({"id": mp, "name": r["mp"]["firstLastName"], "club": r["mp"]["club"],
                    "votes": r["eligible"], "cast": r["cast"], "missed": r["eligible"] - r["cast"], "turnout": r["turnout"],
                    "against": r["rebel_count"] if r["mp"]["club"] not in NO_CLUB else None,
                    "speeches": len(spoken), "minutes": round(sum(s["seconds"] or 0 for s in spoken) / 60),
                    "questions": sum(1 for q in (people.get(mp) or {}).get("questions", []) if (q["date"] or "")[:4] == year),
                    "word": word["mps"].get(mp), "mate": mates.get(mp)})
    # presence only among those who could vote all year (a successor sworn in at the last sitting has missed little)
    full = max((m["votes"] for m in mps), default=0)
    most = lambda key, rows=mps: top(rows, lambda m: m[key] or 0)
    present = top([m for m in mps if m["votes"] >= 0.9 * full], lambda m: full + 1 - m["missed"])   # by votes missed: 2 of 2524 and 2 of 2525 are level

    # ---- clubs
    pairs = sorted((share, a, b) for a, row in ys["agreement"].items() for b, share in row.items() if a < b)
    moves = [m for m in ctx["moves"] if m["date"] and m["date"][:4] == year]
    flows = Counter((m["from"], m["to"]) for m in moves)
    return {
        "year": year, "from": days[0]["day"], "to": days[-1]["day"], "votes": len(votes),
        "votes_before": before["json"]["term"]["votes"] if before else None, "days": len(days), "sittings": len({d["sitting"] for d in days}),
        "busiest": max(days, key=lambda d: (d["votes"], d["day"])),
        "passed": len(passed), "laws": laws, "close": [{"bill": b, "vote": v} for b, v in close],
        "vetoes": {"count": len(vetoes), "status": Counter("waiting" if x["status"] == "committee" else x["status"] for x in vetoes),
                   "top": list(shown.values())[:TOP]},
        "hours": round(sum(m["minutes"] for m in mps) / 60), "speeches": sum(m["speeches"] for m in mps),
        "talkers": most("minutes"), "askers": most("questions"), "against": most("against"), "present": present,
        "words": word["chamber"],
        "alike": pairs[-1:-4:-1], "apart": pairs[:3], "between": ys["term_between"], "between_before": before["term_between"] if before else None,
        "moves": len(moves), "movers": len({m["mp"] for m in moves}), "flows": flows.most_common(TOP),
        "mps": mps, "ids": {m["id"] for m in mps},
    }


def data(w):
    """dane/wrapped-<year>.json: every MP's year, and for each figure the share of MPs with a lower one."""
    def below(key):
        values = sorted(m[key] or 0 for m in w["mps"])
        return lambda m: sum(1 for v in values if v < (m[key] or 0)) / max(1, len(values) - 1)
    ranks = {key: below(key) for key in ("minutes", "questions", "turnout")}
    names = {m["id"]: (m["name"], m["club"]) for m in w["mps"]}
    return {"year": w["year"], "mps": [
        {**{k: m[k] for k in ("id", "name", "club", "votes", "cast", "missed", "against", "speeches", "minutes", "questions", "word")},
         "turnout": round(m["turnout"], 4), "above": {k: round(f(m), 3) for k, f in ranks.items()},
         "mate": m["mate"] and [m["mate"][0], *names[m["mate"][0]], round(m["mate"][1], 4)]}
        for m in sorted(w["mps"], key=lambda m: m["name"])]}
