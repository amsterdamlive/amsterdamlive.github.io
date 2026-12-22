import datetime, os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "parsers"))
import iamsterdam, uitpas

CARD = """<a href="/uit/agenda/x/{slug}"><article><span>{day}</span><span>okt '26</span><h3>{title}</h3>
<span>Datum en/of tijd</span><span>20:00 - 22:00</span><span>Locatie</span><span>{venue}</span>
<div data-testid="card-tags">{tags}</div></article></a>"""


class Uitpas(unittest.TestCase):
    def setUp(self):
        html = (CARD.format(slug="jazz", day=3, title="Jazz Night", venue="De Balie", tags="events, discountuitpas, nouitpas")
                + CARD.format(slug="talk", day=3, title="A Talk", venue="De Balie", tags="events, nouitpas"))
        self.items = uitpas.collect(iamsterdam.parse_pages([html], datetime.date(2026, 10, 1)))

    def marked(self, **e):
        e = {"t": "Jazz night!", "v": "De Balie", "d": "2026-10-03", "u": "https://debalie.nl/jazz", "c": "music", **e}
        uitpas.apply([e], self.items)
        return e.get("up") == 1

    def test_only_tagged_cards(self): self.assertEqual([i["t"] for i in self.items], ["Jazz Night"])
    def test_same_event_on_own_site(self): self.assertTrue(self.marked())
    def test_hall_name(self): self.assertTrue(self.marked(v="De Balie · Grote zaal"))
    def test_same_page(self): self.assertTrue(self.marked(t="Other", u="https://www.iamsterdam.com/uit/agenda/x/jazz"))
    def test_other_date(self): self.assertFalse(self.marked(d="2026-10-04"))
    def test_other_venue(self): self.assertFalse(self.marked(v="Paradiso"))
    def test_other_title(self): self.assertFalse(self.marked(t="A Talk"))
    def test_film(self): self.assertFalse(self.marked(c="film"))


if __name__ == "__main__":
    unittest.main()
