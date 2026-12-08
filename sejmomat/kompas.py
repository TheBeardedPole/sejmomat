"""Kompas sejmowy (kompas.html, static/kompas.js): the reader answers real votes of the term
and is matched with the clubs and sitting MPs, and placed on two axes.

data/kompas.json lists the votes in question order, each with a tier (1 = in the 10-question
version, 2 = from 30, 3 = from 50, 4 = only in the 100), a question about the law itself ("tak" =
for the law), a short label and optional editorial directions for the editorial map: soc (P: support
counts as progressive, K: as conservative) and econ (L: as economically left, R: as right). `build` writes what the page needs to dane/kompas.json:

- a position per question in the law's terms: Y for the law, N against, A abstain. For a motion to
  reject (and a vote on rejecting a Senate amendment) the ballots are flipped: "za" the motion is
  against the law.
- clubs: the sitting clubs, each club's line on every question from its current members' ballots
  (so a club formed mid-term is placed by how its MPs voted before), "-" where fewer than 60% of
  those who voted agreed or none voted;
- MPs: every sitting MP's own position per question, "-" when they did not vote;
- the coalition's and the opposition's line at the time (clubs in stats.COALITION vs the rest,
  independents left out), kept for reference;
- the data map, per length: the two main components of the sitting MPs' votes on that length's
  questions (Y = 1, N = -1, A = 0, a missed vote = the question's mean), no labels of ours. The page
  projects the reader, MPs and clubs onto them the same way (a skipped question = the mean).
"""
import json
from collections import Counter

import numpy as np

from .config import DATA
from .stats import COALITION

TIER_SIZES = {1: 10, 2: 30, 3: 50, 4: 100}
COHESION = 0.6
FLIP = {"Y": "N", "N": "Y", "A": "A"}


def load():
    path = DATA / "kompas.json"
    return json.loads(path.read_text(encoding="utf-8"))["questions"] if path.exists() else []


def flipped(v):
    """True when "za" in this vote is a vote against the law (a motion to reject it, or the
    rejection of a Senate amendment)."""
    if v.get("senate"):
        # a Senate amendment: "za" rejects it; the Senate's motion to reject the law: "za" rejects
        # the Senate's resolution, so keeps the law
        return bool(v.get("amendments"))
    return "odrzuc" in (v.get("topic") or "").lower()


def line(counts):
    t = sum(counts[k] for k in "YNA")
    if not t:
        return "-"
    k = max("YNA", key=lambda x: counts[x])
    return k if counts[k] / t >= COHESION else "-"


def build(ctx, places=None, district_names=None):
    questions = load()
    if not questions:
        return None
    by_id = ctx["by_id"]
    active = {r["mp"]["id"]: r["mp"] for r in ctx["mp_rows"] if r["mp"].get("active")}
    ai = {root: b.get("ai") for root, b in ctx["bill_by_root"].items()}

    qs, ballots = [], []
    for q in questions:
        s, n = q["id"].split("-")
        v = by_id.get((int(s), int(n)))
        if not v:
            raise SystemExit(f"kompas: no vote {q['id']} (data/kompas.json)")
        flip = flipped(v)
        pos = {}
        side = {"coal": Counter(), "opp": Counter()}
        for club, groups in v["ballots"].items():
            for k, ids in groups.items():
                if k not in "YNA":
                    continue
                kk = FLIP[k] if flip else k
                for mp in ids:
                    pos[mp] = kk
                if club != "niez.":
                    side["coal" if club in COALITION else "opp"][kk] += len(ids)
        ballots.append(pos)
        summary = (ai.get(v.get("bill")) or {}).get("summary") if v.get("bill") else None
        qs.append({
            "id": q["id"], "tier": q["tier"], "q": q["q"], "short": q["short"], "soc": q.get("soc"), "econ": q.get("econ"),
            "flip": flip, "date": v["date"][:10], "outcome": v.get("outcome"),
            "yes": v["yes"], "no": v["no"], "abstain": v["abstain"],
            "coal": line(side["coal"]), "opp": line(side["opp"]),
            "ai": summary,
        })

    # Sitting clubs, largest first; independents are matched as MPs, not as a club.
    from .social import club_short
    members = Counter(m.get("club") for m in active.values() if m.get("club") and m.get("club") != "niez.")
    clubs = []
    for club, size in members.most_common():
        ids = [i for i, m in active.items() if m.get("club") == club]
        pos = "".join(line(Counter(b[i] for i in ids if i in b)) for b in ballots)
        clubs.append({"id": club, "name": club_short(club), "size": size, "pos": pos})

    mps = [{"i": i, "n": m["firstLastName"], "c": m.get("club") or "niez.", "d": m.get("districtNum"),
            "pos": "".join(b.get(i, "-") for b in ballots)}
           for i, m in sorted(active.items(), key=lambda x: (x[1].get("lastName") or "", x[1]["firstLastName"]))]

    return {"tiers": TIER_SIZES, "pca": {t: components(mps, clubs, qs, t) for t in TIER_SIZES}, "questions": qs, "clubs": clubs, "mps": mps,
            "places": places or {}, "districts": district_names or {}}


VALUE = {"Y": 1.0, "N": -1.0, "A": 0.0}


def components(mps, clubs, qs, tier):
    """The data map for one length: {"q": [question indexes], "mean", "axes": [[loading per question] x2],
    "scale": [x2], "share": [share of the variance x2]}. Axis 1 (in this term the coalition against the
    opposition, 80-86% of the variance) is turned so the largest club sits on its positive side; axis 2 so its strongest question's "tak" is positive. Scores are divided by the largest
    MP score, so MPs fill -1..1."""
    cols = [k for k, q in enumerate(qs) if q["tier"] <= tier]
    m = np.array([[VALUE.get(mp["pos"][k], np.nan) for k in cols] for mp in mps])
    mean = np.nanmean(m, axis=0)
    m = np.where(np.isnan(m), mean, m) - mean
    _, sv, vt = np.linalg.svd(m, full_matrices=False)
    axes = vt[:2]
    big = clubs[0]
    big_vec = np.array([VALUE.get(big["pos"][k], np.nan) for k in cols])
    big_vec = np.where(np.isnan(big_vec), mean, big_vec) - mean
    if big_vec @ axes[0] < 0:
        axes[0] = -axes[0]
    if axes[1][np.argmax(np.abs(axes[1]))] < 0:
        axes[1] = -axes[1]
    scores = m @ axes.T
    scale = np.abs(scores).max(axis=0)
    var = sv ** 2
    return {"q": cols, "mean": np.round(mean, 4).tolist(), "axes": np.round(axes, 4).tolist(),
            "scale": np.round(scale, 4).tolist(), "share": np.round(var[:2] / var.sum(), 3).tolist()}
