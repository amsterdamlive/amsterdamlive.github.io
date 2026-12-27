"""Faults found on the live site before launch (27 December 2026), each as the rule that keeps it away."""
import datetime, json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import activismeagenda, agendas, build, details, nights


def ev(s, t, v, h=None, c="music", d="2027-01-06", **kw):
    e = {"s": s, "t": t, "v": v, "c": c, "d": d, "u": "https://example.org/" + s, **kw}
    if h: e["h"] = h
    return e


def merge(*events):
    per = {}
    for e in events: per.setdefault(e["s"], []).append(e)
    return build.merge_same_night(build.merge(per))


class Doubles(unittest.TestCase):
    def one(self, *events): self.assertEqual(len(merge(*events)), 1, [e["t"] for e in events])
    def both(self, *events): self.assertEqual(len(merge(*events)), 2, [e["t"] for e in events])

    def test_one_title_in_two_spellings(self):
        self.one(ev("bellevue", "VIER x VIER", "Theater Bellevue", "20:30"), ev("wearepublic", "Vierxvier 2026", "Theater Bellevue", "20:30"))
        self.one(ev("bellevue", "JA!", "Theater Bellevue", "20:00"), ev("ia_bellevue", "Niki Jacobs - JA!", "Theater Bellevue", "20:00"))
        self.one(ev("pllek", "Oud & Nieuw 2026", "Pllek", "18:30"), ev("offbeat", "New Year’s Eve 2026", "Pllek", "18:30"))
        self.one(ev("paradiso", "YEИDRY", "Tolhuistuin", "18:30", u="https://www.paradiso.nl/en/program/yendry/2941970"), ev("iamsterdam", "Yendry", "Tolhuistuin", "19:30"))

    def test_other_shows_in_one_house_stay(self):
        self.both(ev("bellevue", "Welkom", "Theater Bellevue", "20:00"), ev("ia_bellevue", "Raymi Sambo Maakt - Alles onder controle", "Theater Bellevue", "20:00"))
        self.both(ev("bellevue", "JA!", "Theater Bellevue", "15:00", eh="16:00"), ev("ia_bellevue", "Niki Jacobs - JA!", "Theater Bellevue", "20:00"))

    def test_the_same_hours_at_the_venue_in_other_words(self):
        own = ev("pllek", "Ademworkshop Amsterdam", "Pllek", "10:00", c="class", eh="13:00")
        self.one(own, ev("offbeat", "Breathwork workshop", "Pllek", "10:00", c="workshop", eh="13:00"))
        self.both(own, ev("offbeat", "Knitting", "Pllek", "10:00", c="workshop", eh="12:00"))
        self.both(own, ev("offbeat", "Breathwork workshop", "Pllek", "10:00", c="workshop"))
        halls = [ev("concertgebouw", "Bach in de Kleine Zaal", "Het Concertgebouw", "20:15", eh="22:15"), ev("concertgebouw", "Mahler in de Grote Zaal", "Het Concertgebouw", "20:15", eh="22:15"),
                 ev("iamsterdam", "Vioolrecital", "Het Concertgebouw", "20:15", eh="22:15")]
        self.assertEqual(len(merge(*halls)), 3)                                       # two halls: nobody knows which one it is

    def test_a_concert_that_moved_to_another_hall(self):
        own = ev("paradiso", "Scientist", "Parallel", "20:00", p="€23,50")
        out = merge(own, ev("iamsterdam", "Scientist", "Tolhuistuin", "20:00", p="from €23,50"))
        self.assertEqual([e["v"] for e in out], ["Parallel"])
        self.both(own, ev("iamsterdam", "Scientist", "Tolhuistuin", "20:00", p="€15"))
        self.both(ev("mulligans", "Open Mic", "Mulligans", "20:00", p="€5"), ev("iamsterdam", "Open Mic", "Cinetol", "20:00", p="€5"))

    def test_an_agenda_that_often_names_the_wrong_place_gives_way_to_another_agenda(self):
        t = "A lively, interactive wind jazz concert"
        out = merge(ev("amsterdamalternative", t, "Filmhuis Cavia", "11:00"), ev("offbeat", t, "Teatro Munganga", "11:00"))
        self.assertEqual([e["v"] for e in out], ["Teatro Munganga"])

    def test_a_night_after_midnight_filed_under_another_type(self):
        out = merge(ev("ra", "ONWARD 48H", "CLUB RAUM", "01:00", c="club", d="2027-01-01"), ev("offbeat", "ONWARD 48H", "CLUB RAUM", "01:00", c="other", d="2027-01-01"))
        self.assertEqual([(e["d"], e["nd"], e["c"]) for e in out], [("2026-12-31", 1, "club")])
        early = [ev("offbeat", "Winter swim", "Pllek", "04:00", c="sport", d="2027-01-01")]
        nights.to_evening(early)
        self.assertEqual(early[0]["d"], "2027-01-01")


