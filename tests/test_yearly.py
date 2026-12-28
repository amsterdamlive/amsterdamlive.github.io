"""I amsterdam's calendar of the year (parsers/yearly.py): which lines count, and when a line makes way for the programme."""
import contextlib, datetime, io, json, os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import build, yearly

TODAY = datetime.date(2026, 12, 27)
PAGE = """<h2>Events in June 2027</h2><ul><li><strong>27 June – Amsterdam Roots Festival:</strong> Global sounds and culture.</li>
<li><strong>12 June – Tropikali</strong>: Queer dance festival on NDSM</li><li>End of June – Art Week: galleries</li><li>5 June onwards – Summer Fair: a market</li></ul>
<h2>Events in September 2027</h2><ul><li><strong>30 September–3 October – </strong><a href="/en/x/camera"><strong>Camera Japan Festival</strong></a>: Japanese cinema at LAB111.</li></ul>
<h2>Events in December 2026</h2><ul><li>28 December - 3 January – Winter Festival: ice in Westerpark</li><li>31 December – New Year’s Eve: fireworks</li><li>December (dates TBC) – Village: a market</li></ul>"""


def read(page=PAGE, pages=None, today=TODAY): return yearly.parse(json.dumps({"list": page, "pages": pages or {}}), today)


def settle(events):
    with contextlib.redirect_stdout(io.StringIO()): return yearly.settle(events)


class Yearly(unittest.TestCase):
    def test_lines_with_a_real_date(self):
        self.assertEqual([(e["t"], e["d"], e.get("ed"), e["v"]) for e in read()],
                         [("Amsterdam Roots Festival", "2027-06-27", None, "Various locations"), ("Tropikali", "2027-06-12", None, "NDSM"),
                          ("Camera Japan Festival", "2027-09-30", "2027-10-03", "LAB111"), ("Winter Festival", "2027-12-28", "2028-01-03", "Westerpark")])

    def test_next_years_page_brings_the_next_edition(self):
        got = read(PAGE.replace("2027", "2028").replace("2026", "2027"), today=datetime.date(2027, 12, 20))
        self.assertEqual([e["d"] for e in got if e["t"] == "Tropikali"], ["2028-06-12"])

    def test_makes_way_for_the_festival_itself(self):
        y = {"s": "yearly", "t": "DGTL Festival", "d": "2027-03-26", "ed": "2027-03-28", "v": "NDSM", "c": "club"}
        ra = [{"s": "ra", "t": f"DGTL Amsterdam 2027 - {n}", "d": d, "v": "NDSM Docklands", "c": "club"} for n, d in (("Saturday", "2027-03-27"), ("Sunday", "2027-03-28"))]
        self.assertNotIn(y, settle([y] + ra))
        self.assertIn(y, settle([y] + ra[:1]))                     # one day of three says little

    def test_makes_way_for_its_shows(self):
        y = {"s": "yearly", "t": "Grachtenfestival", "d": "2027-08-13", "ed": "2027-08-22", "v": "Various locations", "c": "music"}
        shows = [{"s": "fest_grachten", "fest": "Grachtenfestival", "t": f"Trio {n}", "d": f"2027-08-{13 + n}", "v": "Hall", "c": "classical"} for n in range(10)]
        self.assertNotIn(y, settle([y] + shows))
        self.assertIn(y, settle([y, {"s": "x", "t": "Grachtenfestival: opening", "d": "2027-08-13", "v": "Hall", "c": "classical"}]))

    def test_a_party_named_after_the_day_is_not_the_day(self):
        y = {"s": "yearly", "t": "King’s Night", "d": "2027-04-26", "v": "Various locations", "c": "community"}
        self.assertIn(y, settle([y, {"s": "ra", "t": "King's Night", "d": "2027-04-26", "v": "Panama", "c": "club"}]))

    def test_a_long_festival_is_listed_under_ongoing(self):
        """The Agenda leaves out runs of more than ten days, so whatever is that long has to be with the exhibitions."""
        def after(**e):
            with contextlib.redirect_stdout(io.StringIO()): return build.merge({e["s"]: [e]})[0]["c"]
        roze = dict(s="iamsterdam", t="Roze Filmdagen", d="2027-03-17", v="Het Ketelhuis", c="film", u="https://www.iamsterdam.com/uit/agenda/festivals/events/roze-filmdagen")
        self.assertEqual(after(ed="2027-03-28", **roze), "exhibition")
        self.assertEqual(after(ed="2027-03-20", **roze), "film")
        self.assertEqual(after(s="yearly", t="Fringe Festival", d="2027-09-02", ed="2027-09-12", v="Various locations", c="theatre", u="x"), "exhibition")


if __name__ == "__main__": unittest.main()
