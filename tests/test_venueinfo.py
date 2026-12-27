import contextlib, io, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import venueinfo as vi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = """<h2>Opening hours</h2><ul><li><span>Tuesday</span> 9:00 - 17:00</li><li>Wednesday 10:00 - 17:00</li></ul><h2>Location</h2>
<a href="https://tickets.example/">Get tickets</a><a class="b" href="https://museum.example/?a=1&amp;b=2"><span>Visit website</span></a>"""
U = "https://www.iamsterdam.com/en/whats-on/calendar/museums-and-galleries/museums/x"


class Page(unittest.TestCase):
    def test_hours(self):
        h = vi.hours(PAGE)
        self.assertEqual((h["mon"], h["tue"], h["wed"]), ("closed", "09:00-17:00", "10:00-17:00"))

    def test_doubtful_hours_are_dropped(self):
        self.assertEqual(vi.hours("<p>no hours here</p>"), {})
        self.assertEqual(vi.hours(PAGE.replace("Wednesday", "Tuesday")), {})     # two shifts on one day
        self.assertEqual(vi.hours(PAGE.replace("10:00", "0:00")), {})            # a club night cut at midnight

    def test_website(self):
        self.assertEqual(vi.website(PAGE), "https://museum.example/?a=1&b=2")


class Merge(unittest.TestCase):
    def publish(self, events, pages, hours, info):
        with tempfile.TemporaryDirectory() as d:
            for f, x in (("venue_hours.json", hours), ("venues_info.json", info)): json.dump(x, open(os.path.join(d, f), "w"))
            log = io.StringIO()
            with contextlib.redirect_stdout(log): vi.publish(events, pages, d)
            return (*(json.load(open(os.path.join(d, f))) for f in ("venue_hours.json", "venues_info.json")), log.getvalue())

    def test_our_own_entries_win(self):
        ev = [{"v": "Museum X · Hall", "c": "exhibition"}]
        week = dict.fromkeys(vi.WEEK, "10:00-17:00")
        h, i, log = self.publish(ev, {"Museum X": {"u": U, "h": week, "site": "https://b.example/"}},
                                 {"Museum X": {"mon": "closed"}}, {"Museum X": {"text": "A museum.", "url": "https://a.example/"}})
        self.assertEqual(h["Museum X"], {"mon": "closed"})
        self.assertEqual(i["Museum X"]["url"], "https://a.example/")
        self.assertIn("Museum X (mon closed / 10:00-17:00)", log)

    def test_gaps_are_filled(self):
        week = dict.fromkeys(vi.WEEK, "10:00-17:00")
        pages = {"Museum X": {"u": U, "h": week, "site": "https://b.example/"}, "Club Y": {"u": "https://www.iamsterdam.com/clubbing/y", "h": week}}
        h, i, _ = self.publish([{"v": "Museum X"}, {"v": "Club Y"}], pages, {}, {"Museum X": {"text": "A museum."}})
        self.assertEqual(h["Museum X"]["src"], U)
        self.assertNotIn("Club Y", h)                                            # no walk-in place
        self.assertEqual(i["Museum X"], {"text": "A museum.", "url": "https://b.example/"})

    def test_one_entry_for_every_spelling(self):
        ev = [{"v": v} for v in ("theater de krakeling", "Theater De Krakeling Amsterdam")] + [{"v": "New Place"}] * 10
        _, i, log = self.publish(ev, {}, {}, {"Theater De Krakeling": {"text": "Youth theatre."}})
        self.assertEqual(i["theater de krakeling"], i["Theater De Krakeling Amsterdam"])
        self.assertIn("New Place (10)", log)


class OurTexts(unittest.TestCase):
    def test_style(self):
        for v, i in json.load(open(os.path.join(ROOT, "static", "venues_info.json"))).items():
            for t in (i["text"], i["nl"]):                                       # every venue in English and Dutch
                self.assertTrue(20 < len(t) < 230 and t.endswith("."), v)
                self.assertNotRegex(t, r"[—–|]|\b(we|our|you'll|discover|onze|ontdek)\b", v)
            self.assertTrue(i.get("url", "https://").startswith("http"), v)


if __name__ == "__main__": unittest.main()
