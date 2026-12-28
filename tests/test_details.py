"""Titles, sold out, cancelled, umbrellas: the rules of details.py, with what real pages said."""
import contextlib, datetime, io, os, tempfile, unittest, unittest.mock
import build, details, labels, pagetimes, reading, runs
import _auto, venues

TODAY = datetime.date(2026, 12, 25)


def ev(**k): return {"t": "Band", "d": "2027-01-17", "h": "20:00", "v": "Zaal X", "s": "x", "c": "music", "u": "https://x.nl/agenda/band", **k}


class Titles(unittest.TestCase):
    def same(self, t, day="2027-01-04", venue=""): self.assertEqual(details.title(t, day, venue), (t, None))

    def test_sold_out(self):
        for t, new in (("Impulse Play Plus (SOLD OUT)", "Impulse Play Plus"), ("SOLD OUT - We are iT festival", "We are iT festival"), ("Siren Sessions (32) - UITVERKOCHT", "Siren Sessions (32)"),
                       ("Sound Bootcamp (FULL)", "Sound Bootcamp")):
            self.assertEqual(details.title(t), (new, "so"))
        self.assertEqual(details.title("Emi LC - bijna uitverkocht"), ("Emi LC", None))
        self.same("Sold Out Festival")
        self.assertEqual(details.title("Uitverkocht!"), ("Uitverkocht!", None))

    def test_own_date(self):
        for t, day, new in (("COMMUNITY KITCHEN 04/01", "2027-01-04", "COMMUNITY KITCHEN"), ("CEUVEL ACADEMIE 11/01: Privacy", "2027-01-11", "CEUVEL ACADEMIE: Privacy"),
                            ("16 JAN - Thuishaven with IOSIO", "2027-01-16", "Thuishaven with IOSIO"), ("KRAFT Techno 13th of February 2027", "2027-02-13", "KRAFT Techno"),
                            ("Open Podium 6 januari", "2027-01-06", "Open Podium"), ("De Trut Party - 03-01-2027", "2027-01-03", "De Trut Party"), ("COMMUNITY KITCHEN 08/03", "2027-03-08", "COMMUNITY KITCHEN")):
            self.assertEqual(details.title(t, day)[0], new)
        self.same("COMMUNITY KITCHEN 05/01")                          # another day: that may be information
        self.same("Kunst voor kinderen 4-7 jan")
        self.same("Herdenking 4 mei", "2027-05-04")
        self.same("Matinee 9 & 10 jan", "2027-01-10")

    def test_venue(self):
        for t, v, new in (("Marco Melissen – All Night Long - Basement Amsterdam", "Basement Amsterdam", "Marco Melissen – All Night Long"), ("Aufguss Sauna Ritual bij Stoom", "Stoom", "Aufguss Sauna Ritual"),
                          ("XL Reading Rave | Live Handpan | Posthoornkerk", "Posthoornkerk", "XL Reading Rave | Live Handpan")):
            self.assertEqual(details.title(t, None, v)[0], new)
        for t, v in (("Kerst in Paradiso", "Paradiso"), ("10 jaar Smartlappen Karaoke in Paradiso", "Paradiso"), ("Vulkanen, 7 jaar en ouder | Science in het Hemlab", "Hemlab")): self.same(t, None, v)

    def test_ends(self):
        self.assertEqual(details.title("Pastry & Coffee crawl \u2615\U0001f950")[0], "Pastry & Coffee crawl")
        self.assertEqual(details.title("Rondleiding door de tentoonstelling:")[0], "Rondleiding door de tentoonstelling")
        self.same("\u00a5\u00d8U$UK\u20ac")
        self.assertEqual(venues._calm("A NIGHT IN RED - A PARTY VS THE SUN"), "A Night in Red - A Party vs the Sun")

    def test_brackets(self):
        self.assertEqual(build.clean({"t": "UNOBSTRUCTED: [PLAYGROUND]"})["t"], "UNOBSTRUCTED: [PLAYGROUND]")
        self.assertEqual(build.clean({"t": "Band]"})["t"], "Band")


