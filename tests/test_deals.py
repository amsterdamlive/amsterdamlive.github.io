"""Same-day ticket deals: the price comes from the venue's page, or there is no deal."""
import contextlib, datetime, io, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import deals

DAY = datetime.date(2027, 1, 20)
OPERA = "<p>When a performance isn't sold out, students can purchase a ticket online for just&nbsp;<b>€ 20</b> on the day of the performance starting from 13:00.</p>"
HALLS = "<p>For € 11 (Recital Hall) or € 18 (Main Hall) you can order sprint tickets 4 hours before the start of a concert.</p>"


def opera(**x): return {"s": "iamsterdam", "v": "Nationale Opera & Ballet", "t": "Salome", "c": "music", "d": "2027-01-20", "h": "20:00", **x}
def concert(**x): return {"s": "concertgebouw", "v": "Het Koninklijk Concertgebouw Amsterdam", "t": "Mahler", "c": "classical", "d": "2027-01-20", "h": "20:15", "_hall": "Grote Zaal", **x}


class Deals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "deals.json")

    def fill(self, events, day=DAY, pages=None):
        pages = pages or {"operaballet": OPERA, "concertgebouw": HALLS}
        def get(u):
            page = next(p for k, p in pages.items() if k in u)
            if page is None: raise RuntimeError("no answer")
            return page
        with contextlib.redirect_stdout(io.StringIO()) as log: deals.fill(events, day, self.path, get)
        self.log = log.getvalue()
        return [e.get("dl") for e in events]

    def test_prices_and_times(self):
        self.assertEqual(self.fill([opera(), concert(), concert(_hall="Kleine Zaal", h="14:15")]),
                         [{"w": "student", "p": "€20", "h": "13:00"}, {"w": "u30", "p": "€18", "h": "16:15"}, {"w": "u30", "p": "€11", "h": "10:15"}])

    def test_no_deal(self):
        for e in (opera(so=1), opera(h="12:00"), opera(d="2027-01-24"), opera(c="workshop"), opera(v="Carré"), opera(s="nedpho"),
                  concert(p="Free"), concert(_hall="Koorzaal"), concert(h=None)):
            self.assertEqual(self.fill([{k: v for k, v in e.items() if v is not None}]), [None], e)

    def test_a_changed_page_takes_the_deal_off(self):
        self.assertTrue(self.fill([opera()])[0])
        changed = {"operaballet": "<p>Students pay less.</p>", "concertgebouw": HALLS}
        self.assertEqual(self.fill([opera(dl={"p": "€20"})], pages=changed), [None])
        self.assertIn("!! same-day deal of operaballet", self.log)

    def test_a_closed_page_keeps_the_last_price_a_week(self):
        self.fill([opera()])
        shut = {"operaballet": None, "concertgebouw": None}
        self.assertTrue(self.fill([opera(d="2027-01-26")], DAY + datetime.timedelta(days=6), shut)[0])
        self.assertEqual(self.fill([opera(d="2027-01-27")], DAY + datetime.timedelta(days=7), shut), [None])


if __name__ == "__main__":
    unittest.main()
