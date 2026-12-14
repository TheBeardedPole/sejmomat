"""Mandates taken up during the term: who took whose seat, and why the seat fell vacant.

The Sejm's API gives each MP whose mandate ended its reason (inactiveCause "Zgon" or "Zrzeczenie", or none
where the mandate was declared expired; waiverDesc in the Sejm's words: "Zmarł", "Wybrany na posła do
Parlamentu Europejskiego", "Utrata prawa wybieralności", …) and its date, and every MP the day they took the
oath. It does not say who replaced whom. The seat goes to the next candidate of the same list in the same
constituency (Electoral Code art. 251), so a successor is paired with an MP of their own constituency and
election list (sejmomat/election.py) whose mandate ended before their oath, the earliest vacancy first.
Where seats of one list fell vacant on the same day the order cannot tell, and SAME_DAY says which was whose
(checked against Polish Wikipedia's list of this term's MPs, "Zmiany w składzie", 11 December 2026).
"""
from collections import defaultdict

from . import election

TERM_START = "2023-11-13"
# successor's name: predecessor's name, for vacancies of one list on the same day
SAME_DAY = {
    "Jerzy Meysztowicz": "Jagna Marczułajtis-Walczak",
    "Aleksandra Kot": "Bartłomiej Sienkiewicz",
}


def deceased(mp):
    return mp.get("inactiveCause") == "Zgon"


def reason(mp):
    """Why the mandate ended, in the Sejm's words, already in the MP's gender ("Zmarła", "Wybrany na posła do
    Parlamentu Europejskiego", "Utrata prawa wybieralności"); None for a sitting MP."""
    return mp.get("waiverDesc") or None


def pairs(mps):
    """{successor id: predecessor id} for every MP who took up a seat during the term."""
    mps = list(mps)
    fig = election.figures(mps)
    key = lambda m: (str(m.get("districtNum")), (fig.get(m["id"]) or {}).get("committee"))
    vacated, joined = defaultdict(list), defaultdict(list)
    for m in mps:
        if m.get("mandateExpiryDate") and not m.get("active"):
            vacated[key(m)].append(m)
        if (m.get("oathDate") or "") > TERM_START and m["id"] in fig and not fig[m["id"]]["electedOnNight"]:
            joined[key(m)].append(m)
    by_name = {m["firstLastName"]: m for m in mps}
    out = {}
    for k, new in joined.items():
        left = sorted(vacated.get(k, []), key=lambda m: m["mandateExpiryDate"])
        for m in sorted(new, key=lambda m: m["oathDate"]):
            fixed = SAME_DAY.get(m["firstLastName"])
            pick = by_name.get(fixed) if fixed else next((p for p in left if p["mandateExpiryDate"] <= m["oathDate"]), None)
            if pick in left:
                left.remove(pick)
                out[m["id"]] = pick["id"]
    return out


def figures(mps):
    """{mp id: {...}}: for a successor "after" (the predecessor: id, name, club, reason, deceased, date the
    mandate ended), for an MP whose mandate ended "ended" (reason, deceased, date, and "by": the successor's
    id and name, or None while the seat is vacant)."""
    mps = list(mps)
    by = {m["id"]: m for m in mps}
    p = pairs(mps)
    succ = {old: new for new, old in p.items()}
    out = defaultdict(dict)
    for new, old in p.items():
        o = by[old]
        out[new]["after"] = {"id": old, "name": o["firstLastName"], "club": o.get("club"), "reason": reason(o),
                             "deceased": deceased(o), "date": o["mandateExpiryDate"], "since": by[new].get("oathDate")}
    for m in mps:
        if m.get("mandateExpiryDate") and not m.get("active"):
            s = by.get(succ.get(m["id"]))
            out[m["id"]]["ended"] = {"reason": reason(m), "deceased": deceased(m), "date": m["mandateExpiryDate"],
                                     "by": {"id": s["id"], "name": s["firstLastName"]} if s else None}
    return dict(out)
