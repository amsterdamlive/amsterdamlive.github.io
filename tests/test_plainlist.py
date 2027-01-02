"""The plain list for readers without scripts."""
import datetime, os, re, unittest
import plainlist

DAY = datetime.date(2027, 1, 4)
ev = lambda t, **x: {"t": t, "d": "2027-01-04", "h": "20:00", "v": "Paradiso", "c": "music", "u": "https://a.nl/1", **x}


class PlainList(unittest.TestCase):
    def test_three_days(self):
        b = plainlist.block([ev("Late", h="23:00"), ev("Early", p="€15", ar="Centrum"), ev("Next", d="2027-01-05", so=1), ev("Later", d="2027-01-07"), ev("Film", c="film")], DAY)
        self.assertEqual(re.findall(r"<h2>(.*?)</h2>", b), ["Today in Amsterdam, Monday 4 January 2027", "Tomorrow in Amsterdam, Tuesday 5 January 2027"])
        self.assertEqual(re.findall(r'1">(.*?)</a>', b), ["Early", "Late", "Next"])
        self.assertIn('<li>20:00 <a href="https://a.nl/1">Early</a> · Paradiso, Centrum · €15</li>', b)
        self.assertIn("Paradiso · sold out", b)

    def test_nothing_from_a_listing_becomes_code(self):
        b = plainlist.block([ev("</noscript><script>x()</script>", v='"><b>', u="javascript:x()")], DAY)
        self.assertEqual((b.count("</noscript>"), b.count("<script"), b.count("<b>"), b.count("javascript:")), (1, 0, 0, 0))

    def test_the_page_has_its_place_once(self):
        page = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "template.html")).read()
        self.assertEqual(page.count(plainlist.MARK), 1)
        self.assertNotIn(plainlist.MARK, plainlist.put(page, [], DAY))


if __name__ == "__main__":
    unittest.main()
