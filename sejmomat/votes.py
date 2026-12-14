"""Votes: one place for the codes, the labels, whether a vote passed and what its result means.

A vote's rule is the Sejm's `majorityType`, with `majorityVotes` the votes it needed:

- SIMPLE_MAJORITY: more for than against;
- ABSOLUTE_MAJORITY: more for than against and abstaining together (the Sejm's majorityVotes is
  then half of those voting, plus one);
- the rest (ABSOLUTE_STATUTORY_MAJORITY, MAJORITY_THREE_FIFTHS, STATUTORY_MAJORITY): at least
  majorityVotes for.

This reproduces the Sejm's result for every vote of the term. `static/votes.js` (window.SM_VOTES,
also for Node) has the same rule for the browser; tests/test_votes.py checks the two agree.
Motions where "za" does not mean "for the bill" (MOTIONS) word their result for what was decided.
"""
import re

from .i18n import N_

CODES = ("Y", "N", "A", "X")   # for, against, abstained, did not vote
API_CODE = {"YES": "Y", "NO": "N", "ABSTAIN": "A", "ABSENT": "X"}   # the Sejm API's ballots

LABEL = {"Y": N_("za"), "N": N_("przeciw"), "A": N_("wstrzymał(a) się"), "X": N_("nie głosował(a)")}
LINE_LABEL = {"Y": N_("za"), "N": N_("przeciw"), "A": N_("wstrzymanie się")}   # a club's line
MAJORITY_LABEL = {
    "SIMPLE_MAJORITY": N_("zwykła większość"),
    "ABSOLUTE_MAJORITY": N_("bezwzględna większość"),
    "ABSOLUTE_STATUTORY_MAJORITY": N_("bezwzględna większość ustawowej liczby posłów"),
    "MAJORITY_THREE_FIFTHS": N_("większość 3/5"),
    "STATUTORY_MAJORITY": N_("większość ustawowej liczby posłów"),
}
KIND_LABEL = {"amendment": N_("Poprawka"), "minority": N_("Wniosek mniejszości"), "senate": N_("Poprawka Senatu")}


def passes(y, n, a, kind, need):
    """Whether a vote passes with these numbers (fractions allowed) under its rule."""
    if kind == "SIMPLE_MAJORITY":
        return y > n
    if kind == "ABSOLUTE_MAJORITY":
        return y > n + a
    return y >= need


def margin(y, n, a, kind, need):
    """How far a result is from turning, in votes: positive passes, zero or less fails. Under a
    simple or absolute majority one MP voting the other way moves it by two."""
    if kind == "SIMPLE_MAJORITY":
        return y - n
    if kind == "ABSOLUTE_MAJORITY":
        return y - n - a
    return y - need + 1


def passed(v):
    """Whether a vote (the Sejm's record: yes, no, abstain, majorityType, majorityVotes) passed."""
    return passes(v["yes"], v["no"], v.get("abstain") or 0, v.get("majorityType"), v.get("majorityVotes") or 0)


def surplus(v):
    """Votes for beyond what was needed: 0 passed with none to spare, -1 failed by one."""
    need = v["no"] + 1 if v.get("majorityType") == "SIMPLE_MAJORITY" else (v.get("majorityVotes") or 0)
    return v["yes"] - need


def slug(v):
    """The vote's page name, "S-N" (glosowanie/S-N.html), from a vote (sitting, votingNumber)
    or a (sitting, number) pair."""
    s, num = (v["sitting"], v["votingNumber"]) if isinstance(v, dict) else v
    return f"{s}-{num}"


def url(v, root=""):
    """The address of a vote's page, as templates link it: vote_url(v, root)."""
    return f"{root}glosowanie/{slug(v)}.html"


