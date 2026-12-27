"""Hard titles through the real translation model, printed as the site would show them. Needs requirements-translate.txt.
Runs in "Dump source data" with check_tools; read the lines after a change to translate.py."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import translate

TITLES = """Demonstratie voor betaalbare woningen op de Dam
Schoenenherdenkingsprotest – Plant een Olijfboom
Schrijf voor Palestina | Plein ‘40/’45
Stop zeecruises | Stop cruise ships
Amsterdam | Monument ‘de Fenix’ Kamperfoelieweg
13.45u — Wake van Vrouwen in het Zwart
Solidariteit met Gaza | Spui
Klimaatalarm Amsterdam
Klimaatvrijplaats Amsterdam - Het Groene Veld
Twee avonden over genocide in De Balie, Amsterdam
Utopie in de praktijk: wooncoöperaties in Amsterdam
Demonstratie voor een genocide vrij Amsterdam | Waterlooplein Amstel 1 (voor het stadhuis)
Feminist March Palestine Block – in front of Madame Tussaud – Meld je hier aan om met ons een bord van een vermoorde journaliste vast te houden!
Landelijke demonstratie tegen rascisme en fascisme, Palestine block (13.30u verzamelen), Dam, Amsterdam
Emergency protest – Stop Israhell’s new execution law – de Dam
Zwijgen maakt medeplichtig demo initiatief.voor.palestine – Plein ‘40
Verwelkom Anas en Osman (Activisten Global Sumud) terug op Nederlandse bodem | Schiphol
Klimaatmars, Palestine Block – 12:30 verzamelen voor het monument
Getuigen van Gaza, start stille tocht met namendoek 21.637 vermoorde kinderen naar de Dam
Landelijk Protest “Drie jaar genocide is geen staakt – het – vuren” programma gevolgd door mars
Light a candle for Gaza – Bezoekers wordt gevraagd een kaars, ansichtkaarten of borden mee te nemen
Vlaggen bij het Buikslotermeerplein
Benefietavond voor de vrijplaats aan de Haarlemmerweg
Stille mars van het Museumplein naar het stadhuis, start 19 uur
Buurtprotest tegen de sloop van sociale huurwoningen in Noord""".split("\n")

with tempfile.TemporaryDirectory() as d:
    translate.CACHE = os.path.join(d, "c.json")
    events = [{"t": t, "tl": 1} for t in TITLES]
    n = translate.enrich(events)
    raw = translate._load()
for t, e in zip(TITLES, events):
    print("NL ", t, "\nEN ", e["t"], "\nraw", [raw.get(x) for x in translate.texts_of(t, "t")])
assert n, "the model did not run"
assert not any(translate.broken(e["t"]) for e in events)
assert all(p.replace("’", "'") in e["t"].replace("’", "'") for t, e in zip(TITLES, events) for p in translate._PLACE.findall(t) if p.endswith("plein"))
