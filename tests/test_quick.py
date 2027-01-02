"""The quick refresh changes only what it read: everything else stays as the last full refresh left it."""
import contextlib, copy, datetime, io, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build, quick

DAY = datetime.date(2027, 1, 10)
same = lambda a, b: bool(build.night_match(a, b))


def ev(s, t, d="2027-01-12", v="Paradiso", **x): return {"s": s, "t": t, "d": d, "v": v, "u": f"https://{s}/{t}", "c": "club", **x}


def settle(built, previous, read=("ra",), off=()):
    with contextlib.redirect_stdout(io.StringIO()):
        return quick.settle(copy.deepcopy(built), copy.deepcopy(previous), set(read), DAY, same, build.fill_gaps, off=off)


class Quick(unittest.TestCase):
    def test_unread_sources_stay_exactly_as_they_were(self):
        was = ev("paradiso", "Big Show", h="20:00", p="€20", la=52.1, sl="en", a=["jamr"])
        for built in ([], [ev("paradiso", "Big Show", h="20:00", sl="nl", nl=1)]):      # dropped or changed by the short run
            self.assertEqual(settle(built, [was]), [was])

    def test_sold_out_or_cancelled_on_the_day_itself(self):
        was = ev("carre", "Big Show", h="20:00", p="€20", dl={"w": "u30"})
        self.assertEqual(settle([{**was, "so": 1}], [was]), [{k: v for k, v in was.items() if k != "dl"} | {"so": 1}])
        self.assertEqual(settle([], [was, ev("carre", "Other")], off=[was]), [ev("carre", "Other")])

    def test_past_events_leave(self):
        self.assertEqual(settle([], [ev("paradiso", "Gone", "2027-01-09")]), [])
        self.assertEqual(len(settle([], [ev("w139", "Expo", "2026-12-01", ed="2027-02-01")])), 1)

    def test_a_read_event_keeps_what_a_short_run_cannot_find(self):
        now, was = ev("ra", "Night", h="23:00", eh="05:00"), ev("ra", "Night", h="22:00", p="€15", a=["jamr"], x="text", so=1)
        got, = settle([now], [was])
        self.assertEqual((got["h"], got["eh"], got["p"], got["a"], got["x"]), ("23:00", "05:00", "€15", ["jamr"], "text"))
        self.assertNotIn("so", got)                                   # sold out no longer: tickets are back

    def test_cancelled_and_new(self):
        got = settle([ev("ra", "New Night", v="RADION")], [ev("ra", "Cancelled Night")])
        self.assertEqual([e["t"] for e in got], ["New Night"])

    def test_one_event_never_shows_twice(self):
        was = ev("jamr", "Malugi", h="23:00", p="€18")
        got, = settle([ev("ra", "Malugi", h="23:00")], [was])          # the new listing took the place of the old one
        self.assertEqual((got["s"], got["p"], got["a"]), ("ra", "€18", ["jamr"]))
        got, = settle([{**was, "a": ["ra"]}], [was])                   # or was added to it
        self.assertEqual((got["s"], got["a"]), ("jamr", ["ra"]))

    def test_two_listings_that_stood_side_by_side_both_stay(self):
        a, b = ev("ra", "Malugi", h="23:00"), ev("jamr", "Malugi", h="23:00")
        self.assertEqual(len(settle([a], [a, b])), 2)


if __name__ == "__main__":
    unittest.main()
