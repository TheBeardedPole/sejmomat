"""sejmomat/social.py: a post per law decided (bill_posts, bill_caption, due_bills)."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import social  # noqa: E402

CLUBS = {"KO": {"Y": 150, "N": 0, "A": 0, "line": "Y"}, "PiS": {"Y": 0, "N": 130, "A": 5, "line": "N"},
         "Lewica": {"Y": 20, "N": 0, "A": 0, "line": "Y"}}


def vote(n, minute, motion=None, amendments=(), passed=True, senate=False, outcome="adopted", topic=None):
    return {"votingNumber": n, "date": f"2026-12-03T12:{minute:02d}:00", "sitting": 70, "bill": "3278",
            "agenda": "Sprawozdanie Komisji o rządowym projekcie ustawy o systemie oświaty", "motion": motion,
            "amendments": list(amendments), "passed": passed, "senate": senate, "outcome_class": outcome,
            "topic": topic, "proposer": {"label": "KO"} if amendments else None,
            "yes": 170, "no": 130, "abstain": 5, "clubs": CLUBS}


CTX = {"bill_by_root": {"3278": {"title": "Rządowy projekt ustawy o zmianie ustawy o systemie oświaty"}}}


class BillPosts(unittest.TestCase):
    def test_passed_with_amendments(self):
        votes = [vote(1, 0, amendments=[{"number": 1}], topic="poprawka 1"),
                 vote(2, 1, amendments=[{"number": 2}], outcome="rejected", topic="poprawka 2"),
                 vote(3, 2, motion=["final", "", ("", "")])]
        (b,) = social.bill_posts(CTX, votes)
        self.assertEqual((b["result"], b["key"], b["amendmentVotes"], b["amendmentVotesAdopted"]), ("passed", "70-3", 2, 1))
        self.assertEqual(b["adopted"], [{"what": "poprawka 1", "by": "KO"}])
        self.assertTrue(b["caption"].startswith("✅ #Sejm uchwalił ustawę: zmiana ustawy o systemie oświaty"))
        self.assertIn("✏️ Poprawki: przyjęte 1 z 2", b["caption"])
        self.assertEqual(len(b["alts"]), 2)

    def test_no_post_before_the_vote_on_the_whole(self):
        self.assertEqual(social.bill_posts(CTX, [vote(1, 0, amendments=[{"number": 1}])]), [])

    def test_senate_run_without_a_final_vote(self):
        (b,) = social.bill_posts(CTX, [vote(1, 0, amendments=[{"number": 1}], senate=True)])
        self.assertEqual((b["result"], b["clubs"], b["yes"]), ("senate", [], None))

    def test_resolutions_left_out(self):
        ctx = {"bill_by_root": {"3278": {"title": "Poselski projekt uchwały w sprawie upamiętnienia X"}}}
        self.assertEqual(social.bill_posts(ctx, [vote(1, 0, motion=["final", "", ("", "")])]), [])

    def test_caption_fits_with_a_very_long_title(self):
        ctx = {"bill_by_root": {"3278": {"title": "Rządowy projekt ustawy o zmianie ustawy " + "o czymś bardzo długim " * 20}}}
        (b,) = social.bill_posts(ctx, [vote(1, 0, motion=["final", "", ("", "")])])
        self.assertLessEqual(social.weight(b["caption"]), social.LIMIT)
        self.assertIn("🗳️ 170 za, 130 przeciw, 5 wstrz.", b["caption"])


class Reversed(unittest.TestCase):
    def test_first_reading_rejection_says_za_odrzuceniem(self):
        (b,) = social.bill_posts(CTX, [vote(1, 0, motion=["reject_bill", "", ("", "")])])
        self.assertEqual((b["result"], b["yesWord"]), ("rejected_first", "za odrzuceniem"))
        self.assertIn("🗳️ 170 za odrzuceniem, 130 przeciw, 5 wstrz.", b["caption"])
        self.assertIn("Za odrzuceniem: KO, Lewica", b["caption"])
        self.assertIn("170 za odrzuceniem", b["alts"][0])

    def test_veto_and_senate_motion(self):
        (b,) = social.bill_posts(CTX, [vote(1, 0, motion=["veto", "", ("", "")], passed=False)])
        self.assertEqual((b["result"], b["yesWord"]), ("veto_upheld", "za odrzuceniem weta"))
        self.assertTrue(b["caption"].startswith("❌ Weto Prezydenta utrzymane"))
        (c,) = social.bill_posts(CTX, [vote(1, 0, motion=["reject_senate", "", ("", "")])])
        self.assertEqual(c["result"], "senate_kept")

    def test_vote_on_the_whole_keeps_plain_za(self):
        (b,) = social.bill_posts(CTX, [vote(1, 0, motion=["final", "", ("", "")])])
        self.assertEqual(b["yesWord"], "za")


class Due(unittest.TestCase):
    def test_waits_for_the_run_to_end_and_posts_once(self):
        (b,) = social.bill_posts(CTX, [vote(1, 0, motion=["final", "", ("", "")])])
        day = [{"day": "2026-12-03", "bills": [b]}]
        at = lambda h, m: datetime(2026, 12, 3, h, m, tzinfo=social.WARSAW)
        self.assertEqual(social.due_bills(day, {}, at(12, 20)), [])
        self.assertEqual(social.due_bills(day, {}, at(12, 31)), [b])
        self.assertEqual(social.due_bills(day, {"bill:70-1": "id"}, at(13, 0)), [])
        self.assertEqual(social.due_bills(day, {}, datetime(2026, 12, 9, 12, tzinfo=social.WARSAW)), [])   # too old


if __name__ == "__main__":
    unittest.main()
