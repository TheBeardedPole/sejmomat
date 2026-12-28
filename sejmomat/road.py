"""A bill's road through the Sejm (December 2026 series sejmomat-ustawa-ux: "Oś w pionie ze szczegółami", with the
other roads the law allows beside each stop, and on the list "Wiersz z miniaturą drogi").

The stops are the process's top-level stages from the Sejm's API (sejmomat/processes.py), named in our words, with
what the bill's own votes, committee meetings and prints add to them: a vote goes to the floor stage of its day, a
meeting and a print to the latest stage begun on or before their day. Nothing is guessed: a stage the API has not
listed is not shown, and where the bill is now is the latest stage listed.

`other_roads` are the turnings the Constitution and the Sejm's Rules allow at each kind of stop (art. 118-123 of the
Constitution, the Rules of the Sejm): general facts, the same for every bill, with the one this bill took marked.
"""
import re
from datetime import date, timedelta

from .i18n import N_

# top-level stage name -> (key, our label, the list's five-dot group: 0 submitted, 1 in the Sejm, 2 passed by
# the Sejm, 3 the Senate, 4 the President)
STAGES = {
    "Projekt wpłynął do Sejmu": ("submitted", N_("Wpłynął do Sejmu"), 0),
    "Skierowano do I czytania w komisjach": ("referral", N_("Skierowany do I czytania w komisji"), 0),
    "Skierowano do I czytania na posiedzeniu Sejmu": ("referral", N_("Skierowany do I czytania na posiedzeniu Sejmu"), 0),
    "I czytanie w komisjach": ("first", N_("I czytanie w komisji"), 1),
    "I czytanie na posiedzeniu Sejmu": ("first_floor", N_("I czytanie na posiedzeniu Sejmu"), 1),
    "Praca w komisjach po I czytaniu": ("committee", N_("Praca w komisji po I czytaniu"), 1),
    "II czytanie na posiedzeniu Sejmu": ("second", N_("II czytanie"), 1),
    "Praca w komisjach po II czytaniu": ("committee2", N_("Komisja o poprawkach z II czytania"), 1),
    "Praca w komisjach podczas II czytania": ("committee2", N_("Komisja o poprawkach z II czytania"), 1),
    "III czytanie na posiedzeniu Sejmu": ("third", N_("III czytanie"), 2),
    "Stanowisko Senatu": ("senate", N_("Stanowisko Senatu"), 3),
    "Praca w komisjach nad stanowiskiem Senatu": ("committee_senate", N_("Komisja o stanowisku Senatu"), 3),
    "Rozpatrywanie na forum Sejmu stanowiska Senatu": ("senate_sejm", N_("Sejm o stanowisku Senatu"), 3),
    "Ustawę przekazano Prezydentowi do podpisu": ("president", N_("U Prezydenta"), 4),
    "Prezydent podpisał ustawę": ("signed", N_("Prezydent podpisał ustawę"), 4),
    "Wniosek Prezydenta (weto)": ("veto", N_("Weto Prezydenta"), 4),
    "Praca w komisjach nad wnioskiem Prezydenta": ("committee_veto", N_("Komisja o wecie"), 4),
    "Rozpatrywanie na forum Sejmu wniosku Prezydenta": ("veto_sejm", N_("Sejm o wecie"), 4),
    "nie uchwalona ponownie po wecie Prezydenta": ("veto_upheld", N_("Weto utrzymane: ustawa nie weszła w życie"), 4),
    "Prezydent skierował ustawę do Trybunału Konstytucyjnego": ("tribunal", N_("Prezydent skierował ustawę do Trybunału Konstytucyjnego"), 4),
    "Odrzucono": ("rejected", N_("Projekt odrzucony"), 1),
    "Wycofano": ("withdrawn", N_("Projekt wycofany"), 1),
}
# the Sejm's decisions as we word them
DECISIONS = {
    "uchwalono": N_("Sejm uchwalił ustawę"),
    "odrzucono": N_("Sejm odrzucił projekt"),
    "odrzucony": N_("Sejm odrzucił projekt w I czytaniu"),
    "niedokończone I czytanie": N_("I czytanie niedokończone"),
    "niedokończone II czytanie": N_("II czytanie niedokończone"),
    "skierowano ponownie do komisji w celu przedstawienia sprawozdania": N_("zgłoszono poprawki, projekt wrócił do komisji"),
    "skierowano do komisji w celu przedstawienia sprawozdania": N_("projekt skierowany do komisji"),
    "niezwłocznie przystąpiono do III czytania": N_("bez poprawek, od razu III czytanie"),
    "niezwłocznie przystąpiono do II czytania": N_("od razu II czytanie"),
    "zakończono II czytanie": N_("II czytanie zakończone"),
    "przyjęto poprawki": N_("Sejm przyjął poprawki Senatu"),
    "przyjęto część poprawek": N_("Sejm przyjął część poprawek Senatu"),
    "przyjęto poprawkę": N_("Sejm przyjął poprawkę Senatu"),
    "odrzucono poprawkę": N_("Sejm odrzucił poprawkę Senatu"),
    "odrzucono poprawki": N_("Sejm odrzucił poprawki Senatu"),
    "nie uchwalona ponownie": N_("Sejm nie uchwalił ustawy ponownie: weto utrzymane"),
    "podjęto uchwałę": N_("Sejm podjął uchwałę"),
    "skierowano do komisji w celu przedstawienia dodatkowego sprawozdania": N_("projekt wrócił do komisji po dodatkowe sprawozdanie"),
}
FLOOR = {"first_floor", "second", "third", "senate_sejm", "veto_sejm"}
COMMITTEE = {"referral", "first", "committee", "committee2", "committee_senate", "committee_veto"}
# the list's five dots
DOTS = (N_("Wpłynął"), N_("Sejm"), N_("Uchwalona"), N_("Senat"), N_("Prezydent"))
SIGN_DAYS, SIGN_DAYS_URGENT = 21, 7   # art. 122 ust. 2 and art. 123 ust. 3 of the Constitution

