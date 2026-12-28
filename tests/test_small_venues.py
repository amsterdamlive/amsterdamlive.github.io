"""The readers of 27 December 2026: Zuidoost.nl, De Toverknol, and rules that small venues needed."""
import datetime, json, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parsers"))
import _auto, activismeagenda, build, geo, offbeat, stadsherstel, toverknol, venues, zuidoost

DEC = datetime.date(2026, 12, 27)


class Zuidoost(unittest.TestCase):
    def read(self, title, when, where, kinds=(), today=DEC, text="Over de show."):
        info = f'<div class="event-info"><p class="date">{when}</p><p class="location">{where}</p></div>'
        return zuidoost.parse(json.dumps([{"t": title, "u": "https://zuidoost.nl/evenement/x/", "x": f"<p>{text}</p>", "k": list(kinds), "i": info}]), today)

    PARK = "Bijlmer Parktheater<br>Anton de Komplein 240<br>1102 DR Amsterdam"

    def test_one_evening(self):
        e, = self.read("Fear Me in Bijlmer Parktheater", "16 januari 2027<br >20:00 - 21:15", self.PARK, ["trefwoord-voorstelling"])
        self.assertEqual((e["t"], e["d"], e["h"], e["eh"], e["v"], e["addr"], e["c"]), ("Fear Me", "2027-01-16", "20:00", "21:15", "Bijlmer Parktheater", "Anton de Komplein 240", "theatre"))

    def test_the_hour_belongs_to_the_first_of_two_days(self):
        got = self.read("WIENAAMIK", "9 januari - 10 januari 2027<br >20:00 - 21:00", self.PARK)
        self.assertEqual([(e["d"], e.get("h")) for e in got], [("2027-01-09", "20:00"), ("2027-01-10", None)])

    def test_exhibition_with_opening_hours(self):
        e, = self.read("Materialising Memories", "3 september 2026 - 27 februari 2027<br /><strong>Openingstijden</strong><br />woensdag 10:00-18:00", "The Open Space<br>Bijlmerplein 110<br>1102 DB Amsterdam", ["trefwoord-tentoonstelling"])
        self.assertEqual((e["d"], e["ed"], e["c"], e.get("h")), ("2026-12-27", "2027-02-27", "exhibition", None))

    def test_march_and_a_date_that_is_a_guess(self):
        self.assertEqual([e["d"] for e in self.read("Maria Magdalena", "10 maart - 11 maart 2027<br >15:00 - 16:15", self.PARK)], ["2027-03-10", "2027-03-11"])
        self.assertEqual(self.read("Kwaku", "10 juli - 1 augustus 2027", "Nelson Mandelapark<br>1102 BX Amsterdam", text="Genoemde data voor 2027 zijn onder voorbehoud."), [])

    def test_no_place_or_over(self):
        self.assertEqual(self.read("IDFA", "12 november - 21 november 2027", "Diverse locaties / Various locations<br>1011 DL Amsterdam"), [])
        self.assertEqual(self.read("Oud", "5 november 2026<br>19:30 - 23:00", self.PARK), [])


class Toverknol(unittest.TestCase):
    FRONT = "<p>Elke woensdag (10.30 &amp; 14.00 uur) , zaterdag en zondag (10.30, 12.15 &amp; 14.00 uur) kan je onze voorstellingen bijwonen.</p>"
    SHOW = ("<div><h2>{t}</h2><p>Deze voorstelling speelt van <b>{a}</b> t/m <b>{b}</b></p><p>Toegangsprijs: € 12,- per persoon</p>"
            "<p>Voorstelling: 10.30 uur (1 t/m 4 jaar), 12.15 uur (3 t/m 7 jaar), 14.00 uur (5 t/m 9 jaar)</p></div>")

    def test_days_from_the_rule(self):
        shows = self.SHOW.format(t="De superheld", a="zondag, 6 december", b="zondag, 3 januari") + self.SHOW.format(t="Lies", a="woensdag, 6 januari", b="zondag, 10 januari")
        got = toverknol.parse(json.dumps([self.FRONT, shows]), DEC)
        self.assertEqual([(e["t"], e["d"]) for e in got], [("De superheld", "2026-12-27"), ("De superheld", "2026-12-30"), ("De superheld", "2027-01-02"), ("De superheld", "2027-01-03"),
                                                             ("Lies", "2027-01-06"), ("Lies", "2027-01-09"), ("Lies", "2027-01-10")])
        self.assertEqual((got[1]["h"], got[1]["p"]), ("10:30", "€12"))
        self.assertIn("10:30 (ages 1 to 4) and 14:00 (ages 5 to 9)", got[1]["b"])

    def test_read_in_january(self):
        shows = self.SHOW.format(t="De superheld", a="zondag, 6 december", b="zondag, 3 januari")
        self.assertEqual([e["d"] for e in toverknol.parse(json.dumps([self.FRONT, shows]), datetime.date(2027, 1, 2))], ["2027-01-02", "2027-01-03"])


