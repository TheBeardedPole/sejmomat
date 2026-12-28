"""A vote's result as one sentence, the heading of its page (the December 2026 vote series: "Sejm przyjął
poprawkę 1"). Worded for what was decided, as sejmomat/votes.py's outcome: on the Senate's amendments the
Sejm votes on rejecting them, on a veto "za" overrides it, on a motion to reject a bill "za" rejects it.
A vote no wording here knows reads "Przyjęto: <its short name>" / "Odrzucono: …"."""
import re

from .i18n import N_
from .short_names import short_name

# (passed, failed) per kind of amendment vote: one or several amendments, minority motions, the Senate's
AMENDMENT = {
    ("amendment", False): (N_("Sejm przyjął poprawkę {n}"), N_("Sejm odrzucił poprawkę {n}")),
    ("amendment", True): (N_("Sejm przyjął poprawki {n}"), N_("Sejm odrzucił poprawki {n}")),
    ("minority", False): (N_("Sejm przyjął wniosek mniejszości {n}"), N_("Sejm odrzucił wniosek mniejszości {n}")),
    ("minority", True): (N_("Sejm przyjął wnioski mniejszości {n}"), N_("Sejm odrzucił wnioski mniejszości {n}")),
    # "za" rejects a Senate amendment; it stays unless an absolute majority rejects it
    ("senate", False): (N_("Sejm odrzucił poprawkę Senatu {n}"), N_("Poprawka Senatu {n} zostaje: Sejm jej nie odrzucił")),
    ("senate", True): (N_("Sejm odrzucił poprawki Senatu {n}"), N_("Poprawki Senatu {n} zostają: Sejm ich nie odrzucił")),
}
# (passed, failed) per motion kind of votes.MOTIONS
MOTION = {
    "veto": (N_("Sejm odrzucił weto Prezydenta"), N_("Weto Prezydenta utrzymane: ustawa upada")),
    "reject_info": (N_("Sejm odrzucił dokument"), N_("Sejm nie odrzucił dokumentu")),
    "reject_bill": (N_("Sejm odrzucił projekt"), N_("Sejm nie odrzucił projektu: trafia do dalszych prac")),
    "no_confidence": (N_("Sejm uchwalił wotum nieufności"), N_("Sejm nie uchwalił wotum nieufności")),
    "confidence": (N_("Sejm udzielił wotum zaufania"), N_("Sejm nie udzielił wotum zaufania")),
    "skip_committee": (N_("Sejm przyjął wniosek o przyspieszenie prac"), N_("Sejm odrzucił wniosek o przyspieszenie prac")),
    "reject_senate": (N_("Sejm odrzucił wniosek Senatu: ustawa przyjęta"), N_("Wniosek Senatu utrzymany: ustawa odrzucona")),
}
# the vote on the whole, by what the agenda item is about
FINAL = {
    "act": (N_("Sejm uchwalił ustawę"), N_("Sejm nie uchwalił ustawy")),
    "resolution": (N_("Sejm podjął uchwałę"), N_("Sejm nie podjął uchwały")),
    "other": (N_("Sejm przyjął projekt"), N_("Sejm odrzucił projekt")),
}
GENERIC = (N_("Przyjęto: {what}"), N_("Odrzucono: {what}"))
QUORUM = N_("Sprawdzenie kworum")


def numbers(items, t):
    """"1", "1 i 3", "1, 3 i 5": the amendments' numbers as a sentence lists them."""
    ns = [str(n) for n in items]
    return ns[0] if len(ns) == 1 else f"{', '.join(ns[:-1])} {t('i')} {ns[-1]}"


def headline(v, t=lambda s: s, lang="pl"):
    """The sentence for a vote (the model's record: amendments, senate, motion, passed, topic, agenda)."""
    topic = (v.get("topic") or "").lower()
    amendments = v.get("amendments") or []
    if "kworum" in topic:
        return t(QUORUM)
    if amendments:
        kinds = {"senate" if v.get("senate") else a["kind"] for a in amendments}
        if len(kinds) == 1 and (kind := kinds.pop()) in ("amendment", "minority", "senate"):
            ok, no = AMENDMENT[(kind, len(amendments) > 1)]
            return t(ok if v["passed"] else no).replace("{n}", numbers([a["number"] for a in amendments], t))
    elif (m := v.get("motion")) and m[0] in MOTION:
        return t(MOTION[m[0]][0 if v["passed"] else 1])
    elif m and m[0] == "final":
        # "…o poselskim projekcie uchwały w sprawie…", "…o rządowym projekcie ustawy o…": the first one named
        found = re.search(r"projek\w*\s+(ustaw|uchwał)", (v.get("agenda") or "").lower())
        what = {"ustaw": "act", "uchwał": "resolution"}[found.group(1)] if found else "other"
        return t(FINAL[what][0 if v["passed"] else 1])
    what = short_name(v.get("topic"), bool(v.get("senate"))) if lang == "pl" else (v.get("topic") or "").strip()
    return t(GENERIC[0 if v["passed"] else 1]).replace("{what}", what[:1].lower() + what[1:] if lang == "pl" else what)
