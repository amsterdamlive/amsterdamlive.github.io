import copy, datetime, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import new_year, samples


class Readers(unittest.TestCase):
    """Every reader on its saved sample page (tests/samples). How to add or renew one: see tests/samples.py."""

    def test_samples(self):
        for name in samples.saved_names():
            with self.subTest(source=name):
                bad = samples.problems(samples.load(name))
                self.assertFalse(bad, "\n  " + "\n  ".join(bad) + f"\n  Meant to change? python3 tests/samples.py accept {name}")

    def test_no_date_changes_year(self):
        """The same pages read ten days later: for the samples made just before New Year that is January."""
        for name in samples.saved_names():
            s = samples.load(name); day = datetime.date.fromisoformat(s["day"])
            before, after = (samples.collect(s["files"], day + datetime.timedelta(days=n))[0] for n in (0, 10))
            with self.subTest(source=name): self.assertEqual(new_year.jumps(before, after), [], "use near() in parsers/_dates.py for a date without a year")

    def test_samples_are_anonymous(self):
        for name in samples.saved_names():
            for text in samples.load(name)["files"].values():
                self.assertEqual(text, samples.anonymous(text), f"{name} has an e-mail address or mobile number. Run: python3 tests/samples.py clean")

    def test_anonymous(self):
        self.assertEqual(samples.anonymous('Mail jan.jansen@gmail.com or 06-12 34 56 78, id 0612345678901, img a@2x.png <a data-cfemail="a1b2">'),
                         'Mail name@example.org or 0600000000, id 0612345678901, img a@2x.png <a data-cfemail="00">')

    def test_the_check_can_fail(self):
        names = samples.saved_names()
        if not names: self.skipTest("no samples yet")
        s = samples.load(names[0])
        lost, src = copy.deepcopy(s), next(iter(s["events"]))
        lost["events"][src].append({"t": "Not on the page", "d": "2027-01-01"})
        self.assertIn("not found", samples.problems(lost)[0])
        other = copy.deepcopy(s); other["events"][src][0]["h"] = "03:33"
        self.assertIn("read differently", samples.problems(other)[0])


if __name__ == "__main__": unittest.main()
