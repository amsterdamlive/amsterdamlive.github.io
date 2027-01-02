"""Prices, pins, doubles and types: the second price round, pins from agenda pages, and the corrections of 24 Dec 2026."""
import datetime, os, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import _auto, amsterdamart, build, geo, jamr, labels, pageprices, venues

TODAY = datetime.date(2026, 12, 24)


def ev(t, s="occii", v="OCCII", h="20:00", d="2027-01-22", **kw):
    return {"t": t, "s": s, "v": v, "h": h, "d": d, "c": "live", "u": "https://example.org/" + t, **kw}


class PageFacts(unittest.TestCase):
    def price(self, body):
        return venues.fact_price(_auto.page_facts(f"<html><body><main><p>{body}</p></main></body></html>", "https://example.org/x", TODAY).get("p"))
    def test_ranks(self): self.assertEqual(self.price("Rang 1: € 29,00 Rang 2: € 24,00 Bovenstaande prijzen zijn exclusief € 2,00 boekingskosten per boeking."), "€24-29")
    def test_child_price_is_no_rank(self): self.assertEqual(self.price("Prijs Kindertarief 1 € 15,00 Rang 3 € 23,00 Rang 1+ € 37,50"), "€23-37,50")
    def test_between(self): self.assertEqual(self.price("Entree ( inclusief koffie en thee ) Van € 1,00 tot € 17,50"), "up to €17,50")
    def test_no_euro_sign(self): self.assertEqual(self.price("aanvang 17.00 uur | entree 7,- | Stadspas/CJP/Student 5,- | Vrienden gratis"), "€7")
    def test_label_then_pass(self): self.assertEqual(self.price("aanvang 20.00 uur | Entree € 7,00 | Stadspas/CJP € 5,00"), "€7")
    def test_adult(self): self.assertEqual(self.price("Toegangsprijzen: Volwassenen: € 5,00 Studenten: € 2,50 Stadspashouders Groene stip: gratis Entree 0-18 jaar: € 0,00"), "€5")
    def test_price_before_its_label(self): self.assertIsNone(self.price("TYPE €225.00 - Regulier €175.00 - Student"))
    def test_free_until(self): self.assertEqual(self.price("Gratis entree tot 00:00, daarna € 10"), "up to €10")
    def test_free_for_some_is_not_free(self): self.assertIsNone(self.price("Stadspas: gratis entree. Kinderen gratis toegang."))
    def test_free(self): self.assertEqual(self.price("Te bezoeken van 12.00 tot 24.00 (vanaf 17.00 alleen leden) Gratis toegang"), "Free")
    def test_dear_workshop(self): self.assertEqual(self.price("LANGUAGE: EN PRICE: €230"), "€230")


class SecondRound(unittest.TestCase):
    def test_jamr_line(self):
        self.assertEqual(pageprices.read_jamr("* Prijs: €32,50 - €75,00\n"), "€32,50-75")
        self.assertEqual(pageprices.read_jamr("* Prijs: €39,00\n"), "from €39")
        self.assertEqual(pageprices.read_jamr("* Prijs: €5,00 - €750,00\n"), "from €5")
        self.assertEqual(pageprices.read_jamr("* Prijs: Gratis\n"), "Free")
        self.assertIsNone(pageprices.read_jamr("Tickets vanaf €32,50\n"))
    def test_arti(self):
        self.assertEqual(pageprices.read_arti("Gratis toegang\n\nGratis voor leden"), "Free")
        self.assertEqual(pageprices.read_arti("Toegang €5 | gratis voor leden, introducés en studenten"), "€5")
        self.assertIsNone(pageprices.read_arti("Gratis voor leden"))
    def fill(self, events, pages):
        asked = []
        def get(u):
            asked.append(u); return pages[u]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pageprices, "CACHE", os.path.join(d, "p.json")):
            st = pageprices.fill_own(events, TODAY, 50, get)
            pageprices.fill_own([dict(e, p=None) for e in events if e["s"] != "ra"], TODAY, 50, get)
        return st, asked
    def test_only_without_price_and_read_once(self):
        a = ev("A", "tanker", _j="https://www.jamr.live/event/a"); b = ev("B", "ra", p="€9", _j="https://www.jamr.live/event/b")
        st, asked = self.fill([a, b], {"https://www.jamr.live/event/a": "<ul><li>Prijs: €12,00 - €14,00</li></ul>"})
        self.assertEqual((a["p"], b["p"], st["jamr"], asked), ("€12-14", "€9", 1, ["https://www.jamr.live/event/a"]))
        self.assertNotIn("_j", a); self.assertNotIn("_j", b)
    def test_a_page_of_many_nights_is_no_price(self):
        two = [ev("A", s="huisdepinto", u="https://huisdepinto.nl/programma/x"), ev("B", s="huisdepinto", u="https://huisdepinto.nl/programma/x")]
        self.assertEqual(self.fill(two, {})[1], [])


    def test_no_browser_keeps_the_rest(self):
        async def broken(urls, budget=None): raise RuntimeError("no browser")
        with mock.patch.object(pageprices, "_fetch_http", lambda urls, end: {u: "text" for u in urls}), mock.patch.object(pageprices, "_fetch_all", broken):
            self.assertEqual(pageprices._get_pages(["a", "b"], lambda u: u == "b", 0, 0), {"a": "text"})
    def test_from_stays(self): self.assertEqual([pageprices.clean(x) for x in ("from €14.5", "vanaf 12,50", "€14.5")], ["from €14,50", "from €12,50", "€14,50"])


