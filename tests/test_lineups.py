"""Line-ups: names a source writes down, and nothing that only looks like one."""
import datetime, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import lineups, nights, ra

DAY = datetime.date(2027, 1, 10)


def ev(t="Night", s="ra", **kw): return {"s": s, "t": t, "v": "Garage Noord", "c": "club", "d": "2027-01-16", "u": "https://club.example/a", "h": "23:00", **kw}


class Titles(unittest.TestCase):
    def names(self, t, s="ra", known=(), **kw): return lineups.names(ev(t, s, **kw), lambda n: lineups.key(n) in known)

    def test_names_in_a_title(self):
        for s, t, want in [("garagenoord", "Jooon: Yalda w/ Francis99, nyimi b2b Gervais, Kekebelfort (live), Nena", ["Francis99", "nyimi", "Gervais", "Kekebelfort", "Nena"]),
                           ("garagenoord", "DJ Marcelle (All Night) + Rozaly (All Night Bar40)", ["DJ Marcelle", "Rozaly"]),
                           ("skatecafe", "Identified Patient | All Night Long", ["Identified Patient"]), ("ra", "Espen B2B Netnak All night long", ["Espen", "Netnak"]),
                           ("ra", "RAVING CHARLIE: Hard Techno / Rave w/ STYC / MARQUIS / WFP", ["STYC", "MARQUIS", "WFP"]), ("jamr", "Dansen op Tweede Kerstdag | DJ Zupa", ["DJ Zupa"]),
                           ("sissis", "Jangala: Mattikk, Bram Noel & Ninavannina", ["Mattikk", "Bram Noel", "Ninavannina"])]:
            self.assertEqual(self.names(t, s), want, t)

    def test_the_name_of_a_party_is_no_dj(self):
        for t in ("AFROBEAT VS AMAPIANO", "Old-School R&B • Hip-Hop • Latin & Caribbean vibes", "R&B Lovers", "??? ALL NIGHT LONG", "Young, Rich and Balkan", "KIN", "DJ NIGHT", "NEW YEARS PARTY: dining and dancing!",
                  "RAVELAND: Hard Techno & Hard Bounce", "The Loft presents: Magnifik"):
            self.assertEqual(self.names(t), [], t)
        self.assertEqual(self.names("Selector Sundays: Alexandre Quinto"), [])
        self.assertEqual(self.names("Selector Sundays: Alexandre Quinto", known={"alexandrequinto"}), ["Alexandre Quinto"])


class Texts(unittest.TestCase):
    def test_names_in_a_sentence(self):
        self.assertEqual(lineups.in_text("Kom dansen met DJ BeatBlender en DJ Hassleman. Groove is in the Heart!"), ["DJ BeatBlender", "DJ Hassleman"])
        self.assertEqual(lineups.in_text("weer het podium over, met Joey London Style, Easttown, Joëlla Jackson en Simon Kidzoo."), ["Joey London Style", "Easttown", "Joëlla Jackson", "Simon Kidzoo"])
        for t in ("Dance to the uplifting beats of our favorite DJ's.", "Internationale dj's draaien house, dance en de grootste hits.", "Je danst op soul, funk en disco."): self.assertEqual(lineups.in_text(t), [], t)


class Pages(unittest.TestCase):
    def test_a_list_under_line_up(self):
        page = "<h1>Night</h1><p>Come early.</p><p>Line-up:</p><p>Skatecafe:</p><p>Storm <b>Mollison</b> (UK)</p><p>Dick &amp; Dick:</p><p>fatmuska b2b ELLI B</p><p>22:00 – 03:00</p><p>18+</p><p>Tickets</p><p>See Tickets</p>"
        self.assertEqual(lineups.in_page(page), ["Storm Mollison", "fatmuska", "ELLI B"])

    def test_the_page_s_own_data_comes_first(self):
        page = '<script type="application/ld+json">{"@type":"MusicEvent","performer":[{"@type":"Person","name":"Dwinnah"},{"@type":"Person","name":"Guest DJ\'s"},{"@type":"Organization","name":"The Club"}]}</script><p>Line-up</p><p>Menu</p>'
        self.assertEqual(lineups.in_page(page), ["Dwinnah"])

    def test_not_known_yet(self):
        for p in ("<p>Line-up: to be announced</p><p>Vorige</p>", "<p>Line-up: TBA</p><p>Tickets</p>", "<p>Home · Agenda · Contact</p>"): self.assertEqual(lineups.in_page(p), [], p)

    def test_pages_are_read_again_when_the_night_comes_closer(self):
        with tempfile.TemporaryDirectory() as d:
            asked, path = [], os.path.join(d, "l.json")
            get = lambda u: asked.append(u) or "<p>Line-up:</p><p>Hunee</p>"
            for day, n in ((DAY, 1), (DAY + datetime.timedelta(1), 1), (DAY + datetime.timedelta(4), 2), (DAY + datetime.timedelta(5), 3)):
                e = ev(); lineups.fill([e], day, path, get)
                self.assertEqual((len(asked), e["_lu"]), (n, ["Hunee"]), day)

    def test_the_club_links_a_dj_s_own_page(self):
        page = '<p>Line-up:</p><p><a href="https://www.instagram.com/x_pep/">PEP</a></p><p>Adi-J</p><p>Hunee</p><a href="https://www.instagram.com/djadij">i</a> <a href="https://soundcloud.com/adi-j-bass">s</a> <a href="https://www.instagram.com/theclub/">club</a>'
        self.assertEqual(lineups.own_pages(page, ["PEP", "Adi-J", "Hunee"]), {"PEP": "https://www.instagram.com/x_pep", "Adi-J": "https://soundcloud.com/adi-j-bass"})
        with tempfile.TemporaryDirectory() as d:
            e = ev(); lineups.fill([e], DAY, os.path.join(d, "l.json"), lambda u: page)
            self.assertEqual(e["_ll"]["PEP"], "https://www.instagram.com/x_pep")

    def test_a_host_in_the_title_when_nobody_else_is_named(self):
        for t, want in [("Nino Henning Curates", ["Nino Henning"]), ("CADA VEZ - SILVEN INVITES", ["SILVEN"]), ("Soulkitchen Invites: Zudi", ["Zudi"]), ("Soulkitchen invites: L.O.E. RECORDS", []), ("Vessbroz presents: Nowruz", [])]:
            self.assertEqual(lineups.names({"t": t, "v": "Soulkitchen", "s": "x"}), want, t)

    def test_names_stay_when_a_page_gives_none_any_more(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "l.json")
            lineups.fill([ev()], DAY, path, lambda u: "<p>Line-up:</p><p>Hunee</p>")
            e = ev(); lineups.fill([e], DAY + datetime.timedelta(1), path, lambda u: "<p>New site</p>")
            e = ev(); lineups.fill([e], DAY + datetime.timedelta(5), path, lambda u: "<p>New site</p>")
            self.assertEqual(e["_lu"], ["Hunee"])


