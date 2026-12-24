import datetime, os, struct, tempfile, unittest
import pics

DAY = datetime.date(2026, 12, 24)
OG = '<meta property="og:image" content="%s">'


def show(t, u, v="Museum"): return {"t": t, "d": "2026-12-01", "ed": "2027-02-01", "c": "exhibition", "s": "x", "u": u, "v": v}


class Pics(unittest.TestCase):
    def fill(self, events, pages, **kw):
        with tempfile.TemporaryDirectory() as d:
            return pics.fill(events, DAY, os.path.join(d, "p.json"), pages.get, kw.get("looker", lambda u: [1200, 800]), {})

    def test_candidates(self):
        page = OG % "/img/share.jpg" + '<img src="/theme/logo.png"><img src="/a.svg"><img src="data:x" data-src="/photo.jpg">'
        self.assertEqual(pics.candidates(page, "https://m.nl/x"), ["https://m.nl/img/share.jpg", "https://m.nl/photo.jpg"])
        self.assertEqual(pics.small("https://app.thefeedfactory.nl/a.webp"), "https://app.thefeedfactory.nl/a.webp?w=640")

    def test_size(self):
        self.assertEqual(pics.size(b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + struct.pack(">II", 640, 480)), (640, 480))
        jpg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + struct.pack(">HH", 300, 500) + b"\0" * 12
        self.assertEqual(pics.size(jpg), (500, 300))
        self.assertIsNone(pics.size(b"<html>"))

    def test_own_backup_and_none(self):
        ev = [show("A", "https://m.nl/a"), show("B", "https://m.nl/b"), show("C", "https://m.nl/c"), show("D", "https://k.nl/d", "K"), show("E", "https://z.nl/e", "Z")]
        std = OG % "https://m.nl/standard.jpg"
        n = self.fill(ev, {"https://m.nl/a": OG % "https://m.nl/a.jpg", "https://m.nl/b": std, "https://m.nl/c": std,
                           "https://k.nl/d": "", "https://k.nl/": OG % "https://k.nl/house.jpg", "https://z.nl/e": "", "https://z.nl/": ""})
        self.assertEqual(n, {"own": 1, "backup": 3, "none": 1})
        self.assertEqual(ev[0]["im"], ["https://m.nl/a.jpg", 1.5])
        self.assertEqual(ev[1]["im"], ["https://m.nl/standard.jpg", 1.5, 1])
        self.assertEqual(ev[3]["im"], ["https://k.nl/house.jpg", 1.5, 1])
        self.assertNotIn("im", ev[4])

    def test_a_picture_we_may_not_show(self):
        ev = [show("A", "https://m.nl/a")]
        self.fill(ev, {"https://m.nl/a": OG % "https://m.nl/a.jpg"}, looker=lambda u: None)
        self.assertNotIn("im", ev[0])


if __name__ == "__main__":
    unittest.main()
