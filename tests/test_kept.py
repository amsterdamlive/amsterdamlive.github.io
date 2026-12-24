"""A source that fails keeps its old events for a week, then they leave the site."""
import datetime, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build

DAY = datetime.date(2027, 1, 10)


def old(d, s="a"):
    return {"s": s, "d": d, "t": "x", "la": 1}


class Kept(unittest.TestCase):
    def test_first_failure_starts_the_clock(self):
        first, evs = build.keep_old("a", [old("2027-01-12"), old("2027-01-01"), old("2027-01-12", "b")], {}, DAY)
        self.assertEqual(first, "2027-01-10")
        self.assertEqual(evs, [{"s": "a", "d": "2027-01-12", "t": "x"}])   # own, still to come, pin looked up again

    def test_kept_up_to_six_days(self):
        self.assertEqual(len(build.keep_old("a", [old("2027-02-01")], {"a": "2027-01-04"}, DAY)[1]), 1)

    def test_taken_off_after_a_week_and_stays_off(self):
        first, evs = build.keep_old("a", [old("2027-02-01")], {"a": "2027-01-03"}, DAY)
        self.assertEqual((first, evs), ("2027-01-03", None))

    def test_houses_without_a_backup_stay_a_month(self):
        kept = lambda since: build.keep_old("comedycafe", [old("2027-02-01", "comedycafe")], {"comedycafe": since}, DAY)[1]
        self.assertEqual(len(kept("2026-12-12")), 1)
        self.assertIsNone(kept("2026-12-11"))


if __name__ == "__main__":
    unittest.main()
