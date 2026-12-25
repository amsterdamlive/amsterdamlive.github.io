import datetime, json, os, struct, tempfile, unittest
import pics

DAY = datetime.date(2026, 12, 24)
OG = '<meta property="og:image" content="%s">'


def show(t, u, v="Museum"): return {"t": t, "d": "2026-12-01", "ed": "2027-02-01", "c": "exhibition", "s": "x", "u": u, "v": v}


class Pics(unittest.TestCase):
    def fill(self, events, pages, **kw):
        with tempfile.TemporaryDirectory() as d:
            return pics.fill(events, DAY, os.path.join(d, "p.json"), pages.get, kw.get("looker", lambda u: [1200, 800, 90_000]), {})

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
        self.assertEqual(n, {"own": 1, "backup": 3, "none": 1, "mb": .3, "heavy": 0})
        self.assertEqual(ev[0]["im"], ["https://m.nl/a.jpg", 1.5])
        self.assertEqual(ev[1]["im"], ["https://m.nl/standard.jpg", 1.5, 1])
        self.assertEqual(ev[3]["im"], ["https://k.nl/house.jpg", 1.5, 1])
        self.assertNotIn("im", ev[4])

    def test_a_picture_we_may_not_show(self):
        ev = [show("A", "https://m.nl/a")]
        self.fill(ev, {"https://m.nl/a": OG % "https://m.nl/a.jpg"}, looker=lambda u: None)
        self.assertNotIn("im", ev[0])

    def test_sizes_the_page_lists(self):
        big = "https://m.nl/wp-content/uploads/2026/12/Hall_1-scaled.jpg"
        page = (f'<img src="{big}" srcset="/wp-content/uploads/2026/12/Hall_1-300x200.jpg 300w, /wp-content/uploads/2026/12/Hall_1-768x512.jpg 768w">'
                '<img src="/wp-content/uploads/2026/12/Hall_12-768x512.jpg"><img src="/wp-content/uploads/2026/11/Hall_1-768x512.jpg">')
        self.assertEqual(sorted(pics.listed(page, "https://m.nl/x", big)), [(300, "https://m.nl/wp-content/uploads/2026/12/Hall_1-300x200.jpg"), (768, "https://m.nl/wp-content/uploads/2026/12/Hall_1-768x512.jpg")])
        nxt = '<img srcset="/_next/image?url=https%3A%2F%2Fc.nl%2Fa%2Fgreat-photo.webp&amp;w=640&amp;q=75 640w">'
        self.assertEqual(pics.listed(nxt, "https://m.nl/x", "https://c.nl/a/great-photo.webp"), [(640, "https://m.nl/_next/image?url=https%3A%2F%2Fc.nl%2Fa%2Fgreat-photo.webp&w=640&q=75")])

    def test_a_name_that_says_nothing(self):
        page = '<img src="/one/header.jpg"><img src="/two/header.jpg?w=800"><img src="/one/header.jpg?w=700">'
        self.assertEqual(pics.listed(page, "https://m.nl/x", "https://m.nl/one/header.jpg"), [(700, "https://m.nl/one/header.jpg?w=700")])

    def test_sizes_to_ask_for(self):
        self.assertEqual(pics.asked("https://m.nl/app/uploads/2026/12/a-scaled.jpg", 2560, 1440)[0], "https://m.nl/app/uploads/2026/12/a-768x432.jpg")
        self.assertEqual(pics.asked("https://c.nl/a.jpg?w=2400&h=1200&fit=clip", 2400, 1200), ["https://c.nl/a.jpg?w=800&h=400&fit=clip"])
        self.assertEqual(pics.asked("https://c.nl/a.jpg?w=2400&h=1200&s=77c0ba", 2400, 1200), [])       # signed: left alone
        self.assertEqual(pics.asked("https://r.nl/cdn-cgi/image/width=3840,quality=75/https://e.io/a.png", 3840, 2000), ["https://r.nl/cdn-cgi/image/width=800,quality=75/https://e.io/a.png"])
        self.assertEqual(pics.asked("https://cdn.prod.website-files.com/1/2_a.jpg", 1000, 700), ["https://cdn.prod.website-files.com/1/2_a-p-800.jpg"])

    def test_smaller_must_look_the_same(self):
        big, d = "https://m.nl/files/harbour.jpg", [2400, 1200, 900_000]
        page = '<img srcset="/t/harbour.jpg?w=400 400w, /t/harbour.jpg?w=640 640w, /t/harbour.jpg?w=1024 1024w">'
        have = {"640": [640, 640, 40_000], "1024": [1024, 512, 90_000], "400": [400, 200, 9_000]}
        got = pics.smaller(page, "https://m.nl/x", big, d, lambda u: have.get(u.rpartition("=")[2]))
        self.assertEqual(got, ["https://m.nl/t/harbour.jpg?w=1024", 1024, 512, 90_000])
        self.assertIsNone(pics.smaller(page, "https://m.nl/x", big, d, lambda u: [400, 200, 9_000]))           # too small for the wall
        self.assertIsNone(pics.smaller(page, "https://m.nl/x", big, d, lambda u: [1024, 512, 800_000]))        # hardly lighter
        self.assertIsNone(pics.smaller(page, "https://m.nl/x", big, [2400, 1200, 100_000], lambda u: self.fail("light already")))

    def test_a_heavy_picture_without_a_smaller_version_stays(self):
        sizes = {"https://m.nl/a.jpg": [3000, 2000, 9_000_000], "https://m.nl/other.jpg": [900, 600, 50_000], "https://m.nl/house.jpg": [900, 600, 50_000]}
        ev = [show("A", "https://m.nl/a")]
        pages = {"https://m.nl/a": OG % "https://m.nl/a.jpg" + '<img src="/other.jpg">', "https://m.nl/": OG % "https://m.nl/house.jpg"}
        n = self.fill(ev, pages, looker=sizes.get)
        self.assertEqual(ev[0]["im"], ["https://m.nl/a.jpg", 1.5])
        self.assertEqual((n["mb"], n["heavy"]), (9.0, 1))

    def test_museum_photo_the_light_one_first(self):
        front = OG % "https://m.nl/big.jpg" + '<img src="/light.jpg">'
        for light, want in (50_000, "https://m.nl/light.jpg"), (2_000_000, "https://m.nl/big.jpg"):
            sizes = {"https://m.nl/big.jpg": [3000, 2000, 2_000_000], "https://m.nl/light.jpg": [900, 600, light]}
            ev = [show("A", "https://m.nl/a")]
            self.fill(ev, {"https://m.nl/a": "", "https://m.nl/": front}, looker=sizes.get)
            self.assertEqual(ev[0]["im"], [want, 1.5, 1])

    def test_small_version_on_another_page_of_the_site(self):
        pics.reading.keep("https://t.nl/agenda", '<img src="/thumbs/night-watch.jpg">')
        sizes = {"https://t.nl/big/night-watch.jpg": [3000, 2000, 2_000_000], "https://t.nl/thumbs/night-watch.jpg": [800, 533, 50_000]}
        ev = [show("A", "https://t.nl/a")]
        self.fill(ev, {"https://t.nl/a": OG % "https://t.nl/big/night-watch.jpg"}, looker=sizes.get)
        self.assertEqual(ev[0]["im"], ["https://t.nl/thumbs/night-watch.jpg", 1.5])

    def test_saved_before_sizes_were_measured(self):
        for size, want in ([1200, 800, 90_000], "https://m.nl/a.jpg"), ([1200, 800, 400_000], "https://m.nl/a.jpg?w=700"):
            with tempfile.TemporaryDirectory() as d:
                f = os.path.join(d, "p.json")
                with open(f, "w") as o: json.dump({"https://m.nl/a": ["https://m.nl/a.jpg", 1200, 800, "2026-12-20"]}, o)
                ev, asked = [show("A", "https://m.nl/a")], []
                page = lambda u: asked.append(u) or OG % "https://m.nl/a.jpg" + '<img src="https://m.nl/a.jpg" srcset="/a.jpg?w=700 700w">'
                pics.fill(ev, DAY, f, page, lambda u: [700, 467, 60_000] if "w=700" in u else size, {})
                self.assertEqual(ev[0]["im"][0], want)
                self.assertEqual(bool(asked), size[2] > 100_000)                       # a light one needs no visit


if __name__ == "__main__":
    unittest.main()
