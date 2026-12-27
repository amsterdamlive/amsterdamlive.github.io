"""The shared reader (_auto), the spare reader (_spare), later pages (_pager) and the polite fetcher's rules (_net)."""
import datetime, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "parsers"))
import _auto, _net, _pager, _spare, venues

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
    def test_two_dates_side_by_side_are_a_run(self):
        got = [e for e in _auto.read(page([item("a", "Vestiges", "17.09.2026 21.03.2027"), item("b", "Kijkdoos", "3 t/m 12 januari 2027")]), "https://x.nl/agenda", T)]
        self.assertEqual([(e["d"], e.get("ed")) for e in got if e["t"] == "Vestiges"], [(D(2026, 9, 17), D(2027, 3, 21))])


    def test_dates_written_apart(self):
        self.assertEqual(self.days("07 / 01 / 2027 - 20:00"), [D(2027, 1, 7)])
        self.assertEqual(self.days("Sun 10 01 27"), [D(2027, 1, 10)])
        self.assertEqual(self.days("Sun 11 01 27"), [])                       # a Monday: some other three numbers
    def test_two_days_in_one_month(self):
        self.assertEqual(sorted(self.days("May 2 & 3, 2027")), [D(2027, 5, 2), D(2027, 5, 3)])
        self.assertEqual(self.days("January 9 & 10 am"), [D(2027, 1, 9)])
        self.assertEqual(_auto._strip_when("Usama Siddiquee \u2022 May 2 & 3, 2027", T), "Usama Siddiquee")


class LaterPages(unittest.TestCase):
    """A list that goes on after page 1. Found by itself, so no source has to be told."""
    def test_a_link_to_the_next_page(self):
        for link, want in (('<a href="?pno=2">\u203a</a>', "https://x.nl/agenda?pno={n}"), ('<a href="/agenda/page/2/" class="next">Volgende &raquo;</a>', "https://x.nl/agenda/page/{n}/"),
                           ('<a href="/agenda?p54_page=2#list">Volgende</a>', "https://x.nl/agenda?p54_page={n}"), ('<link rel="next" href="https://www.x.nl/agenda?paged=2">', "https://www.x.nl/agenda?paged={n}")):
            self.assertEqual(_pager.pattern(f"<html><body>{link}</body></html>", "https://x.nl/agenda"), want)
    def test_no_next_page(self):
        for html in ("<a href='/agenda/2'>Next show</a>", "<a href='/nieuws?page=2'>2</a>", "<a href='https://other.nl/?page=2'>Next</a>", "<a href='/agenda?page=1'>Next</a>", ""):
            self.assertIsNone(_pager.pattern(html, "https://x.nl/agenda"), html)
    def test_lists_filled_by_script(self):
        self.assertEqual(_pager.pattern('<script>window.FWP_JSON = {"prefix":"_","x":{"pager":{"page":1,"total_pages":12}}}</script>', "https://x.nl/tickets/"), "https://x.nl/tickets/?_paged={n}")
        self.assertIsNone(_pager.pattern('<script>window.FWP_JSON = {"prefix":"_","x":{"pager":{"page":1,"total_pages":1}}}</script>', "https://x.nl/tickets/"))
        self.assertEqual(_pager.pattern('<span class="pagination-info" data-href="/en/agenda/p" data-total="4"></span>', "https://x.nl/en/agenda"), "https://x.nl/en/agenda/p{n}")

    def read(self, pages):
        """What fetch() keeps of a site with these pages, and which addresses it asked."""
        asked = []
        def get(url, **k):
            asked.append(url)
            if url not in pages: raise RuntimeError("HTTP 404")
            return pages[url], url
        cfg = venues.V("X", "https://x.nl/agenda", "theatre")
        got = [["https://x.nl/agenda", pages["https://x.nl/agenda"]]]
        with mock.patch.object(_net, "get", get): venues._read_on(cfg, got, T, "https://x.nl/agenda?page={n}")
        return [u for u, _ in got], asked

    def test_stops_where_the_archive_starts(self):
        first, second = page([item("a", "Hamlet", "za 9 januari 2027"), item("b", "Macbeth", "zo 10 januari 2027")]), page([item("c", "Othello", "za 16 januari 2027"), item("d", "Lear", "zo 17 januari 2027")])
        old = page([item("e", "Medea", "za 5 september 2026"), item("f", "Elektra", "zo 6 september 2026")])
        got, asked = self.read({"https://x.nl/agenda": first, "https://x.nl/agenda?page=2": second, "https://x.nl/agenda?page=3": old, "https://x.nl/agenda?page=4": old})
        self.assertEqual(got, ["https://x.nl/agenda", "https://x.nl/agenda?page=2"])
        self.assertEqual(len(asked), 2)