class Says(unittest.TestCase):
    def test_text(self):
        for t, what in (("Let op! Deze voorstelling is geannuleerd.", "off"), ("Dit concert is helaas uitverkocht.", "so"), ("The show is moved to Melkweg.", "off"), ("De show is verplaatst naar de Kleine Zaal.", None),
                        ("No tickets at the door if the show is sold out online", None), ("After a sold-out tour they are back", None), ("Vrijdag is uitverkocht, zaterdag nog kaarten", None)):
            self.assertEqual(details.says(t), what, t)

    def page(self, body, **k): return details.page_says("<html><body><h1>Band</h1>" + body + "</body></html>", ev(**k), TODAY)

    def test_page(self):
        self.assertEqual(self.page("<p>zo 17 januari 2027 20:00 Uitverkocht</p><p>zo 24 januari 2027 20:00 Tickets</p>"), "so")
        self.assertEqual(self.page("<p>zo 17 januari 2027 20:00 Tickets</p><p>zo 24 januari 2027 20:00 Uitverkocht</p>"), "")
        self.assertEqual(self.page("<p>zo 17 januari 2027 van 14:00 tot 18:00. After a complete Sold Out show in 2026.</p>", h="14:00"), "")
        self.assertEqual(self.page("<p>zo 17 januari 2027 20:00 Early bird: sold out, regular 20 euro</p>"), "")
        self.assertEqual(self.page("<p>zo 17 januari 2027 14:00 Uitverkocht zo 17 januari 2027 20:00 Tickets</p>"), "")
        self.assertEqual(self.page("<h1>Band (verplaatst)</h1><p>zo 17 januari 2027</p>"), "off")

    def test_schema(self):
        ld = '<script type="application/ld+json">{"@type":"Event","name":"Band","startDate":"2027-01-17T20:00","eventStatus":"https://schema.org/%s","offers":[{"availability":"https://schema.org/SoldOut"},{"availability":"https://schema.org/%s"}]}</script>'
        self.assertEqual(self.page(ld % ("EventScheduled", "SoldOut")), "so")
        self.assertEqual(self.page(ld % ("EventScheduled", "InStock")), "")
        self.assertEqual(self.page(ld % ("EventCancelled", "InStock")), "off")
        self.assertNotEqual(self.page(ld % ("EventCancelled", "SoldOut") + "<p>Uitverkocht</p>"), "off")


class Events(unittest.TestCase):
    def test_check_and_settle(self):
        pages = {"https://x.nl/a": "<h1>A</h1><p>26 december 2026 20:00 uitverkocht</p>", "https://x.nl/b": "<h1>B (geannuleerd)</h1>", "https://x.nl/c": "<h1>C</h1>"}
        evs = [ev(t=k[-1].upper(), u=k, d="2026-12-26") for k in pages] + [ev(t="Far", u="https://x.nl/far", d="2027-06-01")]
        asked = []
        def get(u): asked.append(u); reading.keep(u, pages[u])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "status.json")
            details.check(evs, TODAY, path=path, get=get)
            out, sold, off = details.settle(evs, TODAY, path=path)
            self.assertEqual((sorted(asked), sold, off), (sorted(pages), 1, 1))
            self.assertEqual([(e["t"], e.get("so")) for e in out], [("A", 1), ("C", None), ("Far", None)])
            asked.clear(); details.check(out, TODAY, path=path, get=get)
            self.assertEqual(asked, [])                                # answered today already

    def test_too_many_cancelled(self):
        evs = [ev(t=f"E{i}", u=f"https://y.nl/{i}", d="2026-12-26") for i in range(30)]
        for e in evs: reading.keep(e["u"], "<h1>Show (geannuleerd)</h1>")
        with tempfile.TemporaryDirectory() as d: self.assertEqual(len(details.settle(evs, TODAY, path=os.path.join(d, "s.json"))[0]), 30)

    def test_umbrella(self):
        hours = ("19:15", "20:00", "20:30")
        per = {"ia_h": [ev(s="ia_h", t="Festival X", d=f"2026-12-{d}", h=h) for d in (27, 28) for h in hours],
               "h": [ev(s="h", t=f"Show {h}", d=f"2026-12-{d}", h=h) for d in (27, 28) for h in hours]}
        self.assertEqual(details.umbrellas(per, build.same_venue), 6)
        self.assertEqual((len(per["ia_h"]), len(per["h"])), (0, 6))

    def test_doubles_keep_sold_out(self):
        a = ev(); build.fill_gaps(a, ev(s="y", so=1)); self.assertEqual(a.get("so"), 1)
        b = ev(); build.fill_gaps(b, ev(s="y", so=1, h="14:00")); self.assertNotIn("so", b)

    def test_types(self):
        for t, c, new in (("Jazz Thursdays", "theatre", "music"), ("Symposium: Richard Hills", "classical", "talk"), ("Icarus (8+)", "community", "kids"), ("Kokuho (16+)", "community", "community")):
            self.assertEqual(labels.apply([{"t": t, "c": c}])[0][0]["c"], new)


