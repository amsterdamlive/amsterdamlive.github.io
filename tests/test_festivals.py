"""Festival readers (parsers/festivals.py): small copies of real pages of 2026, read as if it were just before the festival."""
import json, os, sys, unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import build, festivals as F, iamvenues   # noqa: E402
import cineville_common                    # noqa: E402
from _price import from_text               # noqa: E402


def read(key, data, today): return F.parse(key, json.dumps({"data": data}), today)
def quiet(key, data, today, had=False): return F.nothing_yet(key, json.dumps({"data": data}), today, had)


AKF = """<h3 class="wpt_listing_group day">vrijdag 08 januari</h3>
<div class="wp_theatre_event"><div class="wp_theatre_event_time">20:15</div><div class="wp_theatre_event_venue">De Verwachting</div><div class="wp_theatre_event_city">Ritthem</div></div>
<h3 class="wpt_listing_group day">donderdag 11 februari</h3>
<div class="wp_theatre_event"><div class="wp_theatre_event_time">20:30</div><div class="wp_theatre_event_venue">Theater Mascini</div><div class="wp_theatre_event_city">Amsterdam</div>
<div class="wp_theatre_event_remark">Halvefinalistentournee | Sarah Lee, Manu & Jef, Simme</div><a href="https://www.theatermascini.nl">t</a></div>"""
FIBER = """<div class="sqs-html-content"><h2><a href="/concert-1">Concert 1: <br/>Whatever the Weather</a></h2><p><strong>Thu May 28</strong></p><ul><li><p>20:00 - 22:30 | de brakke Grond</p></li></ul></div>
<div class="sqs-html-content"><h2><a href="/concert-2">Concert 2</a>: <a href="/concert-2">Xenia Reaper</a></h2><p>Thu May 28</p><p>Doors 22:00 | First concert 23:00 | murmur</p></div>"""
SONIC = """<div class="day timetable-wrapper"><h1 class="date">Thu 29 Jan</h1><p class="loc-text">Athenaeum</p><p class="loc-text">Paradiso</p>
<div class="timetable-row a"><a class="programme" href="/x/reader-launch"><div class="time">18:00–20:00</div><div class="title">Biennial Reader Launch</div><div class="artists"></div></a></div>
<div class="timetable-row b"><a class="programme" href="/x/opening"><div class="time">20:00–23:00</div><div class="title">Opening</div><div class="artists"><p>KMRU</p><p>Aho Ssan</p></div></a></div></div>"""


def pluk(day, city, *items):
    row = '<div class="wp-block-create-block-the-catcher-collection-item"><div class="type {0}">{0}</div><h3 class="CollecTime">{1}</h3><h3 class="itemTitle">{2}</h3><p class="itemSubTitle">{3}</p></div>'
    return {"title": day, "start_date": day + " 18:00:00", "cost": "&euro;9.50", "url": "https://p/" + day, "categories": [{"name": city + "2026"}], "description": "".join(row.format(*i) for i in items)}