# the turnings at each kind of stop: (key, label, explanation)
OTHER_ROADS = {
    "first": [("reject", N_("Odrzucenie w I czytaniu"), N_("Sejm może odrzucić projekt w całości już po I czytaniu; prace się kończą.")),
              ("committee", N_("Do komisji"), N_("Po I czytaniu projekt idzie do komisji, która pisze sprawozdanie."))],
    "second": [("straight", N_("Od razu III czytanie"), N_("Bez nowych poprawek Sejm głosuje nad projektem zaraz po II czytaniu.")),
               ("back", N_("Powrót do komisji"), N_("Gdy zgłoszono poprawki, komisja je opiniuje przed III czytaniem."))],
    "third": [("passed", N_("Uchwalenie"), N_("Ustawa idzie do Senatu.")),
              ("rejected", N_("Odrzucenie"), N_("Sejm może nie przyjąć projektu w głosowaniu nad całością."))],
    "senate": [("as_is", N_("Bez poprawek"), N_("Senat przyjmuje ustawę bez zmian albo nie zajmuje stanowiska w 30 dni: ustawa idzie do Prezydenta.")),
               ("amend", N_("Poprawki"), N_("Sejm głosuje nad ich odrzuceniem; odrzuca je bezwzględną większością głosów.")),
               ("reject", N_("Odrzucenie ustawy"), N_("Sejm może odrzucić uchwałę Senatu bezwzględną większością; inaczej ustawa upada."))],
    "president": [("sign", N_("Podpis"), N_("Prezydent ma 21 dni (7 dla ustawy pilnej lub budżetowej); ustawa trafia do Dziennika Ustaw.")),
                  ("veto", N_("Weto"), N_("Sejm może je odrzucić większością 3/5 głosów przy obecności co najmniej połowy posłów.")),
                  ("tribunal", N_("Trybunał Konstytucyjny"), N_("Prezydent może zapytać Trybunał, czy ustawa jest zgodna z Konstytucją."))],
    "veto": [("override", N_("Odrzucenie weta"), N_("Sejm uchwala ustawę ponownie większością 3/5; Prezydent podpisuje ją w 7 dni.")),
             ("upheld", N_("Weto utrzymane"), N_("Bez głosowania albo przy zbyt małej liczbie głosów ustawa nie wchodzi w życie."))],
}
# which turning a stop took, from the stages after it
TAKEN = {"first": lambda keys, dec: "reject" if "rejected" in keys or "odrzucony" in dec else "committee",
         "second": lambda keys, dec: "straight" if "niezwłocznie" in dec else "back",
         "third": lambda keys, dec: "passed" if "uchwalono" in dec else "rejected" if "odrzucono" in dec else None,
         "senate": lambda keys, dec: "amend" if "senate_sejm" in keys else "as_is" if "president" in keys else None,
         "president": lambda keys, dec: "veto" if "veto" in keys else "tribunal" if "tribunal" in keys else "sign" if "signed" in keys else None,
         "veto": lambda keys, dec: "upheld" if "veto_upheld" in keys or "nie uchwalona" in dec else None}
