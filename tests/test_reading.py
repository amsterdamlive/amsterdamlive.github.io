"""One visit per page, one pace per site and a time limit per step (reading.py), and the steps that use it."""
import datetime, os, sys, tempfile, threading, time, unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "parsers")]
import blurbs, build, fetch, pageprices, reading

TODAY = datetime.date(2026, 12, 24)
PAGE = '<meta property="og:description" content="A long evening of songs from all over the world, with food.">'


class Reading(unittest.TestCase):
    def setUp(self):
        reading._pages.clear(); reading._sites.clear()
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.addCleanup(reading._pages.clear)

    def test_a_page_is_visited_once(self):
        asked = []
        ask = lambda: asked.append(1) or "text é"
        self.assertEqual([reading.page("https://a.nl/1", ask) for _ in range(3)], ["text é"] * 3)
        self.assertEqual(len(asked), 1)

    def test_a_failed_page_is_not_kept(self):
        self.assertIsNone(reading.page("https://a.nl/1", lambda: None, gap=0))
        self.assertFalse(reading.known("https://a.nl/1"))
        with self.assertRaises(RuntimeError): reading.page("https://a.nl/1", mock.Mock(side_effect=RuntimeError), gap=0)
        self.assertEqual(reading.page("https://a.nl/1", lambda: "back", gap=0), "back")

    def test_one_at_a_time_per_site_also_from_two_steps(self):
        busy, most, at = [0], [0], []
        def ask():
            busy[0] += 1; most[0] = max(most[0], busy[0]); at.append(time.monotonic()); time.sleep(.02); busy[0] -= 1
            return "x"
        ts = [threading.Thread(target=reading.page, args=(f"https://a.nl/{i}", ask, .05)) for i in range(4)]
        for t in ts: t.start()
        for t in ts: t.join()
        self.assertEqual(most[0], 1)
        self.assertTrue(all(b - a >= .06 for a, b in zip(at, at[1:])))

    def test_descriptions_stop_in_time_and_use_pages_already_read(self):
        evs = [{"t": f"Night {i}", "d": "2026-12-26", "c": "music", "s": "x", "u": f"https://a{i}.nl/"} for i in range(3)]
        path = os.path.join(self.tmp.name, "b.json")
        with mock.patch.object(reading, "end", lambda step: time.monotonic() - 1):
            self.assertEqual(blurbs.fill(evs, TODAY, path, lambda u: PAGE)["read"], 0)
        reading.keep("https://a1.nl/", PAGE)
        with mock.patch.object(blurbs, "HOST_MAX", 0), mock.patch.object(blurbs, "ask", mock.Mock(side_effect=AssertionError)):
            self.assertEqual(blurbs.fill(evs, TODAY, path)["read"], 1)      # no room for new visits, but this one costs none
        self.assertTrue(evs[1]["x"].startswith("A long evening"))

    def test_offbeat_prices_wait_for_the_merge(self):
        e = {"t": "Dinner", "d": "2026-12-26", "c": "food", "s": "offbeat", "u": "https://offbeat.amsterdam/event/dinner"}
        with mock.patch.object(pageprices, "CACHE", os.path.join(self.tmp.name, "p.json")):
            with mock.patch.object(pageprices, "_get_pages", mock.Mock(side_effect=AssertionError)): pageprices.fill([e], TODAY)
            st = pageprices.fill_own([e], TODAY, 500, get=lambda u: "<p>The suggested donation makes it possible</p>")
            self.assertEqual((e["p"], st["offbeat"]), ("Donation", 1))

    def test_a_step_that_fails_does_not_stop_the_others(self):
        done = []
        def bad(): raise ValueError("no")
        with mock.patch("builtins.print"): build.side_by_side(bad, lambda: done.append(1))
        self.assertEqual(done, [1])

    def test_slow_sources_start_first(self):
        jobs = [("quick", None), ("new", None), ("slow", None)]
        self.assertEqual([k for k, _ in fetch.longest_first(jobs, {"quick": 2, "slow": 300})], ["slow", "new", "quick"])


if __name__ == "__main__":
    unittest.main()
