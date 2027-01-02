"""Six presses of the clock a day: which one reads what."""
import datetime, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parsers"))
import details, fetch, rhythm

DAY = "2027-01-10"


def press(hour, mode="", full=DAY, event="workflow_dispatch", fast=False):
    p = rhythm.plan(event, mode, hour, DAY, full, fast)
    return "+".join(k for k, v in p.items() if v) or "full"


class Rhythm(unittest.TestCase):
    def test_a_normal_day(self):
        self.assertEqual(press(6, "full", full="2027-01-09"), "full")
        self.assertEqual([press(h, m) for h, m in ((9, "quick"), (12, "quick"), (15, "full"), (18, "quick"), (21, "quick"))],
                         ["quick+again", "quick", "quick+tonight", "quick", "quick"])

    def test_a_day_without_a_full_refresh_gets_it_at_the_next_press(self):
        for hour, mode in ((9, "quick"), (15, "full"), (21, "quick")): self.assertEqual(press(hour, mode, full="2027-01-09"), "full")
        self.assertEqual(press(9, "quick", full=""), "full")

    def test_a_push_and_a_press_by_hand(self):
        self.assertEqual(press(15, event="push"), "full")
        self.assertEqual(press(15, event="push", fast=True), "full")           # the design only: refresh.yml downloads nothing then
        self.assertEqual(press(15, "full-now"), "full")

    def test_who_refused(self):
        for s in ("blocked (refused (200))", "blocked (resting until 2027-01-08)", "error bijlmerparktheater: HTTP 403, stopping (not trying to bypass)", "error 403", "blocked (robots.txt says no)"):
            self.assertTrue(rhythm.refused(s), s)
        for s in ("error no answer (curl 28)", "error https://www.perdu.nl/agenda/ answered 000", "error no events", "ok (12k html)", "", None,
                  "error: Page.goto: net::ERR_CONNECTION_REFUSED at https://iisg.amsterdam/nl/events"): self.assertFalse(rhythm.refused(s), s)
        self.assertTrue(rhythm.refused("ok (12k html)", ["<html><title>Just a moment...</title>"]))
        self.assertFalse(rhythm.refused("ok (12k html)", ["<html><title>Agenda</title>"]))

    def test_every_short_agenda_can_be_read(self):
        jobs = {k for k, _ in fetch.extra_jobs({}, datetime.date(2027, 1, 10), set(fetch.QUICK))} | {"radar"}
        self.assertEqual(jobs, fetch.QUICK)
        self.assertEqual([k for k, _ in fetch.cinema_jobs({}, datetime.date(2027, 1, 10)) if fetch.KEYS.get(k, {k}) & {"kriterion", "studiok"}], ["studiok", "cineville"])

    def test_tonight(self):
        ev = lambda u, **x: {"s": "a", "t": u, "d": DAY, "h": "20:00", "c": "music", "u": f"https://{u}.nl/show", **x}
        asked = []
        evs = [ev("a"), ev("begun", h="15:00"), ev("full", so=1), ev("tomorrow", d="2027-01-11"), ev("film", c="film"), ev("nohour", h=None), {**ev("b"), "u": "https://ra.co/events/1"}]
        self.assertEqual(details.tonight(evs, datetime.datetime(2027, 1, 10, 16, 17), get=asked.append), 1)
        self.assertEqual(asked, ["https://a.nl/show"])


if __name__ == "__main__":
    unittest.main()