class Fields(unittest.TestCase):
    def test_what_a_site_says_by_mistake(self):
        e = build.clean(ev("cinema", "A film", "Eye", "20:00", c="film", dr="[object Object]"))
        self.assertNotIn("dr", e)

    def test_from_midnight_to_midnight_is_no_hour(self):
        e = build.clean(ev("tolhuistuin", "Pop-up expo", "Tolhuistuin", "00:00", eh="23:30"))
        self.assertFalse({"h", "eh"} & set(e))
        self.assertEqual(build.clean(ev("melkweg", "Dusky", "Melkweg", "00:00", eh="05:00"))["h"], "00:00")

    def test_no_raw_addresses_in_a_description(self):
        for raw, good in (("Infokafee op de Binnenpret [http://binnenpr.home.xs4all.nl/index.htm] sinds 1984.", "Infokafee op de Binnenpret sinds 1984."),
                          ("Sarah Jeffery [https://x.com/en/sarah] presents:Max Richter’s Vivaldi", "Sarah Jeffery presents: Max Richter’s Vivaldi"),
                          ("All welcome.https://chaos.amsterdam/ Entrance in the garden", "All welcome. chaos.amsterdam Entrance in the garden"),
                          ("Mail yoga@nieuwland.cc [yoga@nieuwland.cc] first", "Mail yoga@nieuwland.cc first"),
                          ("Kaarten via www.meervaart.nl.", "Kaarten via www.meervaart.nl."), ("Zaal open: 19:30\nStart: 20:00", "Zaal open: 19:30\nStart: 20:00"),
                          ("A [sic] title [2027]", "A [sic] title [2027]")):
            self.assertEqual(details.readable(raw), good)

    def test_another_town(self):
        for v in ("Heroes Music Bar, Zaandam", "Jazzcafé NieuweMeer Aalsmeer", "Doornroosje"): self.assertTrue(build.elsewhere({"v": v}), v)
        for v in ("Van Houtenkerk", "Plofhuis7, Weesp", "Cinema Amstelveen", "Hotel Utrecht", "Café Rotterdam", "Haarlemmerplein", "Paradiso", "Schiphol", ""): self.assertFalse(build.elsewhere({"v": v}), v)


class WholeProgramme(unittest.TestCase):
    """An agenda's events are only left out as unknown to the venue when the venue's own list is really complete."""
    def left(self, *own):
        per = {}
        for e in own: per.setdefault(e["s"], []).append(e)
        per["offbeat"] = [ev("offbeat", "The Comedy Underground", "Theater de Richel", "21:00", c="comedy", d="2027-01-20")]
        rank = lambda s: 2 if s == "offbeat" else 0
        agendas.settle(per, set(), rank, lambda a, b: a["v"] == b["v"], lambda a, b: None)
        return len(per["offbeat"])

    def test_one_play_for_two_weeks_is_no_programme(self):
        play = [ev("richel", "Vier Crematies", "Theater de Richel", "20:15", d=f"2027-02-{i:02d}") for i in range(1, 15)]
        self.assertEqual(self.left(*play), 1)

    def test_neither_are_organisers_who_hire_the_hall(self):
        self.assertEqual(self.left(*[ev(f"club{i % 3}", f"Evening {i}", "Theater de Richel", "20:15", d=f"2027-02-{i:02d}") for i in range(1, 15)]), 1)

    def test_a_long_list_is(self):
        self.assertEqual(self.left(*[ev("richel", f"Show {i}", "Theater de Richel", "20:15", d=f"2027-02-{i:02d}") for i in range(1, 15)]), 0)


class Protests(unittest.TestCase):
    def test_a_sentence_is_no_venue(self):
        def place(title, first):
            return activismeagenda.parse(json.dumps([{"id": 1, "title": title, "description": f"<strong>{first}</strong> Amsterdam", "url": "u", "start_date": "2027-03-15 14:00:00"}]), datetime.date(2026, 12, 27))[0]["v"]
        self.assertEqual(place("Protest “Hands off the Middle East”, Dam, Amsterdam NL", "Protest “Hands off the Middle East”, Dam, Amsterdam NL"), "Dam")
        self.assertEqual(place("18u", "Stilte protest – samen met Palestijnen, Nederlanders, Israëli’s en anderen. We roepen op"), "Amsterdam")
        self.assertEqual(place("Vlaggen voor Palestina Amsterdam", "Lineausstraat 112, vlakbij Jumbo supermarkt, Amsterdam NL"), "Lineausstraat 112, vlakbij Jumbo supermarkt")


if __name__ == "__main__":
    unittest.main()
