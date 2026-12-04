import json
import tempfile
import unittest
from pathlib import Path

from sejmomat import factions

DATA = {"checked": "2026-12-04", "clubs": {"Lewica": {"rest": "pozostali", "factions": [
    {"key": "sld", "name": "ex-SLD", "about": "", "source": "", "members": [1, 2, 3]},
    {"key": "wiosna", "name": "ex-Wiosna", "about": "", "source": "", "members": [4, 5]}]}}}


def vote(n, ballots, topic="głosowanie nad całością projektu"):
    return {"sitting": 1, "votingNumber": n, "date": f"2026-01-01T10:{n:02d}:00", "title": "t", "topic": topic,
            "majorityType": "SIMPLE_MAJORITY", "majorityVotes": 0, "yes": 5, "no": 2, "abstain": 0,
            "ballots": ballots}


class Factions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(DATA, self.tmp); self.tmp.close()
        self.data = factions.load(self.tmp.name)

    def tearDown(self):
        Path(self.tmp.name).unlink()

    def test_faction_only_with_its_club(self):
        self.assertEqual(factions.faction(self.data, 1, "Lewica"), "sld")
        self.assertIsNone(factions.faction(self.data, 1, "KO"))    # left the club: not counted with it
        self.assertIsNone(factions.faction(self.data, 9, "Lewica"))

    def test_apart_against_rest_including_other_factions(self):
        # ex-Wiosna against, the rest (ex-SLD and MPs 6-8) for: Wiosna apart, SLD with the rest
        rows = {r["key"]: r for r in factions.cohesion([vote(1, {"Lewica": {"Y": [1, 2, 3, 6, 7, 8], "N": [4, 5]}})], self.data)}
        self.assertEqual((rows["wiosna"]["votes"], rows["wiosna"]["apart"]), (1, 1))
        self.assertEqual((rows["sld"]["votes"], rows["sld"]["apart"]), (1, 0))
        self.assertEqual(rows["wiosna"]["examples"][0]["faction"], "N")

    def test_too_few_voters_or_tie_left_out(self):
        rows = {r["key"]: r for r in factions.cohesion([
            vote(1, {"Lewica": {"Y": [1, 2, 3, 6, 7, 8], "N": [4]}}),       # one of ex-Wiosna voted
            vote(2, {"Lewica": {"Y": [1, 2, 3, 6, 7, 8, 4], "N": [5]}}),    # ex-Wiosna tied 1:1
        ], self.data)}
        self.assertEqual(rows["wiosna"]["votes"], 0)
        self.assertEqual(rows["sld"]["votes"], 2)

    def test_quorum_check_ignored(self):
        rows = {r["key"]: r for r in factions.cohesion([vote(1, {"Lewica": {"Y": [1, 2], "N": [4, 5]}}, topic="Głosowanie kworum")], self.data)}
        self.assertEqual(rows["sld"]["votes"], 0)

    def test_real_file_ids_unique(self):
        real = json.loads(factions.FILE.read_text(encoding="utf-8"))
        ids = [mp for c in real["clubs"].values() for f in c["factions"] for mp in f["members"]]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
