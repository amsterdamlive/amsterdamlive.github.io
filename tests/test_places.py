"""One place keeps one name, however an agenda spells it; two days in a row show on both days; no codes in a title."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build, places


def at(v, n=1, la=52.37, lo=4.89, c="music"): return [{"v": v, "c": c, "la": la, "lo": lo, "ar": "Centrum"} for _ in range(n)]


def names(*groups, **kw):
    events = [e for g in groups for e in g]
    places.unify(events, **kw)
    return [e["v"] for e in events]


class OnePlace(unittest.TestCase):
    def test_same_letters_are_one_place(self):
        self.assertEqual(set(names(at("NieuwLand", 3), at("Nieuwland"))), {"NieuwLand"})
        self.assertEqual(set(names(at("Loods 6"), at("Loods6", 2))), {"Loods6"})
        self.assertEqual(set(names(at("Café Parisius", 2), at("Cafe Parisius"))), {"Café Parisius"})
        self.assertEqual(set(names(at("Splendor Amsterdam", 5), at("Splendor"))), {"Splendor"})          # the short name, also when the long one is used more

    def test_small_words_only_when_close(self):
        self.assertEqual(set(names(at("Museum Rembrandthuis", 2), at("Museum Het Rembrandthuis"))), {"Museum Rembrandthuis"})
        self.assertEqual(set(names(at("Het Witte Kerkje", 2), at("Witte Kerkje", la=52.33))), {"Het Witte Kerkje", "Witte Kerkje"})
        self.assertEqual(set(names(at("De Dam", 2), [{"v": "Dam", "c": "music"}])), {"De Dam", "Dam"})          # no pin: cannot tell

    def test_chosen_by_hand_and_cinemas_win(self):
        self.assertEqual(set(names(at("NIEUWLAND", 9), at("Nieuwland"), fixed=["Nieuwland"])), {"Nieuwland"})
        self.assertEqual(set(names(at("LAB 111", 9), at("LAB111", c="film"))), {"LAB111"})

    def test_rooms_and_pins_follow(self):
        e = at("Bimhuis", 3) + at("BIMHUIS · Foyer", la=52.38)
        places.unify(e)
        self.assertEqual((e[-1]["v"], e[-1]["la"]), ("Bimhuis · Foyer", 52.37))

    def test_other_places_stay(self):
        v = ["Amsterdam", "Theater Amsterdam", "Q-Factory", "Volkshotel · Doka", "Volkshotel · Canvas", ""]
        self.assertEqual(names(*[at(x) for x in v]), v)

    def test_name_stays_the_same_next_time(self):
        self.assertEqual(set(names(at("Theater De Richel", 3), at("Theater de Richel", 2), previous=at("Theater de Richel", 5))), {"Theater de Richel"})


class TwoDays(unittest.TestCase):
    ev = staticmethod(lambda **kw: {"t": "x", "v": "y", "s": "z", "d": "2027-01-06", "ed": "2027-01-07", "c": "theatre", **kw})
    days = staticmethod(lambda e: [(x["d"], x.get("ed")) for x in build.two_days([e])])

    def test_both_days(self):
        both = [("2027-01-06", None), ("2027-01-07", None)]
        self.assertEqual(self.days(self.ev(h="20:00")), both)
        self.assertEqual(self.days(self.ev(c="community")), both)

    def test_first_day_over(self):
        self.assertEqual(self.days(self.ev(d="2025-01-06", ed="2025-01-07")), [("2025-01-07", None)])

    def test_one_night(self):
        self.assertEqual(self.days(self.ev(c="club", h="21:00", eh="03:00")), [("2027-01-06", None)])
        self.assertEqual(self.days(self.ev(c="live", h="20:00")), [("2027-01-06", None)])
        self.assertEqual(self.days(self.ev(c="community", h="19:00", eh="01:00")), [("2027-01-06", None)])

    def test_runs_stay(self):
        self.assertEqual(self.days(self.ev(ed="2027-01-08")), [("2027-01-06", "2027-01-08")])
        self.assertEqual(self.days(self.ev(c="exhibition")), [("2027-01-06", "2027-01-07")])
        self.assertEqual(self.days(self.ev(ed="soon")), [("2027-01-06", "soon")])


class Tidy(unittest.TestCase):
    def test_codes_and_spaces(self):
        self.assertEqual(build.clean({"t": "Wolf&#8217;s  Hole\u200b", "v": "The\u00a0Movies"}), {"t": "Wolf’s Hole", "v": "The Movies"})
        self.assertEqual(build.clean({"t": "Summer\nwith Monika", "v": "Rialto\nCeintuurbaan 338"}), {"t": "Summer with Monika", "v": "Rialto"})


if __name__ == "__main__":
    unittest.main()
