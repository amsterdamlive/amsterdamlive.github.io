"""Culture.Amsterdam, UpNoord, LatinWorld and UA Local: what counts as an evening out, where it is, and when a backup makes way."""
import contextlib, datetime, io, json, os, sys, unittest, unittest.mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import agendas, build, culture, latinworld, ualocal, upnoord

TODAY = datetime.date(2026, 12, 27)


class Culture(unittest.TestCase):
    def read(self, *cards):
        html = "".join(f'<mdui-card data-id="{i}" href="https://x.nl/{i}?utm_source=culture.amsterdam"><h4>{t}</h4><span><mdui-icon name="calendar_month"></mdui-icon> {w}</span>'
                       f'<span><mdui-icon name="location_on"></mdui-icon> <a href="#">{v}</a></span><span><mdui-icon name="category"></mdui-icon> {k}</span></mdui-card>' for i, (t, w, v, k) in enumerate(cards))
        return culture.parse(json.dumps(list(culture.cards(html))), TODAY)

    def test_a_card(self):
        e, = self.read(("Ahoi", "2027-01-10 11:00 - 12:00", "Black Cat Theatre - Schakelstraat 2 1014 AW", "Poppentheater"))
        self.assertEqual((e["t"], e["d"], e["h"], e["eh"], e["v"], e["addr"], e["u"], e["c"]), ("Ahoi", "2027-01-10", "11:00", "12:00", "Black Cat Theatre", "Schakelstraat 2", "https://x.nl/0", "kids"))

    def test_the_place_behind_an_organiser(self):
        got = self.read(("Candlelight: Queen", "2027-01-10 20:00 - 21:00", "Candlelight Concerts - Zuiderkerk", "Candlelight concert"), ("Tijdmasjien", "2027-01-11 20:00", "Festival - Thuishaven terrein", "Muziek"),
                        ("Valentijn", "2027-02-12 20:00", "Festival - Basisweg 63", "Muziek"), ("Kinetic Energy", "2027-01-12 23:00", "OT301 - Studios", "Club night"))
        self.assertEqual([e["v"] for e in got], ["Zuiderkerk", "Thuishaven", "OT301"])

    def test_not_an_evening_out(self):
        self.assertEqual(self.read(("Preek", "2027-01-10 10:00", "Keizersgrachtkerk", "Kerkdienst"), ("Spaanse taalles", "2027-01-10 10:00", "Huis", "Muziek"), ("KZ closed", "2027-01-10", "Kompaszaal", "Club"),
                                   ("Boek op schoot", "2027-01-10 10:00", "OBA - Oosterdok", "Theater"), ("Rock", "2027-01-10 20:00", "P60 - Podium", "Rock"), ("Fado", "2027-01-10 20:00", "Zaal", "unknown"),
                                   ("Long show", "2027-01-10 - 2027-03-10", "Galerie", "Theater")), [])

    def test_house_nights_go_and_one_night_on_two_pages_is_one(self):
        nights = [("LIV", f"2027-01-{d:02} 23:00", "Club X", "Club night") for d in range(1, 30, 6)]
        two = [("Cecile's", "2027-01-08 23:00", v, "Club night") for v in ("Hans Brinker - Onder Hans", "Onder Hans")]
        self.assertEqual([e["t"] for e in self.read(*nights, *two)], ["Cecile's"])


class UpNoord(unittest.TestCase):
    def read(self, *rows):
        html = f'<script type="application/ld+json">{json.dumps([{"@type": "Place", "name": "x"}] + [{"@type": "Event", "name": t, "startDate": a, "endDate": b, "location": {"name": v, "address": {"streetAddress": "Kade 1, 1033 Amsterdam"}}, "url": u} for t, a, b, v, u in rows])}</script>'
        return upnoord.parse(json.dumps(list(upnoord.events(html))), TODAY)

    def test_hours_and_kinds(self):
        got = self.read(("Jazz Trio", "2027-01-10T9:30:00+01:00", "2027-01-10T11:00:00+01:00", "Bunk", "https://b.nl"), ("Expo: Kleur", "2027-01-10", "2027-02-10", "A Lab", ""), ("Lentefeest", "2027-03-20", None, "NoordOogst", "https://n.nl"))
        self.assertEqual([(e["t"], e.get("h"), e.get("eh"), e.get("ed"), e["c"], e["addr"]) for e in got],
                         [("Jazz Trio", "09:30", "11:00", None, "live", "Kade 1"), ("Kleur", None, None, "2027-02-10", "exhibition", "Kade 1"), ("Lentefeest", None, None, None, "other", "Kade 1")])

    def test_sport_and_lessons_stay_out(self):
        self.assertEqual(self.read(("Fit!", "2027-01-10T10:00:00", None, "Park", "https://gezond-noord.nl/x"), ("Yogales met uitzicht", "2027-01-10T10:00:00", None, "Pllek", "https://p.nl"), ("Senior Fit", "2027-01-10T10:00:00", None, "Park", "")), [])