# where a stop's other roads come from: its kind of stop
ROAD_OF = {"first": "first", "first_floor": "first", "second": "second", "third": "third", "senate": "senate",
           "president": "president", "veto": "veto"}


def _day(value):
    return str(value or "")[:10]


def _shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def stops(proc):
    """The process's top-level stages as stops: [{"key", "label", "date", "decision", "group", "name"}], oldest
    first; stages without a date (the API's closing "Uchwalono") and opinions left out."""
    out = []
    for s in (proc or {}).get("stages") or []:
        if s["depth"] or not s["date"] or s["name"] not in STAGES:
            continue
        key, label, group = STAGES[s["name"]]
        out.append({"key": key, "label": label, "date": s["date"], "decision": DECISIONS.get(s["decision"], s["decision"]),
                    "raw_decision": s["decision"], "group": group, "name": s["name"]})
    return out


def vote_stop(v, road):
    """The index of the stop a vote belongs to: the floor stage of its day that fits its kind, else the latest
    stage begun on or before it."""
    day = _day(v["date"])
    kind = (v.get("motion") or [None])[0]
    want = ("senate_sejm" if v.get("senate") else "veto_sejm" if kind == "veto"
            else "first_floor" if kind == "reject_bill" else "third")
    same = [i for i, s in enumerate(road) if s["date"] == day and s["key"] in FLOOR]
    for i in same:
        if road[i]["key"] == want:
            return i
    if same:
        return same[-1]
    before = [i for i, s in enumerate(road) if s["date"] <= day]
    return before[-1] if before else None


def build(proc, votes, meetings, prints, print_meta, today=None):
    """The road of one bill: {"stops": [...], "now": index or None, "group": 0-4, "state": "open" | "done" |
    "stopped", "label", "date", "deadline"}. `votes` are the bill's votes, `meetings` its committee meetings
    [(code, meeting)], `prints` its print numbers. Each stop gains "votes", "meetings", "prints" and "roads"
    (the other roads at that kind of stop, the one taken marked)."""
    today = today or date.today()
    road = stops(proc)
    if not road:
        return None
    for s in road:
        s.update(votes=[], meetings=[], prints=[], roads=None)
    for v in sorted(votes, key=lambda v: (v["date"], v["votingNumber"])):
        i = vote_stop(v, road)
        if i is not None:
            road[i]["votes"].append(v)
    for code, m in sorted(meetings, key=lambda cm: (cm[1]["date"], cm[1].get("start") or "")):
        day = _day(m["date"])
        before = [i for i, s in enumerate(road) if s["date"] <= day and s["key"] in COMMITTEE | {"second", "senate", "veto"}]
        if before:
            road[before[-1]]["meetings"].append((code, m))
    for num in prints:
        meta = print_meta(num) or {}
        day = _day(meta.get("documentDate"))
        before = [i for i, s in enumerate(road) if day and s["date"] <= day]
        road[before[-1] if before else 0]["prints"].append({"num": num, "title": meta.get("title") or "", "date": day})
    keys = [s["key"] for s in road]
    for i, s in enumerate(road):
        kind = ROAD_OF.get(s["key"])
        if kind:
            later = keys[i + 1:]
            taken = TAKEN[kind](later, (s["raw_decision"] or "") + " " + " ".join(x["raw_decision"] or "" for x in road[i + 1:]))
            s["roads"] = {"kind": kind, "taken": taken, "options": OTHER_ROADS[kind]}

    last = road[-1]
    closed = bool(proc.get("closed"))
    resolution = proc.get("type") == "DRAFT_RESOLUTION"
    decision = last["raw_decision"] or ""
    state = "open"
    if last["key"] == "signed":
        state = "done"
    elif last["key"] in ("rejected", "withdrawn", "veto_upheld") \
            or (last["key"] in ("first", "first_floor", "third") and "odrzuc" in decision) \
            or (last["key"] == "veto_sejm" and "nie" in decision):
        state = "stopped"
    elif resolution and closed:
        state = "done"   # a resolution's work ends in the Sejm ("closed": the Sejm's part is over)
    deadline = None
    if last["key"] == "president":
        urgent = proc.get("urgency") == "URGENT" or "budżetow" in (proc.get("title") or "").lower()
        deadline = _shift(last["date"], SIGN_DAYS_URGENT if urgent else SIGN_DAYS)
    group = max(s["group"] for s in road)
    return {"stops": road, "now": len(road) - 1 if state == "open" else None, "group": group, "state": state,
            "label": status_label(road, state, resolution), "date": last["date"], "deadline": deadline,
            "kind": "resolution" if proc.get("type") == "DRAFT_RESOLUTION" else "bill"}


