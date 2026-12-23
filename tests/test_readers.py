import copy, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import samples


class Readers(unittest.TestCase):
    """Every reader on its saved sample page (tests/samples). How to add or renew one: see tests/samples.py."""

    def test_samples(self):
        for name in samples.saved_names():
            with self.subTest(source=name):
                bad = samples.problems(samples.load(name))
                self.assertFalse(bad, "\n  " + "\n  ".join(bad) + f"\n  Meant to change? python3 tests/samples.py accept {name}")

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
