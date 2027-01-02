"""A source that fails keeps its old events for two weeks, then they leave the site."""
import contextlib, datetime, io, os, sys, unittest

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

    def test_kept_for_two_weeks(self):
        self.assertEqual(len(build.keep_old("a", [old("2027-02-01")], {"a": "2026-12-28"}, DAY)[1]), 1)

    def test_taken_off_after_two_weeks_and_stays_off(self):
        first, evs = build.keep_old("a", [old("2027-02-01")], {"a": "2026-12-27"}, DAY)
        self.assertEqual((first, evs), ("2026-12-27", None))

    def test_houses_without_a_backup_stay_a_month(self):
        kept = lambda since: build.keep_old("comedycafe", [old("2027-02-01", "comedycafe")], {"comedycafe": since}, DAY)[1]
        self.assertEqual(len(kept("2026-12-12")), 1)
        self.assertIsNone(kept("2026-12-11"))

    def test_a_day_nobody_can_believe_keeps_what_was_there(self):
        ev = lambda t, d="2027-01-12", **x: dict({"s": "a", "v": "Zaal", "c": "talk", "d": d, "t": t}, **x)
        old_ones, new = [ev(f"Old {i}") for i in range(200)], [ev("Next week", "2027-01-19"), ev("Run", ed="2027-03-01")]
        with contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(build.believable("a", new + old_ones, [ev("Real", la=1), ev("Real", s="b")]), new + [ev("Real")])
            self.assertEqual(build.believable("a", new + old_ones, old_ones), new)          # the mistake was on the site already
        self.assertIn("!! a: 200 events at Zaal on 2027-01-12", log.getvalue())

    def test_busy_days_that_are_real_stay(self):
        for evs in ([{"s": "a", "v": "Zaal", "c": "film", "d": "2027-01-12", "t": f"Film {i}"} for i in range(60)],
                    [{"s": "a", "v": f"Club {i}", "c": "club", "d": "2027-01-12", "t": f"Night {i}"} for i in range(60)],
                    [{"s": "a", "v": "Zaal", "c": "talk", "d": "2027-01-12", "t": "Tour", "h": f"{i // 4:02d}:{i % 4 * 15:02d}"} for i in range(60)]):
            self.assertEqual(build.believable("a", evs, []), evs)


if __name__ == "__main__":
    unittest.main()
