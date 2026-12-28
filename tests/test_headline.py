"""A vote's result as a sentence (sejmomat/headline.py)."""
from sejmomat.headline import headline, numbers


def vote(**kw):
    v = {"topic": "", "agenda": "", "amendments": [], "senate": None, "motion": None, "passed": True}
    v.update(kw)
    return v


def test_amendments():
    one = [{"kind": "amendment", "number": 3}]
    assert headline(vote(amendments=one)) == "Sejm przyjął poprawkę 3"
    assert headline(vote(amendments=one, passed=False)) == "Sejm odrzucił poprawkę 3"
    three = [{"kind": "amendment", "number": n} for n in (1, 4, 6)]
    assert headline(vote(amendments=three)) == "Sejm przyjął poprawki 1, 4 i 6"
    assert headline(vote(amendments=[{"kind": "minority", "number": 2}], passed=False)) == "Sejm odrzucił wniosek mniejszości 2"


def test_senate_amendment_is_worded_by_what_happened_to_it():
    a = [{"kind": "amendment", "number": 5}]
    assert headline(vote(amendments=a, senate=True)) == "Sejm odrzucił poprawkę Senatu 5"
    assert headline(vote(amendments=a, senate=True, passed=False)) == "Poprawka Senatu 5 zostaje: Sejm jej nie odrzucił"


def test_mixed_amendments_fall_back_to_the_short_name():
    a = [{"kind": "amendment", "number": 1}, {"kind": "minority", "number": 1}]
    assert headline(vote(amendments=a, topic="poprawka nr 1, wniosek mniejszości nr 1")).startswith("Przyjęto: ")


def test_motions_and_final_votes():
    assert headline(vote(motion=("veto",), passed=False)) == "Weto Prezydenta utrzymane: ustawa upada"
    assert headline(vote(motion=("reject_bill",), passed=False)) == "Sejm nie odrzucił projektu: trafia do dalszych prac"
    final = ("final",)
    assert headline(vote(motion=final, agenda="Sprawozdanie Komisji o rządowym projekcie ustawy o drogach")) == "Sejm uchwalił ustawę"
    assert headline(vote(motion=final, passed=False, agenda="o poselskim projekcie uchwały w sprawie")) == "Sejm nie podjął uchwały"
    assert headline(vote(topic="Wniosek o przerwę – sprawdzenie kworum")) == "Sprawdzenie kworum"


def test_english_keeps_the_topic_and_joins_with_and():
    t = {"i": "and", "Przyjęto: {what}": "Adopted: {what}"}.get
    tr = lambda s: t(s) or s
    assert numbers([1, 2], tr) == "1 and 2"
    assert headline(vote(topic="Wniosek formalny"), tr, "en") == "Adopted: Wniosek formalny"

