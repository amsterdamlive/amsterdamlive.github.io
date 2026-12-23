"""The shared reader (_auto), the spare reader (_spare) and the polite fetcher's rules (_net)."""
import datetime, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "parsers"))
import _auto, _net, _spare, venues

T = datetime.date(2026, 12, 23)
D = datetime.date


def page(items): return "<html><body><main><ul>" + "".join(items) + "</ul></main></body></html>"
def item(slug, title, when): return f'<li><a href="/agenda/{slug}"><h3>{title}</h3></a><p>{when}</p></li>'


class Dates(unittest.TestCase):
    def days(self, txt): return [x[2] for x in _auto.dates_in(txt, T)]

    def test_year_rolls_over(self): self.assertEqual(self.days("za 9 januari"), [D(2027, 1, 9)])
    def test_wrong_weekday_is_not_believed(self): self.assertEqual(self.days("ma 9 januari"), [])
    def test_far_date_without_year_or_weekday(self): self.assertEqual(self.days("16 juni"), [])
    def test_far_date_with_year(self): self.assertEqual(self.days("16 juni 2027"), [D(2027, 6, 16)])


class Times(unittest.TestCase):
    def test_tight_hyphen(self): self.assertEqual(_auto.times_in("20:30-22:30 Kai Young"), ("20:30", "22:30"))
    def test_phone_number(self): self.assertEqual(_auto.times_in("020-1234567"), (None, None))
    def test_doors_come_second(self): self.assertEqual(_auto.times_in("Deuren open 19:00, aanvang 20:00")[0], "20:00")


class Read(unittest.TestCase):
    def test_list(self):
        got = _auto.read(page([item("a", "Trio Alfa", "za 9 januari 20:30"), item("b", "Bert Blom", "zo 10 januari 15:00"), item("c", "Koor Cirkel", "vr 15 januari 20:00")]), "https://x.nl/agenda", T)
        self.assertEqual([(e["t"], e["d"], e.get("h")) for e in got],
                         [("Trio Alfa", D(2027, 1, 9), "20:30"), ("Bert Blom", D(2027, 1, 10), "15:00"), ("Koor Cirkel", D(2027, 1, 15), "20:00")])

    def test_page_without_events(self): self.assertEqual(_auto.read("<body><p>Geen agenda</p></body>", "https://x.nl/", T), [])

    def test_event_page(self):
        f = _auto.page_facts("<body><main><h1>Show</h1><aside>Datum 30/01/2027 Prijs €39.00 Deuren open 18.30 Start show 19:30 Einde show 23.00</aside></main></body>", "https://x.nl/e", T, D(2027, 1, 30))
        self.assertEqual((f.get("h"), f.get("eh"), f.get("p")), ("19:30", "23:00", "39"))


class Spare(unittest.TestCase):
    html = page([item("a", "Trio Alfa", "za 9 januari 20:30"), item("b", "Bert Blom", "zo 10 januari 15:00"), item("c", "Koor Cirkel", "vr 15 januari 20:00"), item("d", "Dans Delta", "za 16 januari 20:00")])
    def old(self, *rows): return [{"t": t, "d": d, "v": "Zaal", "c": "live", "s": "zaal", "u": "https://x.nl", "p": "€10"} for t, d in rows]

    def test_stands_in_when_the_old_events_come_back(self):
        got, sees = _spare.look("zaal", [self.html], "https://x.nl/agenda", self.old(("Trio Alfa", "2027-01-09"), ("Bert Blom", "2027-01-10"), ("Koor Cirkel", "2027-01-15")), T)
        self.assertEqual((len(got), sees), (4, 4))
        self.assertEqual((got[0]["p"], got[3]["t"], got[3]["v"], got[3]["c"]), ("€10", "Dans Delta", "Zaal", "live"))

    def test_only_counts_when_unproven(self):
        self.assertEqual(_spare.look("zaal", [self.html], "https://x.nl/agenda", self.old(("Iets anders", "2027-01-09")), T), ([], 4))
        self.assertEqual(_spare.look("zaal", [self.html], "https://x.nl/agenda", [], T), ([], 4))


class Venues(unittest.TestCase):
    def test_table(self):
        for k, c in venues.VENUES.items():
            self.assertTrue(c["name"] and c["url"].startswith("https://") and c["c"], k)
            self.assertIn(c.get("kind"), venues.KINDS, k)


if __name__ == "__main__": unittest.main()
