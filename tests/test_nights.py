"""Club nights: links that work, line-ups that are names, nothing guessed."""
import json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import build, nights, ra


def ev(s="ra", t="Night", c="club", **kw): return {"s": s, "t": t, "v": "Shelter Amsterdam", "c": c, "d": "2027-01-16", "u": "https://example.org", "h": "23:00", **kw}


def run(*events, known=None, find=None):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "djs.json")
        if known: json.dump(known, open(p, "w"))
        nights.apply(list(events), p, os.path.join(d, "djpages.json"), find or (lambda names: {}))
        return json.load(open(p))


class Links(unittest.TestCase):
    def test_soundcloud_first_and_repaired(self):
        sc = lambda s: ra.own_link({"soundcloud": s, "website": "http://www.site.com", "contentUrl": "/dj/x"})
        self.assertEqual(sc("https://www.soundcloud.com/Emma_2000"), "https://soundcloud.com/emma_2000")
        self.assertEqual(sc("https://www.soundcloud.com/https://georgesmeddles"), "https://soundcloud.com/georgesmeddles")
        self.assertEqual(sc("https://www.soundcloud.com/https://soundcloud.com/abc/sets?x=1"), "https://soundcloud.com/abc")
        self.assertEqual(sc("https://www.soundcloud.com/two words"), "http://www.site.com")
        self.assertEqual(sc(None), "http://www.site.com")

    def test_unsafe_or_missing_links(self):
        self.assertEqual(ra.own_link({"website": "javascript:alert(1)", "contentUrl": "/dj/naïko"}), "https://ra.co/dj/naïko")
        self.assertEqual(ra.own_link({"website": 'http://a.com/"><b>', "contentUrl": None}), "")

    def test_two_djs_with_one_name_get_no_link(self):
        a, b, c = ev(dj=[["Luna (1)", "https://soundcloud.com/a"]]), ev(dj=[["Luna", "https://soundcloud.com/b"]]), ev("shelter", b="Luna, Hunee")
        run(a, b, c)
        self.assertEqual(c["dj"], [["Luna", ""], ["Hunee", ""]])

    def test_club_line_up_gets_remembered_links(self):
        e = ev("shelter", b="Hunee, Eileen (NL), TBA")
        run(e, known={"hunee": "https://soundcloud.com/hunee"})
        self.assertEqual(e["dj"], [["Hunee", "https://soundcloud.com/hunee"], ["Eileen", ""]])               # every name is written the same way: no country behind it


class Texts(unittest.TestCase):
    def test_a_sentence_is_not_a_line_up(self):
        for b in ("This NYE we're handing the keys to local music label Handy Records.", "On December 31st, we return to RADION for our New…", "Rich"):
            e = ev("ijland", b=b); run(e)
            self.assertNotIn("dj", e)

    def test_melkweg_line_up(self):
        e = ev("melkweg", b="Weekly Drum & Bass Junglistics. Jessee / Karimooo / Tamza. Drum & Bass, Jungle, Club night"); run(e)
        self.assertEqual(([n for n, _ in e["dj"]], e["g"]), (["Jessee", "Karimooo", "Tamza"], ["Drum & Bass", "Jungle"]))
        e = ev("melkweg", b="De Club. Club / Pop / Hip-hop"); run(e)
        self.assertNotIn("dj", e)

    def test_sounds_from_tags(self):
        self.assertEqual(nights.sounds_in("Weekly Drum & Bass Junglistics. Jessee / Tamza. Drum & Bass, Jungle, Club night"), ["Drum & Bass", "Jungle"])
        self.assertEqual(nights.sounds_in("The annual balloon party at Paradiso"), [])
        self.assertEqual(nights.tidy_sounds(["Club", "House", "House", "Techno", "Acid", "Dub"]), ["House", "Techno", "Acid"])

    def test_end_time_only_when_the_start_agrees(self):
        a = ev("jamr", x="Less is More live in The Tequila Club, Amsterdam op vrijdag 25 december 2026 van 23:00 tot 05:00. Tickets vanaf €15. Bekijk tijden")
        b = ev(x="Dinner 18:00 - 21:00, then the party")
        run(a, b)
        self.assertEqual((a["eh"], a["p"], "x" in a, b.get("eh")), ("05:00", "from €15", False, None))

    def test_not_everything_is_a_club_night(self):
        for t, kw, c in [("DYKE MARCH book club", {}, "talk"), ("Naked Shibari Practice", {}, "workshop"), ("Extince", {"s": "ia_melkweg", "h": "19:30"}, "live"),
                         ("SadSvit in Amsterdam", {"h": "20:00", "eh": "22:00"}, "live"), ("Hart Verloren", {"s": "ia_melkweg", "h": "20:00", "x": "een feestavond"}, "club"),
                         ("Selector Sundays", {"h": "12:00", "eh": "16:00"}, "club"), ("Anything", {}, "club")]:
            e = ev(t=t, **kw); run(e)
            self.assertEqual(e["c"], c, t)