class Hours(unittest.TestCase):
    def facts(self, body, day): return _auto.page_facts("<html><body>" + body + "</body></html>", "https://x.nl/a", TODAY, day)

    def test_plain(self):
        thu = datetime.date(2027, 1, 7)
        for body in ("Every Thursday 18.00 – 20.00, intro 18.00 – 19.00", "Dance class. 18.00 – 20.00", "TIME: 18:00-20:00", "TIMES: 18H-20H00"):
            self.assertEqual((self.facts(body, thu).get("h"), self.facts(body, thu).get("eh")), ("18:00", "20:00"), body)
        for body in ("Open day vrijdag 14 februari 2020, 9.00-16.00 uur", "Openingstijden 11:00 - 17:00", "A 10:00 - 11:00 B 12:00 - 13:00"): self.assertIsNone(self.facts(body, thu).get("h"), body)

    def test_start_not_doors(self):
        page = "Datum 7 januari 2027. De deuren openen om 18:00, de show start om 20:30."
        self.assertEqual(self.facts(page, datetime.date(2027, 1, 7)).get("h"), "20:30")
        self.assertEqual(self.facts("Deuren open om 18:00", datetime.date(2027, 1, 7)).get("h"), "18:00")          # the only hour there is


class NoTime(unittest.TestCase):
    """An event without a time gets what its own page names, and nothing else."""
    def hours(self, body, **k): return details.hours("<html><body>" + body + "</body></html>", ev(h=None, **k), TODAY)

    def test_run(self):
        run = dict(d="2027-02-11", ed="2027-02-13")
        self.assertEqual(self.hours("Band do 11 feb 2027 - za 13 feb 2027 Rode zaal 20:00", **run), {"h": "20:00"})
        self.assertEqual(self.hours("Band 11 februari 2027 20:00 12 februari 2027 20:30 13 februari 2027 14:00", **run)["days"], [["2027-02-11", "20:00"], ["2027-02-12", "20:30"], ["2027-02-13", "14:00"]])
        self.assertEqual(self.hours("Band do 11 feb 2027 - za 13 feb 2027. Tot dan!", **run), {})

    def test_exhibition_and_residency(self):
        run = dict(d="2026-12-03", ed="2027-01-10")
        self.assertEqual(self.hours("Deze tentoonstelling toont nieuw werk.", **run), {"ex": 1})
        self.assertEqual(self.hours("De makers werken in residentie aan een nieuw stuk.", **run), {"no": 1})
        self.assertEqual(self.hours("Workshop in het museum, bij de tentoonstelling.", **run), {})

    def test_settle(self):
        run, one = ev(t="Show", d="2027-01-08", ed="2027-01-10", u="https://x.nl/a/show"), ev(t="Klas", u="https://x.nl/a/klas")
        for e in (run, one): del e["h"]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            day = TODAY.isoformat()
            details.json.dump({details._key(run): ["", day, {"days": [["2027-01-08", "20:00"], ["2027-01-10", "14:00"]]}], details._key(one): ["", day, {"h": "19:30"}]}, open(path, "w"))
            got, *_ = details.settle([run, one], TODAY, path=path)
        self.assertEqual([(e["t"], e["d"], e["h"], e.get("ed")) for e in got], [("Show", "2027-01-08", "20:00", None), ("Show", "2027-01-10", "14:00", None), ("Klas", "2027-01-17", "19:30", None)])

    def test_borrowed_hour(self):
        """The dive: our reader found no hour, another agenda said 10:00, the venue's page says 12:00."""
        own, other = ev(t="Duik", s="marineterrein", u="https://x.nl/a/duik"), ev(t="Duik", s="jamr", h="10:00", eh="14:30", u="https://j.nl/duik")
        del own["h"]
        build.fill_gaps(own, other)
        self.assertEqual((own["h"], own["_b"]), ("10:00", 1))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            details.check([own], TODAY, path=path, get=lambda u: reading.keep(u, "<html><body><p>zondag 17 januari 2027</p><p>Tijd: 12.00 – 14.00 uur</p></body></html>"))
            got, *_ = details.settle([own], TODAY, path=path)
        self.assertEqual((got[0]["h"], got[0]["eh"]), ("12:00", "14:00"))

    def test_not_doors_nor_sale(self):
        e = {"h": "20:00"}
        self.assertTrue(details._better(e, {"h": "23:00"}) and details._better(e, {"h": "14:00", "eh": "17:00"}))
        self.assertFalse(details._better(e, {"h": "18:30"}) or details._better(e, {"h": "20:00", "eh": "23:00"}) or details._better(e, {}))
        self.assertEqual(self.hours("Eurovision. De kaartverkoop start vrijdag 5 februari 2027 om 10:00."), {})
        self.assertEqual(self.hours("De kaartverkoop start om 10:00, aanvang show: 20:00."), {"h": "20:00"})

    def test_fair(self):
        """Other hours every day, as I amsterdam's own page has them."""
        page = '"eventDates":[{"from":"2027-04-21T16:00:00","until":"2027-04-21T21:00:00"},{"from":"2027-04-22T12:00:00","until":"2027-04-22T21:00:00"}]'
        e = ev(t="KunstRAI", s="iamsterdam", d="2027-04-21", ed="2027-04-25"); del e["h"]
        got = details.hours(page, e, TODAY)["days"]
        self.assertEqual([(x["d"], x["h"], x["eh"]) for x in details._dated(e, got)], [("2027-04-21", "16:00", "21:00"), ("2027-04-22", "12:00", "21:00")])

    def test_run_twice(self):
        a, b = ev(d="2026-12-03", ed="2027-01-10"), ev(d="2027-01-02", ed="2027-01-10")
        for e in (a, b): del e["h"]
        self.assertEqual(details._make_way([b, a], TODAY, lambda x, y: x["t"] == y["t"]), [a])

    def test_listed_twice(self):
        run = ev(t="Holiday on Ice", d="2027-01-07", ed="2027-01-10"); del run["h"]
        shows = [ev(t="Holiday on Ice", d="2027-01-08"), ev(t="Holiday on Ice", d="2027-01-09")]
        got = details._make_way([run, *shows], TODAY, lambda a, b: a["t"] == b["t"])
        self.assertEqual([(e["d"], e.get("ed"), e.get("h")) for e in got], [("2027-01-08", None, "20:00"), ("2027-01-09", None, "20:00"), ("2027-01-07", None, None), ("2027-01-10", None, None)])


