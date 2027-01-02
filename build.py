"""Step 2 of a refresh: parse everything in _data/ and write the agenda page (no AI involved).

    python3 build.py [output.html] [--previous old.html]

Prints events per source and flags sources that returned nothing or dropped sharply
compared with the previous page; those parsers probably need a small fix because the
venue changed its website.
"""
import concurrent.futures as cf, contextlib, copy, datetime, difflib, glob, html, importlib, json, math, os, re, signal, sys, threading, time, unicodedata
from collections import Counter
import rhythm, sound

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "_data")
sys.path.insert(0, os.path.join(HERE, "parsers"))

CINEMA_KEYS = ["eye", "rialto", "uitkijk", "themovies", "studiok", "ketelhuis", "hyena", "filmhallen", "cinecenter",
               "melkwegcinema", "amstelveen", "devlugt", "thepulse", "omval", "docpaviljoen", "kriterion", "bijlmerbios", "filmladder"]
AGG = {"radar", "amsterdamalternative", "iamsterdam", "luma", "amsterdamcal", "activismeagenda", "aktieagenda", "jazzin"}
# Page keys whose markdown feeds a parser of the same name
MD_KEYS = ["mezrab", "vrankrijk", "aralez", "desering", "amsterdamalternative", "garagenoord", "deceuvel",
           "nieuweanita", "verzetsmuseum", "wereldmuseum", "ot301", "ccamstel", "volkshotel", "lab111",
           "tolhuistuin", "schooloflife", "verbroederij", "radion", "parallel", "opsolder", "grachten",
           "dehallen", "waterkant", "brecht", "iisg", "frascati", "amsterdammuseum", "marineterrein",
           "tanker", "prik", "supermercator", "supermercator6040"]

SOURCES = {
    "supermercator": ("Supermercator", "https://www.supermercator.nl/"),
    "mezrab": ("Mezrab", "https://mezrab.nl/full-program/"),
    "vrankrijk": ("Vrankrijk", "https://vrankrijk.org/events/"),
    "aralez": ("Stichting Aralez", "https://stichtingaralez.com/events/"),
    "desering": ("De Sering", "https://desering.org/events"),
    "amsterdamalternative": ("Amsterdam Alternative", "https://www.amsterdamalternative.nl/agenda"),
    "vondelbunker": ("Vondelbunker", "https://www.hiddenagenda.nl/venues/vondelbunker"),
    "garagenoord": ("Garage Noord", "https://www.garagenoord.com/club/9-lives-of-garage-noord"),
    "deceuvel": ("De Ceuvel", "https://deceuvel.nl/en/events/"),
    "radar": ("radar.squat.net", "https://radar.squat.net/en/events/city/Amsterdam"),
    "delamar": ("DeLaMar", "https://delamar.nl/en/"),
    "ziggodome": ("Ziggo Dome", "https://www.ziggodome.nl/agenda/"),
    "afaslive": ("AFAS Live", "https://www.afaslive.nl/agenda"),
    "arena": ("Johan Cruijff ArenA", "https://www.johancruijffarena.nl/kalender/"),
    "carre": ("Koninklijk Theater Carré", "https://carre.nl/agenda"),
    "nieuweanita": ("De Nieuwe Anita", "https://denieuweanita.nl/agenda/"),
    "verzetsmuseum": ("Verzetsmuseum", "https://www.verzetsmuseum.org/"),
    "wereldmuseum": ("Wereldmuseum", "https://amsterdam.wereldmuseum.nl/"),
    "ot301": ("OT301", "https://ot301.nl/agenda"),
    "cavia": ("Filmhuis Cavia", "https://www.filmhuiscavia.nl/"),
    "cinetol": ("Cinetol", "https://www.cinetol.nl/programma"),
    "ccamstel": ("CC Amstel", "https://ccamstel.nl/programma"),
    "volkshotel": ("Volkshotel", "https://www.volkshotel.nl/en/agenda/"),
    "wethepeople": ("We The People", "https://www.wethepeopleamsterdam.nl/"),
    "lab111": ("LAB111", "https://www.lab111.nl/programma/"),
    "eye": ("Eye Filmmuseum", "https://www.eyefilm.nl/en/whats-on"),
    "rialto": ("Rialto", "https://depijp.rialtofilm.nl/nl/agenda"),
    "uitkijk": ("De Uitkijk", "https://www.uitkijk.nl/"),
    "themovies": ("The Movies", "https://themovies.nl/"),
    "studiok": ("Studio/K", "https://studio-k.nu/"),
    "ketelhuis": ("Het Ketelhuis", "https://www.ketelhuis.nl/"),
    "hyena": ("FC Hyena", "https://fchyena.nl/"),
    "filmhallen": ("Filmhallen", "https://filmhallen.nl/"),
    "cinecenter": ("Cinecenter", "https://www.cinecenter.nl/programma"),
    "melkwegcinema": ("Melkweg Cinema", "https://www.melkweg.nl/nl/agenda"),
    "amstelveen": ("Cinema Amstelveen", "https://www.cineville.nl/"),
    "devlugt": ("Cinema De Vlugt", "https://www.cineville.nl/"),
    "thepulse": ("Cinema The Pulse", "https://www.cineville.nl/"),
    "omval": ("De Omval", "https://www.cineville.nl/"),
    "docpaviljoen": ("Het Documentaire Paviljoen", "https://www.idfa.nl/vondelpark/agenda-het-documentaire-paviljoen"),
    "kriterion": ("Kriterion", "https://www.cineville.nl/nl-NL/theaters/kriterion"),
    "bijlmerbios": ("Bijlmerbios", "https://www.cineville.nl/"),
    "filmladder": ("Pathé and Vue (via Filmladder)", "https://www.filmladder.nl/amsterdam/bioscopen"),
    "ade": ("Amsterdam Dance Event", "https://www.amsterdam-dance-event.nl/en/program/"),
    "tolhuistuin": ("Tolhuistuin", "https://tolhuistuin.nl/en/agenda"),
    "iamsterdam": ("I amsterdam Uitagenda", "https://www.iamsterdam.com/uit/agenda"),
    "artis": ("ARTIS-Micropia", "https://www.artis.nl/nl/artis-micropia"),
    "schooloflife": ("The School of Life", "https://www.theschooloflife.com/amsterdam/agenda/"),
    "offlineclub": ("The Offline Club", "https://luma.com/theofflineclubamsterdam"),
    "luma": ("Luma Amsterdam", "https://luma.com/amsterdam"),
    "debalie": ("De Balie", "https://debalie.nl/programma/"),
    "felixmeritis": ("Felix Meritis", "https://felixmeritis.nl/programma/"),
    "melkweg": ("Melkweg", "https://www.melkweg.nl/en/agenda/"),
    "paradiso": ("Paradiso", "https://www.paradiso.nl/en/program"),
    "bimhuis": ("Bimhuis", "https://www.bimhuis.nl/agenda"),
    "nieuweliefde": ("De Nieuwe Liefde", "https://denieuweliefde.com/agenda/"),
    "pllek": ("Pllek", "https://pllek.nl/agenda/"),
    "comedycafe": ("Comedy Café Amsterdam", "https://www.comedycafe.nl/agenda/"),
    "maloemelo": ("Maloe Melo", "https://www.maloemelo.com/"),
    "plantagedok": ("Plantage Dok", "https://plantagedok.nl/events/"),
    "hetgroeneveld": ("Het Groene Veld", "https://hetgroeneveld.amsterdam/agenda/"),
    "debrug": ("de Brug (Oost)", "https://debrugkrant.nl/agenda/"),
    "stadsherstel": ("Stadsherstel cultuuragenda", "https://stadsherstel.nl/culturele-activiteiten/cultuuragenda/"),
    "jazzin": ("Jazzin' Amsterdam", "https://jazzin.amsterdam/"),
    "plukdeliefde": ("Pluk de Liefde", "https://www.plukdeliefde.nl/agenda/"),
    "knit": ("KNIT", "https://knit.amsterdam/events"),
    "playpartners": ("Play Partners", "https://www.playpartners.nl/events"),
    "muziekgebouw": ("Muziekgebouw aan 't IJ", "https://www.muziekgebouw.nl/agenda"),
    "splendor": ("Splendor", "https://www.splendoramsterdam.com/en/agenda"),
    "orgelpark": ("Orgelpark", "https://www.orgelpark.nl/en/agenda"),
    "bellevue": ("Theater Bellevue", "https://www.theaterbellevue.nl/agenda"),
    "kleinekomedie": ("De Kleine Komedie", "https://www.dekleinekomedie.nl/agenda"),
    "zaal100": ("Zaal 100", "https://www.zaal100.nl/programma/"),
    "perdu": ("Perdu", "https://www.perdu.nl/agenda/"),
    "framerframed": ("Framer Framed", "https://framerframed.nl/en/agenda/"),
    "amsterdamcal": ("City of Amsterdam activities", "https://activiteiten.amsterdam.nl/"),
    "activismeagenda": ("Activisme Agenda", "https://activismeagenda.nl/events/"),
    "aktieagenda": ("Aktie Agenda", "https://www.aktieagenda.nl/"),
    "waag": ("Waag Futurelab", "https://waag.org/en/events/"),
    "jck": ("Jewish Cultural Quarter", "https://jck.nl/en/agenda"),
    "allardpierson": ("Allard Pierson", "https://www.allardpierson.nl/agenda/"),
    "mediamatic": ("Mediamatic", "https://www.mediamatic.net/en/events"),
    "bijlmerparktheater": ("Bijlmer Parktheater", "https://www.bijlmerparktheater.nl/agenda"),
    "westergas": ("Westergasfabriek", "https://www.westergas.nl/agenda"),
    "pinknieuwwest": ("QueerHub Amsterdam", "https://www.pinknieuwwest.org/activiteiten/"),
    "ra": ("Resident Advisor", "https://ra.co/events/nl/amsterdam"),
    "verbroederij": ("De VerbroederIJ", "https://deverbroederij.nl/"),
    "ruigoord": ("Ruigoord", "https://ruigoord.nl/programma/"),
    "radion": ("RADION", "https://radion.amsterdam/program"),
    "parallel": ("Parallel", "https://parallel.am/"),
    "opsolder": ("Museum Ons' Lieve Heer op Solder", "https://opsolder.nl/agenda/"),
    "grachten": ("Museum of the Canals", "https://grachten.museum/en/temporary-exhibitions/"),
    "dehallen": ("De Hallen", "https://www.dehallen-amsterdam.nl/en/agenda"),
    "waterkant": ("Waterkant", "https://www.waterkantamsterdam.nl/agenda"),
    "brecht": ("Café Brecht", "https://www.cafebrecht.nl/agenda"),
    "iisg": ("IISG", "https://iisg.amsterdam/nl/events"),
    "frascati": ("Frascati", "https://www.frascatitheater.nl/nl/agenda"),
    "amsterdammuseum": ("Amsterdam Museum", "https://www.amsterdammuseum.nl/en/see-and-do/agenda"),
    "marineterrein": ("Marineterrein", "https://www.marineterrein.nl/agenda"),
    "tanker": ("De Roze Tanker", "https://www.detanker.nl/agenda"),
    "prik": ("Prik", "https://www.prikamsterdam.nl"),
    "ia_muziekgebouw": ("Muziekgebouw aan 't IJ (via I amsterdam)", "https://www.iamsterdam.com/uit/agenda/concerten-en-muziek/concerten/muziekgebouw-aan-t-ij"),
    "ia_bijlmerparktheater": ("Bijlmer Parktheater (via I amsterdam)", "https://www.iamsterdam.com/uit/agenda/voorstellingen/theater-en-podiumkunsten/bijlmer-parktheater"),
    "ia_bellevue": ("Theater Bellevue (via I amsterdam)", "https://www.iamsterdam.com/uit/agenda/voorstellingen/theater-en-podiumkunsten/theater-bellevue"),
    "ia_kleinekomedie": ("De Kleine Komedie (via I amsterdam)", "https://www.iamsterdam.com/uit/agenda/voorstellingen/theater-en-podiumkunsten/de-kleine-komedie"),
    "ia_melkweg": ("Melkweg (via I amsterdam)", "https://www.iamsterdam.com/uit/agenda/nachtleven/clubbing/melkweg"),
    "iamsterdamballet": ("I amsterdam (Dutch National Opera & Ballet nights)", "https://www.iamsterdam.com/en/whats-on/calendar/theatre-and-stage/stage/dutch-national-opera-and-ballet"),
    "weekly": ("Weekly nights (entered by hand)", "https://github.com/amsterdamlive/amsterdamlive.github.io/blob/main/parsers/weekly.py"),
    "watkanikdoen": ("Wat kan ik doen?", "https://watkanikdoen.nl/acties"),
    "rightsforum": ("The Rights Forum", "https://rightsforum.org/agenda/"),
    "xr": ("Extinction Rebellion NL", "https://extinctionrebellion.nl/events/"),
    "socialisme": ("socialisme.nu agenda", "https://socialisme.nu/agenda/"),
}
SOURCES.update(importlib.import_module("venues").sources())
AGENDAS = importlib.import_module("agendas")          # agendas that list many venues
SOURCES.update(AGENDAS.sources())
AGG |= set(AGENDAS.AGENDAS) | set(AGENDAS.YEAR)
SOURCES.update(importlib.import_module("festivals").sources())
NOTES = {"filmladder": "big cinema chains, about a week ahead","kriterion": "via Cineville, only a week or two ahead", "artis": "the same programme every day, no events with a date",
         "wethepeople": "check their page for the next event", "aralez": "their site blocks automatic readers, check their page", "schooloflife": "their site blocks automatic readers, check their page", "brecht": "only lists a few nights, often none",         "vondelbunker": "listed through radar.squat.net",
         "weekly": "weekly nights at Jazz Café Alto, MKZ, De Trut, Robin Food Kollektief and The Queen's Head, check before you go",
         "watkanikdoen": "national protest agenda, only Amsterdam, translated into English",
         "rightsforum": "national agenda of actions for Palestine, only Amsterdam, translated into English",
         "xr": "national agenda, only Amsterdam, translated into English",
         "socialisme": "national agenda, only Amsterdam, translated into English",
         "activismeagenda": "national activist agenda, only Amsterdam, translated into English",
         "aktieagenda": "national agenda of grassroots actions, only Amsterdam, translated into English",
         "paradiso": "only the next few days are on their page; later dates come from I amsterdam", "amsterdamcal": "council and district meetings, and neighbourhood sessions (pick only Community, or search)"}