class Bos(unittest.TestCase):
    CARD = ('<article class="ams-card"><h3><a href="https://www.amsterdamsebos.nl/%s" class="ams-card__link">%s</a></h3><p>%s</p><p>Met de boswachter.</p>'
            '<p><time datetime="%s+01:00">10 januari 2027 - 10.30 uur</time> tot <time datetime="%s+01:00">12.00 uur</time><span> – </span>%s</p></article>')

    def read(self, *cards):
        page = "".join(self.CARD % c for c in cards)
        return venues.parse("amsterdamsebos", json.dumps({"pages": [["https://www.amsterdamsebos.nl/boskalender", page]], "facts": {}}), DEC)

    def test_cards(self):
        a, b = self.read(("a", "Tuinvogeltelling", "Gratis, In de natuur", "2027-01-31T13:00:00", "2027-01-31T16:00:00", "De Boswachterij"),
                         ("b", "Kidsclub: Vogelvoer", "Voor kids, Workshop", "2027-01-10T10:30:00", "2027-01-10T12:00:00", "Amsterdamse Bos"))
        self.assertEqual([a[k] for k in ("d", "h", "eh", "v", "p", "c", "x")], ["2027-01-31", "13:00", "16:00", "Amsterdamse Bos · De Boswachterij", "Free", "community", "Met de boswachter."])
        self.assertEqual((b["v"], b["c"], b.get("p")), ("Amsterdamse Bos", "kids", None))

    def test_read_although_robots_says_no_but_slowly(self):
        import _net
        pages = {"https://www.amsterdamsebos.nl/boskalender": "agenda", "https://www.elders.nl/agenda": "agenda"}
        curl = lambda url, *a: (200, "User-agent: *\nDisallow: /", url, 0) if url.endswith("robots.txt") else (200, pages[url], url, 0)
        with mock.patch.object(_net, "_curl", curl), mock.patch.object(_net, "_sites", {}), mock.patch.object(_net, "_state", {}), mock.patch.object(_net, "_load", lambda: None), mock.patch.object(_net.time, "sleep", lambda s: None):
            self.assertEqual(_net.get("https://www.amsterdamsebos.nl/boskalender")[0], "agenda")
            self.assertEqual(_net._sites["www.amsterdamsebos.nl"].gap, _net.SLOW)
            with self.assertRaises(_net.Refused): _net.get("https://www.elders.nl/agenda")
        with mock.patch.object(_net, "_curl", lambda url, *a: (403, "", url, 0)), mock.patch.object(_net, "_sites", {}), mock.patch.object(_net, "_state", {}), mock.patch.object(_net, "_load", lambda: None), mock.patch.object(_net.time, "sleep", lambda s: None):
            with self.assertRaises(_net.Refused): _net.get("https://www.amsterdamsebos.nl/boskalender")


class Rules(unittest.TestCase):
    def test_a_weekday_with_each_day(self):
        got = _auto.dates_in("dinsdag 29 & woensdag 30 december 20:30", DEC)
        self.assertEqual([x[2].isoformat() for x in got], ["2026-12-29", "2026-12-30"])
        got = _auto.dates_in("vrijdag 8, zaterdag 9 en zondag 10 januari", DEC)
        self.assertEqual([x[2].isoformat() for x in got], ["2027-01-08", "2027-01-09", "2027-01-10"])
        for age in ("8+ vr 29 jan", "Zaal 3, vr 29 jan"): self.assertEqual([x[2].isoformat() for x in _auto.dates_in(age, DEC)], ["2027-01-29"])
        self.assertEqual(_auto._strip_when("dinsdag 29 & woensdag 30 december 20:30 NIET SCHIETEN met Hoogtepunt", DEC), "NIET SCHIETEN met Hoogtepunt")

    def test_a_donation_is_no_ticket(self):
        offers = lambda *names: {"@type": "AggregateOffer", "lowPrice": "10", "offers": [{"name": n, "price": p} for n, p in names]}
        page = lambda o: "<script type='application/ld+json'>" + json.dumps({"@type": "Event", "name": "Show", "startDate": "2027-02-05T20:00", "offers": o}) + "</script><p>Show</p>"
        price = lambda *names: _auto.page_facts(page(offers(*names)), "https://x.nl/a", DEC).get("p")
        self.assertEqual(float(price(("On the day", "17"), ("Early", "15"), ("Donate to the Scholarship", "10"))), 15)
        self.assertEqual(float(price(("Early", "15"), ("Student", "10"))), 10)

    def test_calendar_titles_without_the_series(self):
        ics = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=Europe/Amsterdam:20270123T193000\r\nSUMMARY:Launchpad 18 met The Herons @ Helicopter\r\nURL:https://x.nl/a\r\nEND:VEVENT\r\nEND:VCALENDAR"
        e, = venues.parse("helicopter", json.dumps({"pages": [["https://x.nl", ics]]}), DEC)
        self.assertEqual((e["t"], e["d"], e["h"]), ("Launchpad 18 met The Herons", "2027-01-23", "19:30"))