class Standing(unittest.TestCase):
    """A house's own weekly shows, which its list names without a date."""
    def days(self, when):
        html = f"<html><body><h1>The Show \u2022 Boom</h1><p>Calendar Day: {when} Clock Time: 22:15</p></body></html>"
        return [(e["d"], e.get("h")) for e in venues._standing({"name": "X", "c": "comedy", "addr": None}, [["https://x.nl/shows/a/", html]], T)]
    def test_every_friday(self):
        got = self.days("Fridays and Saturdays")
        self.assertEqual(got[0], ("2027-01-02", "22:15"))                     # 25 and 26 December and 1 January are left out
        self.assertEqual({D.fromisoformat(d).weekday() for d, _ in got}, {4, 5})
    def test_some_fridays_is_not_every_friday(self): self.assertEqual(self.days("Selected Fridays"), [])


class Names(unittest.TestCase):
    def test_no_name_is_used_twice(self):
        """A second UNTIL or LEAD further down a file silently replaces the first: this happened twice."""
        import ast, glob
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        for f in glob.glob(os.path.join(root, "*.py")) + glob.glob(os.path.join(root, "parsers", "*.py")):
            seen = set()
            for n in ast.parse(open(f, encoding="utf-8").read()).body:
                names = [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [t.id for t in n.targets if isinstance(t, ast.Name)] if isinstance(n, ast.Assign) else []
                uses = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)} if isinstance(n, ast.Assign) else set()
                for name in names:
                    self.assertFalse(name in seen and name not in uses, f"{os.path.basename(f)}: {name} is defined twice")
                    seen.add(name)


class Agenda(unittest.TestCase):
    def test_amsterdam_alternative_after_new_year(self):
        import amsterdamalternative
        md = lambda day, n: f"{day}\n\n[**OCCII** // 20:00 // € 10\n\n## Night {n}](/agenda/{n}/night-{n})\n\n"
        got = amsterdamalternative.parse(md("Thursday 31 December", 1) + md("Thursday 07 January 2027", 2) + md("Friday 08 January (2027)", 3), T)
        self.assertEqual([e["d"] for e in got], ["2026-12-31", "2027-01-07", "2027-01-08"])