class Readers(unittest.TestCase):
    def test_touring_festival_keeps_amsterdam_only(self):
        e, = read("fest_akf", {"https://akf.nl/speellijst/": AKF}, date(2026, 12, 23))
        self.assertEqual((e["d"], e["h"], e["v"], e["fest"]), ("2027-02-11", "20:30", "Theater Mascini", "Amsterdams Kleinkunst Festival"))
        self.assertEqual(e["u"], "https://akf.nl/speellijst/")            # a bare home page is no event link

    def test_last_years_programme_is_not_next_years(self):
        self.assertEqual(read("fest_akf", {"u": AKF}, date(2027, 12, 20)), [])
        u = "https://2026.fiberfestival.nl/performances-club-programme"
        self.assertEqual(read("fest_fiber", {u: FIBER}, date(2026, 12, 23)), [])

    def test_fiber(self):
        a, b = read("fest_fiber", {"https://2026.fiberfestival.nl/performances-club-programme": FIBER}, date(2026, 5, 1))
        self.assertEqual((a["t"], a["d"], a["h"], a["eh"], a["v"]), ("Whatever the Weather", "2026-05-28", "20:00", "22:30", "Vlaams Cultuurhuis de Brakke Grond"))
        self.assertEqual((b["h"], b.get("eh"), b["v"]), ("22:00", None, "murmur"))

    def test_sonic_acts_hall_goes_with_its_row(self):
        a, b = read("fest_sonicacts", {"https://2026.sonicacts.com/biennial/biennial-2026/timetable/": SONIC}, date(2026, 1, 20))
        self.assertEqual((a["v"], a["c"]), ("Athenaeum", "talk"))
        self.assertEqual((b["v"], b["b"], b["eh"]), ("Paradiso", "KMRU, Aho Ssan", "23:00"))

    def test_pluk_de_nacht_shows_the_film_of_the_evening(self):
        items = [("Art", "Vanaf 18:00", "Kunst", ""), ("Short", "Rond 21:30", "Paper Trail", "x"), ("Feature", "Aansluitend", "Take Me Home", "Liz Sargent | VS | 91 min | 2026 | Drama | Engels gesproken"), ("Party", "Na afloop", "Silent Disco", "")]
        e, = read("fest_pluk", [pluk("2026-08-19", "Amsterdam", *items), pluk("2026-08-06", "Utrecht", *items)], date(2026, 8, 1))
        self.assertEqual((e["t"], e["h"], e["c"], e["p"], e["ef"]), ("Take Me Home", "21:30", "film", "€9,50", 1))

    def test_afrovibes_day_posts_add_nights(self):
        v = {"venue": "Framer Framed", "city": "Amsterdam"}
        evs = [{"title": "iTi Ritual Studies", "start_date": "2026-10-02 17:00:00", "end_date": "2026-10-02 19:00:00", "url": "u", "venue": v, "categories": [{"name": "Performance"}]},
               {"title": "Article 15", "start_date": "2026-10-01 08:00:00", "end_date": "2026-10-01 23:30:00", "url": "u2", "venue": v, "categories": [{"name": "Dans"}]},
               {"title": "Framer Framed Amsterdam", "start_date": "2026-10-03 17:00:00", "url": "p", "venue": v, "categories": [{"name": "Programma"}], "excerpt": "<p>Voorstellingen: iTi Ritual Studies (19:00)</p>"}]
        got = [(e["t"], e["d"], e.get("h")) for e in read("fest_afrovibes", evs, date(2026, 9, 25))]
        self.assertEqual(got, [("iTi Ritual Studies", "2026-10-02", "17:00"), ("Article 15", "2026-10-01", None), ("iTi Ritual Studies", "2026-10-03", "19:00")])

    def test_idfa_times_and_slots(self):
        hit = lambda t, a, b, at, **k: {"fullTitle": t, "startOn": a, "endOn": b, "location": at, "film": {"id": "1"}, "composition": None, **k}
        vr = [hit("VR", f"2027-11-13T{h}:00:00.000Z", f"2027-11-13T{h}:30:00.000Z", "de Brakke Grond: VR Gallery", ticketAvailabilityStatus="SOLD_OUT") for h in range(10, 15)]
        film, stand = read("fest_idfa", {"2027-11-13": [hit("A Film", "2027-11-13T19:00:00.000Z", "2027-11-13T20:30:00.000Z", "Tuschinski 3"), *vr]}, date(2027, 11, 1))
        self.assertEqual((film["h"], film["eh"], film["v"], film["c"]), ("20:00", "21:30", "Pathé Tuschinski", "film"))
        self.assertEqual((stand["h"], stand["eh"], stand["so"]), ("11:00", "15:30", 1))

    def test_unfair(self):
        html = "<p>UNFAIR26 took place from 17 to 20 September, at Gashouder in Amsterdam. Check</p>"
        e, = read("fest_unfair", {"https://unfair.nl/": html}, date(2026, 9, 1))
        self.assertEqual((e["t"], e["d"], e["ed"], e["v"], e["c"]), ("Unfair 26", "2026-09-17", "2026-09-20", "Gashouder", "exhibition"))