class LatinWorld(unittest.TestCase):
    def ev(self, t="Salsa Cafe", at="2027-01-10T12:00:00Z", end="2027-01-10T16:00:00Z", line="CanDance Studios, Isolatorweg 28, 1014 AS Amsterdam", **more):
        return {"title": t, "slug": t.lower().replace(" ", "-"), "status": "published", "start_at": at, "end_at": end, "web_url": None, "external_min_price": "10.00", "address_line": line, "kind": "Party", "by": "Salsa Cafe", "text": "", **more}
    def read(self, *items): return latinworld.parse(json.dumps(items), TODAY)

    def test_time_price_and_place(self):
        a, b = self.read(self.ev(), self.ev("Cubaneando", "2027-01-30T20:00:00Z", "2027-01-31T02:00:00Z", "Isolatorweg 28", external_min_price="0.00"))
        self.assertEqual((a["h"], a["eh"], a["v"], a["addr"], a["p"], a["u"]), ("13:00", "17:00", "CanDance Studios", "Isolatorweg 28", "from €10", "https://www.latinworld.nl/nl/events/salsa-cafe/2027-01-10"))
        self.assertEqual((b["h"], b["eh"], b.get("ed"), b["v"], b["p"]), ("21:00", "03:00", None, "CanDance Studios", "Free"))          # the name of the place comes from the other event

    def test_summer_time(self):
        winter, summer = self.ev(), self.ev(at="2027-05-09T12:00:00Z", end="2027-05-09T16:00:00Z")
        self.assertEqual([e["h"] for e in self.read(winter, summer)], ["13:00", "13:00"])
        self.assertEqual([e["h"] for e in self.read({**summer, "text": "Van 13.00-17.00 is iedereen welkom"})], ["13:00"])
        self.assertEqual([e["h"] for e in self.read(summer)], ["14:00"])

    def test_left_out(self):
        self.assertEqual(self.read(self.ev(status="cancelled"), self.ev("Salsa mix party - Badhoevedorp"), self.ev("Try-Out Classes"), self.ev(kind="Workshop"), self.ev(slug="party-nieuw-vennep")), [])

    def test_a_season_only_in_its_own_weeks(self):
        t = "Fiesta Latino - Christmas Edition"
        self.assertEqual([e["t"] for e in self.read(self.ev(t, "2026-12-28T20:00:00Z", None), self.ev(t, "2027-02-20T20:00:00Z", None))], [t, "Fiesta Latino"])

    def test_festival(self):
        e, = self.read(self.ev("Bachata Festival", "2027-03-12T20:00:00Z", "2027-03-14T00:30:00Z", kind="Festival"))
        self.assertEqual((e["d"], e["ed"]), ("2027-03-12", "2027-03-13"))


class UaLocal(unittest.TestCase):
    def test_cards(self):
        card = lambda *w: '<a href="/en/event/x">' + "".join(f"<span>{x}</span>" for x in w) + "</a>"
        got = ualocal.parse(card("15", "Jan", "Concert", "In person", "SadSvit — Amsterdam solo concert", "Fri 15 Jan 2027", "·", "20:00–22:30", "Toekomstmuziek", "·", "Amsterdam", "Post-punk.")
                            + card("16", "Jan", "Talk", "Online", "Webinar", "Sat 16 Jan 2027", "·", "20:00", "Zoom", "·", "Amsterdam")
                            + card("17", "Jan", "Concert", "In person", "Boombox", "Sun 17 Jan 2027", "·", "20:00", "Doornroosje", "·", "Nijmegen"), TODAY)
        self.assertEqual([(e["t"], e["d"], e["h"], e["eh"], e["v"], e["c"], e["b"], e["u"]) for e in got],
                         [("SadSvit", "2027-01-15", "20:00", "22:30", "Toekomstmuziek", "live", "Post-punk.", "https://www.ualocal.eu/en/event/x")])