class ShortRuns(unittest.TestCase):
    """I amsterdam lists "28 dec - 4 jan" for a film that plays on two of those days."""
    RUN = dict(t="The Tree of Life", d="2026-12-28", ed="2027-01-04", c="film", s="iamsterdam", u="https://i.nl/tree", rn=1, sr=["2026-12-28", "2026-12-29"])

    def page(self, *days): return '"eventDates":[' + ",".join(f'{{"from":"{d}T{h}:00","until":"{d}T{h}:00"}}' for d, h in days) + "]"

    def expand(self, page): return [(e["d"], e.get("h"), e.get("ed"), "rn" in e, "sr" in e) for e in runs.expand([dict(self.RUN)], TODAY, fetcher=lambda u: page)[0]]

    def test_real_days(self):
        self.assertEqual(self.expand(self.page(("2026-12-28", "19:00"), ("2027-01-04", "21:15"))), [("2026-12-28", "19:00", None, False, False), ("2027-01-04", "21:15", None, False, False)])
        self.assertEqual(self.expand(self.page(("2026-12-20", "19:00"))), [])                  # over
        self.assertEqual(self.expand(None), [("2026-12-28", None, None, False, False), ("2026-12-29", None, None, False, False)])          # no answer: as listed

    def test_out_of_time(self):
        """A slow I amsterdam no longer holds up the refresh: what is left keeps the dates that the site shows now."""
        asked, site = [], [ev(t="The Tree of Life", d=d, h="19:00", s=s, u=self.RUN["u"], p="€9") for d, s in (("2026-12-20", "iamsterdam"), ("2026-12-29", "iamsterdam"), ("2026-12-30", "jamr"))]
        with unittest.mock.patch.dict(reading.LIMITS, runs=-1), contextlib.redirect_stdout(io.StringIO()) as said:
            got = runs.expand([dict(self.RUN)], TODAY, fetcher=asked.append, last=site)[0]
        self.assertEqual((asked, [(e["d"], e.get("h"), e.get("p"), "ed" in e) for e in got]), ([], [("2026-12-29", "19:00", "€9", False)]))
        self.assertIn("1 of 1 pages wait", said.getvalue())


