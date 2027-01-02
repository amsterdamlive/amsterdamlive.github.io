"""One strange event, one endless page or half a download must never stop the refresh or push good events off the site."""
import contextlib, datetime, io, json, os, sys, tempfile, time, types, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build, fetch, sound

DAY = datetime.date(2027, 1, 10)
GOOD = {"s": "a", "d": "2027-01-15", "t": "Night of poems", "h": "20:00", "eh": "22:00", "v": "Zaal", "c": "talk", "u": "https://a.nl/x"}


def ev(**x): return {**GOOD, **x}


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out: r = fn(*a, **k)
    return r, out.getvalue()


class Sound(unittest.TestCase):
    def one(self, **x): return sound.one(ev(**x), today=DAY)[0]

    def test_a_good_event_is_left_alone(self):
        e = ev(la=52.3, lo=4.9, so=True, im=["https://a.nl/p.jpg", 1.5, 1], dj=[["Upsammy", "https://ra.co/dj/x"], ["Woody", ""]], pd={"cjp": "€5"}, a=["ra"], ed="2027-02-01", _hall="x", pin=(52.3, 4.9))
        self.assertEqual(sound.one(e, today=DAY), (e, []))

    def test_put_right(self):
        for given, want in (({"h": "9:30"}, "09:30"), ({"h": "20:00:00"}, "20:00"), ({"h": "20.15"}, "20:15"), ({"h": "25:00"}, None), ({"h": "24:00"}, None), ({"h": 20}, None), ({"h": "8 PM"}, None)):
            self.assertEqual(self.one(**given).get("h"), want, given)
        self.assertEqual(self.one(eh="24:00")["eh"], "00:00")
        self.assertEqual(self.one(d="2027-1-15")["d"], "2027-01-15")
        self.assertEqual(self.one(d="2027-01-15T20:00")["d"], "2027-01-15")
        self.assertEqual(self.one(d=datetime.date(2027, 1, 15))["d"], "2027-01-15")
        self.assertEqual(self.one(t="Hi \ud83d there\u202e\x00")["t"], "Hi  there")
        self.assertEqual(self.one(t=1984)["t"], "1984")

    def test_no_event(self):
        for x in ({"d": "2027-02-30"}, {"d": "15 januari"}, {"d": 20270115}, {"d": "2037-01-15"}, {"t": ["x"]}, {"t": None}):
            self.assertIsNone(self.one(**x), x)

    def test_odd_field_left_out(self):
        for x in ({"v": ["A"]}, {"b": 5}, {"ed": "voorjaar"}, {"ed": "2027-01-01"}, {"la": float("nan")}, {"pin": [None, 4.9]}, {"pin": [1, 2, 3]}, {"g": "Techno"}, {"c": ["talk"]}, {"addr": 5}, {"im": "https://a.nl/p.jpg"}):
            f = next(iter(x))
            self.assertNotIn(f, self.one(**x), x)

    def test_only_web_addresses(self):
        for u in ("javascript:alert(1)", " JaVaScript:alert(1)//https://a.nl", "data:text/html,x", "//a.nl", "/agenda", "https://a.nl/<script>", ["https://a.nl"], None):
            self.assertFalse(self.one(u=u).get("u"), u)
        self.assertEqual(self.one(u="https://a.nl/a b'c\"d")["u"], "https://a.nl/a%20b%27c%22d")
        self.assertNotIn("im", self.one(im=["javascript:x", 1.5]))
        self.assertEqual(self.one(dj=[["Upsammy", "javascript:x"], ["x"], 5])["dj"], [["Upsammy", ""]])

    def test_films(self):
        f = {"t": "Dune", "im": "tt1", "ps": "https://a.nl/p.jpg", "st": "javascript:x", "yr": 2026}
        self.assertEqual(sound.films({"dune": f, "bad": None, "none": {"yr": 1}}), {"dune": {k: v for k, v in f.items() if k != "st"}})


class OneSource(unittest.TestCase):
    """What build.run does with a reader that misbehaves."""

    def test_strange_events_do_not_reach_the_merge(self):
        odd = [ev(t=f"Evening number {i}", **x) for i, x in enumerate(({"h": "9:30"}, {"h": 20}, {"d": "2027-1-5"}, {"d": 5}, {"v": {"n": 1}}, {"b": ["x"]}, {"c": ["x"]}, {"ed": datetime.date(2027, 3, 1)}))]
        twins = [ev(s="ra", v="Zaal", t=f"Evening number {i} live") for i in range(8)]
        per, _ = quiet(lambda: {"a": build.run("a", lambda: odd + ["x"]), "ra": build.run("ra", lambda: twins)})
        self.assertEqual(len(per["a"]), 7)
        events, _ = quiet(build.merge, per)
        quiet(build.merge_same_night, events)

    def test_a_reader_that_crashes_or_never_ends_gives_nothing(self):
        def forever():
            while True: pass
        before, build.READ_MAX = build.READ_MAX, 0.2
        try:
            t = time.time()
            self.assertEqual(quiet(build.run, "a", forever)[0], [])
            self.assertLess(time.time() - t, 5)
        finally: build.READ_MAX = before
        self.assertEqual(quiet(build.run, "a", lambda: [][1])[0], [])
        self.assertEqual(quiet(build.guard, "a", json.loads, "<html>", other=("", {}))[0], ("", {}))


