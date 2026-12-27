"""Spoken language, long runs, type corrections and wheelchair facts."""
import datetime, json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import access, build, labels, runs, spoken

TODAY = datetime.date(2026, 12, 23)


def ev(t, c="talk", s="debalie", v="Somewhere", **kw):
    return {"t": t, "c": c, "s": s, "v": v, "d": "2027-01-06", "u": "https://example.org/" + t, **kw}


class Language(unittest.TestCase):
    def lang(self, e, tag="", page=""): return spoken.language(e, tag, page)[0]
    def test_said_beats_the_venue(self): self.assertEqual(self.lang(ev("Lachen", "comedy", "delamar", x="Deze show is Engelstalig.")), "en")
    def test_both(self): self.assertEqual(self.lang(ev("Pubquiz (NL & EN)", "workshop")), "both")
    def test_country_suffix_is_no_language(self): self.assertNotEqual(self.lang(ev("Night Moves (NL)", "theatre", "frascati")), "nl")
    def test_council_is_dutch(self): self.assertEqual(self.lang(ev("Stadsdeelcommissie Oost", "community", "amsterdamcal")), "nl")
    def test_tags(self):
        self.assertEqual(self.lang(ev("Iets", "theatre", "iamsterdam"), "nl"), "nl")
        self.assertEqual(self.lang(ev("Move", "theatre", "iamsterdam"), "x"), "x")
    def test_unknown_stays_unknown(self): self.assertEqual(self.lang(ev("Swarm", "theatre", "iamsterdam")), "?")
    def test_run_needs_no_dutch(self): self.assertEqual(self.lang(ev("Nieuwjaarsduik", "sport", "deceuvel")), "x")
    def test_event_page(self):
        self.assertEqual(spoken.page_says("<p>Language</p><p>English</p>"), "en")
        self.assertEqual(spoken.page_says("<p>Een avond over boeken.</p>"), "")
    def test_filter_flag_follows(self):
        e, m = ev("Avond", "talk", nl=1, x="The evening is in English."), ev("Concert", "music")
        with tempfile.TemporaryDirectory() as d: spoken.fill([e, m], [], TODAY, cache={}, path=os.path.join(d, "l.json"), fetcher=lambda u: None)
        self.assertEqual((e["sl"], e.get("nl"), m.get("sl")), ("en", None, None))
    def test_exhibition_is_dutch_only_when_said(self):
        run = {"d": "2026-12-01", "ed": "2027-03-01", "v": "Rijksmuseum"}
        said, silent = {**ev("Voor iedereen", "exhibition", "rijksmuseum"), **run}, {**ev("De kunst van het zwemmen", "exhibition", "rijksmuseum"), **run}
        tags = [("Voor iedereen", "Rijksmuseum", "https://www.iamsterdam.com/x", "2026-12-01", "2027-03-01", "nl")]
        with tempfile.TemporaryDirectory() as d: spoken.fill([said, silent], tags, TODAY, cache={}, path=os.path.join(d, "l.json"), fetcher=lambda u: None)
        self.assertEqual((said.get("nl"), silent.get("nl"), said.get("sl")), (1, None, None))