class SavedHours(unittest.TestCase):
    """A venue may move an event after we read its hour."""
    URL = "https://marineterrein.nl/agenda/duik"

    def enrich(self, saved, page, day="2027-01-09"):
        keep, e = (pagetimes.CACHE, pagetimes._fetch), {"t": "Duik", "d": day, "u": self.URL, "s": "marineterrein"}
        asked = []
        with tempfile.TemporaryDirectory() as d:
            pagetimes.CACHE = os.path.join(d, "times.json")
            details.json.dump({self.URL: saved}, open(pagetimes.CACHE, "w"))
            pagetimes._fetch = lambda u: asked.append(u) or page
            try: pagetimes.enrich({"marineterrein": [e]}, TODAY)
            finally: pagetimes.CACHE, pagetimes._fetch = keep
        return e.get("h"), len(asked)

    def test_moved(self):
        old, page = {"h": "10:00", "eh": "14:00", "chk": "2026-11-13"}, "<p>zaterdag 9 januari 2027</p><p>Tijd:</p><p>12.00 – 14.00 uur</p>"
        self.URL += "1"; self.assertEqual(self.enrich(old, page), ("12:00", 1))
        self.URL += "2"; self.assertEqual(self.enrich({**old, "chk": "2026-12-24"}, page), ("10:00", 0))          # looked at yesterday
        self.URL += "3"; self.assertEqual(self.enrich(old, page, "2027-03-09"), ("10:00", 0))                      # far away
        self.URL += "4"; self.assertEqual(self.enrich(old, None), ("10:00", 1))                                    # no answer: stays