class Times(unittest.TestCase):
    def test_tight_hyphen(self): self.assertEqual(_auto.times_in("20:30-22:30 Kai Young"), ("20:30", "22:30"))
    def test_phone_number(self): self.assertEqual(_auto.times_in("020-1234567"), (None, None))
    def test_until_is_an_end(self):
        self.assertEqual(_auto.times_in("Doors open 16:00 · until 22:00"), ("16:00", "22:00"))
        self.assertEqual(_auto.times_in("tot 17:00"), (None, None))
        self.assertEqual(_auto.times_in("inloop tot 20:00, start 20:30")[0], "20:30")
    def test_h_as_unit(self):
        self.assertEqual(_auto.times_in("TIME: 20H - 22H30 (Doors open 19H45)"), ("20:00", "22:30"))
        self.assertEqual(_auto.times_in("duur 2h"), (None, None))
    def test_hidden_hour_that_is_off(self):
        evs = [{"t": "A", "d": D(2027, 1, 9), "h": "13:30"}, {"t": "B", "d": D(2027, 1, 10), "h": "21:15"}]
        _auto._clock(evs, "za 9 januari 12:30 A zo 10 januari 20:15 B"); self.assertEqual([e["h"] for e in evs], ["12:30", "20:15"])
    def test_hidden_price_of_zero(self):
        evs = [{"t": "A", "price": "0"}, {"t": "B", "price": "0.00", "txt": "Gratis toegang"}]
        _auto._free(evs); self.assertEqual([e.get("price") for e in evs], [None, "0.00"])
    def test_open_with_a_dash_are_the_hours(self):
        self.assertEqual(_auto.times_in("Open: 17:00 - 19:00"), ("17:00", "19:00"))
        self.assertEqual(_auto.times_in("Doors open: 19:30 - 20:00 start")[0], "20:00")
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


class OwnDays(unittest.TestCase):
    """Items that carry their days in the code, the way de Appel keeps its archive under the heading of the next open day."""
    def block(self, days, words, slug="x", name="data-dates"):
        return f"<div class=ev {name}='{days}'><div class=name><a href='/events/{slug}'>{words}</a></div></div>"
    def read(self, *blocks, **opt):
        return _auto.read("<body><main><div class=day>december 27</div><div>" + "".join(blocks) + "</div></main></body>", "https://x.nl/", T, **opt)

    def test_old_items_do_not_get_the_date_above_them(self):
        got = self.read(self.block("2026-12-27", "12:00–18:00<br><p>Opening</p>", "1", "data-date"), self.block('["2021-04-29"]', "20:00–21:00<br><p>Interview</p>", "2"),
                        self.block("[]", "18:00<br><p>Livestream</p>", "3"), link=r"/events/.")
        self.assertEqual([(e["t"], e["d"], e["h"], e["eh"]) for e in got], [("Opening", D(2026, 12, 27), "12:00", "18:00")])

    def test_only_the_days_to_come(self):
        got = self.read(self.block('["2026-11-30","2027-01-11","2027-01-25"]', "19:00–21:00<br><p>Koor</p>"), item=".ev", title=".name")
        self.assertEqual([(e["t"], e["d"], e["h"]) for e in got], [("Koor", D(2027, 1, 11), "19:00"), ("Koor", D(2027, 1, 25), "19:00")])

    def test_open_nearly_every_day_is_one_run(self):
        days = [str(D(2026, 12, 12) + datetime.timedelta(days=i)) for i in range(40) if i % 7 != 2]
        got = self.read(self.block("2026-12-27", "12:00–18:00<br><p>Show</p>", name="data-date"), self.block(str(days).replace("'", '"'), "12:00–20:00<br><p>Show</p>"), item=".ev", title=".name")
        self.assertEqual([(e["t"], e["d"], e.get("ed")) for e in got], [("Show", D(2026, 12, 12), D(2027, 1, 20))])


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
    def test_many_starts_a_day_are_one_line(self):
        evs = [{"t": "Tour", "d": "2027-01-09", "v": "X", "h": f"{h}:00"} for h in range(10, 16)] + [{"t": "Play", "d": "2027-01-09", "v": "X", "h": "20:00"}]
        self.assertEqual([(e["t"], e["h"], e.get("eh")) for e in venues._slots(evs)], [("Tour", "10:00", "15:00"), ("Play", "20:00", None)])
    def test_country_codes_keep_their_capitals(self):
        self.assertEqual(venues._calm("WRONG MAN (BE) + FEAR OF SIN (DE) + THE EXHALE"), "Wrong Man (BE) + Fear of Sin (DE) + the Exhale")
    def test_until_a_date_is_a_run(self):
        got = _auto.read(page([item("a", "De Kooning", "t/m 17 januari 2027"), item("b", "Prenten", "t/m 31 mei 2027")]), "https://x.nl/agenda", T)
        self.assertEqual([(e["d"], e["ed"]) for e in got], [(None, D(2027, 1, 17)), (None, D(2027, 5, 31))])
    def test_wide_price(self): self.assertEqual([venues._price(x) for x in ("19.50-250", "10-20")], ["from €19,50", "€10-20"])
    def test_a_clock_with_seconds_is_not_a_start(self):
        read = lambda stamp: _auto.read(page([f'<li><a href="/agenda/{x}"><h3>Buurt {x}</h3></a><time datetime="2027-01-0{i}T{stamp}+0000">VR 0{i}|01|2027</time></li>' for i, x in ((8, "koffie"), (9, "feest"))]), "https://x.nl/agenda", T, title="h3")
        self.assertEqual([e.get("h") for e in read("19:52:28")], [None, None])
        self.assertEqual([e.get("h") for e in read("19:30:00")], ["19:30", "19:30"])
    def test_months_in_a_link(self):
        self.assertEqual(venues._urls({"url": "https://x.nl/?month={yyyymm}", "span": 2}, T), ["https://x.nl/?month=202612", "https://x.nl/?month=202701"])
    def test_calendar_feed_follows_the_category_rules(self):
        ics = "BEGIN:VEVENT\nDTSTART;TZID=Europe/Amsterdam:20270106T170000\nDTEND;TZID=Europe/Amsterdam:20270106T190000\nSUMMARY:Buurtkeuken\nCATEGORIES:Koken & Eten\nEND:VEVENT"
        self.assertEqual([(e["c"], e["h"]) for e in venues._ics({"url": "u", "c": "community", "cats": [(r"eten", "food")]}, ics, T)], [("food", "17:00")])
    def test_table(self):
        for k, c in venues.VENUES.items():
            self.assertTrue(c["name"] and c["url"].startswith("https://") and c["c"], k)
            self.assertIn(c.get("kind"), venues.KINDS, k)