NOTES.update(AGENDAS.notes())
NL = set("de het een en van voor met over wat hoe waarom jouw je jij niet ook naar uit bij als wordt worden zijn onze ons wij we leer leren samen avond middag lezing gesprek voorstelling kinderen jeugd verhaal nieuwe zonder tegen door dan kan maar deze dit welkom spreekuur buurt".split())
EN = set("the and of for with about what how why your you not to from at is are our we learn together evening night talk english".split())
PROTEST = re.compile(r"\b(protest\w*|demonstratie\w*|demonstration\w*|vigil|betoging\w*|vlaggen voor)\b", re.I)

# Last-chance classifier for events a source left as "other": venue first, then keywords in title and blurb.
VENUE_CAT = [("de trut","club"),("paradiso","music"),("melkweg","music"),("de balie","talk"),("pakhuis de zwijger","talk"),("nieuwland","workshop"),("rapenburg 51","workshop"),("de hallen","community"),("molli chaoot","community"),("huis vrederiks","community"),("occii","music"),("joe's garage","music"),("griffioen","music"),("zaal 100","music"),("de nieuwe anita","community"),("verzetsmuseum","community"),("de ceuvel","community"),("lag","community"),("podium mozaïek","theatre"),("spui25","talk"),("ot301","music"),("volkshotel","community"),("camping","community"),("museumplein","community")]
WORD_CAT = [
    ("club", r"\b(party|techno|rave|dj set|club night|house night|disco|clubnacht|afterparty|dance floor)\b"),
    ("music", r"\b(concert|live music|beats|gig|band|jam session|jazz|choir|koor|sessie|session|album|DJ|festival)\b"),
    ("workshop", r"\b(workshop|course|cursus|yoga|workout|class|training|massage|treatment|meditation|circle|lesson|les|learn)\b"),
    ("talk", r"\b(book club|talk|lecture|lezing|debate|debat|gesprek|discussion|presentation|panel|conversation|book launch|boekpresentatie|kennismakers|politics|cafe)\b"),
    ("theatre", r"\b(theatre|theater|comedy|cabaret|show|performance|voorstelling|quiz|popquiz|open mic|stand-up|dance)\b"),
    ("community", r"\b(market|markt|yard sale|dinner|diner|lunch|chef|taalcafé|speed|meet|swap|repair|exhibition|expositie|tentoonstelling|opening|gallery|art)\b"),
]
def classify_other(e):
    ven = (e.get("v") or "").lower()
    txt = (e["t"] + " " + (e.get("b") or ""))
    for c, rx in WORD_CAT[:2]:                      # clear music words win over the venue
        if re.search(rx, e["t"], re.I): return c
    for k, c in VENUE_CAT:
        if k in ven: return c
    for c, rx in WORD_CAT:
        if re.search(rx, txt, re.I): return c
    return "other"
def clean(e):
    tidy = lambda s: re.sub(r"[\u200b\ufeff\u00ad]", "", html.unescape(s))      # 'Wolf&#8217;s Hole', invisible marks
    if e.get("t"): e["t"] = " ".join(tidy(e["t"]).split())
    if e.get("v"): e["v"] = "\n".join(" ".join(x.split()) for x in tidy(e["v"]).split("\n"))
    e["t"] = re.sub(r"\]?\s*\((?:/|https?://)[^)]*\)", "", e.get("t", "")).strip()
    if e["t"].count("]") > e["t"].count("["): e["t"] = e["t"].rstrip("]").strip()            # only the half that lost its partner: '[PLAYGROUND]' stays
    elif e["t"].count("[") > e["t"].count("]"): e["t"] = e["t"].lstrip("[").strip()
    e["t"] = re.sub(r"(?i)^(.+?)\s+(?:w/|with)\s*(?:\1|tba|tbc|tbd)\.?$", r"\1", e["t"])     # 'Ambrosia w/ Ambrosia', 'TWOFACED w/ TBA'
    if e.get("v"): e["v"] = re.split(r"\*\*|\n", e["v"])[0].strip()
    if e.get("p") in ("€0", "€ 0", "€0,-", "0"): e["p"] = "Free"
    if e.get("h") == "00:00" and (e.get("eh") or "") >= "22:00": del e["h"], e["eh"]          # 'from 00:00 to 23:30': the whole day, the source knows no time
    for k in list(e):
        if isinstance(e[k], str) and "[object " in e[k]: e[k] = ""                              # a slip of the source's own site: 'Director [object Object]'
        if e[k] in (None, "", []): del e[k]
    return e

CANCELLED = re.compile(r"\((?:cancelled|canceled|geannuleerd|afgelast)\)|\b(?:cancelled|canceled|geannuleerd|afgelast)\s*[:!]"
                       r"|^\W*(?:cancelled|canceled|geannuleerd|afgelast)\b\W|\W(?:cancelled|canceled|geannuleerd|afgelast)\W*$", re.I)

READ_MAX = 90       # seconds for reading one source's pages; the slowest takes a few

@contextlib.contextmanager
def at_most(seconds):
    """Stops work that never ends, such as a search pattern lost in a strange page. Only works in the main thread, where the sources are read."""
    if threading.current_thread() is not threading.main_thread(): yield; return
    def stop(*_): raise TimeoutError(f"took more than {seconds} seconds")
    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try: yield
    finally: signal.setitimer(signal.ITIMER_REAL, 0); signal.signal(signal.SIGALRM, before)

def guard(key, fn, *args, other=None):
    """fn(*args), or other when it fails or never ends: whatever one source sends, the others go on."""
    try:
        with at_most(READ_MAX): return fn(*args)
    except Exception as ex:
        print(f"  !! {key}: {type(ex).__name__} {str(ex)[:200]!a}")
        return other

def run(key, fn, *args):
    """A source's events: sound (sound.py), clean, no empty or dash-only titles, no cancelled ones. A reader that fails gives none, and the old ones stay."""
    evs = sound.events(guard(key, lambda: list(fn(*args)), other=[]), key)
    cleaned = guard(key, lambda: [clean(e) for e in evs], other=[])
    return [e for e in cleaned if re.search(r"\w", e.get("t", "")) and not CANCELLED.search(e.get("t", ""))]

def _load_json(path):
    try: return json.load(open(path))
    except Exception: return None

def drop_unfinished(per, path=None):
    """The download was stopped halfway through these sources (see fetch.py): half a list is no list, their old events stay."""
    late = [k for k in _load_json(path or os.path.join(DATA, "unfinished.json")) or [] if per.get(k)]
    for k in late: per[k] = []
    if late: print(f"  !! download not finished for {', '.join(late)}")

EMPTY = set()   # sources whose own page says it lists nothing right now: show nothing, keep no old events

