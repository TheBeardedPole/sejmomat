"""sejmomat/posts.py: the MPs from A to Z on X (due_today, schedule, post)."""
import json
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sejmomat import posts, social  # noqa: E402
from sejmomat.posts import SERIES_END, SERIES_START, due_today, schedule  # noqa: E402


class Schedule(unittest.TestCase):
    def test_spread_evenly_to_the_last_day(self):
        plan = schedule(0, list(range(460)), SERIES_START, SERIES_END + timedelta(days=5))
        days = [d for d, ids in plan.items() if ids]
        self.assertEqual(sum(len(ids) for ids in plan.values()), 460)
        self.assertEqual((days[0], days[-1]), (SERIES_START, SERIES_END))
        self.assertEqual(set(Counter(len(ids) for d, ids in plan.items() if d <= SERIES_END)), {1, 2})
        self.assertEqual([len(plan[SERIES_START + timedelta(days=k)]) for k in range(6)], [1, 2, 1, 2, 1, 2])

    def test_nothing_outside_the_series(self):
        self.assertEqual(due_today(0, 460, SERIES_START - timedelta(days=1)), 0)
        self.assertEqual(due_today(0, 5, SERIES_END + timedelta(days=1)), 0)
        self.assertEqual(due_today(460, 0, SERIES_START + timedelta(days=9)), 0)

    def test_missed_days_made_up_at_most_three_a_day(self):
        day = SERIES_START + timedelta(days=20)
        on_time = sum(len(v) for v in schedule(0, list(range(460)), SERIES_START, day - timedelta(days=1)).values())
        self.assertEqual(due_today(on_time - 4, 460 - on_time + 4, day), 3)

    def test_a_departed_mp_shrinks_the_series(self):
        # MPs who left are not in the queue: the line is drawn through what is left
        plan = schedule(0, list(range(450)), SERIES_START, SERIES_END)
        self.assertEqual(sum(len(v) for v in plan.values()), 450)


def row(i, active=True):
    return {"mp": {"id": i, "active": active, "firstLastName": f"Poseł {i}"}}


class Post(unittest.TestCase):
    def run_post(self, now, state, rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "social.json"
            path.write_text(json.dumps(state))
            fn = mock.Mock(side_effect=lambda text, png, alt, size, env: f"id-{text}")
            img = mock.Mock(width=1200, height=1500)
            with mock.patch.object(social, "STATE", path), \
                 mock.patch.dict(social.PLATFORMS, {"x": (("X_CLIENT_ID",), fn)}, clear=True), \
                 mock.patch("sejmomat.build.build_context", return_value={"mp_rows": rows}), \
                 mock.patch.object(posts, "order", return_value=[r["mp"]["id"] for r in rows]), \
                 mock.patch.object(posts, "mp_post", side_effect=lambda r, place, total: (f"{place}/{total}", "alt")), \
                 mock.patch.object(posts, "photo", return_value=None), \
                 mock.patch("sejmomat.card.mp_term", return_value=img), \
                 mock.patch.object(posts, "_png", return_value=b"png"), \
                 mock.patch.object(posts.time, "sleep"):
                ok = posts.post(env={"X_CLIENT_ID": "k"}, now=now)
            return ok, fn, json.loads(path.read_text())

    def test_two_mp_day_split_over_two_runs(self):
        rows = [row(i) for i in range(1, 461)]
        day = SERIES_START + timedelta(days=1)   # a two-MP day, one posted the day before
        state = {"x": {"mp:1": "id-1/460"}, "adoz": {"1": SERIES_START.isoformat()}}
        ok, fn, state = self.run_post(datetime.combine(day, datetime.min.time()).replace(hour=11, tzinfo=social.WARSAW), state, rows)
        self.assertTrue(ok)
        self.assertEqual([c.args[0] for c in fn.call_args_list], ["2/460"])
        ok, fn, state = self.run_post(datetime.combine(day, datetime.min.time()).replace(hour=17, tzinfo=social.WARSAW), state, rows)
        self.assertEqual([c.args[0] for c in fn.call_args_list], ["3/460"])
        self.assertEqual(state["adoz"], {"1": SERIES_START.isoformat(), "2": day.isoformat(), "3": day.isoformat()})
        self.assertEqual(state["x"]["mp:3"], "id-3/460")
        # a third run that day posts nothing more
        ok, fn, _ = self.run_post(datetime.combine(day, datetime.min.time()).replace(hour=20, tzinfo=social.WARSAW), state, rows)
        fn.assert_not_called()

    def test_departed_mp_skipped_number_kept(self):
        rows = [row(1, active=False)] + [row(i) for i in range(2, 461)]
        ok, fn, state = self.run_post(datetime.combine(SERIES_START, datetime.min.time()).replace(hour=17, tzinfo=social.WARSAW), {}, rows)
        self.assertEqual([c.args[0] for c in fn.call_args_list], ["2/460"])

    def test_failed_post_not_recorded(self):
        rows = [row(i) for i in range(1, 461)]
        now = datetime.combine(SERIES_START, datetime.min.time()).replace(hour=17, tzinfo=social.WARSAW)
        fail = mock.Mock(side_effect=RuntimeError("HTTP 503"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "social.json"
            with mock.patch.object(social, "STATE", path), \
                 mock.patch.dict(social.PLATFORMS, {"x": (("X_CLIENT_ID",), fail)}, clear=True), \
                 mock.patch("sejmomat.build.build_context", return_value={"mp_rows": rows}), \
                 mock.patch.object(posts, "order", return_value=list(range(1, 461))), \
                 mock.patch.object(posts, "mp_post", side_effect=lambda r, p, t: (f"{p}/{t}", "alt")), \
                 mock.patch.object(posts, "photo", return_value=None), \
                 mock.patch("sejmomat.card.mp_term", return_value=mock.Mock(width=1, height=1)), \
                 mock.patch.object(posts, "_png", return_value=b"png"):
                self.assertFalse(posts.post(env={"X_CLIENT_ID": "k"}, now=now))
                self.assertEqual(json.loads(path.read_text()).get("adoz"), {})


if __name__ == "__main__":
    unittest.main()