class Zaal100(unittest.TestCase):
    PAGE = ('<article class="agenda-item"><a href="https://z/1"><span class="datum">12</span><span class="maand">01</span><h2 class="titel">Trio Boeren</h2><div class="tijd">21:00</div></a></article>'
            '<article class="agenda-item"><a href="https://z/2"><span class="datum">19</span><span class="maand">01</span><h2 class="titel">Geen jazz (afgelast)</h2></a></article>'
            '<article class="agenda-item galerie"><a href="https://z/expo"><h4 class="voor-titel">tot 30 januari:</h4><h2 class="titel">Beeldvondsten</h2></a></article>'
            '<div class="elkedag"><h5>Elke dinsdag</h5><h4><a href="https://z/jazz">Impro Jazzcafé</a></h4><p>€5 | 21:00</p><hr class="x"/>'
            '<h5>Elke 3e donderdag</h5><h4>Dichters</h4><hr/><h5>Elke donderdag</h5><h4>Oktopedians</h4><p>luisteren gratis</p><p>meedoen €5 | 20:00</p></div></aside>')

    def test_standing_nights_and_exhibition(self):
        import zaal100
        evs = zaal100.parse(self.PAGE, T)
        self.assertEqual([(e["d"], e["h"], e["p"]) for e in evs if e["t"] == "Impro Jazzcafé"], [("2026-12-29", "21:00", "€5"), ("2027-01-05", "21:00", "€5")])   # 12 and 19 January have their own listing
        self.assertEqual([(e["d"], e["p"]) for e in evs if e["t"] == "Oktopedians"], [("2027-01-07", "Free"), ("2027-01-14", "Free")])                               # not on 24 and 31 December
        self.assertEqual([(e["ed"], e["c"]) for e in evs if e["t"] == "Beeldvondsten"], [("2027-01-30", "exhibition")])
        self.assertFalse([e for e in evs if e["t"] == "Dichters" or "Geen" in e["t"]])


if __name__ == "__main__": unittest.main()
