import os, sys, unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import _auto, wearepublic
from _dates import find_dates, in_order, near

DEC, NYE, JAN, LATE = date(2026, 12, 26), date(2026, 12, 31), date(2027, 1, 2), date(2027, 1, 20)


class Year(unittest.TestCase):
    """Dates without a year around New Year (parsers/_dates.py: the one rule of all readers)."""

    def test_january_read_in_december(self):
        for today in (DEC, NYE): self.assertEqual(near(5, 1, today), date(2027, 1, 5))

    def test_december_read_in_january(self):
        for today in (JAN, LATE): self.assertEqual(near(30, 12, today), date(2026, 12, 30))

    def test_the_rest_of_the_year(self):
        self.assertEqual(near(1, 10, date(2026, 11, 20)), date(2026, 10, 1))
        self.assertEqual(near(1, 9, date(2026, 11, 20)), date(2027, 9, 1))
        self.assertEqual(near(20, 11, JAN), date(2026, 11, 20))
        self.assertEqual(near(20, 10, JAN), date(2027, 10, 20))

    def test_the_weekday_decides(self):
        self.assertEqual(near(3, 11, JAN, "wo"), date(2027, 11, 3))
        self.assertEqual(near(3, 11, JAN, "dinsdag"), date(2026, 11, 3))
        self.assertEqual(near(2, 1, DEC, "maandag"), date(2027, 1, 2))       # a slip of the venue: the date counts

    def test_leap_day(self):
        self.assertEqual(near(29, 2, JAN), date(2028, 2, 29))
        self.assertIsNone(near(31, 2, JAN))

    def test_runs(self):
        for today in (DEC, JAN):
            self.assertEqual(find_dates("20 december t/m 10 januari", today), [date(2026, 12, 20), date(2027, 1, 10)])
            self.assertEqual(find_dates("9 oktober t/m 17 januari", today), [date(2026, 10, 9), date(2027, 1, 17)])
            self.assertEqual(find_dates("15 januari t/m 30 november", today), [date(2027, 1, 15), date(2027, 11, 30)])
        self.assertEqual(find_dates("9 oktober t/m 17 januari 2027", JAN), [date(2026, 10, 9), date(2027, 1, 17)])
        self.assertEqual(find_dates("22, 29 december & 5 januari", DEC)[-1], date(2027, 1, 5))
        self.assertEqual(in_order(date(2027, 12, 20), date(2027, 1, 3), JAN, end_sure=True), (date(2026, 12, 20), date(2027, 1, 3)))

    def test_shared_reader(self):
        for today in (DEC, JAN):
            got = [x[2] for x in _auto.dates_in("Van 20 december t/m 10 januari", today)]
            self.assertEqual(got, [date(2026, 12, 20), date(2027, 1, 10)])
        self.assertEqual(_auto.dates_in("za 2 jan 21:00", NYE)[0][2], date(2027, 1, 2))
        self.assertEqual(_auto.dates_in("31 december 22:00", JAN)[0][2], NYE)

    def test_we_are_public(self):
        self.assertEqual(wearepublic._when("Vrijdag 25 dec. om 14:30", JAN), {"d": "2026-12-25", "h": "14:30"})
        self.assertEqual(wearepublic._when("Zaterdag 5 dec. tot 3 jan. 2027", JAN), {"d": "2026-12-05", "ed": "2027-01-03"})
        self.assertEqual(wearepublic._when("Zaterdag 5 dec. tot 3 jan. 2027", DEC), {"d": "2026-12-05", "ed": "2027-01-03"})


if __name__ == "__main__": unittest.main()