class FilmTitles(unittest.TestCase):
    """What a cinema writes about subtitles belongs to the screening, not to the name of the film."""
    def film(self, t, **k): return ev(**{"t": t, "c": "film", "v": "Studio/K", "s": "studiok", **k})

    def test_notes_leave_the_title(self):
        for t, new, subs in (("Eng Subs: La Bola Negra", "La Bola Negra", ["en"]), ("Fjord (English subs)", "Fjord", ["en"]), ("HK Forbidden Heroes(2013, ENG Subs)", "HK Forbidden Heroes (2013)", ["en"]),
                             ("La bola negra (English Subtitles)", "La bola negra", ["en"]), ("Korte Film (ENG SUBS) + Q&A with Silver", "Korte Film + Q&A with Silver", ["en"]), ("X-Men (OV, EN subs)", "X-Men (OV)", ["en"]),
                             ("Minotaur | EN subs", "Minotaur", ["en"]), ("Minotaur - English subtitles", "Minotaur", ["en"]), ("Coward ENG SUBS", "Coward", ["en"]), ("Violette | ENG SUBS | Cinebaby", "Violette | Cinebaby", ["en"]),
                             ("Fatherland (German with English subtitles)", "Fatherland", ["en"]), ("Fatherland (English spoken with Dutch subs)", "Fatherland", ["nl"]), ("Fatherland (Engels en Nederlands ondertiteld)", "Fatherland", ["en", "nl"]),
                             ("Fatherland (EN/NL subs)", "Fatherland", ["en", "nl"]), ("Fatherland met Engelse ondertiteling", "Fatherland", ["en"])):
            self.assertEqual(details.film_title(t)[:2], (new, subs))

    def test_names_stay(self):
        for t in ("The English Patient", "Yellow Submarine", "Hexed (NL)", "Hexed (OV)", "Das Boot en subs", "Dutch Sub Culture", "ENG SUBS", "The Snowman (4+) - in De Duif"):
            self.assertEqual(details.film_title(t), (t, [], []))

    def test_nothing_is_lost(self):
        """Every language that leaves a title is on the screening; one we do not know stays in the title."""
        for t, new, subs, heard in (("Fatherland (German with English subtitles)", "Fatherland", ["en"], ["de"]), ("Fatherland (Duits gesproken, Engels ondertiteld)", "Fatherland", ["en"], ["de"]),
                                    ("Naza (Hebrew spoken, ENG subs)", "Naza", ["en"], ["he"]), ("Paddington (English spoken with Dutch subs)", "Paddington", ["nl"], ["en"]), ("Kin (Quechua spoken, English subs)", "Kin (Quechua spoken)", ["en"], [])):
            e = self.film(t, nl=1)
            details.film_titles([e])
            self.assertEqual((e["t"], e["sb"], e.get("lg", []), e["ef"], "nl" in e), (new, subs, heard, 1, False))
        self.assertEqual(details.film_title("Hexed (Nederlands gesproken)")[0], "Hexed (Nederlands gesproken)")

    def test_other_events_keep_their_title(self):
        e = ev(t="Hamlet (English subtitles)", c="theatre")
        self.assertEqual((details.film_titles([e]), e["t"]), (0, "Hamlet (English subtitles)"))

    def test_the_screening_knows_its_subtitles(self):
        e = self.film("Naza (ENG SUBS)", nl=1)
        self.assertEqual(details.film_titles([e]), 1)
        self.assertEqual((e["t"], e["sb"], e["ef"], "nl" in e), ("Naza", ["en"], 1, False))
        self.assertEqual(details.film_titles([e]), 0)

    def test_the_title_beats_the_lists(self):
        import cinevillelang
        e, p = self.film("La Bola Negra (ENG SUBS)", d="2026-12-28", h="15:35"), self.film("Naza (ENG SUBS)", s="filmladder", v="Pathé City", lg=["he"])
        details.film_titles([e, p])
        cinevillelang.apply([e], {"events": [["Studio/K", "2026-12-28T14:35:00Z", "1", ["nl"]]], "films": {"1": {"t": "La bola negra", "sp": ["es"]}}})
        cinevillelang.chains([p])
        for x in (e, p): self.assertEqual((x["sb"], x["ef"], "nl" in x), (["en"], 1, False))

    def test_one_screening_in_two_listings(self):
        a, b = self.film("Fjord", nl=1), self.film("Fjord (English subs)", s="iamsterdam")
        details.film_titles([a, b])
        out = build.merge({"studiok": [a], "iamsterdam": [b]})
        self.assertEqual([(e["t"], e["sb"], e["ef"], "nl" in e) for e in out], [("Fjord", ["en"], 1, False)])


if __name__ == "__main__":
    unittest.main()