def status_label(road, state, resolution=False):
    """Where the bill is, in a few words, for the header's label and the list."""
    last = road[-1]
    key = last["key"]
    if resolution and state == "done":
        return N_("Uchwała podjęta")
    if key == "signed":
        return N_("Podpisana przez Prezydenta")
    if key in ("rejected", "withdrawn", "veto_upheld"):
        return last["label"]
    if key == "veto_sejm":
        return N_("Weto utrzymane") if "nie" in (last["raw_decision"] or "") else N_("Weto odrzucone")
    if key == "third":
        if "odrzucono" in (last["raw_decision"] or ""):
            return N_("Odrzucona przez Sejm")
        return N_("Uchwalona przez Sejm")
    if key in ("senate", "committee_senate"):
        return N_("Po stanowisku Senatu")
    if key == "senate_sejm":
        return N_("Po poprawkach Senatu")
    if key == "president":
        return N_("U Prezydenta")
    if key in ("veto", "committee_veto"):
        return N_("Po wecie Prezydenta")
    if key == "tribunal":
        return N_("W Trybunale Konstytucyjnym")
    if key == "first_floor" and "odrzuc" in (last["raw_decision"] or ""):
        return N_("Odrzucona w I czytaniu")
    if key in ("submitted", "referral"):
        return N_("Czeka na I czytanie")
    if key == "second":
        return N_("Po II czytaniu")
    return N_("W komisji")


# ---- a short name for a bill: its own topic where we gave it one, else its title shortened ----

TITLE_HEAD = re.compile(r"^.*?\bprojekt\w*\s+(ustaw\w*|uchwał\w*)\s+", re.I)


def short_name(title, tags, tag_counts, limit=90):
    """A name a reader recognises: the bill's first topic (data/tags.json) when that topic names at most three
    bills (so a name, not a field such as "Skład komisji"), else the title without "Rządowy projekt ustawy",
    "o zmianie ustawy" put in the nominative, cut at the first act it amends."""
    if tags and tag_counts.get(tags[0], 0) <= 3:
        return tags[0]
    t = " ".join((title or "").split())
    m = TITLE_HEAD.match(t)
    kind = (m.group(1).lower() if m else "")
    rest = t[m.end():] if m else t
    rest = re.sub(r"^zmieniając\w+ ustawę ", "o zmianie ustawy ", rest)
    if rest.startswith("o zmianie "):
        rest = "zmiana " + rest[len("o zmianie "):]
        cut = re.search(r",\s+(?:ustawy|niektórych)|\s+oraz\s+(?:ustawy|niektórych)", rest)
        if cut:
            rest = rest[:cut.start()] + " i innych ustaw"
    elif kind.startswith("ustaw") and rest.startswith("o "):
        rest = "ustawa " + rest
    elif kind.startswith("uchwał") and rest.startswith("w sprawie"):
        rest = "uchwała " + rest
    rest = rest.rstrip(". ")
    if len(rest) > limit:
        rest = rest[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "…"
    return rest[:1].upper() + rest[1:]


def description(proc):
    """The first sentence of the Sejm's description of the process ("projekt dotyczy …"), capitalised, or ""."""
    d = " ".join(((proc or {}).get("description") or "").split())
    if not d:
        return ""
    first = re.split(r"(?<=[a-ząćęłńóśźż0-9)])\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])", d, maxsplit=1)[0].rstrip(".")
    return first[:1].upper() + first[1:] + "."