# Votes on motions where "for" does not mean "for the bill": an explanation
# and outcome wording per kind. Patterns are matched against the lowercased topic.
MOTIONS = [
    ("veto", r"ponown\w* uchwaleni|wniosku o ponowne rozpatrzenie ustawy",
     N_("Głosowanie nad ponownym uchwaleniem ustawy, której Prezydent odmówił podpisania: „za” oznacza odrzucenie weta i przyjęcie ustawy w dotychczasowym brzmieniu. Potrzebna jest większość 3/5 głosów przy obecności co najmniej połowy posłów. W przeciwnym razie ustawa upada."),
     (N_("Weto odrzucone: ustawa uchwalona ponownie"), N_("Weto utrzymane: ustawa upada"))),
    ("reject_info", r"odrzuceni\w* (informacji|sprawozdania|dokumentu)",
     N_("Głosowanie nad wnioskiem o odrzucenie informacji lub sprawozdania: „za” oznacza odrzucenie dokumentu, „przeciw” jego przyjęcie do wiadomości."),
     (N_("Wniosek przyjęty: dokument odrzucony"), N_("Wniosek odrzucony: dokument nie został odrzucony"))),
    ("reject_bill", r"odrzuceni\w*|wniosek o odrzucenie",
     N_("Głosowanie nad wnioskiem o odrzucenie projektu: „za” oznacza odrzucenie projektu i koniec prac nad nim, „przeciw”, że projekt trafia do dalszych prac."),
     (N_("Wniosek przyjęty: projekt odrzucony"), N_("Wniosek odrzucony: projekt trafia do dalszych prac"))),
    ("no_confidence", r"wotum nieufności",
     N_("Głosowanie nad wotum nieufności: „za” oznacza poparcie dla odwołania. Konstruktywne wotum nieufności wobec rządu wymaga większości ustawowej liczby posłów (231 głosów)."),
     (N_("Wotum nieufności uchwalone"), N_("Wotum nieufności nieuchwalone"))),
    ("confidence", r"wotum zaufania",
     N_("Głosowanie nad wotum zaufania: „za” oznacza poparcie dla rządu."),
     (N_("Wotum zaufania udzielone"), N_("Wotum zaufania nieudzielone"))),
    ("skip_committee", r"bez (kierowania|odsyłania)|niezwłoczne przystąpienie|przejście do drugiego czytania",
     N_("Głosowanie nad wnioskiem o przyspieszenie prac: „za” oznacza, że projekt od razu przechodzi do kolejnego etapu bez prac w komisji."),
     (N_("Wniosek przyjęty: bez kierowania do komisji"), N_("Wniosek odrzucony"))),
    ("adjourn", r"wniosek o (przerwę|odroczenie posiedzenia|zamknięcie posiedzenia)",
     N_("Wniosek formalny o przerwę, odroczenie lub zamknięcie posiedzenia: „za” oznacza przerwanie obrad."),
     (N_("Wniosek przyjęty"), N_("Wniosek odrzucony"))),
    ("final", r"całością projektu",
     N_("Głosowanie nad całością projektu: „za” oznacza uchwalenie ustawy lub uchwały w całości. Uchwalona ustawa trafia następnie do Senatu."),
     (N_("Projekt przyjęty"), N_("Projekt odrzucony"))),
]
REJECT_SENATE = ("reject_senate",
                 N_("Senat zaproponował odrzucenie ustawy. „Za” oznacza odrzucenie uchwały Senatu, a więc przyjęcie ustawy; potrzebna jest bezwzględna większość. W przeciwnym razie ustawa upada."),
                 (N_("Uchwała Senatu odrzucona: ustawa przyjęta"), N_("Uchwała Senatu utrzymana: ustawa odrzucona")))


def motion(v):
    """(kind, note, (outcome if passed, outcome if not)) or None. Reads the vote's topic, and the
    model's "amendments" and "senate"."""
    if v["amendments"]:
        return None
    topic = (v.get("topic") or "").lower()
    if v["senate"] and "odrzuc" in topic:
        return REJECT_SENATE
    for kind, pattern, note, outcomes in MOTIONS:
        if re.search(pattern, topic):
            return kind, note, outcomes
    return None


def outcome(v):
    """(the result worded for what was decided, "adopted" | "rejected")."""
    if m := motion(v):
        return (m[2][0], "adopted") if v["passed"] else (m[2][1], "rejected")
    if v["senate"] and v["amendments"]:
        # The Sejm votes on *rejecting* a Senate amendment, which needs an
        # absolute majority; otherwise the amendment stands.
        return (N_("Poprawka Senatu odrzucona"), "rejected") if v["passed"] else (N_("Poprawka Senatu przyjęta"), "adopted")
    if v["amendments"]:
        minority = all(a["kind"] == "minority" for a in v["amendments"])
        plural = len(v["amendments"]) > 1
        yes, no = {
            (False, False): (N_("Poprawka przyjęta"), N_("Poprawka odrzucona")),
            (False, True): (N_("Poprawki przyjęte"), N_("Poprawki odrzucone")),
            (True, False): (N_("Wniosek mniejszości przyjęty"), N_("Wniosek mniejszości odrzucony")),
            (True, True): (N_("Wnioski mniejszości przyjęte"), N_("Wnioski mniejszości odrzucone")),
        }[(minority, plural)]
        return (yes, "adopted") if v["passed"] else (no, "rejected")
    return (N_("Przyjęto"), "adopted") if v["passed"] else (N_("Odrzucono"), "rejected")


def against_recommendation(v):
    """True when the Sejm's decision differs from the committee's recommendation."""
    recs = {a["item"]["recommendation"] for a in v["amendments"] if a["item"] and a["item"]["recommendation"]}
    if len(recs) != 1:
        return False
    adopted = outcome(v)[1] == "adopted"
    return adopted != (recs.pop() == "przyjąć")
