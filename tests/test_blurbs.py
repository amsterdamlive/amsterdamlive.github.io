import datetime, os, tempfile, unittest
import blurbs

PAGE = '<meta name="description" content="%s">'


class Blurbs(unittest.TestCase):
    def test_tidy(self):
        self.assertEqual(blurbs.tidy("On Friday, Band will perform at Paradiso in Amsterdam. Click here for more info."), "")
        self.assertTrue(blurbs.tidy("Wednesday, Dec 16, 2026 @ 7:00 pm - 8:30 pm - A weekly hour where groups meet and help you out.").startswith("A weekly"))
        self.assertIn("rhythms A musical", blurbs.tidy("Brazilian and jazz rhythmsA musical evening to warm the soul."))
        self.assertLessEqual(len(blurbs.tidy("word " * 200)), blurbs.LENGTH + 1)

    def test_fill(self):
        ev = [{"t": "A", "d": "2026-12-20", "s": "x", "c": "music", "u": "https://a.nl/1"},
              {"t": "B", "d": "2026-12-20", "s": "x", "c": "music", "u": "https://a.nl/2", "b": "kept"}]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.json"); asked = []
            get = lambda u: asked.append(u) or PAGE % "An evening of new songs from three local writers."
            blurbs.fill(ev, datetime.date(2026, 12, 16), path, get)
            blurbs.fill(ev, datetime.date(2026, 12, 16), path, get)
        self.assertEqual(asked, ["https://a.nl/1"])
        self.assertTrue(ev[0]["x"].startswith("An evening"))
        self.assertNotIn("x", ev[1])

    def test_story(self):
        story = "Vier muzikanten spelen oude liederen uit de Jordaan. Daarna is er dansen tot laat in de avond met de hele buurt en een drankje."
        self.assertEqual(blurbs.options("<body><p>Tickets kosten 12 euro en zijn aan de kassa te koop, wij accepteren alleen pin en geen contant geld. Tickets: €12</p><p>%s</p></body>" % story), [story])
        self.assertEqual(blurbs.options("<body><p>Kort.</p></body>"), [])

    def test_general_text_gives_way(self):
        ev = [{"t": t, "d": "2026-12-20", "s": "x", "c": "music", "u": f"https://b.nl/{t}"} for t in "ABC"]
        page = lambda u: PAGE % "A house for music, talk and dinner in the old town." + f"<p>Group {u[-1]} plays the songs of a long winter by the sea. They made them last year in a small house near the harbour.</p>"
        with tempfile.TemporaryDirectory() as d: blurbs.fill(ev, datetime.date(2026, 12, 16), os.path.join(d, "c.json"), page)
        self.assertTrue(all(e["x"].startswith("Group " + e["t"]) for e in ev))


if __name__ == "__main__":
    unittest.main()