class Backups(unittest.TestCase):
    """Next to the other sources: a backup only adds what nobody else has."""
    def left(self, s, e, *others):
        per = {s: [{"s": s, "c": "live", "u": "x", "d": "2027-01-10", **e}]}
        for o in others: per.setdefault(o["s"], []).append({"c": "live", "u": "y", "d": "2027-01-10", **o})
        with contextlib.redirect_stdout(io.StringIO()): agendas.settle(per, set(), build.source_rank, build.same_venue, build.fill_gaps)
        return {k: len(v) for k, v in per.items()}

    def test_doors_and_start(self):
        own = {"s": "paradiso", "t": "Gilla Band", "v": "Paradiso", "h": "20:30"}
        self.assertEqual(self.left("culture", {"t": "Gilla Band", "v": "Paradiso", "h": "19:00"}, own)["culture"], 0)
        self.assertEqual(self.left("culture", {"t": "Gilla Band", "v": "Paradiso", "h": "16:00"}, own)["culture"], 1)               # an afternoon show as well

    def test_same_show_under_another_place_name(self):
        own = {"s": "krakeling", "t": "De Kersthaas", "v": "Theater De Krakeling", "h": "14:30"}
        self.assertEqual(self.left("culture", {"t": "Kersthaas en Vos", "v": "Westergas", "h": "14:30"}, {**own, "t": "De Kersthaas en Vos"})["culture"], 0)
        self.assertEqual(self.left("culture", {"t": "Pub Quiz", "v": "Westergas", "h": "14:30"}, {**own, "t": "Pub Quiz"})["culture"], 1)

    def test_the_same_title_in_other_words(self):
        for ours, theirs, left in (("Skeletje", "Skeletje (5+)", 0), ("Voorspeelavond viool", "Klassiek | Voorspeelavond viool", 0), ("Feel-good theatre: Flockrangers", "Flock Rangers", 0),
                                   ("New Year's Eve", "New Year's Eve", 1), ("Monday Night Jazz", "Jazz on Monday Night", 1)):
            self.assertEqual(self.left("culture", {"t": theirs, "v": "Westergas", "h": "14:30"}, {"s": "krakeling", "t": ours, "v": "Theater De Krakeling", "h": "14:30"})["culture"], left, theirs)

    def test_a_festival_in_dutch(self):
        import yearly
        y = {"s": "yearly", "t": "Rolling Kitchens", "d": "2027-05-12", "v": "Westerpark", "u": "y", "c": "food"}
        x = {"s": "iamsterdam", "t": "Rollende Keukens", "d": "2027-05-12", "v": "Westerpark", "u": "https://www.iamsterdam.com/uit/agenda/festivals/events/rollende-keukens", "c": "other"}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(yearly.settle([y, x]), [x])
            self.assertEqual(len(yearly.settle([y, {**x, "u": "https://z.nl/yoga", "h": "09:00"}])), 2)

    def test_the_better_backup_stays(self):
        got = self.left("culture", {"t": "Trio Bier", "v": "De KHL", "h": "20:00"}, {"s": "jamr", "t": "Trio Bier", "v": "De KHL", "h": "20:00"})
        self.assertEqual((got["jamr"], got["culture"]), (1, 0))

    def test_a_room_is_not_a_place(self):
        same = lambda a, b: bool(build.same_venue({"v": a}, {"v": b}))
        self.assertFalse(same("CanDance Studios", "OT301 · Studios") or same("Muziekgebouw aan 't IJ · Grote Zaal", "Pakhuis De Zwijger · Grote Zaal"))
        self.assertTrue(same("OT301 · Studios", "OT301") and same("Amsterdam Museum", "Amsterdam Museum · Grote Zaal"))


class HalfAList(unittest.TestCase):
    """A few pages that do not come: the rest counts, and the build is told that events may be missing."""
    def test_upnoord(self):
        import tempfile
        page = '<script type="application/ld+json">' + json.dumps([{"@type": "Event", "name": f"Show {{0}} {i}", "startDate": "2027-01-10", "location": {"name": "Zaal"}} for i in range(10)]) + "</script>"
        def answers(gone):
            def get(url, **_):
                if url.endswith("sitemap.xml"): return "".join(f"<loc>https://upnoord.nl/plek/{i}/</loc>" for i in range(12)), url
                if url.endswith("/3/"): raise RuntimeError(gone)
                return page.replace("{0}", url), url
            return get
        for error, cut in (("HTTP 500", True), ("HTTP 404", False)):
            upnoord._net.CUT.discard("upnoord")
            with unittest.mock.patch.object(upnoord._net, "get", answers(error)), tempfile.TemporaryDirectory() as d:
                self.assertEqual(upnoord.fetch(os.path.join(d, "x.json"), TODAY), 110)
            self.assertEqual("upnoord" in upnoord._net.CUT, cut)


if __name__ == "__main__": unittest.main()