class Nameless(unittest.TestCase):
    def test_title_that_only_says_where(self):
        yes = [("Party@DeTrut", "De Trut"), ("De Trut Party", "De Trut"), ("Club Night at Melkweg", "Melkweg"), ("Paradiso", "Paradiso · Upstairs Room")]
        no = [("Party@DeTrut - Trutterbury tales", "De Trut"), ("Melkweg Sound: Aria", "Melkweg"), ("Sunday Jazz", "De Trut"), ("Party", "LAB")]
        self.assertEqual([build.nameless({"t": t, "v": v}) for t, v in yes + no], [True] * 4 + [False] * 4)
    def test_one_party_two_agendas(self):
        a, b = (dict(ev(t, s=s, v="De Trut", h="22:00"), c="club") for t, s in (("De Trut Party", "offbeat"), ("Party@DeTrut", "queerkalender")))
        self.assertTrue(build.night_match(a, b)); self.assertFalse(build.night_match(a, dict(b, h="16:00")))


class Pins(unittest.TestCase):
    LD = '{"address":{"@type":"PostalAddress","streetAddress":"%s","postalCode":"%s","addressLocality":"Amsterdam"},"geo":{"latitude":%s,"longitude":%s}}'
    def test_page(self):
        self.assertEqual(geo.place_on_page(self.LD % ("KNSM-laan 143", "1019 LB", 52.3772663, 4.9390962)), ({"lat": 52.37727, "lon": 4.9391}, "KNSM-laan 143"))
        self.assertEqual(geo.place_on_page(self.LD % ("Da Costakade 160 160", "1053 XD", 0, 0)), (None, "Da Costakade 160"))
        self.assertEqual(geo.place_on_page(self.LD % ("Kardoes 12", "1505 RG", 52.41, 4.8)), (None, None))        # Zaandam
        self.assertEqual(geo.place_on_page(self.LD % ("Amsterdam", "1011 AA", 52.3676, 4.9041)), (None, None))      # the middle of town is no address
    def test_football_is_not_tba(self):
        self.assertFalse(geo.SKIP.search("Football Shirts Pop-up Store")); self.assertFalse(geo.SKIP.search("Coco's Outback")); self.assertTrue(geo.SKIP.search("Location TBA"))
    def enrich(self, events, known, pages=None, found=None):
        saved_as = {}
        with mock.patch.object(geo, "load", lambda: known), mock.patch.object(geo, "save", saved_as.update), mock.patch.object(geo, "ask_pages", lambda u: {n: pages[n] for n in u if n in (pages or {})}), \
                mock.patch.object(geo, "_photon", lambda q: [{"geometry": {"coordinates": found[q][::-1]}, "properties": {"name": q}}] if q in (found or {}) else []), mock.patch.object(geo.time, "sleep", lambda s: None):
            geo.enrich(events)
        return saved_as
    def test_guess_gives_way_to_the_page(self):
        e = ev("A", s="jamr", v="Onder Hans", u="https://www.jamr.live/event/a")
        self.enrich([e], {"Onder Hans": {"lat": 52.37166, "lon": 4.77467, "q": "name"}}, {"Onder Hans": ({"lat": 52.36356, "lon": 4.88805}, "Kerkstraat 136")})
        self.assertEqual((e["la"], e["lo"], e["ar"]), (52.36356, 4.88805, "Centrum"))
    def test_by_hand_stays(self):
        e = ev("A", s="jamr", v="X", u="https://www.jamr.live/event/a", addr="Dam 1", pin=[52.36, 4.9])
        self.enrich([e], {"X": {"lat": 52.4, "lon": 4.9, "q": "hand"}}, {"X": ({"lat": 52.36356, "lon": 4.88805}, "Kerkstraat 136")})
        self.assertEqual((e["la"], "pin" in e), (52.4, False))
    def test_guess_gives_way_to_an_address_once(self):
        e = ev("A", v="Borzo Gallery", addr="Keizersgracht 516"); known = {"Borzo Gallery": {"lat": 52.34, "lon": 4.9, "q": "name"}}
        self.enrich([e], known, found={"Keizersgracht 516, Amsterdam": [52.3646, 4.8854]})
        self.assertEqual((e["la"], known["Borzo Gallery"]["q"]), (52.3646, "addr"))
    def test_address_by_hand_moves_any_pin_once(self):
        e = ev("A", v="Comedy Club"); known = {"Comedy Club": {"lat": 52.34, "lon": 4.9, "q": "pin on an agenda page"}}
        with mock.patch.object(geo.saved, "fixes", lambda kind: {"Comedy Club": "Pazzanistraat 1"} if kind == "addresses" else {}):
            self.enrich([e], known, found={"Pazzanistraat 1, Amsterdam": [52.3861, 4.8741]}); self.assertEqual((e["la"], known["Comedy Club"]["q"]), (52.3861, "addr"))
            self.enrich([e], known, found={"Pazzanistraat 1, Amsterdam": [52.3, 4.8]}); self.assertEqual(e["la"], 52.3861)      # looked up once
    def test_put_right_by_hand_goes_first(self):
        known = {"Old Hall": {"lat": 52.34, "lon": 4.9, "q": "name"}}; events = [ev("A", v="New Place"), ev("B", v="New Place"), ev("C", v="Old Hall")]
        with mock.patch.object(geo.saved, "fixes", lambda kind: {"Old Hall": "Batjanstraat 3"} if kind == "addresses" else {}), mock.patch.object(geo, "MAX_LOOKUPS", 1):
            self.enrich(events, known, found={"Batjanstraat 3, Amsterdam": [52.3597, 4.9386]}); self.assertEqual((events[2]["la"], "la" in events[0]), (52.3597, False))
    def test_no_pin_by_hand_stays(self):
        e = ev("A", v="Frans Halsbuurt")
        with mock.patch.object(geo.saved, "fixes", lambda kind: {"Frans Halsbuurt": {"skip": True}} if kind == "venues" else {}):
            self.enrich([e], {"Frans Halsbuurt": {"skip": True}}, found={"Frans Halsbuurt Amsterdam": [52.3627, 4.902]})
        self.assertNotIn("la", e)
    def test_somewhere_in_the_street_is_a_guess(self):
        at = lambda lat, **p: {"geometry": {"coordinates": [4.86, lat]}, "properties": {"street": "Jan van Galenstraat", **p}}
        look = lambda *feats: mock.patch.object(geo, "_photon", lambda q: list(feats))
        with mock.patch.object(geo.time, "sleep", lambda s: None):
            with look(at(52.31), at(52.32, housenumber="125H")): self.assertEqual(geo.lookup("X", "Jan van Galenstraat 125")["lat"], 52.32)
            with look(at(52.31), at(52.33, housenumber="12")): self.assertEqual(geo.lookup("X", "Jan van Galenstraat 125")["q"], "street")
        self.assertTrue(geo.WEAK.match("street"))
    def test_square_in_free_text(self):
        e = ev("A", v="op het Spuiplein (het Lieverdje)"); self.enrich([e], {}, found={"Spui, Amsterdam": [52.3689, 4.8892]})
        self.assertEqual(e["la"], 52.3689)
    def test_another_street_is_no_address(self):
        self.assertFalse(geo._same_street("Amstel 1", {"name": "Amstelkade 1", "street": "Amstelkade"})); self.assertFalse(geo._same_street("Polonceaukade 23", {"street": "Hoekenrode"}))
        for a, p in (("Amstel 1", {"street": "Amstel"}), ("1e Boerhaavestraat 7", {"street": "Eerste Boerhaavestraat"}), ("Lineausstraat 112", {"street": "Linnaeusstraat"}), ("Museumplein 6, 1071 DJ", {"name": "Museumplein"})):
            self.assertTrue(geo._same_street(a, p), a)
    def test_kind_of_place_is_no_name(self):
        known = {n: {"lat": 52.40137, "lon": 4.7382, "q": "name"} for n in ("Club Royal", "Club Noir Amsterdam")}; known |= {n: {"lat": 52.359, "lon": 4.913, "q": "name"} for n in ("Badhuistheater", "Mike's Badhuistheater")}
        self.assertEqual(sorted(geo.clashes(known, list(known))), ["Club Noir Amsterdam", "Club Royal"])
        with mock.patch.object(geo, "_photon", lambda q: [{"geometry": {"coordinates": [4.87373, 52.39049]}, "properties": {"name": "Museum Het Schip"}}]), mock.patch.object(geo.time, "sleep", lambda s: None):
            self.assertIsNone(geo.lookup("Veronica Schip")); self.assertEqual(geo.lookup("Het Schip")["q"], "own name")
    def test_street_without_number_is_no_pin(self): self.assertIsNone(geo.STREET.search("ergens op de Prinsengracht"))
    def test_gallery_map(self):
        got = amsterdamart.spots('{"latitude":"52.3659444","longitude":"4.9033427","name":"Galerie Fleur &amp; Wouter"}')
        self.assertEqual(got, {amsterdamart._name("Galerie Fleur & Wouter"): [52.3659444, 4.9033427]})


