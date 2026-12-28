"""Short names of vote kinds (sejmomat/short_names.py), with the user's choices of 23 December 2026."""
import pytest

from sejmomat.short_names import RULES, short_name

CASES = [
    ("głosowanie nad całością projektu", False, "Całość projektu"),
    ("głosowanie nad całością projektu uchwały", False, "Całość projektu uchwały"),
    ("poprawka nr 3", False, "Poprawka 3"),
    ("poprawki nr 3-4 oraz 7-8", False, "Poprawki 3-4 i 7-8"),
    ("poprawki nr 1-3, 5-6 oraz 8-9", True, "Odrzucenie poprawek Senatu 1-3, 5-6 i 8-9"),
    ("poprawki nr 1 i 4", True, "Odrzucenie poprawek Senatu 1 i 4"),
    ("poprawka 5", True, "Odrzucenie poprawki Senatu 5"),
    ("wnioski mniejszości nr 1 oraz 3", False, "Wnioski mniejszości 1 i 3"),
    ("głosowanie nad przyjęciem wniosku z druku", False, "Wniosek z druku"),
    ("głosowanie nad przyjęciem wniosku z druku nr 3106", False, "Wniosek z druku 3106"),
    ("wniosek o przyjęcie wniosku z druku nr ", False, "Wniosek z druku"),
    ("wniosek o uzupełnienie porządku dziennego", False, "Uzupełnienie porządku"),
    ("głosowanie nad przyjęciem wniosku o uzupełnienie porządku dziennego", False, "Uzupełnienie porządku"),
    ("ustalenie czasów debat", False, "Czas debat"),
    ("Ustalenie czasu debaty", False, "Czas debat"),
    ("głosowanie nad wnioskiem o wyrażenie wotum nieufności wobec Ministra Andrzeja Domańskiego", False, "Wotum nieufności"),
    ("głosowanie nad wnioskiem o odrzucenie informacji", False, "Odrzucenie informacji"),
    ("wniosek o odrzucenie informacji", False, "Odrzucenie informacji"),
    ("głosowanie nad kandydaturą Pana Artura Kotowskiego na stanowisko sędziego Trybunału Konstytucyjnego", False,
     "Wybór Artura Kotowskiego"),
    ("głosowanie nad kandydaturą p. Dominiki Czerniak na stanowisko członka Państwowej Komisji", False,
     "Wybór Dominiki Czerniak"),
    ("Powołanie Pani Karoliny Marii Bućko na członka Państwowej Komisji", False, "Wybór Karoliny Marii Bućko"),
    ("głosowanie nad powołaniem Mateusza Szpytmy na Prezesa Instytutu Pamięci Narodowej", False, "Wybór Mateusza Szpytmy"),
    ("wybór posła Macieja Tomczykiewicza jako oskarżyciela w postępowaniu przed Trybunałem Stanu", False,
     "Wybór Macieja Tomczykiewicza"),
    ("Powołanie Rzecznika Praw Obywatelskich", False, "Powołanie Rzecznika Praw Obywatelskich"),   # nobody named
    ("głosowanie nad wnioskiem o ponowne uchwalenie ustawy w brzmieniu dotychczasowym", False, "Odrzucenie weta"),
    ("głosowanie nad ponownym uchwaleniem ustawy", False, "Odrzucenie weta"),
    ("wniosek o coś zupełnie nowego.", False, "Wniosek o coś zupełnie nowego"),   # unknown: as written, capitalised
]


@pytest.mark.parametrize("topic,senate,short", CASES)
def test_short_name(topic, senate, short):
    assert short_name(topic, senate) == short


def test_every_rule_is_sure():
    assert all(sure for _p, _n, sure in RULES)


def test_english_short_names_come_from_the_catalog():
    from sejmomat.i18n import translator
    t = translator("en")
    assert short_name("poprawki nr 1-3, 5-6 oraz 8-9", True, t) == "Rejection of Senate amendments 1-3, 5-6 and 8-9"
    assert short_name("głosowanie nad całością projektu", False, t) == "Whole bill"
    assert short_name("głosowanie nad kandydaturą Pana Artura Kotowskiego na stanowisko sędziego Trybunału Konstytucyjnego",
                      False, t) == "Election of Artura Kotowskiego"   # the name as the topic writes it
