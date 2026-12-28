"""A bill's road (sejmomat/road.py) and how an amendment's change is shown (sejmomat/diffscope.py), on made-up data."""
from datetime import date

from sejmomat import diffscope, road


def stage(day, name, decision=None, depth=0):
    return {"date": day, "name": name, "decision": decision, "depth": depth}


PROC = {"number": "100", "title": "Rządowy projekt ustawy o zmianie ustawy o lasach", "type": "BILL", "urgency": None,
        "closed": False, "description": "projekt dotyczy lasów. Inne zdanie.",
        "stages": [stage("2026-10-01", "Projekt wpłynął do Sejmu"),
                   stage("2026-10-02", "Skierowano do I czytania w komisjach"),
                   stage("2026-10-10", "I czytanie w komisjach"),
                   stage("2026-10-10", "Opinia BAS", depth=1),
                   stage("2026-11-05", "II czytanie na posiedzeniu Sejmu", "skierowano ponownie do komisji w celu przedstawienia sprawozdania"),
                   stage("2026-11-06", "III czytanie na posiedzeniu Sejmu", "uchwalono"),
                   stage("2026-11-20", "Stanowisko Senatu"),
                   stage("2026-12-03", "Rozpatrywanie na forum Sejmu stanowiska Senatu", "przyjęto poprawki"),
                   stage("2026-12-04", "Ustawę przekazano Prezydentowi do podpisu"),
                   stage(None, "Uchwalono")]}


def vote(day, n, motion=None, senate=False):
    return {"date": day + "T10:00:00", "votingNumber": n, "motion": motion, "senate": senate, "amendments": []}


def test_stops_votes_and_roads():
    votes = [vote("2026-11-06", 3, ["final"]), vote("2026-12-03", 9, senate=True)]
    r = road.build(PROC, votes, [], [], lambda n: None, today=date(2026, 12, 10))
    keys = [s["key"] for s in r["stops"]]
    assert keys == ["submitted", "referral", "first", "second", "third", "senate", "senate_sejm", "president"]
    third = r["stops"][keys.index("third")]
    assert [v["votingNumber"] for v in third["votes"]] == [3]
    assert [v["votingNumber"] for v in r["stops"][keys.index("senate_sejm")]["votes"]] == [9]
    assert r["stops"][keys.index("second")]["roads"]["taken"] == "back"
    assert r["stops"][keys.index("senate")]["roads"]["taken"] == "amend"
    assert r["state"] == "open" and r["now"] == len(keys) - 1
    assert r["label"] == "U Prezydenta" and r["deadline"] == "2026-12-25"   # 21 days
    assert r["group"] == 4


def test_urgent_deadline_and_signed():
    urgent = {**PROC, "urgency": "URGENT"}
    assert road.build(urgent, [], [], [], lambda n: None)["deadline"] == "2026-12-11"
    signed = {**PROC, "closed": True, "stages": PROC["stages"][:-1] + [stage("2026-12-15", "Prezydent podpisał ustawę")]}
    r = road.build(signed, [], [], [], lambda n: None)
    assert r["state"] == "done" and r["now"] is None and r["label"] == "Podpisana przez Prezydenta"
    assert r["stops"][-2]["roads"]["taken"] == "sign"


def test_names_and_description():
    assert road.short_name(PROC["title"], [], {}) == "Zmiana ustawy o lasach"
    assert road.short_name("Rządowy projekt ustawy o zmianie ustawy o lasach oraz niektórych innych ustaw", [], {}) \
        == "Zmiana ustawy o lasach i innych ustaw"
    assert road.short_name("Poselski projekt ustawy o ochronie zwierząt", [], {}) == "Ustawa o ochronie zwierząt"
    assert road.short_name("x", ["Ochrona lasów"], {"Ochrona lasów": 2}) == "Ochrona lasów"
    assert road.short_name("Poselski projekt ustawy o ochronie zwierząt", ["Upamiętnienie"], {"Upamiętnienie": 120}) \
        == "Ustawa o ochronie zwierząt"
    assert road.description(PROC) == "Projekt dotyczy lasów."


def row(state, html, depth=0):
    return {"state": state, "html": html, "depth": depth}


def test_change_scope():
    small = [row("parent", "art. 5"), row("changed", "termin wynosi <del>14</del><ins>30</ins> dni od dnia doręczenia")]
    v = diffscope.view({"rows": small})
    assert v["scope"] == "small" and "<del>14</del>" in v["snippet"] and "<ins>30</ins>" in v["snippet"]
    added = [row("added", " ".join(["słowo"] * 45))]
    assert diffscope.view({"rows": added})["scope"] == "medium"   # nothing on the "before" side
    large = added + [row("removed", "stare brzmienie")]
    v = diffscope.view({"rows": large})
    assert v["scope"] == "large" and "<ins>" in v["after"] and "<del>" in v["before"]
    medium = [row("changed", "a <del>b c d e f g h i j k l m n o</del><ins>p</ins> q")]
    assert diffscope.view({"rows": medium})["scope"] == "medium"


def test_states_after_the_sejm():
    # passed by the Sejm: the API closes the process, the road goes on to the Senate
    passed = {**PROC, "closed": "2026-11-06", "stages": PROC["stages"][:6]}
    r = road.build(passed, [], [], [], lambda n: None)
    assert r["state"] == "open" and r["label"] == "Uchwalona przez Sejm"
    # the Sejm rejected the Senate's amendments: the law goes on
    kept = {**PROC, "stages": PROC["stages"][:7] + [stage("2026-12-03", "Rozpatrywanie na forum Sejmu stanowiska Senatu", "odrzucono poprawki")]}
    assert road.build(kept, [], [], [], lambda n: None)["state"] == "open"
    rejected = {**PROC, "stages": PROC["stages"][:5] + [stage("2026-11-06", "III czytanie na posiedzeniu Sejmu", "odrzucono")]}
    assert road.build(rejected, [], [], [], lambda n: None)["state"] == "stopped"
    resolution = {**PROC, "type": "DRAFT_RESOLUTION", "closed": "2026-11-05", "stages": PROC["stages"][:5]}
    r = road.build(resolution, [], [], [], lambda n: None)
    assert r["state"] == "done" and r["label"] == "Uchwała podjęta"