class Fallen(unittest.TestCase):
    """A source that suddenly gives a handful of events."""
    was = [ev(t=f"Show {i}", d=f"2027-02-{i % 28 + 1:02d}", la=1) for i in range(100)]

    def test_the_missing_ones_stay_a_few_days(self):
        (first, evs), log = quiet(build.fallen, "a", self.was[:5] + [ev(t="New")], self.was, {}, DAY)
        self.assertEqual((first, len(evs), len({e["t"] for e in evs})), ("2027-01-10", 101, 101))
        self.assertNotIn("la", evs[-1])
        self.assertIn("!! a: 6 events, the site has 100", log)
        self.assertIsNotNone(quiet(build.fallen, "a", self.was[:5], self.was, {"a": "2027-01-08"}, DAY)[0])
        self.assertIsNone(build.fallen("a", self.was[:5], self.was, {"a": "2027-01-07"}, DAY))       # after three days it is believed

    def test_a_normal_decline_is_believed(self):
        self.assertIsNone(build.fallen("a", self.was[:35], self.was, {}, DAY))
        self.assertIsNone(build.fallen("a", self.was[:1], self.was[:19], {}, DAY))
        self.assertIsNone(build.fallen("a", self.was[:1], [dict(e, d="2027-01-09") for e in self.was], {}, DAY))       # over: nothing is missing
        self.assertIsNone(build.fallen("a", self.was[:1], [dict(e, s="b") for e in self.was], {}, DAY))
        self.assertIsNone(build.fallen("a", self.was[:1], [dict(e, d="2027-02-01") for e in self.was], {}, DAY))       # a hundred on one day in one place: that was the mistake


class HalfADownload(unittest.TestCase):
    def test_a_list_cut_short_loses_nothing(self):
        """27 Dec 2026: Activisme Agenda stopped answering at page 4, and 8 of its 142 events stayed on the site."""
        was = Fallen.was
        (_, evs), log = quiet(build.fallen, "a", was[:70], was, {}, DAY, True)
        self.assertEqual(len(evs), 100)
        self.assertIn("stopped answering partway", log)
        self.assertIsNone(build.fallen("a", was, was, {}, DAY, True))                       # everything came all the same
        self.assertIsNone(build.fallen("a", was[:70], was, {"a": "2026-12-27"}, DAY, True))
        self.assertIsNotNone(quiet(build.fallen, "a", was[:70], was, {"a": "2026-12-28"}, DAY, True)[0])      # as long as a site that does not answer at all
        import _net, activismeagenda
        first = json.dumps({"events": [{"title": "x"}], "total": 3, "next_rest_url": "more"})
        answers = [first] + ["no"] * 4, [first, json.dumps({"code": "error"})]               # no answer any more, or one without events (31 Dec 2026)
        run, sleep = activismeagenda.subprocess.run, activismeagenda.time.sleep
        activismeagenda.subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout=next(pages))
        activismeagenda.time.sleep = lambda s: None
        try:
            for a in answers:
                pages = iter(a); _net.CUT.clear()
                with tempfile.TemporaryDirectory() as tmp: self.assertEqual(activismeagenda.fetch(os.path.join(tmp, "x")), 1)
                self.assertEqual(_net.CUT, {"activismeagenda"})
        finally:
            activismeagenda.subprocess.run, activismeagenda.time.sleep = run, sleep; _net.CUT.clear()

    def test_the_list_of_unfinished_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "unfinished.json")
            def now():
                with open(path) as f: return json.load(f)
            seen = []
            def broken(): seen.append(now()); raise ValueError
            jobs = fetch.tracked([("mezrab", lambda: seen.append(now())), ("iamsterdam", broken), ("browser", lambda: None)], path)
            for name, job in jobs:
                with contextlib.suppress(ValueError): job()
            self.assertEqual(seen, [["iamsterdam", "iamsterdamballet", "mezrab"], ["iamsterdam", "iamsterdamballet"]])
            self.assertEqual(now(), [])

    def test_half_a_list_is_no_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, per = os.path.join(tmp, "unfinished.json"), {"a": [ev()], "b": [ev(s="b")], "c": []}
            quiet(build.drop_unfinished, per, path)                 # no download at all: a push of the design only
            self.assertEqual(per["a"], [ev()])
            with open(path, "w") as f: json.dump(["b", "c", "not a source"], f)
            _, log = quiet(build.drop_unfinished, per, path)
            self.assertEqual(per, {"a": [ev()], "b": [], "c": []})
            self.assertIn("not finished for b", log)


if __name__ == "__main__":
    unittest.main()
