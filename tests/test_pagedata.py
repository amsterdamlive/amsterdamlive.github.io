import datetime, json, os, re, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import pagedata

TODAY = datetime.date(2026, 12, 25)
E = [
    {"t": "Last night's club", "d": "2026-12-24", "c": "club", "h": "23:00"},
    {"t": "Too long ago", "d": "2026-12-23", "c": "music"},
    {"t": "Today", "d": "2026-12-25", "c": "music"},
    {"t": "Day after tomorrow", "d": "2026-12-27", "c": "talk"},
    {"t": "Later", "d": "2027-03-01", "c": "music"},
    {"t": "Market that runs", "d": "2026-12-20", "ed": "2026-12-26", "c": "community"},
    {"t": "Exhibition", "d": "2026-11-01", "ed": "2027-02-01", "c": "exhibition"},
    {"t": "One day in a museum", "d": "2026-12-26", "c": "exhibition"},
    {"t": "A film", "d": "2026-12-25", "h": "20:00", "c": "film", "sy": "Long text", "dr": "Someone"},
    {"t": "Film festival", "d": "2026-12-24", "ed": "2026-12-30", "c": "film"},
]


class Parts(unittest.TestCase):
    def setUp(self): self.p = pagedata.split(E, {"x": {"name": "X"}}, "2026-12-25T06:39Z", TODAY)

    def names(self, f): return [e["t"] for e in self.p[f]["events"]]

    def test_nothing_is_lost(self):
        self.assertEqual(sorted(self.names("agenda.json") + self.names("cinema.json")), sorted(e["t"] for e in E))
        self.assertEqual(self.names("cinema.json"), ["A film"])

    def test_first_days(self):
        self.assertEqual(self.names("soon.json"), ["Last night's club", "Today", "Day after tomorrow", "Market that runs", "One day in a museum"])
        s = self.p["soon.json"]
        self.assertEqual((s["from"], s["to"], s["last"]), ("2026-12-24", "2026-12-27", "2027-03-01"))
        self.assertEqual(s["sources"], self.p["agenda.json"]["sources"])

    def test_one_tab(self):
        self.assertEqual(self.names("exhibitions.json"), ["Exhibition"])
        self.assertEqual([self.p[f]["tab"] for f in ("cinema.json", "exhibitions.json")], ["cin", "exh"])
        self.assertTrue(self.p["exhibitions.json"]["updated"])

    def test_film_text_once_per_film(self):
        self.assertNotIn("sy", self.p["cinema.json"]["events"][0])
        self.assertEqual(E[8]["sy"], "Long text")                       # events.json, for the next refresh, keeps it

    def test_quiet_day(self):
        self.assertEqual(pagedata.split([], {}, "x", TODAY)["soon.json"]["events"], [])

    def test_pages_ask_for_files_that_are_made(self):
        with tempfile.TemporaryDirectory() as d:
            pagedata.write(E, {}, "x", TODAY, d)
            made = set(os.listdir(d)) | {"films.json", "venues_info.json", "venue_hours.json", "venue_access.json"}
            self.assertEqual(json.load(open(os.path.join(d, "cinema.json")))["events"][0]["t"], "A film")
        for page in ("template.html", "static/film.html", "static/venue.html", "static/about.html"):
            text = open(os.path.join(HERE, page)).read()
            asked = set(re.findall(r"""(?:fetch|get)\(["']([\w.]+\.json)|["']((?:soon|agenda|cinema|exhibitions)\.json)["']""", text))
            asked = {a or b for a, b in asked}
            self.assertTrue(asked, page)
            self.assertLessEqual(asked, made, page)


if __name__ == "__main__": unittest.main()
