"""What a committee's meetings list says about each meeting (committees.kind_of and friends, build._meeting_kind,
_stack_marks, _committee_lists): the kind and subject of a row, the print, the grouping by bill, the axis of changes."""
from datetime import date

from sejmomat import committees
from sejmomat.build import _committee_lists, _meeting_kind, _stack_marks


def test_kind_of_reads_how_the_item_begins():
    assert committees.kind_of("Pierwsze czytanie poselskiego projektu ustawy o zmianie ustawy o X (druk nr 2675).")[0] == "first_reading"
    assert committees.kind_of("Rozpatrzenie poprawek zgłoszonych w czasie drugiego czytania do projektu ustawy o X")[0] == "amendments"
    assert committees.kind_of("Rozpatrzenie wniosku i poprawki zgłoszonych w czasie drugiego czytania do projektu ustawy")[0] == "amendments"
    assert committees.kind_of("Rozpatrzenie uchwały Senatu w sprawie ustawy o X")[0] == "senate"
    assert committees.kind_of("Rozpatrzenie i zaopiniowanie poselskiego wniosku o wyrażenie wotum nieufności")[0] == "opinion"
    assert committees.kind_of("Zaopiniowanie kandydatury na stanowisko Konsula")[0] == "opinion"
    assert committees.kind_of("Rozpatrzenie rządowego projektu ustawy o zmianie ustawy o Y")[0] == "bill"
    assert committees.kind_of("Rozpatrzenie projektu dezyderatu w sprawie Z")[0] == "desideratum"
    assert committees.kind_of("Rozpatrzenie sprawozdania Podkomisji nadzwyczajnej o rządowym projekcie ustawy")[0] == "report"
    assert committees.kind_of("Wybór Prezydium Komisji.")[0] == "presidium"
    assert committees.kind_of("Przesłuchanie świadka nr 3")[0] == "hearing"
    # a kind no rule knows shows no label and keeps its words
    assert committees.kind_of("Prezentacja zaktualizowanych danych") == ("other", "Prezentacja zaktualizowanych danych")
    assert committees.kind_of("") == ("other", "")


def test_the_subject_drops_only_the_words_that_name_the_kind():
    assert committees.kind_of("Rozpatrzenie informacji na temat wykonywania ustawy")[1] == "Na temat wykonywania ustawy"
    assert committees.kind_of('Informacja Ministra Zdrowia o stanie szpitali')[1] == "Ministra Zdrowia o stanie szpitali"
    # the other kinds keep the whole item
    text = "Rozpatrzenie projektu dezyderatu w sprawie Z"
    assert committees.kind_of(text)[1] == text
    assert set(committees.KIND_LABEL) == {k for k, *_ in committees.KINDS} | {"other"}


def test_bill_kind_and_print():
    assert committees.bill_kind("Poselski projekt ustawy o zmianie ustawy") == "Poselski"
    assert committees.bill_kind("Rządowy projekt ustawy o X") == "Rządowy"
    assert committees.bill_kind("Projekt ustawy o X") == ""
    assert committees.first_print("Pierwsze czytanie … (druk nr 2675).") == "2675"
    assert committees.first_print("… (druki nr: 270, 271 i 273)") == "270"
    assert committees.first_print("Sprawy bieżące.") == ""


def test_a_meeting_on_a_bill_is_named_by_the_bill():
    bills = {"2675": {"title": "Poselski projekt ustawy o zmianie ustawy o X", "name": "Zmiana ustawy o X"}}
    m = {"first": "Pierwsze czytanie poselskiego projektu ustawy o zmianie ustawy o X", "bill_lines": {"2675": "…"}}
    _meeting_kind(m, bills)
    assert (m["kind"], m["subject"], m["druk"]) == ("first_reading", "Poselski projekt: Zmiana ustawy o X", "2675")
    # an information item names no bill even if its line quotes a print; the print is the one the item names
    m = {"first": "Informacja o realizacji (druk nr 99)", "bill_lines": {"2675": "…"}}
    _meeting_kind(m, bills)
    assert (m["kind"], m["subject"], m["druk"]) == ("information", "O realizacji (druk nr 99)", "99")


def test_marks_move_a_row_out_for_each_close_one():
    marks = [{"x": 0.50, "side": "add", "name": "A B"}, {"x": 0.52, "side": "add", "name": "C D"},
             {"x": 0.51, "side": "drop", "name": "E F"}, {"x": 0.90, "side": "add", "name": "G H"}]
    _stack_marks(marks)
    rows = {m["name"]: m["row"] for m in marks}
    assert rows == {"A B": 0, "C D": 1, "E F": 0, "G H": 0}
    assert marks[0]["surname"] == "B"


def _meeting(num, day, *roots):
    return {"num": num, "date": day, "kind": "other", "bill_lines": {r: "" for r in roots}}


def test_held_meetings_group_by_the_bill_of_their_first_item():
    b1, b2 = {"root": "1", "title": "Poselski projekt ustawy o A", "name": "A"}, {"root": "2", "title": "Rządowy projekt ustawy o B", "name": "B"}
    held = [_meeting(5, "2026-03-02", "2"), _meeting(4, "2026-02-01"), _meeting(3, "2025-12-05", "1", "2"), _meeting(2, "2025-12-01", "1"), _meeting(1, "2024-11-20")]
    c = {"held": held, "planned": [_meeting(6, "2026-12-30")], "bills": [(b1, 2), (b2, 2)]}
    _committee_lists(c, date(2023, 11, 13), date(2026, 12, 24))
    assert [(g["bill"]["root"], [m["num"] for m in g["meetings"]]) for g in c["cases"]] == [("2", [5]), ("1", [3, 2])]
    assert [m["num"] for m in c["rest"]] == [4, 1]
    assert (c["cases"][1]["first"], c["cases"][1]["last"], c["cases"][1]["who"]) == ("2025-12-01", "2025-12-05", "Poselski")
    assert c["years"] == [("2026", 2), ("2025", 2), ("2024", 1)]
    assert c["kinds"] == [("other", 5)]
    assert (c["last"]["num"], c["next"]["num"]) == (5, 6)
    # the months of the term, from the one it began in to the current one; the busiest marked
    assert c["activity"][0] == (2023, 11, 0) and c["activity"][-1] == (2026, 12, 0)
    assert (2025, 12, 2) in c["activity"] and c["activity_peak"] == (2025, 12, 2)