class Doubles(unittest.TestCase):
    def merged(self, *evs): return len(build.merge_same_night([dict(e) for e in evs]))
    def test_spelling(self): self.assertEqual(self.merged(ev("HNDRD FataMorganisch", "ra", "Toekomstmuziek", "19:00", c="club"), ev("HNDRD's Fata Morganisch", "jamr", "Toekomstmuziek", "20:30", c="club")), 1)
    def test_two_senders(self): self.assertEqual(self.merged(ev("‘Peggy Lee Tribute’ Mark, Joep", "jazzin", "Ramses"), ev("Concert | The Strange Life of Peggy Lee", "jazzin", "Ramses")), 1)
    def test_numbers_stay_apart(self): self.assertEqual(self.merged(ev("Strijkkwartet Serie Concert 2", "ra"), ev("Strijkkwartet Serie Concert 3", "jamr")), 2)
    def test_other_venue(self):
        own, copy = ev("Orchestre Tout Puissant Marcel Duchamp XXL", h="19:30"), ev("ORCHESTRE TOUT PUISSANT MARCEL DUCHAMP XXL", "jamr", "Willem de Zwijgerkerk")
        self.assertEqual([e["s"] for e in build.drop_misplaced([own, copy])], ["occii"])
    def test_every_bar_has_new_years_eve(self): self.assertEqual(len(build.drop_misplaced([ev("New Years Eve", "shelter", "Shelter"), ev("New Years Eve", "jamr", "Coco's Outback")])), 2)
    def test_jamr_page_is_remembered(self):
        keep, copy = ev("A"), ev("A", "jamr", u="https://www.jamr.live/event/a"); build.fill_gaps(keep, copy)
        self.assertEqual(keep["_j"], "https://www.jamr.live/event/a")
    def test_jamr_season_of_soloists(self):
        import json
        rows = [["/event/a", {"t": "Gratis lunchconcert Jan", "d": "2027-02-09", "h": None, "v": "De Waalse Kerk"}], ["/event/b", {"t": "Gratis lunchconcert Robert", "d": "2027-02-09", "h": "12:00", "v": "De Waalse Kerk"}]]
        self.assertEqual([e["t"] for e in jamr.parse(json.dumps(rows), TODAY)], ["Gratis lunchconcert Robert"])


class Types(unittest.TestCase):
    def kind(self, t, c, **kw): return labels.apply([dict(ev(t), c=c, **kw)])[0][0]["c"]
    def test_types(self):
        for t, c, want in [("Cursus Orgelkunde: College 1", "classical", "workshop"), ("Rondleiding", "classical", "community"), ("Splendor Kinderconcert #5", "community", "kids"), ("Comedy Corner", "music", "comedy"),
                           ("New Year’s Eve Countdown Party", "live", "club"), ("Oudejaarsconcert met feest", "live", "live"), ("Drag Queen Bingo", "other", "community"), ("Live jazz", "live", "live"), ("Workshopconcert", "classical", "classical")]:
            self.assertEqual(self.kind(t, c), want, t)
    def test_exhibition_runs_stay(self): self.assertEqual(self.kind("Rondleiding", "classical", ed="2027-05-01"), "classical")


if __name__ == "__main__":
    unittest.main()
