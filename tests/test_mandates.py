import json
import unittest

from sejmomat import mandates
from sejmomat.config import DATA


class Seats(unittest.TestCase):
    """Who took whose seat, checked against Polish Wikipedia's list of this term's MPs ("Zmiany w składzie",
    11 December 2026): all 39 pairs agreed then."""

    @classmethod
    def setUpClass(cls):
        cls.mps = json.loads((DATA / "mps.json").read_text(encoding="utf-8"))
        cls.name = {m["id"]: m["firstLastName"] for m in cls.mps}
        cls.pairs = {cls.name[new]: cls.name[old] for new, old in mandates.pairs(cls.mps).items()}

    def test_every_vacancy_filled(self):
        self.assertEqual(len(self.pairs), sum(1 for m in self.mps if m.get("mandateExpiryDate") and not m["active"]))

    def test_same_list_same_constituency(self):
        for new, old in [("Bożena Borowiec", "Łukasz Litewka"), ("Monika Pawłowska", "Mariusz Kamiński"),
                         ("Dominik Jaśkowiec", "Aleksander Miszalski"), ("Michał Połuboczek", "Grzegorz Braun")]:
            self.assertEqual(self.pairs[new], old)

    def test_vacancies_of_one_day(self):
        # Wąsik's seat stayed vacant until after the European election: dates alone cannot tell
        self.assertEqual(self.pairs["Wioletta Maria Kulpa"], "Maciej Wąsik")
        self.assertEqual(self.pairs["Rafał Romanowski"], "Jacek Ozdoba")
        self.assertEqual(self.pairs["Jerzy Meysztowicz"], "Jagna Marczułajtis-Walczak")
        self.assertEqual(self.pairs["Aleksandra Kot"], "Bartłomiej Sienkiewicz")

    def test_reasons(self):
        by = {m["firstLastName"]: m for m in self.mps}
        self.assertTrue(mandates.deceased(by["Łukasz Litewka"]))
        self.assertEqual(mandates.reason(by["Izabela Katarzyna Mrzygłocka"]), "Zmarła")
        self.assertEqual(mandates.reason(by["Maciej Wąsik"]), "Utrata prawa wybieralności")
        self.assertFalse(mandates.deceased(by["Maciej Wąsik"]))


if __name__ == "__main__":
    unittest.main()
