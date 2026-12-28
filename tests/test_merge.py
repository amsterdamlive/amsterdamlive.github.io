"""Listings of one event from several sources become one; the same title at two venues stays two."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build


def ev(s, t, v, h=None, c="music", d="2027-01-06", **kw):
    e = {"s": s, "t": t, "v": v, "c": c, "d": d, "u": "https://example.org/" + s, **kw}
    if h: e["h"] = h
    return e


def merge(*events):
    per = {}
    for e in events: per.setdefault(e["s"], []).append(e)
    return build.merge_same_night(build.merge(per))


class Merge(unittest.TestCase):
    def test_club_night_gets_the_line_up(self):
        out = merge(ev("shelter", "Club Night", "Shelter Amsterdam", "23:00", c="club"), ev("ra", "Kyra Khaldi, Sam Girling", "Shelter", "23:00", c="club"))
        self.assertEqual([(e["s"], e["t"]) for e in out], [("shelter", "Kyra Khaldi, Sam Girling")])

    def test_exhibition_told_by_museum_and_agenda(self):
        ex = lambda s, t, d, ed, v="Van Gogh Museum": ev(s, t, v, c="exhibition", d=d, ed=ed)
        out = build.merge_exhibitions([ex("iamsterdam", "Tentoonstelling Whistler in het Van Gogh Museum", "2026-10-16", "2027-01-10"), ex("vangogh", "Whistler. Dandy en dwarsdenker", "2026-12-23", "2027-01-10"),
                                       ex("iamsterdam", "Yoshitoshi", "2026-10-01", "2027-01-04"), ex("iamsterdam", "Whistler", "2026-10-16", "2027-01-10", "Rijksmuseum")])
        self.assertEqual(sorted((e["s"], e["t"][:9], e["d"]) for e in out), [("iamsterdam", "Whistler", "2026-10-16"), ("iamsterdam", "Yoshitosh", "2026-10-01"), ("vangogh", "Whistler.", "2026-10-16")])

    def test_one_page_listed_twice_by_its_own_source(self):
        ex = lambda d: {"s": "dehallen", "t": "Colour beyond the Grey", "d": d, "ed": "2027-02-26", "c": "exhibition", "v": "De Hallen", "u": "https://x.nl/grey"}
        out = build.merge_exhibitions([ex("2027-01-07"), ex("2027-01-10")])
        self.assertEqual([e["d"] for e in out], ["2027-01-07"])

    def test_same_title_other_venue_stays(self):
        out = merge(ev("cinetol", "Jam Session", "Cinetol", "20:00"), ev("ra", "Jam Session", "Skatecafe", "20:00"),
                    ev("iamsterdam", "Jam Session", "Bimhuis", "21:00"))
        self.assertEqual(len(out), 3)

    def test_third_listing_joins_the_right_venue(self):
        out = merge(ev("cinetol", "Open Mic", "Cinetol", "20:00"), ev("mezrab", "Open Mic", "Mezrab", "20:00"),
                    ev("iamsterdam", "Open Mic", "Mezrab", "20:00", p="€5"))
        self.assertEqual({e["v"]: e.get("p") for e in out}, {"Cinetol": None, "Mezrab": "€5"})

    def test_one_house_two_names(self):
        self.assertEqual(len(merge(ev("ra", "Homohop", "Club Annie", "23:00"), ev("ia_melkweg", "Homohop", "Melkweg", "23:00"))), 1)
        self.assertEqual(len(merge(ev("paradiso", "Super-Sonic Series", "Skatecafe", "19:00"), ev("iamsterdam", "Super-Sonic Series", "Het Skatecafé", "20:00"))), 1)

    def test_own_site_beats_ra_whatever_the_order(self):
        for order in (0, 1):
            pair = [ev("ra", "Night Shift", "RADION", "23:00", c="club", p="€15", eh="06:00"), ev("radion", "Night Shift", "Radion Amsterdam", c="club")]
            out = merge(*(pair if order else pair[::-1]))
            self.assertEqual(len(out), 1)
            self.assertEqual((out[0]["s"], out[0]["a"], out[0]["h"], out[0]["eh"], out[0]["p"]), ("radion", ["ra"], "23:00", "06:00", "€15"))

    def test_what_the_kept_listing_says_is_not_overwritten(self):
        out = merge(ev("radion", "Night Shift", "RADION", "22:00", p="€10"), ev("ra", "Night Shift", "RADION", "23:00", p="€15", eh="06:00"))
        self.assertEqual((len(out), out[0]["h"], out[0]["p"], out[0].get("eh")), (1, "22:00", "€10", None))

    def test_copy_goes_to_the_closest_session(self):
        out = merge(ev("frascati", "Hamlet", "Frascati", "14:00", c="theatre"), ev("frascati", "Hamlet", "Frascati", "20:00", c="theatre"),
                    ev("iamsterdam", "Hamlet", "Frascati", "20:00", c="theatre", p="€18"))
        self.assertEqual({e["h"]: e.get("p") for e in out}, {"14:00": None, "20:00": "€18"})

    def test_no_real_venue_is_the_same_event(self):
        for v in ("", "Amsterdam", "Various locations"):
            self.assertEqual(len(merge(ev("cinetol", "Jam Session", "Cinetol", "20:00"), ev("iamsterdam", "Jam Session", v, "20:00"))), 1, v)

    def test_protest_place_in_other_words(self):
        out = merge(ev("xr", "Klimaatmars", "Dam", "13:00", c="protest"), ev("radar", "Klimaatmars", "Paleisstraat 1", "13:00", c="protest"))
        self.assertEqual(len(out), 1)

    def test_exhibition_at_the_same_spot_under_another_name(self):
        spot = {"la": 52.3580, "lo": 4.8810, "ed": "2027-03-01"}
        out = merge(ev("eye", "Light Years", "Gebouw A", c="exhibition", **spot), ev("iamsterdam", "Light Years", "Pand B", c="exhibition", **spot))
        self.assertEqual(len(out), 1)
        far = {**spot, "la": 52.40}
        out = merge(ev("eye", "Light Years", "Gebouw A", c="exhibition", **spot), ev("iamsterdam", "Light Years", "Pand B", c="exhibition", **far))
        self.assertEqual(len(out), 2)

    def test_flock_plays_in_the_treehouse(self):
        out = merge(ev("flock", "Signature Show - Short Waves", "Flock Theatre", "19:30", c="theatre"), ev("iamsterdam", "Feel-good theatre: Signature Show", "Treehouse NDSM", "19:30", c="theatre"),
                    ev("treehouse", "Soundpainting Laboratory", "Treehouse NDSM", "19:00"))
        self.assertEqual([(e["s"], e["v"]) for e in out], [("treehouse", "Treehouse NDSM"), ("flock", "Flock Theatre")])

    def test_a_name_inside_another_name(self):
        same = lambda a, b: build.same_venue({"v": a}, {"v": b})
        self.assertEqual([same("Sloterkerk", "Buiksloterkerk"), same("Concertgebouw", "Het Koninklijk Concertgebouw"), same("Theater Bellevue", "Theater Bellevue Amsterdam"), same("Paradiso Noord", "Paradiso Noord · Grote Zaal"), same("Stadsschouwburg", "ITA")], [0, 2, 2, 2, 2])

    def test_city_is_no_name(self):
        self.assertEqual((build.same_venue({"v": "Pathé City"}, {"v": "City of Wesopa"}), build.same_venue({"v": "Pathé City"}, {"v": "Pathé City Amsterdam"})), (0, 2))

    def test_film_extras_come_from_what_the_cinema_says(self):
        for title, want in (("Kain + Nagesprek", ["Q&A"]), ("Playtime (70mm)", ["70mm"]), ("Control (2007) incl. introduction", ["Intro"]),
                            ("The Introvert", None), ("Q", None)):
            self.assertEqual(merge(ev("lab111", title, "LAB111", "20:00", c="film"))[0].get("fx"), want, title)

    def test_eye_screening_labels(self):
        import datetime, json
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parsers"))
        import eye
        show = lambda h, **kw: {"startDateTime": f"2027-01-06T{h}:00+01:00", "production": [{"title": "Dune", "url": "u"}], **kw}
        text = json.dumps({"data": {"items": [show("12:00", label="0", carrier=[{"carrier": "8f34ffe1-bc79"}]), show("20:00", label="1", carrier=[{"carrier": "342d5a1e-f6e0"}]),
                                              show("22:00", label="2", carrier=[{"carrier": None}]), show("23:00")]}})
        out = eye.parse(text, datetime.date(2027, 1, 6))
        self.assertEqual([e.get("fx") for e in out], [None, ["70mm", "Intro"], ["Q&A"], None])

class Faults(unittest.TestCase):
    def test_agenda_naming_another_venue_gives_way(self):
        out = merge(ev("occii", "Pretty Ugly Night", "OCCII", h="20:00"), ev("amsterdamalternative", "Pretty Ugly Night", "Filmhuis Cavia", h="20:00"))
        self.assertEqual([e["v"] for e in out], ["OCCII"])

    def test_line_without_time_joins_the_timed_one(self):
        a = ev("iamsterdam", "Hedda Gabler", "Nationale Opera & Ballet", h="20:00")
        b = dict(a); b.pop("h")
        for pair in ((a, b), (b, a)):
            out = build.merge_same_night([dict(x) for x in pair])
            self.assertEqual([e.get("h") for e in out], ["20:00"])

    def test_two_sessions_stay(self):
        a = ev("iamsterdam", "Cinderella", "Nationale Opera & Ballet", h="14:00")
        self.assertEqual(len(build.merge_same_night([a, dict(a, h="20:00")])), 2)

if __name__ == "__main__":
    unittest.main()