class Written(unittest.TestCase):
    def test_every_name_looks_the_same(self):
        for a, b in [("UNAUNA", "Unauna"), ("drum song (dj)", "Drum Song"), ("Eileen (NL)", "Eileen"), ("DJ HEARTSTRING", "DJ Heartstring"), ("RMM", "RMM"), ("3NRGY", "3NRGY"), ("Mc Yanto", "MC Yanto"), ("I-F", "I-F"), ("Hello.Sasy", "Hello.Sasy")]:
            self.assertEqual(lineups.pretty(a), b)

    def test_one_dj_once(self):
        self.assertEqual(lineups.unique(["Sophie McAlister", "Sophie Mcallister", "DJ ATN", "ATN", "Cinnaman & Monty DJ", "Cinnaman", "Monty DJ"]), ["Sophie McAlister", "DJ ATN", "Cinnaman", "Monty DJ"])

    def test_the_club_s_own_list_on_resident_advisor(self):
        text = 'CLUB\n<artist id="1">Merel</artist> B2B <artist id="2">Tommy Chikara</artist> (all night)\n\nRESTROOM \nAqui\nIS:NESS B2B Romano\nMore TBA'
        page = {"data": {"eventListings": {"data": [{"event": {"id": "1", "title": "Merel", "date": "2027-01-16T00:00:00.000", "startTime": "2027-01-16T23:00:00.000", "contentUrl": "/events/1", "lineup": text, "venue": {"name": "Shelter"},
                                                               "artists": [{"name": "Merel"}, {"name": "Tommy Chikara"}]}}]}}}
        e = ra.parse_pages([page], DAY)[0]
        self.assertEqual(e["_ln"], ["Merel", "Tommy Chikara", "Aqui", "IS:NESS", "Romano"])


class Links(unittest.TestCase):
    hit = staticmethod(lambda n, c="Netherlands", i="1": {"id": i, "value": n, "countryName": c})

    def test_only_the_right_dj(self):
        h = self.hit
        self.assertEqual(ra.the_one("nthng", [h("nthng"), h("NTHNG (2)", "Germany", "2")])["id"], "1")
        self.assertIsNone(ra.the_one("Raymundo", [h("Raymundo Rodriguez", "United Kingdom")]))
        self.assertIsNone(ra.the_one("Della", [h("Della", "Italy")]))                       # a short name from abroad: probably another Della
        self.assertIsNone(ra.the_one("Luna", [h("Luna"), h("Luna (3)", i="2")]))
        self.assertEqual(ra.the_one("Yousuke Yukimatsu", [h("Yousuke Yukimatsu", "Japan")])["id"], "1")

    def test_asked_once_and_remembered(self):
        with tempfile.TemporaryDirectory() as d:
            asked, path = [], os.path.join(d, "p.json")
            find = lambda names: asked.append(names) or {n: "https://ra.co/dj/x" if n == "Nena" else "" for n in names}
            for day, n in ((0, 1), (3, 1), (60, 2)):
                e = ev(dj=[["Nena", ""], ["Paap", ""], ["Luna", ""]])
                nights.look_up([e], {"luna": ""}, path, find, DAY + datetime.timedelta(day))
                self.assertEqual((len(asked), e["dj"]), (n, [["Nena", "https://ra.co/dj/x"], ["Paap", ""], ["Luna", ""]]))
            self.assertEqual(asked, [["Nena", "Paap"], ["Paap"]])


if __name__ == "__main__": unittest.main()
