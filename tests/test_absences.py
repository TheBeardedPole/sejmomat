"""sejmomat/absences.py: who did not vote (away, or in the hall) and the votes they would have turned."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import absences as ab  # noqa: E402


def vote(n, minute, ballots, kind="SIMPLE_MAJORITY", need=None):
    y = sum(len(b.get("Y", [])) for b in ballots.values())
    no = sum(len(b.get("N", [])) for b in ballots.values())
    a = sum(len(b.get("A", [])) for b in ballots.values())
    return {"sitting": 1, "votingNumber": n, "date": f"2026-12-03T12:{minute:02d}:00", "ballots": ballots,
            "yes": y, "no": no, "abstain": a, "majorityType": kind, "majorityVotes": need or (no + 1)}


class Classify(unittest.TestCase):
    def test_in_the_hall_needs_votes_on_both_sides(self):
        votes = [vote(1, 0, {"A": {"Y": [1, 2]}}), vote(2, 5, {"A": {"Y": [1], "X": [2, 3]}}),
                 vote(3, 9, {"A": {"Y": [2], "X": [1, 3]}})]
        got = ab.classify(votes)
        self.assertEqual(got[(1, 2)], {2: "hall", 3: "absent"})   # 2 voted at 12:00 and 12:09
        self.assertEqual(got[(1, 3)], {1: "absent", 3: "absent"})  # 1 voted before only: may have left


class Decided(unittest.TestCase):
    def test_absent_club_would_have_turned_it(self):
        # passed 3:2; club B (against) had two away: with them, 3:4
        v = vote(1, 0, {"A": {"Y": [1, 2, 3]}, "B": {"N": [4, 5], "X": [6, 7]}})
        (d,) = ab.decided([v])
        self.assertEqual((d["kind"], d["actual"], d["if"], d["mps"]), ("absent", True, (3, 4, 0), [6, 7]))

    def test_absent_on_the_winning_side_decided_nothing(self):
        v = vote(1, 0, {"A": {"Y": [1, 2, 3], "X": [8]}, "B": {"N": [4, 5]}})
        self.assertEqual(ab.decided([v]), [])

    def test_independents_must_not_matter(self):
        # 3:2 with two independents away: they could go either way, so nothing is certain
        v = vote(1, 0, {"A": {"Y": [1, 2, 3]}, "B": {"N": [4, 5]}, "niez.": {"X": [6, 7]}})
        self.assertEqual(ab.decided([v]), [])

    def test_absolute_majority_counts_abstentions_against(self):
        # 4 for, 2 against, 1 abstaining: passes (4 > 3); club C abstaining, two away: 4 > 5 fails
        v = vote(1, 0, {"A": {"Y": [1, 2, 3, 4]}, "B": {"N": [5, 6]}, "C": {"A": [7], "X": [8, 9]}},
                 kind="ABSOLUTE_MAJORITY", need=4)
        (d,) = ab.decided([v])
        self.assertEqual((d["actual"], d["if"]), (True, (4, 2, 3)))

    def test_rules_match_the_sejm_threshold(self):
        for y, n, a, kind, need in [(5, 4, 0, "SIMPLE_MAJORITY", 5), (5, 3, 3, "ABSOLUTE_MAJORITY", 6),
                                    (231, 100, 0, "STATUTORY_MAJORITY", 231)]:
            self.assertEqual(ab.passed(y, n, a, kind, need), y >= need)


if __name__ == "__main__":
    unittest.main()