class Doubles(unittest.TestCase):
    def test_standing_night_makes_way(self):
        out = build.merge({"weekly": [ev("weekly", "Sunday night party", v="De Trut", h="22:00", eh="03:00"), ev("weekly", "Sunday night party", v="De Trut", h="22:00", d="2027-01-23")],
                           "queerkalender": [ev("queerkalender", "Party@DeTrut", v="De Trut", h="22:00")]})
        self.assertEqual([(e["s"], e["d"], e.get("eh"), "a" in e) for e in out], [("queerkalender", "2027-01-16", "03:00", False), ("weekly", "2027-01-23", None, False)])

    def test_line_up_goes_to_the_clubs_own_listing(self):
        out = build.merge_same_night(build.merge({"shelter": [ev("shelter", "Night Shift")], "ra": [ev("ra", "Night Shift", dj=[["Hunee", "https://soundcloud.com/hunee"]], g=["House"])]}))
        self.assertEqual([(e["s"], e["dj"][0][0], e["g"]) for e in out], [("shelter", "Hunee", ["House"])])


class AfterMidnight(unittest.TestCase):
    def test_a_start_after_midnight_belongs_to_the_evening(self):
        out = build.merge_same_night(build.merge({"volkshotel": [ev("volkshotel", "Doka Studio x Handy", v="Doka", d="2026-12-31", h="00:30", eh="07:00")],
                                                  "ra": [ev("ra", "Doka Studio x Handy with DJs", v="Doka", d="2027-01-01", h="00:30", eh="07:00"), ev("ra", "Early", d="2027-01-01", h="05:00")]}))
        self.assertEqual([(e["s"], e["d"], e.get("nd")) for e in out], [("volkshotel", "2026-12-31", 1), ("ra", "2027-01-01", None)])
        self.assertEqual(nights.to_evening(out), 0)                      # an event kept from the last refresh is not moved again

    def test_still_on(self):
        import datetime
        at = lambda h, m=0: datetime.datetime(2027, 1, 17, h, m)
        self.assertTrue(nights.still_on(ev(eh="07:00"), at(6, 59)))
        self.assertFalse(nights.still_on(ev(eh="07:00"), at(7)))
        self.assertTrue(nights.still_on(ev(), at(3)))
        self.assertFalse(nights.still_on(ev(), at(4)))
        self.assertTrue(nights.still_on(ev(h="00:30", nd=1, eh="06:00"), at(5)))
        self.assertFalse(nights.still_on(ev(h="13:00", eh="23:00"), at(1)))


class LateParties(unittest.TestCase):
    def kind(self, *a, **k):
        e = ev(*a, **k); e["c"] = k.get("c", "live"); return nights.late_party(e)

    def test_a_guess_that_runs_until_five_is_a_club_night(self):
        self.assertTrue(self.kind("jamr", "No Borders", v="The Tequila Club", h="22:00", eh="05:00"))
        self.assertTrue(self.kind("iamsterdam", "Latin Wednesday", v="OUT Latin Club", h="22:00", eh="03:00", c="music"))

    def test_concerts_stay(self):
        self.assertFalse(self.kind("jamr", "Steve Levi Live", h="22:00", eh="04:00"))
        self.assertFalse(self.kind("jamr", "No Borders", h="22:00"))                         # no end time: not known
        self.assertFalse(self.kind("jamr", "No Borders", h="20:00", eh="23:00"))
        self.assertFalse(self.kind("bourbonstreet", "SOULJAMZ", h="23:00", eh="03:00"))      # the venue's own word stands

    def test_a_wednesday_night_is_on_wednesdays(self):
        import datetime, iamsterdam
        week = [datetime.date(2026, 12, 30) + datetime.timedelta(n) for n in range(8)]
        self.assertEqual([str(d) for d in iamsterdam.on_its_day("Latin Wednesday", week)], ["2026-12-30", "2027-01-06"])
        self.assertEqual(iamsterdam.on_its_day("Kerstcircus", week), week)
        self.assertEqual(iamsterdam.on_its_day("Friday", week[:2]), week[:2])
        self.assertEqual(iamsterdam.on_its_day("Friday to Sunday", week), week)


class Listing(unittest.TestCase):
    def test_ra_event(self):
        page = lambda **v: {"data": {"eventListings": {"data": [{"event": {"id": str(i), "title": "X", "date": "2027-01-16T00:00:00.000", "startTime": "2027-01-16T23:00:00.000", "contentUrl": "/events/1", **x}} for i, x in enumerate(v["evs"])]}}}
        import datetime
        out = ra.parse_pages([page(evs=[{"venue": {"name": "Shelter", "address": "Overhoeksplein 3, Amsterdam"}, "genres": [{"name": "House"}], "artists": [{"name": "A", "soundcloud": "https://www.soundcloud.com/a_b"}]},
                                        {"venue": {"name": "Gasfabriek", "address": "Bolwerk 1, Alkmaar"}}, {"venue": {"name": "Club X", "address": "Haarlemmerdijk 1, Haarlemmerweg, Amsterdam"}}])], datetime.date(2027, 1, 1))
        self.assertEqual([e["v"] for e in out], ["Shelter", "Club X"])
        self.assertEqual((out[0]["dj"], out[0]["g"]), ([["A", "https://soundcloud.com/a_b"]], ["House"]))

    def test_sounds_named_in_title_or_text(self):
        for text, want in [("Amsterdam Nights: Hard Techno Rave", ["Hard Techno"]), ("AFROBEAT VS AMAPIANO", ["Afrobeats", "Amapiano"]), ("R&B Sundays", ["R&B"]),
                           ("Dansfeest met house en techno", ["House", "Techno"]), ("Latin @ Orchid House", []), ("Agrio: CC:DISCO!, Tjade", []), ("Silent disco", []), ("Garage Noord", [])]:
            self.assertEqual(nights.sounds_said(text), want, text)


if __name__ == "__main__": unittest.main()
