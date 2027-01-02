"""One event listed twice, and the details that came out of the check of launch week (January 2027)."""
import contextlib, datetime, io, json, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), "parsers")]
import agendas, build, culture, details, labels, nights, translate, wearepublic

TODAY = datetime.date(2027, 1, 2)
def ev(s, t, v="Zaal", h="20:00", d="2027-01-09", c="live", **x): return {"s": s, "t": t, "v": v, "h": h, "d": d, "c": c, "u": "https://x.nl/" + s, **x}
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)


class Protests(unittest.TestCase):
    old = ev("activismeagenda", "Silent protest", "Amsterdam", "17:00", c="protest", eh="18:00", to="Stilte protest", la=1, a=["radar"])

    def test_a_translated_title_is_known_again(self):
        new = [ev("activismeagenda", "Stilte protest", "Amsterdam", "17:00", c="protest", eh="18:00", tl=1)]
        gone = {**self.old, "t": "March", "to": "Mars", "d": "2027-01-10"}
        _, got = quiet(build.fallen, "activismeagenda", new, [self.old, gone], {}, TODAY, True)
        self.assertEqual([(e["t"], e["d"]) for e in got], [("Stilte protest", "2027-01-09"), ("Mars", "2027-01-10")])
        self.assertEqual((got[1]["tl"], "to" in got[1], "la" in got[1]), (2, False, False))
        self.assertEqual(build.keep_old("activismeagenda", [self.old], {}, TODAY)[1][0]["t"], "Stilte protest")

    def test_only_the_title_is_translated_again(self):
        asked = []
        load, save, key = translate._load, translate._save, os.environ.get("DEEPL_API_KEY")
        translate._load, translate._save = lambda: {}, lambda c: None
        os.environ["DEEPL_API_KEY"] = "x"
        try: quiet(translate.enrich, [{"t": "Stilte protest", "b": "Wij staan samen in stilte op het plein voor de vrede", "tl": 2}], lambda k, b: asked.extend(b) or b)
        finally:
            translate._load, translate._save = load, save
            if key is None: os.environ.pop("DEEPL_API_KEY")
            else: os.environ["DEEPL_API_KEY"] = key
        self.assertFalse([x for x in asked if "samen" in x])

    def test_two_wordings_in_one_agenda(self):
        long = ev("activismeagenda", "Stilte protest – samen met Palestijnen, Nederlanders en anderen", "Spui", "17:00", c="protest", eh="18:00")
        for pair in ([long, ev("activismeagenda", "Stilte protest", "Amsterdam", "17:00", c="protest", eh="18:00")], [ev("activismeagenda", "Stilte protest", "Amsterdam", "17:00", c="protest", eh="18:00"), long]):
            got = quiet(build.merge_protests, [dict(e) for e in pair])
            self.assertEqual([(e["t"], e["v"]) for e in got], [("Stilte protest", "Spui")])
        other = ev("activismeagenda", "Stilte protest", "Dam", "17:00", c="protest", eh="18:00")
        self.assertEqual(len(quiet(build.merge_protests, [dict(long), other])), 2)


