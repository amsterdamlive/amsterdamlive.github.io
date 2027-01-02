import datetime, os, re, shutil, subprocess, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import shares

TODAY = datetime.date(2027, 1, 2)
TEMPLATE = open(os.path.join(HERE, "template.html")).read()
E = [
    {"t": "Café & Friends: \"Live\" </script>", "d": "2027-01-03", "c": "music", "v": "Paradiso", "ar": "Centrum", "h": "20:00", "p": "from €15"},
    {"t": "Mahler 5", "d": "2027-01-03", "c": "music", "v": "Concertgebouw", "h": "20:15"},
    {"t": "Market", "d": "2026-12-20", "ed": "2027-01-10", "c": "community", "v": "Museumplein"},
    {"t": "Twice", "d": "2027-01-04", "c": "theatre", "v": "DeLaMar", "h": "19:00"},
    {"t": "Twice", "d": "2027-01-04", "c": "theatre", "v": "DeLaMar", "h": "14:00"},
    {"t": "Big Show", "d": "2026-11-01", "ed": "2027-04-12", "c": "exhibition", "v": "Foam"},
    {"t": "Кино", "d": "2027-01-04", "c": "music", "v": "Кино"},
    {"t": "Dune: Part Three (OV)", "d": "2027-01-04", "c": "film", "v": "Eye"},
]


class Shares(unittest.TestCase):
    def setUp(self): self.p = shares.pages(E, {"dune part three": {"t": "Dune: Part Three", "yr": 2026}}, {}, TEMPLATE, TODAY)

    def test_addresses(self):
        for path in ("e/2027-01-03/cafe-and-friends-live-script-at-paradiso", "x/big-show-at-foam", "f/dune-part-three", "v/paradiso"): self.assertIn(path, self.p)
        self.assertFalse([k for k in self.p if not k.isascii()])

    def test_name_and_facts(self):
        p = self.p["e/2027-01-03/cafe-and-friends-live-script-at-paradiso"]
        self.assertIn('og:title" content="Café &amp; Friends: &quot;Live&quot; &lt;/script&gt;"', p)
        self.assertIn('og:description" content="Sun 3 Jan, 20:00 · Paradiso, Centrum · from €15"', p)
        self.assertIn("share-live.png", p)
        self.assertEqual(p.count("</script>"), 1)
        self.assertIn("share-classical.png", self.p["e/2027-01-03/mahler-5-at-concertgebouw"])
        self.assertIn("14:00 and 19:00", self.p["e/2027-01-04/twice-at-delamar"])
        self.assertIn("Until Sun 10 Jan", self.p["e/2026-12-20/market-at-museumplein"])
        self.assertIn('"/#exhibitions/big-show-at-foam"', self.p["x/big-show-at-foam"])
        self.assertIn("film.html#dune%20part%20three", self.p["f/dune-part-three"])

    def test_every_kind_has_a_picture(self):
        for k in shares.WORDS: self.assertTrue(os.path.exists(os.path.join(HERE, "static", f"share-{k}.png")), k)

    def test_rules_are_found(self):
        for rx in shares.rules(TEMPLATE).values(): self.assertNotEqual(rx.pattern, "(?!)")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_same_as_the_button(self):
        js = re.search(r"window\.shareSlug = (function[\s\S]*?\n  \});", open(os.path.join(HERE, "static", "app.js")).read()).group(1)
        names = ["Café & Friends", "  A_b -- c ", "x" * 70, "one two " * 12, "İstanbul ½ ² ①", "Ætt Øl ß", "日本 a", "a" * 59 + " bc", ""]
        import json
        got = subprocess.run(["node", "-e", f"const f={js};console.log(JSON.stringify({json.dumps(names)}.map(x=>[f(x,60),f(x,40)])))"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(got.stdout), [[shares.slug(n, 60), shares.slug(n, 40)] for n in names])


if __name__ == "__main__": unittest.main()