def collect(today):
    per = {}
    for key in MD_KEYS:
        f = os.path.join(DATA, f"{key}.md")
        if not os.path.exists(f): per[key] = []; continue
        _m, _txt = importlib.import_module(key), open(f, errors="ignore").read()
        per[key] = run(key, _m.parse, _txt, today)
        if not per[key] and getattr(_m, "EMPTY", None) and re.search(_m.EMPTY, _txt): EMPTY.add(key)
        _h = os.path.join(DATA, f"{key}.html")
        if per[key] and hasattr(_m, "relink") and os.path.exists(_h): guard(key, _m.relink, per[key], open(_h, errors="ignore").read())   # own event pages
    th = os.path.join(DATA, "tolhuistuin.html")          # Tolhuistuin's own event JSON: times, end times, prices, halls
    if os.path.exists(th):
        _evs = run("tolhuistuin", importlib.import_module("tolhuistuin").parse_json, open(th, errors="ignore").read(), today)
        if _evs: per["tolhuistuin"] = _evs
    _det = importlib.import_module("_detail")
    for key in _det.SOURCES:
        if per.get(key):
            n = guard(key, _det.enrich, per[key], os.path.join(DATA, "detail", key))
            if n: print(f"  {key}: filled times or prices from {n} event pages")
    f = os.path.join(DATA, "ruigoord.ics")
    per["ruigoord"] = run("ruigoord", importlib.import_module("ruigoord").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    vn = importlib.import_module("venues")                # the table of venues read by the shared reader
    _vf = {k: os.path.join(DATA, f"venue_{k}.json") for k in vn.VENUES}
    for _k, f in _vf.items():
        per[_k] = run(_k, vn.parse, _k, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    guard("pages.json", vn.keep_facts, [f for f in _vf.values() if os.path.exists(f)], today)
    for _k in AGENDAS.READERS:
        f = os.path.join(DATA, f"agenda_{_k}.json")
        per[_k] = run(_k, importlib.import_module(_k).parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    fs = importlib.import_module("festivals")             # festivals with a programme of their own: most list nothing for much of the year
    for _k in fs.FESTIVALS:
        f = os.path.join(DATA, f"venue_{_k}.json")
        per[_k] = run(_k, fs.parse, _k, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    per["weekly"] = run("weekly", importlib.import_module("weekly").parse, "", today)   # standing nights entered by hand
    cav = importlib.import_module("cavia"); per["cavia"] = []
    for f in sorted(glob.glob(os.path.join(DATA, "cavia_*.md"))):
        per["cavia"] += run("cavia", cav.parse, open(f, errors="ignore").read(), today)
    f = os.path.join(DATA, "cinetol.html")
    per["cinetol"] = run("cinetol", importlib.import_module("cinetol").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "radar.json")
    radar = {}
    try: radar = json.load(open(f)).get("result", {}) if os.path.exists(f) else {}
    except Exception as ex: print(f"  !! radar.json unreadable ({ex}); keeping the previous radar events")
    per["radar"] = run("radar", importlib.import_module("radar").parse_api, radar, today) if radar else []
    for key in CINEMA_KEYS:
        f = os.path.join(DATA, f"{key}.cin")
        if not os.path.exists(f): per[key] = []; continue
        _m, _txt = importlib.import_module(key), open(f, errors="ignore").read()
        per[key] = run(key, _m.parse, _txt, today)
        if not per[key] and getattr(_m, "EMPTY", None) and re.search(_m.EMPTY, _txt): EMPTY.add(key)
    ade_pages = []
    for p in sorted(glob.glob(os.path.join(DATA, "ade", "p*.json"))):
        try: ade_pages.append(json.load(open(p)))
        except Exception: pass
    per["ade"] = run("ade", importlib.import_module("ade").parse_pages, ade_pages, today)
    ra_pages = []
    for p in sorted(glob.glob(os.path.join(DATA, "ra", "p*.json"))):
        try: ra_pages.append(json.load(open(p)))
        except Exception: pass
    per["ra"] = run("ra", importlib.import_module("ra").parse_pages, ra_pages, today)
    dl = [("https://delamar.nl/voorstellingen/" + os.path.basename(p)[:-5] + "/", open(p, errors="ignore").read())
          for p in sorted(glob.glob(os.path.join(DATA, "delamar", "*.html")))]
    per["delamar"] = run("delamar", importlib.import_module("delamar").parse_pages, dl, today)
    _bv = importlib.import_module("bigvenues")
    for _k in _bv.KEYS:
        per[_k] = run(_k, _bv.load_and_parse, os.path.join(DATA, "bigvenues"), _k, today)
    f = os.path.join(DATA, "offlineclub.html")
    per["offlineclub"] = run("offlineclub", importlib.import_module("offlineclub").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "debalie.json")
    per["debalie"] = run("debalie", importlib.import_module("debalie").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    for _k, _fn in (("jazzin", "jazzin.html"), ("playpartners", "playpartners.json")):     # one-file sources
        f = os.path.join(DATA, _fn)
        per[_k] = run(_k, importlib.import_module(_k).parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    for _k in ("plukdeliefde", "knit"):                                                     # list page plus event pages
        _m = importlib.import_module(_k)
        _in = guard(_k, _m.load, os.path.join(DATA, _k), other=("", {})) if os.path.isdir(os.path.join(DATA, _k)) else ("", {})
        per[_k] = run(_k, _m.parse_pages, *_in, today) if _in[0] else []
    for _k in ("bimhuis", "nieuweliefde", "pllek", "melkweg", "paradiso", "zaal100", "perdu", "framerframed", "muziekgebouw", "splendor", "orgelpark", "stadsherstel"):
        _d = os.path.join(DATA, _k)
        _m = importlib.import_module(_k)
        _in = guard(_k, _m.load, _d, other=("", {})) if os.path.isdir(_d) else ("", {})
        if _in[0]: per[_k] = run(_k, _m.parse_pages, *_in, today)
        else: per[_k] = []           # fetch failed this run: the previous events are kept below
    _ec = importlib.import_module("eventcard")
    _ecd = guard("eventcard", _ec.load, os.path.join(DATA, "eventcard"), other={})
    for _k in _ec.SITES:
        per[_k] = run(_k, _ec.parse_site, _k, _ecd[_k], today) if _ecd.get(_k) else []
    _tr = importlib.import_module("tribe")
    _data = guard("tribe", lambda: _tr.load(os.path.join(DATA, "tribe"))[0], other={})
    for _k in _tr.SITES:
        per[_k] = run(_k, _tr.parse_pages, {_k: _data[_k]}, {}, today) if _data.get(_k) else []
    fm_pages = [open(p, errors="ignore").read() for p in sorted(glob.glob(os.path.join(DATA, "felixmeritis", "p*.html")))]
    fm_det = {os.path.basename(p)[:-5]: open(p, errors="ignore").read() for p in glob.glob(os.path.join(DATA, "felixmeritis", "detail", "*.html"))}
    per["felixmeritis"] = run("felixmeritis", importlib.import_module("felixmeritis").parse_pages, fm_pages, fm_det, today) if fm_pages else []
    def _dir_parse(key, mod_name):
        d = os.path.join(DATA, key)
        lp = os.path.join(d, "list.html")
        if not os.path.exists(lp): return []
        det = {os.path.basename(p)[:-5]: open(p, errors="ignore").read() for p in glob.glob(os.path.join(d, "detail", "*.html"))}
        return run(key, importlib.import_module(mod_name).parse_pages, [open(lp, errors="ignore").read()], det, today)
    per["jck"] = _dir_parse("jck", "jck")
    per["allardpierson"] = _dir_parse("allardpierson", "allardpierson")
    md = os.path.join(DATA, "mediamatic")
    per["mediamatic"] = run("mediamatic", lambda t: (lambda m: m.parse_pages(*m.load(md), t))(importlib.import_module("mediamatic")), today) if os.path.isdir(md) else []
    for key, fn in (("bijlmerparktheater", "bijlmerparktheater.json"), ("westergas", "westergas.json"), ("pinknieuwwest", "pinknieuwwest.ics")):
        f = os.path.join(DATA, fn)
        per[key] = run(key, importlib.import_module(key).parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "activismeagenda.json")
    per["activismeagenda"] = run("activismeagenda", importlib.import_module("activismeagenda").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "aktieagenda.html")
    per["aktieagenda"] = run("aktieagenda", importlib.import_module("aktieagenda").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "waag.html")
    per["waag"] = run("waag", importlib.import_module("waag").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "amsterdamcal.json")
    per["amsterdamcal"] = run("amsterdamcal", importlib.import_module("amsterdamcal").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "luma.json")
    per["luma"] = run("luma", importlib.import_module("luma").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    f = os.path.join(DATA, "socialisme.html")
    per["socialisme"] = run("socialisme", importlib.import_module("socialisme").parse, open(f, errors="ignore").read(), today) if os.path.exists(f) else []
    rf = [open(p, errors="ignore").read() for p in sorted(glob.glob(os.path.join(DATA, "rightsforum", "p*.html")))]
    per["rightsforum"] = run("rightsforum", importlib.import_module("rightsforum").parse_pages, rf, today) if rf else []
    xr_pages = [open(p, errors="ignore").read() for p in sorted(glob.glob(os.path.join(DATA, "xr", "p*.html")))]
    xr_det = {os.path.basename(p)[:-5]: open(p, errors="ignore").read() for p in glob.glob(os.path.join(DATA, "xr", "detail", "*.html"))}
    per["xr"] = run("xr", importlib.import_module("xr").parse_pages, xr_pages, xr_det, today) if xr_pages else []
    wk_pages = [j for j in (_load_json(p) for p in sorted(glob.glob(os.path.join(DATA, "watkanikdoen", "p*.json")))) if j]
    wk_det = {os.path.basename(p)[:-5]: _load_json(p) for p in glob.glob(os.path.join(DATA, "watkanikdoen", "detail", "*.json"))}
    per["watkanikdoen"] = run("watkanikdoen", importlib.import_module("watkanikdoen").parse_pages, wk_pages, {k: v for k, v in wk_det.items() if v}, today) if wk_pages else []
    pages = [open(p, errors="ignore").read() for p in sorted(glob.glob(os.path.join(DATA, "iamsterdam", "p*.html")))]
    per["iamsterdam"] = run("iamsterdam", importlib.import_module("iamsterdam").parse_pages, pages, today)
    bl = {os.path.basename(p)[:-5]: open(p, errors="ignore").read() for p in glob.glob(os.path.join(DATA, "iamsterdam_ballet", "*.html"))}
    per["iamsterdamballet"] = run("iamsterdamballet", importlib.import_module("iamsterdamballet").parse_pages, {"/uit/agenda/voorstellingen/theater-en-podiumkunsten/" + k: v for k, v in bl.items()}, today) if bl else []
    _iv = importlib.import_module("iamvenues")
    for _k in _iv.VENUES:                     # venues whose own site blocks us, from their I amsterdam page
        _pg = guard(_k, _iv.load, os.path.join(DATA, "iamvenues"), _k)
        per[_k] = run(_k, _iv.parse_venue, _k, _pg, today) if _pg else []
    drop_unfinished(per)
    if not os.environ.get("NO_PAGE_TIMES"):
        try:
            import pagetimes
            pagetimes.enrich(per, today)
        except Exception as ex:
            print(f"  !! start-time lookup skipped: {ex}")
    try:   # one consistent look for prices that parsers wrote ("€18.00", "donation", "Sold out" ...)
        from _price import tidy
        for evs in per.values():
            for e in evs:
                if e.get("p"):
                    e["p"], sold = tidy(e["p"])
                    if sold:
                        e["so"] = True
                    if not e["p"]:
                        del e["p"]
    except Exception as ex:
        print(f"  !! price tidy skipped: {ex}")
    if not os.environ.get("NO_PAGE_PRICES"):
        try:
            import pageprices
            st = pageprices.fill([e for evs in per.values() for e in evs], today)
            print(f"  prices from event pages: {st['applied']} events priced from cache, {st['fetched']} pages read, "
                  f"{st['found']} with a price, {st['unreadable']} unreadable, {st['wanted']} pages wanted in total")
            for src, x in sorted(st["by_source"].items()):
                print(f"    {src:16} read {x['read']:4}  price {x['price']:4}  unreadable {x['unreadable']:3}")
        except Exception as ex:
            print(f"  !! page price lookup skipped: {ex}")
    return per

def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())[:22]

# Words that say nothing about which event it is, ignored when comparing titles across sources
TITLE_NOISE = set("ade amsterdam dance event special the a de het een van pres presents x w with at in met bij live 2025 2026 2027 2028".split())
def title_words(t): return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in TITLE_NOISE and len(w) > 1}
def same_event(t1, t2):
    """Clearly the same event: one title's words all appear in the other ('Malugi' and 'Malugi - ADE')."""
    a, b = title_words(t1), title_words(t2)
    if not a or not b: return False
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    if not small <= big: return False
    return len(small) > 1 or len(next(iter(small))) >= 4

def fill_gaps(keep, copy):
    """Two listings of one event: what the kept one does not say (time, price, text) comes from the one that is dropped."""
    if copy.get("h") and not keep.get("h"): keep["_b"] = 1              # a borrowed hour: the event's own page may know better (details.py)
    for f in ("h", "eh", "p", "pd", "b", "x", "ed"):
        if copy.get(f) and not keep.get(f) and not (f == "eh" and keep.get("h") and copy.get("h") != keep.get("h")): keep[f] = copy[f]
    for f in ("nl", "ef", "fest", "qr", "dj", "_ln", "g", "nd"):
        if copy.get(f) and not keep.get(f): keep[f] = copy[f]
    if copy.get("_sb") and not keep.get("sb"):                          # subtitles named in the other listing's title
        keep["sb"] = keep["_sb"] = copy["_sb"]
        if "en" in copy["_sb"]: keep["ef"] = 1; keep.pop("nl", None)
    if copy.get("so") and not (copy.get("h") and keep.get("h") and copy["h"] != keep["h"]): keep["so"] = 1      # one of them knows that it is sold out
    j = copy["u"] if copy.get("s") == "jamr" else copy.get("_j")          # Jamr's page often has the price and the address: read later when nobody else has it
    if j and not keep.get("_j"): keep["_j"] = j
    pa = list(dict.fromkeys(keep.get("pa", []) + copy.get("pa", [])))   # passes that let you in free, set by the reader
    if pa: keep["pa"] = pa
    if copy["s"] != keep["s"]:
        a = keep.setdefault("a", [])
        for s in [copy["s"]] + copy.get("a", []):
            if s != keep["s"] and s not in a: a.append(s)

def merge_doubles(out):
    """Same date, start time and venue plus clearly the same title = one event listed twice."""
    groups, keep, merged = {}, [], 0
    for e in out:
        if e.get("c") == "film" or not e.get("h") or not e.get("v"): keep.append(e); continue
        k = (e["d"], e["h"], norm(e["v"])[:8])
        hit = next((x for x in groups.get(k, []) if same_event(x["t"], e["t"])), None)
        if hit:
            fill_gaps(hit, e)
            merged += 1
            continue
        groups.setdefault(k, []).append(e); keep.append(e)
    if merged: print(f"  merged {merged} double listings (same date, time, venue, clearly the same title)")
    return keep

STRONG_PROTEST = re.compile(r"\b(demonstratie\w*|demonstration\w*|betoging\w*|vigil|flitsactie\w*|vlaggen voor)\b", re.I)
ACTION = re.compile(r"\b(wake|demonstrat\w*|protest\w*|betoging\w*|mars|march|actie\w*|action\w*|vigil|rode lijn|red line|blokkade\w*|sit-?in)\b", re.I)
NOT_PROTEST = [(re.compile(r"\b(%s)\b" % w, re.I), c) for w, c in [
    (r"lezing\w*|lecture\w*|vertoning\w*|documentaire\w*|screening\w*|film\w*|boekpresentatie\w*|boek\w*|book\w*|debat\w*|debate|gesprek\w*|discussie\w*|panel|talk|science fiction\w*|marxism|marxisme|presentation|presentatie", "talk"),
    (r"workshop\w*|training\w*|cursus\w*|course|leerkring", "workshop"),
    (r"community night|dinner|diner|eten|borrel|potluck|spreekuur|woonspreekuur|bijeenkomst|meetup|social", "community")]]
PROTEST_NOISE = set("de het een en van voor in op met tegen naar te the of and for to a at amsterdam protest protests demonstratie demonstration actie action mars march nieuw nieuwe geen enkele".split())

def merge_protests(out):
    """The same protest often comes from two agendas with differently worded titles ('De rode lijn voorbij' and
    'Rode lijn: geen enkele steun voor genocide!'). Same day, protest category and at least two shared meaningful
    title words = one event. The listing with a start time, then the longer description, is kept."""
    def words(t): return {w for w in re.findall(r"[a-zà-ÿ0-9]+", t.lower()) if len(w) > 2 and w not in PROTEST_NOISE}
    def mins(h): return int(h[:2]) * 60 + int(h[3:5])
    def apart(a, b): return bool(a.get("h") and b.get("h") and abs(mins(a["h"]) - mins(b["h"])) >= 60)   # a service before the march is its own event
    def nowhere(e): return bool(VAGUE_VENUE.fullmatch(e.get("v") or ""))
    def one_call(a, wa, b, wb):                     # 'Stilte protest' in "Amsterdam" and 'Stilte protest – samen met ...' on the Spui, the same hours
        return bool(wa and wb and (wa <= wb or wb <= wa) and a.get("h") and a.get("eh") and (a["h"], a["eh"]) == (b.get("h"), b.get("eh")) and (nowhere(a) or nowhere(b)))
    keep, by_day, merged = [], {}, 0
    for e in out:
        if e.get("c") != "protest": keep.append(e); continue
        w = words(e["t"])
        hit = next((x for x, xw in by_day.get(e["d"], []) if len(w & xw) >= 2 and not apart(e, x) or one_call(e, w, x, xw)), None)
        if hit is None:
            by_day.setdefault(e["d"], []).append((e, w)); keep.append(e); continue
        merged += 1
        for f in ("h", "eh"):
            if e.get(f) and not hit.get(f): hit[f] = e[f]
        if len(e.get("b", "")) > len(hit.get("b", "")): hit["b"] = e["b"]
        if not nowhere(e) and (nowhere(hit) or len(e.get("v", "")) > len(hit.get("v", "")) and "amsterdam" in e.get("v", "").lower()): hit["v"] = e["v"]
        if e["s"] == hit["s"] and len(e["t"]) < len(hit["t"]):
            hit["t"], hit["u"] = e["t"], e["u"]          # one agenda, two wordings: the short one
            if e.get("tl") and not hit.get("tl"): hit["tl"] = e["tl"]
        if e["s"] != hit["s"]:
            a = hit.setdefault("a", [])
            if e["s"] not in a: a.append(e["s"])
    if merged: print(f"  merged {merged} protests listed by more than one agenda")
    return keep

# One event listed by two sources: RA and the club's own site, or I amsterdam and the theatre ('Pornceptual' 23:59
# and 'Pornceptual w/ I-RO, Nene H & Tekna' 23:00 at Parallel). Same day, same venue, overlapping times and clearly
# the same title = one event. The venue's own listing is kept; RA, then the alternative agendas, then I amsterdam fill gaps.
RANK = {"ra": 1, "iamsterdam": 3, "jamr": 3.5, "museumnl": 3.5, "upnoord": 3.5, "culture": 3.6, "yearly": 4, "ia_muziekgebouw": 2.5, "ia_bijlmerparktheater": 2.5, "ia_bellevue": 2.5, "ia_kleinekomedie": 2.5, "ia_melkweg": 2.5}
def source_rank(s): return RANK.get(s, 2 if s in AGG else 0)   # 0 = the venue's own site, whose listing is the one we keep
NIGHT_NOISE = TITLE_NOISE | set("club night nights nacht party feest invites invite all long allnight b2b dj djs and en or of for by on to "
                                 "edition editie friday saturday sunday vrijdag zaterdag zondag vol part guests guest records sessions session tour album release "
                                 "hosted host bar40 concert show voorstelling sold out uitverkocht new festival".split())
VENUE_NOISE = set("the de het city theater theatre club cafe café bar amsterdam zaal hall room main grote kleine studio studios koninklijk noord oost west zuid zuidoost "
                  "centrum nieuw nieuwe bijlmer huis house galerie gallery museum kerk church library bibliotheek centre center space stage podium garden tuin park".split())

def _night_words(t): return {w for w in re.findall(r"[a-z0-9à-ÿ]+", t.lower()) if w not in NIGHT_NOISE and (len(w) >= 3 or w.isdigit())}
SAME_HOUSE = {"amsterdamrai": "raiamsterdam", "clubannie": "melkweg", "annannie": "melkweg",       # one house, two names: RA lists Melkweg's own club nights under Club Annie
              "flocktheatre": "treehousendsm",                             # I amsterdam lists its shows under the building
              "internationaaltheateramsterdam": "stadsschouwburgamsterdam", "ita": "stadsschouwburgamsterdam", "rabozaalstadschouwburgamsterdam": "stadsschouwburgamsterdam"}
def _plain(v): return unicodedata.normalize("NFKD", v.lower()).encode("ascii", "ignore").decode()       # café = cafe
def _segs(v):
    """The names in 'OT301 · Studios'. After the first name, a room called just 'Studio' or 'Grote Zaal' says nothing: other places have one too."""
    parts = v.split(" · ")
    named = parts[:1] + [w for w in parts[1:] if not all(x in VENUE_NOISE for x in re.findall(r"[a-z0-9]+", _plain(w)))]
    return {SAME_HOUSE.get(x, x) for x in (re.sub(r"[^a-z0-9]", "", _plain(w)) for w in named) if x and x != "amsterdam"}
def _venue_words(v): return {w for w in re.findall(r"[a-z0-9]+", _plain(v)) if w not in VENUE_NOISE and len(w) >= 4}

def _from_a_word(name, v):
    """'concertgebouw' begins where a word of 'Het Koninklijk Concertgebouw' begins; 'sloterkerk' in 'Buiksloterkerk' does not: another church."""
    words = [re.findall(r"[a-z0-9]+", _plain(seg)) for seg in v.split(" · ")]
    if name not in "".join(w for ws in words for w in ws): return True          # compared by its other name (SAME_HOUSE)
    return any("".join(ws[i:]).startswith(name) for ws in words for i in range(len(ws)))

def same_venue(a, b):
    sa, sb = _segs(a.get("v", "")), _segs(b.get("v", ""))
    if not sa or not sb: return False
    if sa & sb: return 2
    if any(len(x) >= 6 and len(y) >= 6 and (x in y and _from_a_word(x, b["v"]) or y in x and _from_a_word(y, a["v"])) for x in sa for y in sb): return 2      # 'concertgebouw' in 'hetkoninklijkconcertgebouw'
    if _venue_words(a["v"]) & _venue_words(b["v"]): return 2
    pa, pb = a.get("pin") or [a.get("la"), a.get("lo")], b.get("pin") or [b.get("la"), b.get("lo")]
    if pa[0] and pb[0] and abs(pa[0] - pb[0]) < 0.0006 and abs(pa[1] - pb[1]) < 0.0009: return 1   # same spot, other name
    return 0

def _mins(h): return int(h[:2]) * 60 + int(h[3:5])
def _span(e):
    s = _mins(e["h"]); s += 1440 if s < 360 else 0              # 00:30 belongs to the night before
    if e.get("eh"):
        x = _mins(e["eh"])
        while x <= s: x += 1440
    else: x = s + (420 if e.get("c") == "club" else 120)
    return s, x

def nameless(e):
    """A title that only says where: 'Party@DeTrut', 'De Trut Party', 'Club Night at Melkweg'."""
    where = "".join(w for w in re.findall(r"[a-z0-9]+", _plain(e.get("v", "").split(" · ")[0])) if w not in ("de", "het", "the", "club", "cafe"))
    title = _plain(e["t"]).replace("@", " ")
    if len(where) < 4 or where not in re.sub(r"[^a-z0-9]", "", title): return False
    title = re.sub("[^a-z0-9]*".join(where), " ", title)          # the name, however it is spaced: 'De Trut', 'DeTrut'
    return not [w for w in re.findall(r"[a-z0-9]+", title) if w not in NIGHT_NOISE and w not in ("de", "het", "the", "at")]

NEW_YEARS_EVE = re.compile(r"\b(?:oud (?:&|en|\+) ?nieuw|oud ?jaars?(?:avond|nacht)|nye)\b", re.I)
def _letters(t): return re.sub(r"[^a-z0-9]", "", _plain(NEW_YEARS_EVE.sub("new years eve", re.sub(r"\b20[2-3]\d\b", "", t))))

def other_words(a, b):
    """One title in two spellings. Written apart or with the year ('VIER x VIER', 'Vierxvier 2026'), one part of the other ('JA!',
    'Niki Jacobs - JA!'), or only the web address has it in plain letters ('YEИDRY' at /yendry)."""
    la, lb = _letters(a["t"]), _letters(b["t"])
    if len(la) >= 4 and la == lb: return True
    if a["h"] == b["h"]:
        for x, y in ((a, lb), (b, la)):
            if len(y) >= 2 and y in [_letters(w) for w in re.split(r"\s[-–—|]\s|:\s", x["t"])[1:]]: return True
    slug = lambda e: {re.sub(r"[^a-z0-9]", "", w) for w in (e.get("u") or "").lower().split("/")[3:]}
    odd = lambda t: any(ord(ch) > 0x24F and ch.isalpha() for ch in t)                             # letters of another alphabet
    return len(lb) >= 5 and odd(a["t"]) and lb in slug(a) or len(la) >= 5 and odd(b["t"]) and la in slug(b)

def next_door(a, b):
    """The same title at the same hour, told by two sources, at two places within 400 metres: an agenda that names the grounds ('Westergas')
    and the hall on it ('Gashouder', 'Comedytrain')."""
    if a["s"] == b["s"] or not (a.get("h") and b.get("h")) or _letters(a["t"]) != _letters(b["t"]) or len(_letters(a["t"])) < 4: return False
    if not all(e.get(f) for e in (a, b) for f in ("la", "lo")) or abs(_mins(a["h"]) - _mins(b["h"])) > 30: return False
    return math.hypot((a["la"] - b["la"]) * 111200, (a["lo"] - b["lo"]) * 68000) < 400

def night_match(a, b):
    """0 = different events, else a score (higher = surer)."""
    if a["d"] != b["d"]: return 0
    sv = same_venue(a, b) or next_door(a, b)
    if not sv: return 0
    ta, tb = norm(a["t"]), norm(b["t"])
    na = {w for w in _night_words(a["t"]) if w.isdigit()}; nb = {w for w in _night_words(b["t"]) if w.isdigit()}
    if na and nb and not na & nb: return 0             # 'Concert 2' and 'Concert 3'
    if a["s"] == b["s"]:                                          # one source listing a show twice
        if ta == tb:                                            # same title, other time = another session
            if (a.get("h") or "") == (b.get("h") or ""): return 9
            return 4 if not (a.get("h") and b.get("h")) and a.get("u") == b.get("u") else 0   # a second line without a time for the same page
        if sv == 2 and a["s"] in AGG and a.get("h") and a["h"] == b.get("h") and nameless(a) != nameless(b): return 5      # an agenda with 'Maandagjazz' and, from another sender, only the name of the café
        wa, wb = _night_words(a["t"]), _night_words(b["t"])
        if not (a.get("h") and b.get("h")) or not wa or not wb: return 0
        if (a["s"] in AGG or a["s"] == "ra") and a["s"] != "amsterdamcal" and a["h"] == b["h"] and len({w for w in wa & wb if not w.isdigit()}) >= 2: return 5     # an agenda with two entries, each from another sender ('Concert | The Strange Life of Peggy Lee')
        sa, sb = _span(a), _span(b)
        if a.get("u") != b.get("u") and a.get("p") != b.get("p") and abs(sa[0] - sb[0]) >= 120: return 0     # dinner plus party, and the party alone
        return 5 if len(wa & wb) / len(wa | wb) >= 0.6 and sa[0] < sb[1] and sb[0] < sa[1] else 0
    both = a.get("h") and b.get("h")
    if both:
        sa, sb = _span(a), _span(b)
        if not (sa[0] < sb[1] and sb[0] < sa[1]): return 0
        gap = abs(sa[0] - sb[0])
    else: gap = 0
    if ta == tb: return 8
    if both and sv == 2 and gap <= 60 and other_words(a, b): return 7
    wa, wb = _night_words(a["t"]), _night_words(b["t"])
    common = wa & wb
    if both and sv == 2 and min(len(ta), len(tb)) >= 8 and difflib.SequenceMatcher(None, re.sub(r"[^a-z0-9]", "", _plain(a["t"])), re.sub(r"[^a-z0-9]", "", _plain(b["t"]))).ratio() >= 0.88: return 5     # spelled differently: 'Fata Morganisch', 'FataMorganisch'
    if both and sv == 2 and gap <= 30 and (nameless(a) or nameless(b)) and "club" in (a.get("c"), b.get("c")): return 4      # 'De Trut Party' and 'Party@DeTrut'
    if not common:                                               # the club says 'Club Night', RA names the DJs: one night in one club
        return 1 if both and gap <= 30 and sv == 2 and a.get("c") == b.get("c") == "club" and {source_rank(a["s"]), source_rank(b["s"])} == {0, 1} else 0
    small = wa if len(wa) <= len(wb) else wb
    if small <= common or len(common) >= 2 or len(common) / len(wa | wb) >= 0.5: return 6 - gap / 600
    return 3 if both and gap <= 30 and sv == 2 else 0             # one shared word: only same venue name and (nearly) the same start

def merge_same_night(events):
    skip = lambda e: e.get("c") == "film" or not e.get("v")
    order = sorted(range(len(events)), key=lambda i: (source_rank(events[i]["s"]), i))
    by_day, gone, n = {}, set(), 0
    for i in order:
        e = events[i]
        if skip(e): continue
        best, bs = None, 0
        for x in by_day.get(e["d"], []):
            if "exhibition" in (x.get("c"), e.get("c")) and not (x.get("c") == e.get("c") and x["s"] != e["s"] and norm(x["t"]) == norm(e["t"])): continue   # exhibitions: only the same title from another source
            sc = night_match(x, e)
            if sc and e.get("h") and x.get("h"): sc -= abs(_mins(x["h"]) - _mins(e["h"])) / 1000   # the closest session wins
            if sc > bs: best, bs = x, sc
        if not best:
            by_day.setdefault(e["d"], []).append(e); continue
        gone.add(i); n += 1
        fill_gaps(best, e)
        if e.get("c") == "club" and _night_words(e["t"]) and not nameless(e) and (nameless(best) or not _night_words(best["t"])): best["t"] = e["t"]       # who plays says more than 'Club Night'
    if n: print(f"  merged {n} events listed twice (same day and venue, overlapping times, the same title)")
    return merge_same_slot([e for i, e in enumerate(events) if i not in gone])


def same_slot(a, b):
    """The venue's own site and an agenda, one venue, the same start and the same end: one event, even when the titles share no word
    ('Ademworkshop', 'Breathwork workshop'; the bands, and the name of the evening). A protest told by two agendas counts too."""
    return (a["s"] != b["s"] and a["d"] == b["d"] and a.get("h") and a.get("eh") and (a["h"], a["eh"]) == (b.get("h"), b.get("eh"))
            and not {a.get("c"), b.get("c")} & {"film", "exhibition"} and same_venue(a, b) == 2
            and (0 in (source_rank(a["s"]), source_rank(b["s"])) and source_rank(a["s"]) != source_rank(b["s"]) or a.get("c") == b.get("c") == "protest"))


def merge_same_slot(events):
    """Only when it is the one pair with those hours there: a house with several halls can have two shows at the same time."""
    slots, gone = {}, set()
    for e in events:
        if e.get("h") and e.get("eh") and e.get("v"): slots.setdefault((e["d"], e["h"], e["eh"]), []).append(e)
    for es in slots.values():
        for i, a in enumerate(es):
            twins = [b for b in es if b is not a and same_venue(a, b) == 2]
            if len(twins) != 1 or id(a) in gone or not same_slot(a, twins[0]): continue
            keep, copy = sorted((a, twins[0]), key=lambda e: source_rank(e["s"]))
            fill_gaps(keep, copy); gone.add(id(copy))
    if gone: print(f"  merged {len(gone)} events told in other words (same venue, the same start and end)")
    return [e for e in events if id(e) not in gone]


_NAMES = re.compile(r"(?=\b([A-ZÀ-Þ][\w'’-]+ [A-ZÀ-Þ][\w'’-]{2,}))")

def told_in_text(a, b):
    """One event, and only the description of one listing gives the other's title away: 'Ledenconcert Maarten Ornstein' and 'Zoutmijnen: ...
    vertelt Maarten Ornstein', 'Measure for Measure' and an evening of Shakespeare. Two sources, one venue, the same start.
    Gives the listing that tells it, else None."""
    if a["s"] == b["s"] or a["d"] != b["d"] or not a.get("h") or a["h"] != b.get("h") or {a.get("c"), b.get("c")} & {"film", "exhibition"} or a.get("ed") or b.get("ed") or same_venue(a, b) != 2: return None
    for x, y in ((a, b), (b, a)):
        said, title = _letters(" ".join(y.get(f) or "" for f in ("b", "x"))), _letters(x["t"])
        if len(title) >= 10 and " " in x["t"].strip() and title in said: return y
        house = _letters(x["v"])
        if any(len(_letters(n)) >= 9 and _letters(n) not in house and _letters(n) in said for n in _NAMES.findall(x["t"])): return y
    return None

def merge_told(events):
    """After the descriptions are in: doubles that only those show, and single days of a run that another source already lists as a run."""
    by, gone = {}, set()
    for e in events:
        if e.get("h") and e.get("v") and e.get("c") not in ("film", "exhibition"): by.setdefault((e["d"], e["h"]), []).append(e)
    for es in by.values():
        for i, a in enumerate(es):
            for b in es[:i]:
                teller = None if {id(a), id(b)} & gone else told_in_text(a, b)
                if not teller: continue
                keep, copy = sorted((a, b), key=lambda e: (source_rank(e["s"]), e is not teller))
                fill_gaps(keep, copy); gone.add(id(copy))
    told = len(gone)
    days = lambda r: (datetime.date.fromisoformat(r["ed"]) - datetime.date.fromisoformat(r["d"])).days
    runs = [r for r in events if r.get("ed") and r.get("h") and r.get("v") and r.get("c") not in ("film", "exhibition") and days(r) <= 10]       # a longer run is not in the Agenda every day
    for e in events:
        if not runs or e.get("ed") or not e.get("h") or e.get("c") in ("film", "exhibition") or id(e) in gone: continue
        run = next((r for r in runs if r["d"] <= e["d"] <= r["ed"] and r["s"] != e["s"] and abs(_mins(r["h"]) - _mins(e["h"])) <= 30 and _letters(r["t"]) == _letters(e["t"]) and same_venue(r, e) == 2), None)
        if run: fill_gaps(run, e); gone.add(id(e))
    if gone: print(f"  merged {told} events that only their descriptions show to be the same, {len(gone) - told} single days of a run")
    return [e for e in events if id(e) not in gone]


def merge_exhibitions(events):
    """A museum's own list and an agenda name the same exhibition differently ('Whistler. Dandy en dwarsdenker', 'Whistler in het Van Gogh
    Museum'). Same venue, runs that overlap, and most of the shorter title in the other: one exhibition, told by the best source."""
    house = lambda e: set(re.findall(r"[a-z0-9]+", _plain(e["v"])))
    words = lambda e: {w for w in _night_words(e["t"]) if _plain(w) not in house(e) and w not in EXHIBITION_NOISE}
    order = sorted((i for i, e in enumerate(events) if e.get("c") == "exhibition" and e.get("ed") and e.get("v")), key=lambda i: (source_rank(events[i]["s"]), i))
    kept, gone = [], set()
    for i in order:
        e = events[i]; w = words(e)
        for x, xw in kept:
            both = w & xw
            if x["s"] == e["s"] and (x["u"], x["t"]) != (e["u"], e["t"]) or x["d"] > e["ed"] or e["d"] > x["ed"] or not both or len(both) < 0.6 * min(len(w), len(xw)) or len(both) == 1 and len(next(iter(both))) < 4: continue
            if same_venue(x, e) != 2: continue
            fill_gaps(x, e); x["d"] = min(x["d"], e["d"])                       # a page that only says 'until' has no first day
            gone.add(i); break
        else: kept.append((e, w))
    if gone: print(f"  merged {len(gone)} exhibitions listed twice")
    return [e for i, e in enumerate(events) if i not in gone]

EXHIBITION_NOISE = set("tentoonstelling expositie exhibition expo het een van aan voor met door the and from with een museum art kunst solo work works werk".split())


# Festivals spread over several venues: each event stays on its own day and gets a small festival label ("fest").
# Known festivals by name; others when the title starts with "<Name> Festival:" (or "<Name> Festival –", "x", "presents").
FESTIVALS = [("Humans of Film Festival", r"humans of film"), ("Anarchist Film Festival", r"anarchist film festival|\bAFF 20\d\d\b"),
             ("RIGHTABOUTNOW Festival", r"rightaboutnow"), ("Amsterdam Light Festival", r"amsterdam light festival"),
             ("Kaboom Animation Festival", r"kaboom"), ("Sprouts Film Festival", r"sprouts film festival"),
             ("Winterfestival", r"\bwinterfestival\b"), ("Imagine Film Festival", r"imagine (?:film|fantastic|amsterdam)[\w ]{0,20}festival|\bclub imagine\b"), ("IDFA", r"\bidfa\b"),
             ("Cinedans", r"\bcinedans\b"), ("Amsterdam Museum Festival", r"amsterdam museum festival"), ("Oorzaken Festival", r"oorzaken festival"),
             ("Pluk de Nacht", r"\bpluk de nacht\b"), ("Afrovibes", r"\bafrovibes\b"), ("Flamenco Biënnale", r"flamenco bi[eë]nn?ale"), ("FIBER Festival", r"\bfiber (?:festival|x)\b"),
             ("Over het IJ Festival", r"over het ij[- ]festival"), ("What Design Can Do", r"what design can do|\bWDCD\b"), ("Jazzfest Amsterdam", r"\bjazzfest (?:amsterdam|minifest)\b"),
             ("Strijkkwartet Biennale", r"strijkkwartet bi[eë]nn?ale|string quartet bi[eë]nn?ale"), ("Nederlands Theater Festival", r"nederlands theater ?festival"),
             ("Amsterdams Kleinkunst Festival", r"amsterdams kleinkunst ?festival|\bAKF\b")]
# Names that artists also put in their biography ("played at the Holland Festival"): in the text only during the festival's own
# months, in the title always. Holland Festival and Cello Biennale refuse automatic readers, so this label is all we have of them.
FEST_MONTHS = [("Holland Festival", r"\bholland festival\b", (6,)), ("Cello Biënnale", r"\bcello ?bi[eë]nn?ale\b", (10, 11)), ("Julidans", r"\bjulidans\b", (6, 7)),
               ("Grachtenfestival", r"\bgrachtenfestival\b", (8,)), ("Cinekid", r"\bcinekid\b", (10,)), ("Sonic Acts", r"\bsonic acts\b", (2, 3))]
FEST_RX = [(n, re.compile(r, re.I)) for n, r in FESTIVALS]
FEST_MONTH_RX = [(n, re.compile(r, re.I), m) for n, r, m in FEST_MONTHS]
FEST_PREFIX = re.compile(r"^\W*((?:[A-Z0-9][\w'&.-]*\s){0,4}[\w'&.-]*\s?Festival)\s*(?:20\d\d\s*)?(?::|\u2013|-|\bx\b|presents)", re.I)


# What a cinema adds to one screening, when it says so in the title or its own note: film print, talk or introduction ("fx")
FILM_EXTRAS = [("70mm", r"\b70 ?mm\b"), ("35mm", r"\b35 ?mm\b"), ("16mm", r"\b16 ?mm\b"),
               ("Q&A", r"\bq ?(?:&|&amp;|and|en) ?a\b|\bnagesprek\b"), ("Intro", r"\bintroduction\b|\binleiding\b|(?:\bincl\.?|\bmet|\bwith|\+) (?:an? |een )?intro\b")]
FILM_EXTRAS = [(n, re.compile(r, re.I)) for n, r in FILM_EXTRAS]


def tag_film_extras(events):
    for e in events:
        if e.get("c") != "film": continue
        said = e.get("fx") or []                    # Eye gives them per screening
        found = said + [n for n, rx in FILM_EXTRAS if n not in said and rx.search(e["t"] + " | " + (e.get("b") or ""))]
        if found: e["fx"] = found


def tag_festivals(events):
    n = 0
    for e in events:
        if e.get("fest") or e.get("c") == "exhibition": continue
        txt = (e.get("t") or "") + " " + (e.get("b") or "")
        name = next((fn for fn, rx in FEST_RX if rx.search(txt)), None) or \
               next((fn for fn, rx, ms in FEST_MONTH_RX if rx.search(txt if int(e["d"][5:7]) in ms else e.get("t") or "")), None)
        if not name:
            m = FEST_PREFIX.match(e.get("t") or "")
            if m and len(m.group(1)) > 9: name = re.sub(r"\s+", " ", m.group(1)).strip()
        if name and name.lower() != (e.get("t") or "").strip().lower():   # an event that is only the festival itself is not "part of" it
            e["fest"] = name; n += 1
    return n


def merge_umbrellas(events):
    """A hall that lists the evening only as "<Festival>", while the festival itself says what plays there: keep the festival's line."""
    named = {n.lower() for n, *_ in FESTIVALS + FEST_MONTHS}
    bare = [e for e in events if e["t"].strip().lower() in named and not e.get("ed")]
    gone = set()
    for e in bare:
        for x in events:
            if x["d"] == e["d"] and (x.get("fest") or "").lower() == e["t"].strip().lower() and x["s"] != e["s"] and same_venue(x, e) \
               and (not x.get("h") or not e.get("h") or abs(_mins(x["h"]) - _mins(e["h"])) <= 60):
                fill_gaps(x, e); gone.add(id(e))
                if e.get("u") and x.get("u") == SOURCES.get(x["s"], ("", ""))[1]: x["u"] = e["u"]      # the hall's ticket page beats the festival's list
                break
    return [e for e in events if id(e) not in gone]


VAGUE_VENUE = re.compile(r"(?i)\W*(?:(?:various|multiple|several|diverse|verschillende) (?:locations?|venues|locaties)|online|location|locatie|t\.?b\.?[ac]\.?|amsterdam|\W)*\W*")

def same_place(a, b):
    """Can two listings with the same title and day be one event? Not when both name a venue and the venues differ
    (Open Mic at two cafes). Protests are the exception: agendas describe the same square in different words."""
    va, vb = a.get("v") or "", b.get("v") or ""
    if VAGUE_VENUE.fullmatch(va) or VAGUE_VENUE.fullmatch(vb) or norm(va) == norm(vb) or same_venue(a, b): return True
    return a.get("c") == b.get("c") == "protest" and (not a.get("h") or not b.get("h") or a["h"] == b["h"])

def drop_misplaced(events):
    """An agenda sometimes names another venue than the one that hosts a night. When a venue's own site has the same full
    title on that day, starting within half an hour, its listing stands and the other one goes. Amsterdam Alternative does
    this often, so any title counts, and another agenda's word is enough when the title is long; for the other agendas it has
    to be a title of three words or more ('New Year's Eve' is a different party in every bar), or the same start and the same
    ticket price: a concert that moved to another hall."""
    title = lambda e: re.sub(r"[^a-z0-9]", "", e["t"].lower())
    price = lambda e: next((float(x.replace(",", ".")) for x in re.findall(r"\d+(?:,\d\d)?", e.get("p") or "")), 0)
    own, told = {}, {}
    for e in events:
        if e.get("c") == "film" or not e.get("h"): continue
        if not source_rank(e["s"]): own.setdefault((e["d"], title(e)), []).append(e)
        elif e["s"] != "amsterdamalternative": told.setdefault((e["d"], title(e)), []).append(e)
    def stays(e):
        if source_rank(e["s"]) < 2 or not e.get("h") or e.get("c") == "film" or e.get("ed"): return True
        k, long = (e["d"], title(e)), len({w for w in _night_words(e["t"]) if not w.isdigit()}) >= 3
        alternative = e["s"] == "amsterdamalternative"
        for x in own.get(k, []) + (told.get(k, []) if alternative and long else []):
            moved = x["h"] == e["h"] and price(x) >= 10 and price(x) == price(e)
            if (alternative or long or moved) and abs(_mins(x["h"]) - _mins(e["h"])) <= 30: fill_gaps(x, e); return False
        return True
    return [e for e in events if stays(e)]

# One place, two names in the agendas -> the name we use
PLACE_NAMES = {"meneer de wit, centrum voor kunst en cultuur": "Meneer de Wit", "end of the world": "Einde van de Wereld", "theater de omval": "De Omval", "het schip": "Museum Het Schip", "vereniging de trut": "De Trut", "mkz": "MKZ (Binnenpret)", "club panama amsterdam": "Panama", "the tequila club | amsterdam": "The Tequila Club", "doka": "Volkshotel · Doka", "canvas": "Volkshotel · Canvas", "het sieraad, amsterdam": "Het Sieraad",
               "q factory": "Q-Factory", "westweelde - westerunie": "WestWeelde", "the hoxton, amsterdam": "The Hoxton", "café the queen's head": "The Queen's Head", "de tanker in noord": "De Roze Tanker",
               "sociëteit de kring": "Sociëteit de Kring", "de kring": "Sociëteit de Kring", "de landing": "Theater De Landing", "theater de landing – nieuwe hotspot uilensted": "Theater De Landing", "podium buiksloterkerk": "Buiksloterkerk",
               "arcam, het architectuurcentrum van amsterdam": "Arcam", "the famous boom chicago comedy show": "Boom Chicago", "grachtenmuseum amsterdam": "Museum of the Canals",
               "huis willet-holthuysen": "Amsterdam Museum · The Willet-Holthuysen House", "ndsm-werf": "NDSM", "ndsm loods": "NDSM · Loods", "ndsm fuse": "NDSM · Fuse",
               "leidse amsterdam": "Club Leidse", "theatercafé de roode remise": "Roode Remise", "museum het schip - de amsterdamse school": "Museum Het Schip",
               "dam square amsterdam": "Dam", "dam square": "Dam", "spuiplein": "Spui", "spuiplein (het lieverdje)": "Spui", "op het spuiplein (het lieverdje)": "Spui", "spui, bij ‘t lieverdje": "Spui",
               "station amsterdam": "Centraal station", "station amsterdam cs": "Centraal station", "station amsterdam centraal": "Centraal station"}

def merge_standing(events):
    """A standing night typed in by hand (parsers/weekly.py) makes way for the venue's real listing of that evening."""
    real, out, n = {}, [], 0
    for e in events:
        if e["s"] != "weekly" and e.get("c") != "film" and e.get("h"): real.setdefault(e["d"], []).append(e)
    for e in events:
        hit = e["s"] == "weekly" and e.get("h") and next((x for x in real.get(e["d"], []) if same_venue(x, e) == 2 and abs(_mins(x["h"]) - _mins(e["h"])) <= 30), None)
        if hit:
            fill_gaps(hit, e); n += 1
            hit["a"] = [s for s in hit["a"] if s != "weekly"]
            if not hit["a"]: del hit["a"]
        else: out.append(e)
    if n: print(f"  {n} standing nights replaced by the venue's own listing")
    return out

def two_days(events):
    """The site shows a run from three days on; two days in a row ("6 and 7 January") become an event on each day. A night
    that ends the next morning is one evening, and so is a concert: halls also write "14 - 15 March" for one that ends after midnight."""
    out, today = [], datetime.date.today().isoformat()
    for e in events:
        try: days = (datetime.date.fromisoformat(e["ed"]) - datetime.date.fromisoformat(e["d"])).days if e.get("ed") else 0
        except ValueError: days = 0
        if days != 1 or e.get("c") in ("exhibition", "film"): out.append(e); continue
        last = e.pop("ed")
        night = e.get("c") == "club" or e.get("h") and (e.get("c") in ("live", "music") or e.get("eh") and e["eh"] < e["h"])
        if night or e["d"] >= today: out.append(e)
        if not night: out.append(dict(e, d=last))
    return out

# Agendas and halls sometimes list a night in another town, on tour or by a friendly house. (Weesp belongs to Amsterdam, Cinema Amstelveen is ours by choice.)
ELSEWHERE = re.compile(r"(?i)[\s,(](?:Zaandam|Zaanstad|Haarlem|Aalsmeer|Hoofddorp|Purmerend|Volendam|Zandvoort|Almere|Hilversum|Utrecht|Leiden|Den Haag|The Hague|Rotterdam|Eindhoven|"
                       r"Groningen|Nijmegen|Arnhem|Tilburg|Breda|Alkmaar|Hoorn|Delft|Maastricht|Den Bosch)\)?\s*$"
                       r"|^(?:Doornroosje|TivoliVredenburg|Tivoli Vredenburg|Effenaar|De Effenaar|Muziekgebouw Eindhoven|MainStage|013|Poppodium 013|Patronaat|Hedon|Paard|Rotown|Annabel)$")
STREETS = re.compile(r"(?i)\b(?:station|hotel|café|cafe|restaurant|huis|house|plein|straat|kade)\s+\w+$")          # 'Hotel Utrecht' is a name, not a town

def elsewhere(e):
    v = (e.get("v") or "").split(" · ")[0]
    return bool(ELSEWHERE.search(v)) and not STREETS.search(v)

def merge(per):
    allev = two_days([clean(e) for k in per for e in per[k]])
    away = [e for e in allev if elsewhere(e)]
    if away:
        print(f"  in another town: {len(away)} left out ({', '.join(sorted({e['v'] for e in away}))[:200]})")
        allev = [e for e in allev if not elsewhere(e)]
    for e in allev:
        v = e.get("v", "")
        v = e["v"] = re.sub(r"^(Volkshotel · )+", "Volkshotel · ", v)   # events kept from a failed fetch already carry the room prefix
        if e["s"] == "ot301" and v and not v.startswith("OT301"): e["v"] = f"OT301 · {v}"
        elif e["s"] == "volkshotel" and v and not v.startswith("Volkshotel"): e["v"] = f"Volkshotel · {v}"
        elif e["s"] == "deceuvel": e["v"] = "De Ceuvel"
        e["v"] = re.sub(r"^OT301-", "OT301 · ", e.get("v", ""))
        if re.fullmatch(r"(?i)de nieuwe anita", e["v"]): e["v"] = "De Nieuwe Anita"
        e["v"] = PLACE_NAMES.get(e["v"].lower(), e["v"])
    import nights
    nights.to_evening(allev)
    allev.sort(key=lambda e: source_rank(e["s"]))
    allev = drop_misplaced(allev)
    seen, out = {}, []
    for e in allev:
        k = (e["d"], norm(e["t"])) if e.get("c") != "film" else (e["d"], norm(e["t"]), norm(e.get("v", ""))[:10], e.get("h") or "")
        same = [x for x in seen.get(k, []) if x["s"] != e["s"] and (e.get("c") == "film" or same_place(x, e))]
        if same:                                    # several sessions that day: the copy belongs to the closest one
            far = lambda x: abs(_mins(x["h"]) - _mins(e["h"])) if x.get("h") and e.get("h") else 0
            fill_gaps(min(same, key=far), e)
            continue
        seen.setdefault(k, []).append(e); out.append(e)
    out = merge_standing(merge_doubles(out))
    for e in out:                                   # films: English signals in the title when the cinema gives no language data
        if e.get("c") == "film" and not e.get("ef") and not e.get("nl") and re.search(r"eng(?:lish)?\.? ?subs?|english sub|\bOV\b|english spoken", e["t"], re.I): e["ef"] = 1
        if e.get("c") == "film" and not e.get("sb") and re.search(r"eng(?:lish)?\.? ?subs?|english sub", e["t"], re.I): e["sb"] = ["en"]
    try:
        cp = json.load(open(os.path.join(HERE, "cinema_prices.json")))
        for e in out:
            if e.get("c") == "film" and not e.get("p") and isinstance(cp.get(e.get("v")), dict):
                e["p"] = cp[e["v"]]["p"]
                if cp[e["v"]].get("pd") and not e.get("pd"): e["pd"] = dict(cp[e["v"]]["pd"])   # pass prices from the cinema's own price page
    except (OSError, ValueError): pass
    for e in out:
        if e.get("c") in ("other", None, ""): e["c"] = classify_other(e)
    for e in out:
        if e.get("c") in ("community", "talk", "other", "kids") and PROTEST.search(e["t"]) and not (e["c"] == "talk" and any(rx.search(e["t"]) for rx, _ in NOT_PROTEST)): e["c"] = "protest"
    for e in out:                                   # the activism agendas also list lectures, films, dinners: only real actions stay Protest
        if e.get("c") == "protest" and not STRONG_PROTEST.search(e["t"]):
            for rx, cat in NOT_PROTEST:
                if rx.search(e["t"]): e["c"] = cat; break
            else:
                if e.get("s") == "rightsforum" and not ACTION.search(e["t"]): e["c"] = "talk"   # its agenda mixes in events with no action word
    for e in out:
        if e.get("c") == "protest": e.pop("nl", None)    # protests are never hidden by the English-friendly filter
        if not e.get("p") and (e.get("c") == "protest" or e.get("s") == "amsterdamcal"): e["p"] = "Free"   # public meetings and demonstrations cost nothing
        # Things that run for weeks with no set time (markets, light festivals, long programmes) are list items, not
        # calendar items: they go to the Exhibitions tab under "Ongoing".
        # A festival by name goes there whatever it is about: a film festival of two weeks is no film.
        festival = e.get("s") == "yearly" or "/festivals/" in (e.get("u") or "") and e.get("s") == "iamsterdam"
        if e.get("ed") and e.get("c") != "exhibition" and (festival or e.get("c") not in ("film", "protest", "club", "workshop", "theatre", "comedy", "talk")):
            try:
                if (datetime.date.fromisoformat(e["ed"]) - datetime.date.fromisoformat(e["d"])).days >= 10:      # the Agenda leaves out runs of more than 10 days
                    e["oc"], e["c"], e["og"] = e["c"], "exhibition", 1
            except ValueError: pass
    import labels
    out, n_food, n_sport = labels.apply(out)         # dinners get the Food label, sport events the type Sport
    print(f"  types: {n_food} dinners to Food, {n_sport} events to Sport")
    out = merge_protests(out)
    tag_festivals(out)
    out = merge_umbrellas(out)
    out = importlib.import_module("yearly").settle(out)
    tag_film_extras(out)
    out.sort(key=lambda e: (e["d"], e.get("h") or "99"))
    return out

def load_previous(path_or_url):
    """Events from the last published events.json (file path or URL). When the site is there but cannot be read, stop:
    going on would drop every source that failed today, because their last good events come from this file."""
    if not path_or_url.startswith("http"):
        try: return json.load(open(path_or_url)).get("events", [])
        except Exception: return []
    import subprocess, time
    code = ""
    for wait in (0, 10, 30):
        time.sleep(wait)
        r = subprocess.run(["curl", "-sS", "-m", "60", "-w", "\n%{http_code}", path_or_url], capture_output=True, text=True)
        body, _, code = r.stdout.rpartition("\n")
        try: return json.loads(body)["events"]
        except Exception: pass
    if os.environ.get("ALLOW_DROP") == "1": return []        # a first publish at a new address
    sys.exit(f"STOPPED: the published events.json could not be read (answer {code}); the site stays as it is")

def check_size(events, previous, today):
    """Never replace the site with a half-empty one. ALLOW_DROP=1 (a repository variable) switches this off for a drop on purpose."""
    ahead = [e for e in previous if (e.get("ed") or e["d"]) >= today.isoformat()]
    if len(ahead) >= 500 and len(events) < 0.5 * len(ahead) and os.environ.get("ALLOW_DROP") != "1":
        sys.exit(f"STOPPED: only {len(events)} events, the site has {len(ahead)}; the site stays as it is")

KEEP_DAYS = 14      # a source that keeps failing keeps its old events this long, then they leave the site
KEEP_LONGER = {"comedycafe": 30, "bijlmerparktheater": 30}      # their sites refuse the refresh and no other agenda covers them
SINCE = os.path.join(HERE, "kept_since.json")      # {"since": {source: first day of the failing stretch}, ...}, saved between refreshes, see rhythm.py

def failing_since(path=SINCE):
    try: return json.load(open(path))["since"]
    except Exception: return {}

def as_listed(e):
    """An event from the published list as its source gave it: a translated title is its own again, so that it is known as the same event
    as the one the source sends today. ("Silent protest" next to "Stilte protest" put every protest on the site twice.)"""
    e = {f: y for f, y in e.items() if f not in ("la", "lo", "ar", "a")}
    if e.get("c") == "protest" and e.get("to"): e["t"], e["tl"] = e.pop("to"), 2
    return e

def keep_old(k, previous, since, today):
    """A failed source: (first day of the failing stretch, its old events still to show, or None after KEEP_DAYS days)."""
    first = since.get(k) or today.isoformat()
    if (today - datetime.date.fromisoformat(first)).days >= KEEP_LONGER.get(k, KEEP_DAYS): return first, None
    return first, [as_listed(e) for e in previous if e["s"] == k and (e.get("ed") or e["d"]) >= today.isoformat()]

FEW, SHARE, FALL_DAYS = 20, 0.3, 3

def fallen(k, evs, previous, since, today, cut=False):
    """A source with FEW or more events ahead on the site that suddenly has less than SHARE of them: half a page or a new design read
    wrong is far more likely than a venue that clears its agenda. The missing ones stay FALL_DAYS days, then the source is believed.
    cut: the download noticed that the site stopped answering partway: then any missing event counts, and they stay as long as those of a site
    that does not answer at all.
    (first day, what it has now and the missing ones), or None when all is well. ALLOW_DROP=1 switches it off."""
    ahead = lambda es: [e for e in es if (e.get("ed") or e["d"]) > today.isoformat()]
    before, first = ahead(e for e in previous if e["s"] == k), since.get(k) or today.isoformat()
    wrong = {id(e) for x in crowded(before).values() for e in x}
    before = [e for e in before if id(e) not in wrong]
    if not cut and (len(before) < FEW or len(ahead(evs)) >= SHARE * len(before)) or os.environ.get("ALLOW_DROP") == "1": return None
    days = KEEP_LONGER.get(k, KEEP_DAYS) if cut else FALL_DAYS
    if (today - datetime.date.fromisoformat(first)).days >= days: return None
    have = {(e["d"], norm(e["t"])) for e in evs}
    missing = [e for e in map(as_listed, before) if (e["d"], norm(e["t"])) not in have]
    if not missing: return None
    print(f"  !! {k}: {'the site stopped answering partway, ' if cut else ''}{len(ahead(evs))} events, the site has {len(before)}: the missing ones stay for now (since {first}, at most {days} days)")
    return first, evs + missing

TOO_MANY = 25       # different events in one place on one day; the busiest real day has 6

def crowded(evs):
    """{(place, day): its events} where a source puts more on one day than a place can hold: old events read with today's date."""
    days = {}
    for e in evs:
        if not e.get("ed") and e.get("c") != "film": days.setdefault((e.get("v"), e["d"]), []).append(e)
    return {k: x for k, x in days.items() if len({e["t"] for e in x}) > TOO_MANY}

def believable(k, evs, previous):
    """A source's events without the days nobody can believe; those days keep what the site already showed."""
    bad = crowded(evs)
    if not bad: return evs
    before = [e for e in previous if e["s"] == k]
    wrong, was = {id(e) for x in bad.values() for e in x}, crowded(before)
    out = [e for e in evs if id(e) not in wrong]
    for (v, d), x in bad.items():
        old = [] if (v, d) in was else [as_listed(e) for e in before if (e.get("v"), e["d"]) == (v, d) and not e.get("ed")]
        print(f"  !! {k}: {len(x)} events at {v} on {d} cannot be right, kept the {len(old)} from before")
        out += old
    return out

def side_by_side(*steps):
    """Run steps at the same time. One that fails is left out, like every step of the build that is not essential."""
    def one(step):
        try: step()
        except Exception as ex: print(f"  !! {step.__name__} skipped ({ex})")
    with cf.ThreadPoolExecutor(len(steps)) as ex: list(ex.map(one, steps))

def cinema_page(k):
    try: return [open(os.path.join(DATA, f"{k}.cin"), errors="ignore").read()]
    except OSError: return []

_clock = [time.monotonic()]
def took(what):
    """Print how long the part of the build that just ended took."""
    now = time.monotonic()
    print(f"  time: {what} {now - _clock[0]:.0f}s", flush=True)
    _clock[0] = now

def main():
    """python3 build.py [--out public] [--previous URL-or-path-of-events.json]"""
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(HERE, "public")
    prev = sys.argv[sys.argv.index("--previous") + 1] if "--previous" in sys.argv else None
    os.makedirs(out, exist_ok=True)
    today = datetime.date.today()
    per = collect(today)
    took("reading the sources, start times, prices")
    previous = sound.events(load_previous(prev) if prev else [], today=today)
    try:                                             # long runs in I amsterdam's listing: their real dates (runs.py)
        import runs
        per["iamsterdam"], n_runs = runs.expand(per.get("iamsterdam") or [], today, last=previous)
        if n_runs: print(f"  long runs: {n_runs} now show their own dates")
    except Exception as ex:
        print(f"  !! long runs skipped ({ex})")
        per["iamsterdam"] = [{k: v for k, v in e.items() if k not in ("ed", "rn", "sr")} if e.get("sr") else e for e in per.get("iamsterdam") or [] if e.get("sr") or not e.get("rn")]
    try: lang_tags = importlib.import_module("spoken").collect(per)
    except Exception: lang_tags = []
    try: uit = importlib.import_module("uitpas").collect(per.get("iamsterdam") or [])   # taken now: the merge drops I amsterdam's copies
    except Exception: uit = []
    try:                                             # 'Fjord (ENG SUBS)' is Fjord: before anything compares titles, on the old events too
        import details
        n_subs = sum(details.film_titles(evs or []) for evs in per.values())
        details.film_titles(previous)
        if n_subs: print(f"  film titles: {n_subs} subtitle notes moved to the screening")
    except Exception as ex: print(f"  !! film titles skipped ({ex})")
    quick = bool(os.environ.get("QUICK_REFRESH"))    # only the sources that change during the day were read: the rest stays as it is (quick.py)
    on_site = copy.deepcopy(previous) if quick else []
    old = {}
    for e in previous: old[e["s"]] = old.get(e["s"], 0) + 1
    # A source that broke or was blocked this run keeps its last good events (future ones only)
    kept, spare, cut = [], {}, set(_load_json(os.path.join(DATA, "cut.json")) or [])
    since, failing, gone = failing_since(), {}, set()
    fs = importlib.import_module("festivals")
    for k in fs.FESTIVALS:                                # nothing listed is normal outside a festival's season
        f = os.path.join(DATA, f"venue_{k}.json")
        try:
            if not per.get(k) and os.path.exists(f) and fs.nothing_yet(k, open(f, errors="ignore").read(), today, k in old): EMPTY.add(k)
        except Exception as ex: print(f"  !! {k}: {ex}")
    import _spare
    for k, evs in per.items():
        if not evs and k not in EMPTY and k in SOURCES and not k.startswith("ia_"):     # the page is there but our reader finds nothing: ask the shared reader
            found, sees = _spare.look(k, _spare.pages(DATA, k), SOURCES[k][1], [e for e in previous if e["s"] == k], today)
            if sees: spare[k] = {"sees": sees, "used": len(found)}
            if found: per[k] = [clean(e) for e in found]; continue
        if not evs and (old.get(k) or k in since) and k not in EMPTY:
            failing[k], still = keep_old(k, previous, since, today)
            if still is None: gone.add(k); continue
            per[k] = still; kept.append(k); continue
        fall = fallen(k, evs, previous, since, today, k in cut) if evs else None
        if fall: failing[k], per[k] = fall; kept.append(k)
    for k in per:
        if k not in fs.FESTIVALS and k != "ade": per[k] = believable(k, per[k] or [], previous)
    try:                                             # who else lists each venue (backups.json), counted before the doubles are merged away
        import backups
        readable = {k for k, evs in per.items() if evs and k in SOURCES and k not in AGG and k not in kept and not k.startswith("ia_")
                    and _spare.look(k, _spare.pages(DATA, k), SOURCES[k][1], evs, today)[0]}
        if not quick: backups.update(per, AGG, readable, today, names=PLACE_NAMES)
    except Exception as ex: print(f"  !! backup record skipped ({ex})")
    try:                                             # titles, sold out and cancelled, for every source alike
        import details
        details.clean(per, same_venue)
        for evs in per.values(): details.exhibitions(evs)
    except Exception as ex: print(f"  !! details skipped ({ex})")
    # Venues read from their own site: drop the I amsterdam / RA copies for the dates that site covers
    for src, vname in (("melkweg", "Melkweg"), ("paradiso", "Paradiso"), ("bimhuis", "Bimhuis"), ("comedycafe", "Comedy Café"), ("muziekgebouw", "Muziekgebouw"), ("maloemelo", "Maloe Melo"), ("bellevue", "Theater Bellevue"), ("kleinekomedie", "De Kleine Komedie"), ("bijlmerparktheater", "Bijlmer Parktheater"), ("splendor", "Splendor"), ("orgelpark", "Orgelpark"),
                       ("ziggodome", "Ziggo Dome"), ("afaslive", "AFAS Live"), ("arena", "Johan Cruijff ArenA"), ("carre", "Koninklijk Theater Carré"), ("concertgebouw", "Het Koninklijk Concertgebouw"), ("scala", "Scala")):
        own = per.get(src) or []
        if not own: continue
        last = max(e["d"] for e in own)
        # Own site unreachable this run (events kept from last time): drop only the copies of those kept events,
        # so shows announced since then still come in through I amsterdam or RA.
        # (The quick refresh keeps most sources on purpose: there only the ones that failed at the last full refresh count.)
        stale = src in kept and (not quick or src in since)
        by_day = {}
        if stale:
            for x in own: by_day.setdefault(x["d"], []).append(x["t"])
        if not by_day:
            for x in own: by_day.setdefault(x["d"], []).append(x["t"])
        for agg in ("iamsterdam", "ra", "ia_" + src):
            if per.get(agg):
                # the ia_ readers stand in for a blocked venue site: only drop their copies of the same show, never the rest
                match = stale or agg.startswith("ia_")
                drop = lambda e: (e.get("v", "").lower().startswith(vname.lower()) and e["d"] <= last and e.get("c") != "film" and not e.get("ed")
                                  and (not match or any(same_event(t, e["t"]) for t in by_day.get(e["d"], []))))
                for e in per[agg]:          # keep a price or time the venue's own site does not give (Ziggo Dome sells via Ticketmaster)
                    if (e.get("p") or e.get("h")) and drop(e):
                        hits = [x for x in own if x["d"] == e["d"] and same_event(x["t"], e["t"])]
                        unpriced = next((x for x in hits if not x.get("p")), None)
                        if e.get("p") and unpriced: unpriced["p"] = e["p"]
                        if len(hits) == 1 and e.get("h") and not hits[0].get("h"):
                            hits[0]["h"] = e["h"]; hits[0]["_b"] = 1
                            if e.get("eh"): hits[0]["eh"] = e["eh"]
                per[agg] = [e for e in per[agg] if not drop(e)]
    AGENDAS.settle(per, set(kept) & set(since) if quick else set(kept), source_rank, same_venue, fill_gaps)
    try: runs.settle(per, same_venue)
    except Exception as ex: print(f"  !! long runs not compared with other sources ({ex})")
    events = merge(per)
    try:
        import translate
        translated = translate.enrich(events)
        if translated: print(f"  translated {translated} protest texts to English")
    except Exception as ex: print(f"  !! translation failed ({ex}); continuing with the original text")
    try:
        import filmmeta
        filmmeta.enrich(events, today)
    except Exception as ex: print(f"  !! film info lookup failed ({ex}); continuing without it")
    try:                                             # exact spoken language and subtitles per screening (Cineville), Pathe and Vue rule
        cl = importlib.import_module("cinevillelang")
        f_cl = os.path.join(DATA, "cinevillelang.json")
        n_cl = cl.apply(events, json.load(open(f_cl))) if os.path.exists(f_cl) else 0
        n_ch = cl.chains(events)
        print(f"  film language: {n_cl} screenings matched to Cineville, {n_ch} Pathe and Vue screenings")
    except Exception as ex: print(f"  !! film language skipped ({ex})")
    try:                                             # description, picture, trailer from Filmladder or the cinema's own page, where TMDB and Cineville have none
        import filmpages, filmmeta, translate
        try: fp_cache = json.load(open(filmmeta.CACHE))
        except Exception: fp_cache = {}
        def to_english(items):
            translate.MAX_CHARS = max(translate.MAX_CHARS, 120000)
            translate.enrich(items)
        filmpages.enrich(events, fp_cache, today, fetch=os.environ.get("FILMMETA_MAX", "500") != "0", translate=to_english)
        json.dump(fp_cache, open(filmmeta.CACHE, "w"), ensure_ascii=False, indent=0, sort_keys=True)
    except Exception as ex:
        print(f"  !! film pages skipped ({ex})")
        for e in events: e.pop("fl", None)
    films_out = {}
    try:                                             # one entry per film (pictures, trailer, cast, IMDb) for the film page and Cinema tab
        import films, filmmeta
        try: fm_cache = json.load(open(filmmeta.CACHE))
        except Exception: fm_cache = {}
        films_out = films.build(events, fm_cache, films.load_previous(prev), filmmeta.norm)
        print(f"  films.json: {len(films_out)} films, {sum(1 for f in films_out.values() if f.get('st'))} with a still, "
              f"{sum(1 for f in films_out.values() if f.get('ps'))} with a poster, {sum(1 for f in films_out.values() if f.get('im'))} with an IMDb id")
    except Exception as ex:                          # the Cinema tab goes on with the films it had
        print(f"  !! films.json not made ({ex}), the last one stays")
        films_out = guard("films.json", lambda: films.load_previous(prev), other={}) or {}
    if films_out:                                    # I amsterdam's copy of a film that is already in Cinema: Agenda keeps only series and festivals
        import filmmeta
        bare = lambda t: filmmeta.norm(re.sub(r"\s*\((re-?release|restored|restauratie|4k)\)\s*$", "", t, flags=re.I))
        cinemas = {(e["d"], bare(e["t"])) for e in events if e.get("c") == "film" and e.get("s") != "iamsterdam"}
        gone = {id(e) for e in events if e.get("s") == "iamsterdam" and e.get("c") == "film" and (e.get("ed") and bare(e["t"]) in films_out or (e["d"], bare(e["t"])) in cinemas)}
        if gone: events = [e for e in events if id(e) not in gone]; print(f"  films already in Cinema: {len(gone)} dropped from the Agenda")
    try:                                             # museum admission for exhibitions that have no price of their own
        mp = importlib.import_module("museumprices")
        n_mp = mp.apply(events, mp.load(os.path.join(DATA, "museumprices.json")))
        if n_mp: print(f"  museum admission: price on {n_mp} exhibitions")
    except Exception as ex: print(f"  !! museum prices skipped ({ex})")
    try:                                             # Stadspas deals: discount price for events at partner venues
        sp = importlib.import_module("stadspas")
        n_sp = sp.apply(events, sp.load(os.path.join(DATA, "stadspas")))
        if n_sp: print(f"  stadspas: deal price on {n_sp} events")
    except Exception as ex: print(f"  !! stadspas deals skipped ({ex})")
    try:                                             # Uitpas: mark the events its discount applies to
        up = importlib.import_module("uitpas")
        print(f"  uitpas: {len(uit)} tagged entries, mark on {up.apply(events, uit)} events")
    except Exception as ex: print(f"  !! uitpas marks skipped ({ex})")
    took("merging, films")
    import geo
    looked = geo.enrich(events)
    events = merge_same_night(events)
    events = merge_exhibitions(events)
    import places, saved
    names = saved.fixes("names")                     # one short name per museum, after the pins are looked up
    try:                                             # one name per place, however an agenda spells it (places.py)
        one = places.unify(events, [*names, *names.values(), *PLACE_NAMES.values()], previous)
        if one: print("  one name per place: " + "; ".join(f"{a} = {b}" for a, b in sorted(one.items())))
    except Exception as ex: print(f"  !! venue names not compared ({ex})")
    for e in events:
        if e.get("v") in names: e["v"] = names[e["v"]]
    import nights
    running = [e for e in previous if nights.still_on(e, datetime.datetime.now())]     # a refresh after midnight: last night's clubs stay until they close
    if running:
        have = {(e["d"], e["t"], e.get("v")) for e in events}
        events = [e for e in running if (e["d"], e["t"], e.get("v")) not in have] + events
        print(f"  club nights still on: {len(running)}")
    def prices():                                    # prices for what is still without: the venue's own page, then the agendas
        import pageprices
        st = pageprices.fill_own(events, today, 0 if quick or os.environ.get("NO_PAGE_PRICES") else None)
        print(f"  prices, second round: {st['venue']} events from the venue's page, {st['jamr']} from Jamr, {sum(st[k] for k in pageprices.LATE)} from other agendas; "
              f"{st['read']} of {st['wanted']} pages read, {st['found']} with a price\n    "
              + ", ".join(f"{h} {n[1]}/{n[0]}" for h, n in sorted(st["sites"].items(), key=lambda x: -x[1][0])[:25]))
    def descriptions():                              # a short description from each event's own page, read once (blurbs.json)
        import blurbs
        st = blurbs.fill(events, today)
        print(f"  descriptions: {st['applied']} of {st['wanted']} events without one, {st['read']} pages read")
    def pictures():                                  # a picture for every exhibition (pics.py, pics.json)
        import pics
        st = pics.fill(events, today)
        print(f"  exhibition pictures: {st.get('own', 0)} of their own, {st.get('backup', 0)} of the museum, {st.get('none', 0)} without")
    lists = {u.rstrip("/") for _, u in SOURCES.values()}
    def status():                                    # sold out, cancelled or moved, from the pages of events in the coming days (status.json)
        import details
        print(f"  status: {details.check(events, today, lists)} pages of the coming days read")
    def tonight():                                   # once more in the afternoon, for what starts later today (rhythm.py)
        import details
        print(f"  tonight: {details.tonight(events, datetime.datetime.now(), lists)} pages read")
    def players():                                   # who plays on a club night, from its own page (lineups.py, lineups.json)
        import lineups
        st = lineups.fill(events, today)
        print(f"  line-ups: {st['with names']} of {st['wanted']} club nights have names on their page, {st['read']} pages read")
    took("map pins and doubles")
    side_by_side(prices, descriptions, *([tonight] if os.environ.get("TONIGHT") else []) if quick else [pictures, status], players)     # mostly waiting for websites, and each fills its own fields
    for e in events: e.pop("_j", None)
    off = []
    try:
        import details
        events, n_sold, n_off = details.settle(events, today, lists, lambda a, b: same_venue(a, b) == 2 and same_event(a["t"], b["t"]), off=off)
        print(f"  status: {n_sold} more marked sold out, {n_off} cancelled or moved taken out")
        print(f"  no time listed: {sum(1 for e in events if not e.get('h') and e.get('c') != 'exhibition')} events besides exhibitions")
    except Exception as ex: print(f"  !! status skipped ({ex})")
    try: events = merge_told(events)
    except Exception as ex: print(f"  !! doubles by their descriptions skipped ({ex})")
    took("prices, descriptions, pictures, status")
    try:                                             # club nights: line-up with links, sound, end time (nights.py)
        import nights
        print(f"  club nights: {nights.apply(events)}")
    except Exception as ex: print(f"  !! club nights skipped ({ex})")
    try:                                             # spoken language per event (spoken.py)
        import spoken
        st = spoken.fill(events, lang_tags, today)
        print(f"  spoken language: {st['count']}, {st['read']} pages read, {st['said']} pages say it")
    except Exception as ex: print(f"  !! spoken language skipped ({ex})")
    for e in events: e.pop("en", None); e.pop("_ln", None); e.pop("_b", None); e.pop("_sb", None); e.pop("_lu", None); e.pop("_ll", None)
    try:                                             # wheelchair access per venue, for the venue page (access.py)
        import access
        n_acc, n_read = access.update(events, today)
        access.publish(access.CACHE, os.path.join(out, "venue_access.json"))
        print(f"  access: {n_acc} venues with facts, {n_read} pages read")
    except Exception as ex: print(f"  !! venue access skipped ({ex})")
    import reading
    took("languages, access")
    print(f"  pages used twice instead of read twice: {reading.again}")
    if quick:
        import quick as halves
        events = halves.settle(events, on_site, {k for k, evs in per.items() if evs and k not in kept}, today,
                               lambda a, b: bool(night_match(a, b)) or same_slot(a, b) or (same_venue(a, b) and same_event(a["t"], b["t"])), fill_gaps,
                               lambda e: nights.still_on(e, datetime.datetime.now()), off)
    elif os.environ.get("SAME_DAY_DEALS"):           # off until launch, see refresh.yml; a quick refresh leaves the marks as they are
        try:
            import deals
            print(f"  same-day deals: {deals.fill(events, today)} events")
        except Exception as ex: print(f"  !! same-day deals skipped ({ex})")
    for e in events: e.pop("_hall", None)
    events, films_out = sound.events(events, today=today), sound.films(films_out)
    check_size(events, previous, today)
    src = {k: {"name": n, "url": u, "agg": k in AGG, **({"note": NOTES[k]} if k in NOTES else {})} for k, (n, u) in SOURCES.items()}
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    json.dump({"updated": stamp, "events": events, "sources": src}, open(os.path.join(out, "events.json"), "w"),
              ensure_ascii=False, separators=(",", ":"))
    json.dump(films_out, open(os.path.join(out, "films.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    import pagedata                                  # the same listings in the parts the pages load
    pagedata.write(events, src, stamp, today, out)
    import shutil
    for d in ("fonts", "static"):                    # fonts are served from this site; static/ holds the About and venue pages
        sdir = os.path.join(HERE, d)
        if not os.path.isdir(sdir): continue
        if d == "fonts": shutil.copytree(sdir, os.path.join(out, "fonts"), dirs_exist_ok=True)
        else: shutil.copytree(sdir, out, dirs_exist_ok=True)
    try:                                             # opening hours and websites from the same pages as the access facts (venueinfo.py)
        import access, venueinfo
        n_hours, n_text = venueinfo.publish(events, json.load(open(access.CACHE)), out)
        print(f"  venue pages: {n_text} with a description, {n_hours} with opening hours from I amsterdam")
    except Exception as ex: print(f"  !! venue hours skipped ({ex})")
    try:                                             # venue descriptions in Dutch get the same English translation as protests
        vi_path = os.path.join(out, "venues_info.json")
        vi = json.load(open(vi_path))
        fake = []
        for v, i in vi.items():
            words = re.findall(r"[a-zà-ÿ]+", i.get("text", "").lower())
            if words and sum(w in NL for w in words) / len(words) > 0.12: fake.append({"b": i["text"], "tl": 1, "_v": v})
        import translate
        translate.enrich(fake)
        for f in fake:
            if f["b"] != vi[f["_v"]]["text"]: vi[f["_v"]].update({"text": f["b"], "tr": 1})
        json.dump(vi, open(vi_path, "w"), ensure_ascii=False, indent=0)
    except Exception as ex: print(f"  !! venue text translation skipped ({ex})")
    page = open(os.path.join(HERE, "template.html")).read().replace("__CONTACT__", os.environ.get("CONTACT_EMAIL", ""))
    try:                                             # the first three days as plain text, for assistants and simple robots (plainlist.py)
        import plainlist
        page = plainlist.put(page, events, today)
    except Exception as ex: print(f"  !! plain list skipped ({ex})")
    open(os.path.join(out, "index.html"), "w").write(page)
    try:                                             # a page per event for the preview of a shared link (shares.py)
        import shares
        texts = json.load(open(os.path.join(out, "venues_info.json")))
        print(f"  share pages: {shares.write(events, films_out, texts, open(os.path.join(HERE, 'template.html')).read(), today, out)}")
    except Exception as ex: print(f"  !! share pages skipped ({ex})")

    final = {}
    for e in events: final[e["s"]] = final.get(e["s"], 0) + 1
    print(f"{'source':22} parsed  on site  previous")
    warn = []
    for k in sorted(per):
        n, o = len(per[k]), old.get(k)
        flag = f"  <-- kept previous data since {failing[k]}" if k in kept else f"  <-- fails since {failing[k]}: old events taken off" if k in gone else ""
        if k in spare: flag += f"  <-- own reader finds nothing, the spare reader sees {spare[k]['sees']} events" + (" and stands in" if spare[k]["used"] else "")
        if k in EMPTY: print(f"{k:22} {n:6} {final.get(k,0):8} {o if o is not None else '-':>9}  (venue lists nothing now)"); continue
        if not flag and n == 0: flag = "  <-- nothing parsed"
        elif not flag and o and n < o * 0.4: flag = "  <-- big drop"
        lump = Counter(e["d"] for e in per[k] if not e.get("ed")).most_common(1)
        if not flag and n >= 20 and lump and lump[0][1] >= 0.8 * n: flag = f"  <-- {lump[0][1]} events on {lump[0][0]}: are the dates read right?"
        if flag: warn.append(k)
        print(f"{k:22} {n:6} {final.get(k,0):8} {o if o is not None else '-':>9}{flag}")
    placed = sum(1 for e in events if e.get("la")); areas = sum(1 for e in events if e.get("ar"))
    print(f"\n{len(events)} events, {placed} on the map, {areas} with an area; {looked} new venue lookups")
    if warn: print("Check these sources:", ", ".join(warn))
    # For health.py (the health report)
    status = {k: {"n": len(v), "kept": k in kept or k in gone, "empty": k in EMPTY, "final": final.get(k, 0),
                  "last": max((e.get("ed") or e["d"] for e in v), default=""), **({"spare": spare[k]} if k in spare else {})} for k, v in per.items()}
    site = {"events": len(events), "placed": placed, "priced": sum(1 for e in events if e.get("p")), "timed": sum(1 for e in events if e.get("h")),
            "films": len(films_out), "posters": sum(1 for f in films_out.values() if f.get("ps"))}
    if os.path.isdir(DATA):
        rec = rhythm.record(SINCE)
        if quick:          # a short refresh leaves most sources unread on purpose: it starts no clock, it only stops that of a source that answers again
            well = {k for k, evs in per.items() if evs and k not in kept}
            rec = {**rec, "since": {k: d for k, d in since.items() if k not in well}, "again": []}
        elif os.path.exists(os.path.join(DATA, "fetch_status.json")):
            said = (_load_json(os.path.join(DATA, "fetch_status.json")) or {}).get("status") or {}
            again = sorted(k for k in failing if not rhythm.refused(said.get(k), _spare.pages(DATA, k) + cinema_page(k)))
            rec = {"since": failing, "again": again, "full": today.isoformat()}
            print(f"second try later today: {', '.join(again) or 'not needed'}")
        json.dump(rec, open(SINCE, "w"), sort_keys=True)
        json.dump({"day": today.isoformat(), "quick": quick, "names": {k: v[0] for k, v in SOURCES.items()},
                   "sources": status, "site": site}, open(os.path.join(DATA, "build_status.json"), "w"), ensure_ascii=False)

if __name__ == "__main__":
    import faulthandler
    faulthandler.dump_traceback_later(35 * 60, exit=True)      # a build that never ends says in the log where it hangs; the site stays as it is
    main()
