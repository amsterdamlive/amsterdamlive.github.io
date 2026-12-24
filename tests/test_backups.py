import datetime, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import backups

TODAY = datetime.date(2026, 12, 23)
ev = lambda s, v, c="live": {"s": s, "v": v, "c": c, "t": "x", "d": "2027-01-01"}


class Backups(unittest.TestCase):
    def setUp(self): self.path = os.path.join(tempfile.mkdtemp(), "b.json")

    def run_it(self, per, today=TODAY, readable=()): return backups.update(per, {"radar", "iamsterdam"}, readable, today, self.path)

    def test_agendas_count_as_backups_under_the_venues_own_name(self):
        k = self.run_it({"radar": [ev("radar", "OCCII")], "ra": [ev("ra", "OCCII Amsterdam")], "occii": [ev("occii", "OCCII")],
                         "concertgebouw": [ev("concertgebouw", "Het Concertgebouw")], "iamsterdam": [ev("iamsterdam", "Het Koninklijk Concertgebouw Amsterdam")]},
                        readable={"occii"})
        self.assertEqual(k["OCCII"], {"main": ["occii"], "agendas": {"ra": "2026-12-23", "radar": "2026-12-23"}, "second_reader": True})
        self.assertEqual(k["Het Concertgebouw"]["agendas"], {"iamsterdam": "2026-12-23"})
        self.assertEqual(len(k), 2)

    def test_an_agendas_other_name_for_a_place(self):
        k = backups.update({"arcam": [ev("arcam", "Arcam")], "iamsterdam": [ev("iamsterdam", "Arcam, het Architectuurcentrum")]}, {"iamsterdam"}, (), TODAY, self.path,
                           names={"arcam, het architectuurcentrum": "Arcam"})
        self.assertEqual({n: list(x["agendas"]) for n, x in k.items()}, {"Arcam": ["iamsterdam"]})

    def test_rooms_films_protests_and_vague_places(self):
        k = self.run_it({"ot301": [ev("ot301", "OT301 · Studio")], "radar": [ev("radar", "Dam", "protest"), ev("radar", "Diverse locaties"), ev("radar", "OT301")],
                         "eye": [ev("eye", "Eye", "film")]})
        self.assertEqual(list(k), ["OT301"])

    def test_names_that_only_look_alike(self):
        same = lambda a, b: backups._same(backups._names(a), backups._names(b))
        for a, b in (("Comedy Café Amsterdam", "Comedytrain (Toomler)"), ("Comedy Café Amsterdam", "Southend Comedy Club"), ("Museum Rembrandthuis", "Brandt Gallery")): self.assertFalse(same(a, b), (a, b))
        for a, b in (("Contra", "Contra Rest. & Jazz Bar"), ("OT 301", "OT301"), ("Theatercafé De Roode Remise", "Roode Remise"), ("QueerHub Nieuw-West", "QueerHub")): self.assertTrue(same(a, b), (a, b))

    def test_a_night_elsewhere_is_not_the_houses_own_site(self):
        k = self.run_it({"skatecafe": [ev("skatecafe", "Skatecafe")] * 9 + [ev("skatecafe", "Doka")], "radar": [ev("radar", "Doka")]})
        self.assertEqual(k["Doka"].get("main"), None)

    def test_an_agenda_that_stopped_listing_the_venue_is_forgotten(self):
        self.run_it({"occii": [ev("occii", "OCCII")], "radar": [ev("radar", "OCCII"), ev("radar", "Joe's Garage")]})
        k = self.run_it({"occii": [ev("occii", "OCCII")]}, TODAY + datetime.timedelta(days=100))
        self.assertEqual(k, {"OCCII": {"main": ["occii"], "agendas": {}, "second_reader": False}})


if __name__ == "__main__":
    unittest.main()