class NothingYet(unittest.TestCase):
    def test_quiet_season(self):
        self.assertTrue(quiet("fest_sqba", {"u": "<p>29 januari 2028 tot 5 februari 2028</p>"}, date(2026, 12, 23)))
        self.assertTrue(quiet("fest_sonicacts", {}, date(2026, 12, 23)))

    def test_changed_page_is_trouble(self):
        page = "".join(f"<div>{d} juli 2027</div>" for d in range(1, 12))
        self.assertFalse(quiet("fest_akf", {"u": page}, date(2027, 6, 1)))

    def test_missing_site_never_drops_what_we_had(self):
        self.assertFalse(quiet("fest_sonicacts", {}, date(2028, 2, 1), had=True))


class Around(unittest.TestCase):
    def ev(self, **k): return {"t": "Quartet", "d": "2027-06-10", "v": "DeLaMar", "s": "delamar", "c": "theatre", "u": "u", **k}

    def test_label_only_in_the_festivals_own_months(self):
        a, b = self.ev(b="Part of the Holland Festival"), self.ev(d="2027-02-10", b="They played at the Holland Festival")
        build.tag_festivals([a, b])
        self.assertEqual((a.get("fest"), b.get("fest")), ("Holland Festival", None))

    def test_hall_listing_only_the_festival_name_is_dropped(self):
        a = self.ev(t="AKF Finale", h="20:15", s="fest_akf", fest="Amsterdams Kleinkunst Festival", v="De Kleine Komedie")
        b = self.ev(t="Amsterdams Kleinkunst Festival", h="20:15", s="kleinekomedie", v="De Kleine Komedie", p="€20")
        self.assertEqual([(e["t"], e["p"]) for e in build.merge_umbrellas([a, b])], [("AKF Finale", "€20")])

    def test_dinner_and_party_are_two_tickets(self):
        a = self.ev(t="Feest K+Peren NYE: de Druppel", s="studiokevents", v="Studio/K", h="23:00", eh="03:00", p="€12,50", c="club", u="a")
        b = self.ev(t="Diner+Feest K+Peren NYE: de Druppel", s="studiokevents", v="Studio/K", h="19:00", eh="03:00", p="€50", c="club", u="b")
        self.assertEqual(build.night_match(a, b), 0)

    def test_every_day_from_eight_is_one_run(self):
        days = [self.ev(t="Holland Festival", d=f"2027-06-{d:02d}", h="08:00") for d in range(3, 28)]
        e, = iamvenues._whole(days)
        self.assertEqual((e["d"], e["ed"], e.get("h")), ("2027-06-03", "2027-06-27", None))
        self.assertEqual(len(iamvenues._whole([dict(x, h="20:00") for x in days])), 25)

    def test_cineville_specials(self):
        raw = [{"startDate": "2027-01-06T19:00:00.000Z", "productionHint": {"title": t}} for t in ("Opname (1979)", "test omval", "Filmcollege: Londen")]
        got = [(e["t"], e["c"]) for e in cineville_common.parse_venue(json.dumps(raw), date(2026, 12, 23), "Kriterion", "kriterion")]
        self.assertEqual(got, [("Opname (1979)", "film"), ("Filmcollege: Londen", "talk")])

    def test_price_behind_the_number(self):
        self.assertEqual(from_text("Tijd: 11:00 pm Prijs: 12,50 €"), "€12,50")
        self.assertEqual(from_text("Prijs: Gratis Elke laatste woensdag"), "Free")


if __name__ == "__main__":
    unittest.main()