class Older(unittest.TestCase):
    def test_a_building_in_another_town(self):
        slot = lambda place: [{"date_str": "30-01-2027", "time_str": "20:00", "eventlocatie": place}]
        text = json.dumps({"posts": [{"post_title": p + " concert", "permalink": "https://stadsherstel.nl/" + p, "speellijst": slot(p)} for p in ("Kerkje", "De Duif", "Nieuwe Kapel")]})
        out = stadsherstel.parse(text, DEC, {"Kerkje": ["Camplaan 18", "Heemstede"], "De Duif": ["Prinsengracht 756", "Amsterdam"]})
        self.assertEqual([(e["v"], e.get("addr")) for e in out], [("De Duif", "Prinsengracht 756"), ("Nieuwe Kapel", None)])
        self.assertEqual(stadsherstel.MAP.search('<a class="agenda-detail-aside-map" href="https://www.google.nl/maps/place/Camplaan,18,Heemstede" class').groups(), ("Camplaan", "18", "Heemstede"))

    def test_sit_in(self):
        def read(title, first):
            e, = activismeagenda.parse(json.dumps([{"id": 1, "title": title, "description": f"<p><strong>{first}</strong> {first}</p>", "url": "u", "start_date": "2027-10-23 14:00:00"}]), DEC)
            return e["t"], e["v"]
        self.assertEqual(read("Sit | in- Station Amsterdam CS", "in- Station Amsterdam CS"), ("Sit-in", "Station Amsterdam CS"))
        self.assertEqual(read("Sit – in- Amsterdam Centraal", "in- Amsterdam Centraal"), ("Sit-in", "Station Amsterdam Centraal"))
        self.assertEqual(read("Sit – in- | Station Amsterdam Centraal", "Station Amsterdam Centraal"), ("Sit-in", "Station Amsterdam Centraal"))
        self.assertEqual(read("Sit-in voor vrede – Dam, Amsterdam", "Dam, Amsterdam NL"), ("Sit-in voor vrede", "Dam"))

    def test_a_spot_of_the_source_is_a_pin(self):
        base = {"title": "Quiz", "start_datetime": 1799863200, "slug": "quiz", "place": {"name": "De Kelder", "latitude": 52.37, "longitude": 4.9}}
        e, = offbeat.parse(json.dumps([base]), DEC)
        self.assertEqual((e["pin"], "la" in e), ([52.37, 4.9], False))
        a, b = {"v": "De Kelder", "pin": [52.37, 4.9]}, {"v": "Souterrain", "pin": [52.3701, 4.9001]}
        self.assertEqual((build.same_venue(a, b), build.same_venue(a, {"v": "Souterrain", "la": 52.37, "lo": 4.9}), build.same_venue(a, {"v": "Souterrain"})), (1, 1, 0))

    def test_a_pin_without_a_place(self):
        at = [{"v": "Amsterdam", "pin": [52.3702, 4.8952]}, {"v": "Amsterdam"}, {"v": "De Kelder", "pin": [52.3702, 4.8952]}]
        with mock.patch.object(geo, "load", lambda: {"De Kelder": {"lat": 52.3, "lon": 4.8, "q": "name"}}), mock.patch.object(geo, "save", lambda v: None), mock.patch.object(geo, "_photon", lambda q: []), \
                mock.patch.object(geo.time, "sleep", lambda s: None), mock.patch.object(geo, "ask_pages", lambda u: {}): geo.enrich(at)
        self.assertEqual([e.get("la") for e in at], [52.3702, None, 52.3702]); self.assertEqual(at[0]["ar"], "Centrum")


if __name__ == "__main__": unittest.main()
