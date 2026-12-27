"""Titles and texts from Dutch to English: what the model never sees, and what is put right afterwards."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "parsers"))
import datetime
import translate, activismeagenda

MODEL = {        # what Opus-MT really said
    "Stop de oorlogskoorts protest": "Stop the war fever protest",
    "Zwijgen maakt medeplichtig demo initiatief": "Silence makes complicit demo initiative",
    "Solidariteit met Gaza": "Solidarity with Gaza",
    "12:30 verzamelen voor het stadhuis": "12:30 PM Collecting for the city hall",
    "Wake op de Dam om 16:30": "Wake on Dam at 4:30 p.m.",
    "Vlaggen bij het Buikslotermeerplein": "Flags at the Belly Locker Square",
    "Stille mars van het Museumplein naar het stadhuis, start 19:00": "Quiet march from Museum Square to City Hall, starting 19:00",
    "Buurtprotest tegen de sloop van sociale huurwoningen in Noord": "Neighborhood protest against the demolition of social housing in North",
    "Demonstratie voor een genocide vrij Amsterdam": "Demonstration of a genocide free Amsterdam",
    "Avond 2 over genocide": "Three nights about genocide",
    "Kom met een bord naar de stille tocht. Start 20:00": "Bring a plate to the silent journey .. Start 8 p.m.",
}


class Translate(unittest.TestCase):
    def run_on(self, *events):
        asked = []
        old = translate.CACHE
        with tempfile.TemporaryDirectory() as d:
            translate.CACHE = os.path.join(d, "c.json")
            os.environ["DEEPL_API_KEY"] = "x"
            try: translate.enrich(events, call=lambda key, ts: asked.extend(ts) or [MODEL.get(t, "?" + t) for t in ts])
            finally: translate.CACHE = old; del os.environ["DEEPL_API_KEY"]
        return asked

    def title(self, t):
        e = {"t": t, "tl": 1, "nl": 1}
        self.run_on(e)
        return e["t"]

    def test_model_is_not_asked(self):
        for dutch, english in {
            "Vlaggen4Palestina": "Flags4Palestine", "Wake van Vrouwen in het Zwart": "Women in Black vigil", "Stilteprotest": "Silent protest",
            "Vlaggen4Palestina – Buikslotermeerplein": "Flags4Palestine, Buikslotermeerplein",
            "Palestina Demonstratie | Gemeentehuis": "Demonstration for Palestine – City Hall",
            "Vlaggen voor Palestina Lineausstraat 112": "Flags for Palestine, Lineausstraat 112", "Sit – in-": "Sit-in",
            "Amsterdam Plein 40 – 45 | Stop the war – de Dam": "Amsterdam Plein 40-45 – Stop the war, Dam Square",
            "Wekelijks stil protest, Amsterdam": "Weekly silent protest, Amsterdam",
            "Demanding the Red Cross to visit Palestijnse gevangenen | Valkenburgerstraat 24": "Demanding the Red Cross to visit Palestinian prisoners, Valkenburgerstraat 24",
            "Demonstration at Spui, bij ‘t Lieverdje, Amsterdam NL": "Demonstration at Spui, near ‘t Lieverdje, Amsterdam",
        }.items():
            e = {"t": dutch, "tl": 1}
            self.assertEqual(self.run_on(e), [], dutch)
            self.assertEqual(e["t"], english)

    def test_place_goes_round_the_model(self):
        e = {"t": "Solidariteit met Gaza | Spui", "tl": 1, "nl": 1}
        self.assertEqual(self.run_on(e), ["Solidariteit met Gaza"])
        self.assertEqual((e["t"], e["to"]), ("Solidarity with Gaza, Spui", "Solidariteit met Gaza | Spui"))
        self.assertNotIn("nl", e)

    def test_known_mistakes(self):
        self.assertEqual(self.title("Klimaatmars – 12.30u verzamelen voor het stadhuis"), "Climate march – Gather at 12:30 in front of the city hall")
        self.assertEqual(self.title("Wake op de Dam om 16:30u"), "Vigil on Dam at 16:30")
        self.assertEqual(self.title("Stop de oorlogskoorts protest"), "Stop the war fever protest")

    def test_names_in_town_and_british_spelling(self):
        self.assertEqual(self.title("Stille mars van het Museumplein naar het stadhuis, start 19 uur"), "Silent march from Museumplein to City Hall, starting 19:00")
        self.assertEqual(self.title("Buurtprotest tegen de sloop van sociale huurwoningen in Noord"), "Neighbourhood protest against the demolition of social housing in Noord")
        self.assertEqual(self.title("Demonstratie voor een genocide vrij Amsterdam | Dam"), "Demonstration for a genocide free Amsterdam, Dam Square")

    def test_wrong_name_or_number_stays_dutch(self):
        self.assertEqual(self.title("Vlaggen bij het Buikslotermeerplein"), "Vlaggen bij het Buikslotermeerplein")
        self.assertEqual(self.title("Avond 2 over genocide"), "Avond 2 over genocide")

    def test_text(self):
        e = {"t": "Stilteprotest", "b": "Kom met een bord naar de stille tocht. Start 20 uur", "tl": 1}
        self.run_on(e)
        self.assertEqual(e["b"], "Bring a sign to the silent march. Start 20:00")
        e = {"t": "Stilteprotest", "b": "Every day we meet on the Dam to read books by Palestinian writers.", "tl": 1}
        self.assertEqual(self.run_on(e), [])

    def test_no_model(self):
        e = {"t": "Solidariteit met Gaza | Spui", "tl": 1, "nl": 1}
        with tempfile.TemporaryDirectory() as d:
            old, translate.CACHE = translate.CACHE, os.path.join(d, "c.json")
            def fail(key, ts): raise OSError("down")
            os.environ["DEEPL_API_KEY"] = "x"
            try: translate.enrich([e], call=fail)
            finally: translate.CACHE = old; del os.environ["DEEPL_API_KEY"]
        self.assertEqual((e["t"], e.get("nl")), ("Solidariteit met Gaza | Spui", 1))

    def test_not_cut_inside_quotes(self):
        self.assertEqual(translate.pieces("Protest “Drie jaar – Geen staakt” in Amsterdam"), [("Protest “Drie jaar – Geen staakt” in Amsterdam", "")])


class Reader(unittest.TestCase):
    def read(self, title, first, start="2027-02-21 14:00:00", rest=""):
        return activismeagenda.parse(json.dumps([{"id": 1, "title": title, "description": f"<strong>{first}</strong> Amsterdam {rest}", "url": "u", "start_date": start, "end_date": start}]), datetime.date(2026, 12, 27))[0]

    def test_hour_in_title(self):
        e = self.read("16:30u. – Vlaggen4Palestina", "Buikslotermeerplein, Amsterdam NL")
        self.assertEqual((e["t"], e["h"], e["v"]), ("Vlaggen4Palestina", "16:30", "Buikslotermeerplein"))
        e = self.read("18u", "Stilte protest – samen met Palestijnen en anderen. We roepen om een einde")
        self.assertEqual((e["t"], e["h"], e["v"]), ("Stilte protest – samen met Palestijnen en anderen", "18:00", "Amsterdam"))
        self.assertEqual(self.read("17u", "Lineausstraat 112")["t"], "Protest")
        self.assertEqual(self.read("5 jaar oorlog", "Dam")["t"], "5 jaar oorlog")


if __name__ == "__main__": unittest.main()
