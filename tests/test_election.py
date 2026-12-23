import json
import unittest
from collections import Counter

from conftest import SAMPLE
from sejmomat import election
from sejmomat.config import DATA

# a constituency of 3 seats with two parties over the threshold, one under, and a coalition
SMALL = {
    "committees": {"A": {"name": "A", "kind": "party"}, "B": {"name": "B", "kind": "party"},
                   "C": {"name": "C", "kind": "party"}, "K": {"name": "K", "kind": "coalition"}},
    "districts": {"1": {"seats": 3, "electorate": 1000, "ballots": 700, "validVotes": 1000,
                        "lists": {"A": 600, "B": 330, "C": 40, "K": 30}}},
    "candidates": {"1": [
        ["A", 1, "NOWAK", "Tomasz Andrzej", 100], ["A", 2, "NOWAK", "Tomasz Piotr", 300], ["A", 3, "KOWAL", "Jan", 200],
        ["B", 1, "WIŚNIEWSKA", "Aleksandra Karolina", 250], ["B", 2, "ZIELIŃSKI", "Piotr", 80],
        ["C", 1, "LIS", "Ewa", 40], ["K", 1, "WRONA", "Adam", 30]]},
}


def mp(i, name, last, district=1):
    return {"id": i, "firstLastName": name, "lastName": last, "districtNum": district}


class Rules(unittest.TestCase):
    def test_threshold_and_dhondt(self):
        nat = election.national(SMALL)
        self.assertTrue(nat["A"][2] and nat["B"][2])
        self.assertFalse(nat["C"][2])          # 4% < 5%
        self.assertFalse(nat["K"][2])          # 3% < 8% for a coalition
        # A 600, 300, 200; B 330, 165: seats A, B, A
        self.assertEqual(election.seats(SMALL), {"1": {"A": 2, "B": 1}})

    def test_seats_go_to_the_most_votes_on_the_list(self):
        self.assertEqual(election.elected(SMALL), {("1", "A", 2), ("1", "A", 3), ("1", "B", 1)})

    def test_names(self):
        # the second given name tells two Tomasz Nowaks apart
        self.assertEqual(election.candidacy(SMALL, mp(1, "Tomasz Piotr Nowak", "Nowak"))[1], 2)
        # a surname changed after the election: one part of the double-barrelled one
        self.assertEqual(election.candidacy(SMALL, mp(2, "Aleksandra Karolina Uznańska-Wiśniewska", "Uznańska-Wiśniewska"))[0], "B")
        # another constituency, another first name: no candidacy
        self.assertIsNone(election.candidacy(SMALL, mp(3, "Jan Kowal", "Kowal", 2)))
        self.assertIsNone(election.candidacy(SMALL, mp(4, "Józef Kowal", "Kowal")))


@unittest.skipUnless((DATA / "election_2023.json").exists(), "no data/election_2023.json")
class Result2023(unittest.TestCase):
    def test_the_result(self):
        data = election.load()
        total = Counter()
        for won in election.seats(data).values():
            total.update(won)
        self.assertEqual(dict(total), {"PiS": 194, "KO": 157, "TD": 65, "NL": 26, "Konf": 18})

    def test_every_mp_with_votes_is_found(self):
        mps = json.loads((SAMPLE / "mps.json").read_text(encoding="utf-8"))
        figures = election.figures(mps)
        for m in mps:
            if m.get("numberOfVotes"):
                self.assertIn(m["id"], figures, m["firstLastName"])
                self.assertEqual(figures[m["id"]]["votes"], m["numberOfVotes"], m["firstLastName"])
        self.assertEqual(sum(f["electedOnNight"] for f in figures.values()), 460)


    def test_districts(self):
        mps = json.loads((SAMPLE / "mps.json").read_text(encoding="utf-8"))
        ds = election.districts(mps)
        self.assertEqual([d["num"] for d in ds], list(range(1, 42)))
        cands = [c for d in ds for l in d["lists"] for c in l["candidates"]]
        self.assertEqual(len(cands), 6333)
        for d in ds:
            self.assertEqual(sum(c["elected"] for l in d["lists"] for c in l["candidates"]), d["seats"])
        self.assertEqual(len({c["mp"]["id"] for c in cands if c["mp"]}), len([m for m in mps if m.get("numberOfVotes")]))

    def test_display_name(self):
        self.assertEqual(election.display_name("GĘSICKA-BIAŁY", "Kinga"), "Kinga Gęsicka-Biały")
        self.assertEqual(election.display_name("CASTAÑEDA TRUJILLO", "Beata"), "Beata Castañeda Trujillo")

if __name__ == "__main__":
    unittest.main()