class Doubles(unittest.TestCase):
    def test_grounds_and_hall(self):
        a, b = ev("culture", "Naïka", "Westergas", la=52.3860, lo=4.8710), ev("gashouder", "Naïka", "Gashouder", la=52.3880, lo=4.8730)
        self.assertTrue(build.night_match(a, b))
        self.assertFalse(build.night_match(a, {**b, "la": 52.40}))
        self.assertFalse(build.night_match(a, {**b, "h": "22:00"}))

    def test_club_annie_is_melkweg(self):
        self.assertEqual(build.same_venue({"v": "ANN / Annie"}, {"v": "Melkweg"}), 2)

    def test_an_agenda_that_gives_only_the_cafe(self):
        self.assertTrue(build.night_match(ev("jazzin", "IJVER", "IJver"), ev("jazzin", "Maandagjazz", "IJver")))
        self.assertFalse(build.night_match(ev("jazzin", "Trio A", "IJver"), ev("jazzin", "Maandagjazz", "IJver")))

    def test_the_description_tells(self):
        own = ev("badhuis", "Short Shakespeare", "Badhuistheater", x="Measure for Measure, Twelfth Night and Macbeth in one night.")
        self.assertEqual(len(quiet(build.merge_told, [own, ev("debrug", "Measure for Measure", "Badhuistheater")])), 1)
        self.assertEqual(len(quiet(build.merge_told, [own, ev("debrug", "Measure for Measure", "Badhuistheater", "15:00")])), 2)
        self.assertEqual(len(quiet(build.merge_told, [own, ev("debrug", "Hamlet", "Badhuistheater")])), 2)
        a, b = ev("splendor", "Ledenconcert Maarten Ornstein", "Splendor"), ev("iamsterdam", "Zoutmijnen", "Splendor", x="Maarten Ornstein vertelt over zijn plannen.")
        self.assertEqual([e["s"] for e in quiet(build.merge_told, [b, a])], ["splendor"])

    def test_single_days_of_a_run(self):
        run = ev("brakkegrond", "Enkidu Khaled", "Brakke Grond", "10:00", "2027-01-07", ed="2027-01-15")
        day = lambda d, h="10:00": ev("iamsterdam", "Enkidu Khaled", "Brakke Grond", h, d)
        self.assertEqual(len(quiet(build.merge_told, [run, day("2027-01-08"), day("2027-01-20"), day("2027-01-09", "20:00")])), 3)
        self.assertEqual(len(quiet(build.merge_told, [{**run, "ed": "2027-03-15"}, day("2027-01-08")])), 2)

    def test_a_silent_hall_and_a_rough_backup(self):
        own = lambda: [ev("ziggodome", f"Artist number{i}", "Ziggo Dome", "19:00", f"2027-01-{i:02d}") for i in range(9, 29)]
        per = {"ziggodome": own(), "culture": [ev("culture", "The Ugly Tour", "Ziggo Dome", "20:00", "2027-01-12")]}
        quiet(agendas.settle, per, {"ziggodome"}, build.source_rank, build.same_venue, build.fill_gaps)
        self.assertEqual(per["culture"], [])


class Details(unittest.TestCase):
    def test_titles(self):
        for t, day, v, want in (
            ("Cacao Ecstatic Dance | Jera | Alizee Blue Cacao Ecstatic Dance Jera (dj); Alizee Blue (livemuziek)", "2027-01-08", "Odessa", "Cacao Ecstatic Dance | Jera | Alizee Blue"),
            ("Ecstatic Journey | TBA Ecstatic Journey", "2027-01-09", "Odessa", "Ecstatic Journey | TBA"),
            ("Gong Fu Cha – The Art of Chinese Tea | Thursday 7 January | 16:30", "2027-01-07", "Moychay", "Gong Fu Cha – The Art of Chinese Tea"),
            ("Esther van der Voort – “Mama probeert ook maar wat” Southend Comedy Club", "2027-01-10", "Southend Comedy Club", "Esther van der Voort – “Mama probeert ook maar wat”"),
            ("New York, New York", "2027-01-10", "Zaal", "New York, New York"),
            ("Jazz op zondag en jazz op maandag", "2027-01-10", "Zaal", "Jazz op zondag en jazz op maandag"),
        ): self.assertEqual(details.title(t, day, v)[0], want)

    def test_the_party_goes_on(self):
        said = "13:00-15:00: Turkish brunch. 15:00-end: amore in the Studio"
        page = f"<html><body><main><h1>amore</h1><p>Sun 10 01 27</p><p>{said}</p></main></body></html>"
        self.assertEqual(details.hours(page, ev("clubraum", "amore", d="2027-01-10"), TODAY), {"h": "13:00"})
        self.assertIsNone(nights.end_time({"h": "13:00", "b": said}))
        self.assertEqual(nights.end_time({"h": "13:00", "b": "13:00-15:00: brunch"}), "15:00")

    def test_one_night_over_midnight(self):
        self.assertEqual(wearepublic._when("Zaterdag 9 jan. 23:00 tot zondag 10 jan. 03:00", TODAY), {"d": "2027-01-09", "h": "23:00", "eh": "03:00"})

    def test_the_ticket_page_knows_the_day(self):
        row = {"t": "Cada Vez - Silven", "w": "2027-01-08 22:00", "v": "Soulkitchen", "k": "Club", "u": "https://t.com/events/cada-vez-09-01-2027-6XZP"}
        a, b = culture.parse(json.dumps([row, {**row, "t": "Other", "u": "https://t.com/events/x-08-01-2027"}]), TODAY)
        self.assertEqual((a["d"], a.get("h"), b["d"], b["h"]), ("2027-01-09", None, "2027-01-08", "22:00"))

    def test_types(self):
        got = lambda t, c: labels.apply([ev("x", t, c=c)])[0][0]["c"]
        self.assertEqual([got("Give away shop", "music"), got("The January Reading Rave", "club"), got("Martin’s Monthly Pencil Parlour", "music")], ["community", "talk", "workshop"])


if __name__ == "__main__": unittest.main()