class Runs(unittest.TestCase):
    def dates(self, *days): return {"dates": [{"from": f"{d}T14:00:00", "until": f"{d}T17:00:00"} for d in days]}
    def test_monthly_becomes_dates(self):
        got = runs.split({"t": "Dance", "d": "2026-03-29", "ed": "2027-02-28"}, self.dates("2026-11-29", "2026-12-27", "2027-01-31"), TODAY)
        self.assertEqual([(e["d"], e["h"], "ed" in e) for e in got], [("2026-12-27", "14:00", False), ("2027-01-31", "14:00", False)])
    def test_open_every_day_stays_one(self):
        days = [(TODAY + datetime.timedelta(days=n)).isoformat() for n in range(25)]
        self.assertIsNone(runs.split({"t": "Market", "d": days[0], "ed": days[-1]}, self.dates(*days), TODAY))
    def test_page_down_keeps_the_run(self):
        e = {"t": "Fair", "d": "2027-01-01", "ed": "2027-01-05", "u": "https://example.org/f", "c": "other"}
        self.assertEqual(runs.expand([e], TODAY, fetcher=lambda u: None), ([e], 0))
    def test_weekly_event_without_its_dates_goes(self):
        e = {"t": "Jam", "d": "2027-01-01", "ed": "2027-03-05", "u": "https://example.org/f", "c": "music", "rn": 1}
        self.assertEqual(runs.expand([e], TODAY, fetcher=lambda u: None), ([], 0))
    def test_many_shows_a_day_become_one_line(self):
        data = {"dates": [{"from": f"2027-01-{d}T{h}:00:00", "until": f"2027-01-{d}T{h}:15:00"} for d in ("07", "14") for h in (19, 20, 21)]}
        got = runs.split({"t": "Short show", "d": "2027-01-07", "ed": "2027-01-14", "rn": 1}, data, TODAY)
        self.assertEqual([(e["d"], e["h"], e["eh"]) for e in got], [("2027-01-07", "19:00", "21:15"), ("2027-01-14", "19:00", "21:15")])
    def test_the_bands_name_beats_jazz_on_sunday(self):
        jam = lambda day: {"t": "Sunday jazz", "d": day, "h": "16:30", "v": "De Engelbewaarder", "s": "iamsterdam", "c": "music", "rn": 1}
        per = {"iamsterdam": [jam("2027-01-03"), jam("2027-01-10")], "jazzin": [{"t": "Una Bergin", "d": "2027-01-03", "h": "16:30", "v": "Café De Engelbewaarder", "s": "jazzin", "c": "music"}]}
        runs.settle(per, build.same_venue)
        self.assertEqual([(e["d"], "rn" in e) for e in per["iamsterdam"]], [("2027-01-10", False)])


class Types(unittest.TestCase):
    def cat(self, t, c="community"): r = labels.apply([ev(t, c)])[0]; return r[0]["c"] if r else None
    def test_types(self):
        for t, c, want in (("Community dinner", "community", "food"), ("Dinner Show with live music", "community", "community"), ("Vondelparkloop", "other", "sport"),
                           ("Foodsteps x Amsterdam Light Festival", "music", "other"), ("Lunchconcert", "music", "music"), ("NO EVENT!", "theatre", None)):
            self.assertEqual(self.cat(t, c), want, t)


class Passes(unittest.TestCase):
    def test_free_passes_survive_the_merge(self):
        a, b = {"s": "x", "pa": ["wap"]}, {"s": "y", "pa": ["nachtpas", "wap"]}
        build.fill_gaps(a, b); self.assertEqual(a["pa"], ["wap", "nachtpas"])


PAGE = """<h2>Algemene voorzieningen en -informatie <li role="listitem"><span class="leading-6">Lift</span></li>
<li role="listitem"><span class="leading-6 line-through">Aangepast toilet</span></li> "latitude":"52.3700","longitude":"4.8900" """


class Access(unittest.TestCase):
    def test_struck_through_is_not_there(self): self.assertEqual(access.read(PAGE), (["lift"], (52.37, 4.89)))
    def test_same_name_elsewhere_is_not_it(self):
        self.assertTrue(access.near((52.37, 4.89), (52.371, 4.891))); self.assertFalse(access.near((52.37, 4.89), (52.39, 4.89)))
    def test_publish_only_known(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a"), os.path.join(d, "b")
            json.dump({"A": {"d": "x"}, "B": {"d": "x", "u": "u", "f": ["lift"]}}, open(a, "w")); access.publish(a, b)
            self.assertEqual(json.load(open(b)), {"B": {"u": "u", "f": ["lift"]}})


if __name__ == "__main__":
    unittest.main()
