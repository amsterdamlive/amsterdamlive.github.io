import datetime, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build, health

F, Q = health.FAILED, health.QUIET


def history(values, key="venue", why="error 000", last=None):
    """A state built day by day from a list of daily values."""
    st, day = {}, datetime.date(2026, 11, 1)
    for i, v in enumerate(values):
        row = {"n": max(v, 0), "kept": v == F, "empty": v == Q, "final": max(v, 0) or (5 if v == F else 0), "last": last[i] if last else ""}
        health.add_day(st, (day + datetime.timedelta(i)).isoformat(), {key: row}, {key: why} if v == F else {})
    return st


def level(values, key="venue", **kw):
    st = history(values, key, **kw)
    return health.judge(key, st["sources"][key], st["days"])[0]


class Judge(unittest.TestCase):
    def test_every_other_day_is_fine(self): self.assertEqual(level([20, 20, F, 20, F, 21, F]), "ok")
    def test_four_bad_days_need_a_fix(self):
        self.assertEqual(level([20, 20, F, F, F]), "ok")
        self.assertEqual(level([20, 20, F, F, F, F]), "fix")
    def test_page_loads_but_nothing_found(self):
        self.assertEqual(level([20, 20, 0]), "look")
        self.assertEqual(level([20, 20, 0, 0, 0, 0]), "fix")
    def test_small_venue_with_nothing_is_quiet(self): self.assertEqual(level([2, 1, 0, 0, 0, 0, 0]), "small")
    def test_venue_says_it_is_empty(self): self.assertEqual(level([20, F, F, F, F, Q]), "small")
    def test_known_block_is_never_a_problem(self): self.assertEqual(level([60] + [F] * 9, "bellevue"), "known")
    def test_known_source_that_works_again_is_judged_normally(self): self.assertEqual(level([60, F, 61], "bellevue"), "ok")
    def test_never_read(self): self.assertEqual(level([F, F]), "fix")

    def test_frozen_source(self):
        self.assertEqual(level(list(range(60, 28, -1))), "look")                      # only ever counts down
        self.assertEqual(level(list(range(60, 40, -1)) + list(range(45, 33, -1))), "ok")   # went up once

    def test_same_count_but_later_last_date_is_new(self):
        days = [f"2027-01-{i + 1:02d}" for i in range(31)]
        self.assertEqual(level([9] * 31, last=days), "ok")
        self.assertEqual(level([9] * 31), "look")

    def test_weekly_cinema_rhythm_is_not_a_drop(self):
        week = [500, 440, 370, 330, 290, 240, 190]
        self.assertEqual(level(week * 3), "ok")
        self.assertEqual(level(week * 3 + [60]), "look")


class Days(unittest.TestCase):
    def test_best_refresh_of_the_day_counts(self):
        st = {}
        for v in ({"n": 30, "kept": False}, {"n": 28, "kept": True}): health.add_day(st, "2026-12-01", {"a": v})
        self.assertEqual(st["sources"]["a"]["h"], [30]); self.assertEqual(st["days"], ["2026-12-01"])

    def test_history_stays_aligned_and_short(self):
        st = history([5] * (health.KEEP + 9))
        health.add_day(st, "2027-06-01", {"venue": {"n": 5}, "newcomer": {"n": 1}})
        self.assertEqual(len(st["days"]), health.KEEP)
        self.assertTrue(all(len(s["h"]) == health.KEEP for s in st["sources"].values()))
        self.assertEqual(set(st["site"]), set(st["days"]))

    def test_removed_source_disappears_after_a_week(self):
        st = history([5, 5])
        for i in range(8): health.add_day(st, f"2026-12-{i + 1:02d}", {"other": {"n": 1}})
        self.assertNotIn("venue", st["sources"])

    def test_warnings_keep_their_first_day_and_end(self):
        st = {}
        log = "x\n  !! translation stopped (Cannot use something); the rest stay\n"
        self.assertEqual(health.warnings_from(log), ["translation stopped"])
        for d in ("2026-12-01", "2026-12-02"): health.add_day(st, d, {}, warnings=health.warnings_from(log))
        self.assertIn("since 1 Dec", " ".join(health.site_problems(st)))
        health.add_day(st, "2026-12-03", {})
        self.assertEqual(health.site_problems(st), [])

    def test_site_number_far_under_normal(self):
        st = {}
        for i in range(8): health.add_day(st, f"2026-12-{i + 1:02d}", {}, site={"events": 10000, "priced": 6000})
        health.add_day(st, "2026-12-09", {}, site={"events": 9900, "priced": 900})
        self.assertEqual(health.site_problems(st), ["900 events with a price, usually about 6000"])


class Guards(unittest.TestCase):
    today = datetime.date(2026, 12, 1)
    def test_half_empty_site_is_stopped(self):
        old = [{"d": "2026-12-05"}] * 1000
        with self.assertRaises(SystemExit): build.check_size([{}] * 499, old, self.today)
        build.check_size([{}] * 501, old, self.today)
    def test_past_events_do_not_count(self): build.check_size([{}] * 400, [{"d": "2026-11-05"}] * 9000 + [{"d": "2026-12-05"}] * 600, self.today)


if __name__ == "__main__":
    unittest.main()
