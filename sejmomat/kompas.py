"""Kompas sejmowy (kompas.html, static/kompas.js): the reader answers real votes of the term,
is matched with the clubs and sitting MPs, and is seated in the chamber's plan (dane/sala.json) at the
seat of the MP who voted most like them.

data/kompas.json lists the votes in question order, each with a tier (1 = in the 30-question
version, 2 = from 60, 3 = only in the 100), a question about the law itself ("tak" = for the law)
and a short label. data/ai/kompas.json holds an AI explanation per question (written by Claude
subagents from the vote's title, the bill's summary or print and the amendment's text). Its soc/econ fields (editorial axis tags from the earlier map version) are not
used now. data/ai/kompas_stances.json holds, per question, the clubs' lines with the reasons for them (AI,
from the club votes, the bills' summaries and quotes from the debates), shown with the results. `build` writes what the page needs to dane/kompas.json:

- a position per question in the law's terms: Y for the law, N against, A abstain. For a motion to
  reject (and a vote on rejecting a Senate amendment) the ballots are flipped: "za" the motion is
  against the law.
- clubs: the sitting clubs, each club's line on every question from its current members' ballots
  (so a club formed mid-term is placed by how its MPs voted before), "-" where fewer than 60% of
  those who voted agreed or none voted;
- MPs: every sitting MP's own position per question, "-" when they did not vote.
"""
import json
from collections import Counter


from .config import DATA

TIER_SIZES = {1: 30, 2: 60, 3: 100}
COHESION = 0.6
BUDGET = 9   # the length number of the separate set of budget amendments (tier 9 in data/kompas.json: only there)
FLIP = {"Y": "N", "N": "Y", "A": "A"}


def load():
    """data/kompas.json: {"questions": [...], "budget": [ids of the budget set, in its order]}."""
    path = DATA / "kompas.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def stances():
    """data/ai/kompas_stances.json: {question id: [{"who": clubs, "pos": their line, "why": [reasons]}]}."""
    path = DATA / "ai" / "kompas_stances.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {k: v for k, v in data.items() if not k.startswith("_")}


def explanations():
    """data/ai/kompas.json: {question id: an AI-written explanation of the vote}, shown under each question."""
    path = DATA / "ai" / "kompas.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# Polish first names: a woman's ends in -a, a man's almost never (these few do). The API gives no gender;
# checked on the 460 sitting MPs of 9 December 2026, all right. Used only for "Mój/Moja nemezis".
MALE_IN_A = {"Kuba", "Barnaba", "Bonawentura", "Kosma", "Jarema"}


def female(name):
    first = (name or "").split()[0] if name else ""
    return first.endswith("a") and first not in MALE_IN_A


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
    doc = load()
    questions, budget = doc.get("questions") or [], doc.get("budget") or []
    if not questions:
        return None
    by_id = ctx["by_id"]
    active = {r["mp"]["id"]: r["mp"] for r in ctx["mp_rows"] if r["mp"].get("active")}
    ai = {root: b.get("ai") for root, b in ctx["bill_by_root"].items()}
    explain = explanations()
    why = stances()

    qs, ballots = [], []
    for q in questions:
        s, n = q["id"].split("-")
        v = by_id.get((int(s), int(n)))
        if not v:
            raise SystemExit(f"kompas: no vote {q['id']} (data/kompas.json)")
        flip = flipped(v)
        pos = {}
        for club, groups in v["ballots"].items():
            for k, ids in groups.items():
                if k not in "YNA":
                    continue
                kk = FLIP[k] if flip else k
                for mp in ids:
                    pos[mp] = kk
        ballots.append(pos)
        # an amendment is asked about itself: the bill's summary would describe something else
        amend = (v.get("topic") or "").lower().startswith(("poprawk", "wniosek mniejszości", "wnioski mniejszości"))
        summary = (ai.get(v.get("bill")) or {}).get("summary") if v.get("bill") and not amend else None
        qs.append({
            "id": q["id"], "tier": q["tier"], "q": q["q"], "short": q["short"],
            "flip": flip, "date": v["date"][:10], "outcome": v.get("outcome"),
            "yes": v["yes"], "no": v["no"], "abstain": v["abstain"],
            "ai": summary, "amend": amend, "by": q.get("by"), "note": q.get("note"),
            "explain": explain.get(q["id"]),
            "stances": why.get(q["id"]),
            "budget": "budżetow" in (v.get("title") or ""),
        })

    # Sitting clubs, largest first; independents are matched as MPs, not as a club.
    from .social import club_short
    members = Counter(m.get("club") for m in active.values() if m.get("club") and m.get("club") != "niez.")
    clubs = []
    for club, size in members.most_common():
        ids = [i for i, m in active.items() if m.get("club") == club]
        pos = "".join(line(Counter(b[i] for i in ids if i in b)) for b in ballots)
        clubs.append({"id": club, "name": club_short(club), "size": size, "pos": pos})

    mps = [{"i": i, "n": m["firstLastName"], "c": m.get("club") or "niez.", "d": m.get("districtNum"), "f": female(m["firstLastName"]),
            "pos": "".join(b.get(i, "-") for b in ballots)}
           for i, m in sorted(active.items(), key=lambda x: (x[1].get("lastName") or "", x[1]["firstLastName"]))]

    tiers = dict(TIER_SIZES)
    if budget:
        tiers[BUDGET] = len(budget)   # the budget set: its own length, not nested in the others
    return {"tiers": tiers, "budget": budget, "questions": qs, "clubs": clubs, "mps": mps,
            "places": places or {}, "districts": district_names or {}}

