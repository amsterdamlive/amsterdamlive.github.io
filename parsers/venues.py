"""Venues read from their own website: one table, one reader. To add a venue, add a line to VENUES.

    "key": V("Name on the site", "https://.../agenda", "category", "Street 1")

That is usually all: _auto.py finds the events on the page by their links and dates, _net.py asks for the page politely,
and event pages are opened once for a start time or price that the agenda leaves out (kept in pages.json).
build.py and fetch.py pick up new lines by themselves.

Options for V(...), only when the plain line does not give a clean list:
    link, item, title, date, skip, scope, heads ...   passed on to _auto.read (explained there)
    kind    "ics"    iCal feed
            "posts"  WordPress whose agenda is built by script: the list of event posts, then each event's page
            "heeren", "geelvinck"   WordPress with the date in custom fields, each named differently
            "abc"   the American Book Center: the public feed its events page is built from
            "bos"   Amsterdamse Bos: cards with exact times and the whole text
    more    list of extra pages of the same agenda; {ym} in a link becomes the month (2027-01, {yyyymm}: 202701, {y/m}: 2027/01), for span=N months from this one
    paged   "?page={n}": read on from page 2 until a page brings nothing new (at most MORE_PAGES). Only for a site that does not
            show where its next page is: links to a next page and the usual pagers are found by themselves (_pager.py)
    look    True: the regexes of cats also look at the text next to the title        en   regex that marks an event as English
    museum  True: a run longer than ten days is an exhibition
    open    how many event pages per run, for a big house whose agenda has no hours (default 15)
    facts   False: never open event pages        need   regex the event page or list text must match (touring companies: "Amsterdam")
    only    regex on title or text an event must match         cats  [(regex, category)] tried before the general rules
    show    True: a run of days is a stage run; its separate nights are read from the event page
    at      {regex: place} when the list says in which hall it is; r"\\1" is the place as the list has it     strip  regex to take out of titles
    evening {t, h, sun, p}: many short shows a night become one event per evening, with these words, hour, Sunday hour and price
    standing  regex of links to the house's own shows, listed without a date: their page says "Calendar Day: Fridays, Clock Time: 22:15"
    months_pt  True: the site writes some months in Portuguese (07 Fev 2027)
    moved   (regex, replacement) for the links of a list that writes them wrong
    place   True: what follows the title in the list is the place (an agenda with concerts all over town)

Each venue is its own source: when its site fails, the events of the last good refresh stay (see build.py).
"""
import datetime, json, os, re, sys
from collections import Counter
from html import unescape
from urllib.parse import urljoin

try:
    import _auto, _net, _pager
    from _price import clean as clean_price, from_text as price_from_text
    from ruigoord import _unfold, _unesc, _stamp
except ImportError:
    from parsers import _auto, _net, _pager
    from parsers._price import clean as clean_price, from_text as price_from_text
    from parsers.ruigoord import _unfold, _unesc, _stamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACTS = os.path.join(ROOT, "pages.json")      # {event page: {"h", "eh", "p", "so", "x", "chk"}}, kept in the repository
FACTS_MAX, FACTS_AHEAD = 15, 75               # event pages per venue per run; only events this many days ahead, further when the hour is not known yet
FACTS_AGAIN = 21                              # days before a page that did not say it is looked at once more
READER, PRICES = 3, 2                         # raise READER when page_facts reads hours differently: pages without an hour are then read again. PRICES: the first one that
                                              # reads prices as now; pages with a price from before it are read again
DAYS = 240
MORE_PAGES = 45              # De Richel shows three events a page
WP_PAGES = 3                                  # pages of 100, newest post first: enough to reach every date still to come


def V(name, url, c, addr=None, **opt):
    return dict(opt, name=name, url=url, c=c, addr=addr)


VENUES = {
    # big houses and long-standing venues
    # De Zwijger: /agenda stops after 20 events, the month pages have the rest
    "dezwijger": V("Pakhuis de Zwijger", "https://dezwijger.nl/agenda", "talk", "Piet Heinkade 179", link=r"/programma/.", guess=False, more=["https://dezwijger.nl/agenda/start/{y/m}"], en=r"\benglish\b",
                   at={r"Grote Zaal PDZ": "Pakhuis de Zwijger · Grote Zaal", r"Studio PDZ": "Pakhuis de Zwijger · Studio", r"IJzaal PDZ": "Pakhuis de Zwijger · IJzaal"},
                   cats=[(r"\bworkshop\b", "workshop"), (r"filmvertoning|screening|pakhuis kino", "community"), (r"theatervoorstelling", "theatre")], look=True),
    "skatecafe": V("Skatecafe Karin & Yvonne", "https://skatecafe.weticket.io/", "club", "Gedempt Hamerkanaal 42", guess=False,
                   cats=[(r"kids|skateles", "kids"), (r"brainwash|curious minds", "talk")]),
    "odessa": V("Odessa Amsterdam", "https://www.odessa.amsterdam/agenda", "dance", "Veemkade 259", link=r"/agenda/.", guess=False),
    "likeminds": V("Likeminds", "https://likeminds.nl/agenda/", "theatre", "Gedempt Hamerkanaal 203", item=".agenda-row", title=".agenda-title", months=True, guess=False, show=True),
    "occii": V("OCCII", "https://occii.org/events/", "live", "Amstelveenseweg 134", link=r"/events/.", cats=[(r"\bkids\b|kinder", "kids")], guess=False),
    "krakeling": V("Theater De Krakeling", "https://krakeling.nl/programma", "kids", "Pazzanistraat 15", link=r"/programma/.", guess=False,
                   at={r"speelt bij Buurtcultuurhuis De Rietwijker": "De Rietwijker"}),
    "ita": V("Stadsschouwburg Amsterdam", "https://ita.nl/nl/agenda-stadsschouwburg", "theatre", "Leidseplein 26", item=".OverviewListItem", title="h3",
             date=".info .heading-3, .info .heading-4", short=True, paged="?page={n}", look=True, guess=False,
             cats=[(r"rondleiding|guided tour", "community"), (r"\bDans\b", "dance"), (r"jeugd en familie", "kids"), (r"\bPerspectief\b", "talk"), (r"\bMuziek\b", "music")]),
    "operaballet": V("Nationale Opera & Ballet", "https://www.operaballet.nl/programma/kalender?month={ym}", "music", "Amstel 3", item=".calendar__event", title="h4",
                     page="https://www.operaballet.nl/programma/kalender", span=5, look=True, guess=False,
                     cats=[(r"rondleiding|workshop|open dag", "community"), (r"^.{0,80}\bballet\b", "dance")]),
    "nieuwekerk": V("De Nieuwe Kerk", "https://www.nieuwekerk.nl/", "talk", "Dam", museum=True, cats=[(r"^the importance of being", "theatre")]),
    "meervaart": V("Meervaart", "https://meervaart.nl/agenda?month={ym}", "theatre", "Meer en Vaart 300", link=r"/agenda/.", page="https://meervaart.nl/agenda", span=8, open=40, look=True, guess=False, show=True, http1=False,
                   cats=[(r"\bcabaret\b|stand-?up", "comedy"), (r"\bfamilie\b|\bjeugd\b", "kids"), (r"\bdans\b", "dance"), (r"\bmuziek\b|concert", "music"), (r"\blezing|\btalk\b|college", "talk")]),
    "scala": V("Scala", "https://www.scala-amsterdam.nl/voorstellingen", "theatre", "Van Hallstraat 286", link=r"/voorstelling/.", guess=False, facts=False,
               evening=dict(t="Short shows at Scala", h="18:00", sun="15:00", p="from €12,50")),
    "mascini": V("Theater Mascini", "https://www.theatermascini.nl/theater", "theatre", "Zeedijk 24A", link=r"datum=", look=True, guess=False,
                 cats=[(r"comedy|cabaret|stand-?up", "comedy"), (r"sing along|jam\b|trio|quartet|kwartet|band\b|jazz|albumpresentatie|concert", "live")]),
    "rai": V("RAI Amsterdam", "https://www.rai.nl/agenda", "theatre", "Europaplein 24", skip=r"horecava|vakbeurs|congres|trade fair|integrated systems", guess=False, show=True,
             moved=(r"^(https://www\.rai\.nl/)(?!agenda/)(?=[^/]+$)", r"\1agenda/"),   # "/loboda2027" gives an error, "/agenda/loboda2027" is the page
             cats=[(r"concert|\bloboda\b", "music"), (r"ballet|notenkraker", "dance"), (r"winterparadijs|hillsong|jumping|huishoudbeurs|beurs", "community")]),
    "gashouder": V("Gashouder", "https://gashouder.nl/", "live", "Klönneplein 1", link=r"/programma/.", look=True, guess=False, museum=True, show=True,
                   cats=[(r"\bdance\b.{0,40}|\bclub\b", "club"), (r"performance|\bshow\b", "theatre"), (r"\bart\b", "exhibition"), (r"\btalk", "talk")]),
    "conservatorium": V("Conservatorium van Amsterdam", "https://www.conservatoriumvanamsterdam.nl/agenda/", "classical", "Oosterdokskade 151", link=r"/agenda/20", only=r"amsterdam", facts=False,
                        place=True, strip=r"^(?:Klassiek|Jazz|Pop|Oude muziek|Algemeen)\s*\|\s*", look=True, guess=False, cats=[(r"\bjazz\b|\bpop\b", "live"), (r"open dag|masterclass|workshop", "workshop")]),
    # stages
    "polanentheater": V("Polanentheater", "https://polanentheater.nl/agenda/", "theatre", "Polanenstraat 174"),
    "brakkegrond": V("Vlaams Cultuurhuis de Brakke Grond", "https://brakkegrond.nl/agenda", "theatre", "Nes 45", link=r"/agenda/\d+", show=True, skip=r"^residentie"),
    "clubdauphine": V("Club Dauphine", "https://www.clubdauphine.nl/tickets-events", "live", "Prins Bernhardplein 175"),
    "ick": V("ICK Dans Amsterdam", "https://ickamsterdam.nl/agenda/", "workshop", "Rijnlandlaan 3", link=r"/academy/", guess=False),
    "boomchicago": V("Boom Chicago", "https://boomchicago.nl/shows/", "comedy", "Rozengracht 117", guess=False, cats=[], standing=r"boomchicago\.nl/shows/[^/?]+/?$"),
    "westweelde": V("WestWeelde", "https://www.westweelde.nl/events", "club", "Klönneplein 4", link=r"westweelde\.nl/events/."),
    "vrijburcht": V("Theater Vrijburcht", "https://theatervrijburcht.nl/programma/", "theatre", "Jan Olphert Vaillantlaan 143", link=r"/agenda/", paged="?pno={n}"),
    "nowhere": V("Nowhere", "https://nowhere.nl/", "workshop", "Madurastraat 90", skip=r"closed", strip=r"^COMMUNITY[\W〇]+", guess=False, both=True),
    "nedpho": V("Nederlands Philharmonisch", "https://orkest.nl/concerten/", "classical", None, link=r"/concerten/\d+", only=r"concertgebouw|nedpho-koepel|opera & ballet", guess=False,
                at={r"opera & ballet": "Nationale Opera & Ballet", r"nedpho-koepel": "NedPhO-Koepel", r"concertgebouw": "Het Koninklijk Concertgebouw Amsterdam"}),
    "buiksloterkerk": V("Podium Buiksloterkerk", "https://buiksloterkerk.nl/agenda/", "live", "Buiksloterkerkpad 10", link=r"/agenda/."),
    "zojazz": V("ZOJazz Stage", "https://www.zojazzstage.com/agenda/", "live", "Bijlmerplein 888", guess=False),
    "badhuis": V("Badhuistheater", "https://www.badhuistheater.nl/agenda/", "theatre", "Boerhaaveplein 28", link=r"/events/."),
    "desloot": V("De Sloot", "https://desloot.nl/agenda/", "theatre", "Rhôneweg 6", link=r"/events/."),
    "huisdepinto": V("Huis de Pinto", "https://huisdepinto.nl/programma/", "talk", "Sint Antoniesbreestraat 69", link=r"/programma/.", look=True, guess=False,
                     cats=[(r"\bconcert\b|\bmuziek\b|componisten|jong talent|\bsolo\b.*\bduo\b|\bsalon lunaire\b", "live"), (r"\bfilm\b|\bcinema\b|trefpunt|\bcafe\b", "community"), (r"\bcursus|\bworkshop", "workshop")]),
    "munganga": V("Teatro Munganga", "https://munganga.nl/", "live", "Schinkelhavenstraat 27", link=r"/programma/.", months_pt=True),
    "roodebioscoop": V("De Roode Bioscoop", "https://www.roodebioscoop.nl/programma", "live", "Haarlemmerplein 7"),
    "zid": V("ZID Theater", "https://zidtheater.nl/agenda/", "theatre", "De Roos van Dekamaweg 1", link=r"/event/.", strip=r"\s+[–-]\s+ZID Theater$"),
    "richel": V("Theater De Richel", "https://theaterderichel.nl/", "theatre", "Nieuwezijds Voorburgwal 282", link=r"/evenementen/.", guess=False, show=True, open=30, cats=[(r"\bvpro boeken\b", "talk"), (r"comedy|stand-?up|cabaret|\bopen bak\b", "comedy")]),
    "ijzerstaven": V("Salon de IJzerstaven", "https://www.ijzerstaven.nl/agenda", "classical", "Bickersgracht 10", link=r"/event-details/."),
    "dethomas": V("De Thomas", "https://dethomas.nl/programma/", "live", "Prinses Irenestraat 36", link=r"/activiteiten/."),
    "rupare": V("Ru Paré", "https://rupare.nl/agenda/", "community", "Chris Lebeaustraat 4", link=r"/event/."),
    "zuidafrikahuis": V("Zuid-Afrikahuis", "https://www.zuidafrikahuis.nl/evenementen/", "talk", "Keizersgracht 141C", cats=[(r"cursus", "workshop")], guess=False),
    "treehouse": V("Treehouse NDSM", "https://www.treehousendsm.com/pages/agenda-tiles", "community", "tt. Neveritaweg 55", link=r"/agenda/.",
                   cats=[(r"live at our place|soundscape|jazz|concert", "live"), (r"painting|clay|for beginners|laboratory|makeup club|workshop", "workshop"), (r"improvised theatre", "theatre")]),
    "contra": V("Contra", "https://contra-amsterdam.nl/program/", "live", "Oudezijds Achterburgwal 235", guess=False),
    "mulligans": V("Mulligans", "https://www.mulligans.nl/event-calender/", "live", "Amstel 100", guess=False, cats=[(r"dance", "class")]),
    "shelter": V("Shelter Amsterdam", "https://shelteramsterdam.nl/", "club", "Overhoeksplein 3", guess=False, link=r"fourvenues\.com/shelter-amsterdam/."),
    "skek": V("'Skek", "https://skekamsterdam.cargo.site/agenda-1", "live", "Zeedijk 4-8", item="column-set", title="column-unit[slot='1']", date="h2"),   # days only; offbeat has the hours
    "sissis": V("SISSI'S Amsterdam", "https://www.sissisamsterdam.nl/agenda", "club", None, guess=False),
    "ijland": V("Ijland", "https://ijland.nl/", "club", "tt. Vasumweg 171", link=r"/agenda/.", look=True, guess=False, skip=r"private event", cats=[(r"\bconcert\b", "live"), (r"festival|brunch", "community")]),
    "clubraum": V("CLUB RAUM", "https://www.clubraum.nl/program", "club", None, link=r"/events/.", guess=False),
    "othersideclub": V("THE OTHER SIDE", "https://the-other-side.nl/", "club", "Rigakade 10", guess=False),
    "murmur": V("murmur", "https://murmurmur.nl/", "club", None, item="tr.card", title=".artist", stamp="data-start", guess=False,
                cats=[(r"exhibition", "exhibition"), (r"draw|drawing", "workshop"), (r"listening|concert|live set", "live")]),
    "ndsm": V("NDSM", "https://www.ndsm.nl/", "community", "NDSM-Plein 85", link=r"/(?:kunst|agenda|tentoonstellingen|events)/.", museum=True, guess=False, cats=[(r"\btalk\b", "talk")], skip=r"^theaterlessen|legacy courts", strip=r"^BINNENKORT:\s*",
              at={r"\bSTRAAT\b": "STRAAT Museum", r"\bFuse\b": "NDSM Fuse"}),
    "tolhuis": V("Het Tolhuis", "https://www.tolhuis.nl/agenda", "live", "Buiksloterweg 7", item="[data-hook=events-card]", title="[data-hook=title]", date="[data-hook=date]", facts=False,
                 skip=r"^pop.?up restaurant", cats=[(r"salsa|balfolk", "class"), (r"festival|cinema culinair", "community")], empty=r"aankomende evenementen"),
    "eindevdwereld": V("Einde van de Wereld", "https://www.eindevandewereld.nl/agenda1.php", "live", "Javakade 61", item="font[color='#FFCC99']", title="font[size='5']", facts=False, guess=False,
                       skip=r"vakantie|schoon schip|nldoet", empty=r"Agenda Einde van de Wereld"),
    "tempel": V("Tempel", "https://tempel-amsterdam.nl/programma/", "community", None, link=r"/programma/.", museum=True, empty=r"Er zijn geen evenementen gepland"),
    "kitlive": V("KIT Live", "https://www.kit.nl/live/agenda/", "theatre", "Mauritskade 64", link=r"/live/news/.", only=r"\b20\d\d\b", empty=r"Upcoming shows"),   # the page keeps shows of years ago without a year: only believed with one
    "surinamemuseum": V("Suriname Museum", "https://surinamemuseum.nl/events/", "community", "Zeeburgerdijk 19A", item=".sm-ag", title="h3", date=".sm-ag-datum", facts=False,
                        only=r"^(?![\s\S]*programma volgt)", empty=r"sm-agenda-lijst"),   # days without a programme yet are left out until there is one
    "nemo": V("NEMO Science Museum", "https://www.nemosciencemuseum.nl/nl/activiteiten/", "kids", "Oosterdok 2", link=r"/activiteit/.", skip=r"^(?:kerst|voorjaars|mei|zomer|herfst)vakantie$|amsterdam light festival",
              look=True, cats=[(r"\b(?:19|2[0-2])[:.][0-5]\d\b[\s\S]*(?:voorstelling|theater|show)", "theatre"), (r"\b(?:19|2[0-2])[:.][0-5]\d\b", "talk")]),   # evenings are for adults
    "sample": V("SAMPLE", "https://www.thenewamsterdam.nl/", "community", "Hoekenrode 10A", look=True, guess=False, only=r"hoekenrode|\bsample\b", skip=r"^aankomende events", facts=False, empty=r"Aankomende events",
                cats=[(r"\brave\b|clubna|open deck", "club"), (r"\bjam\b", "live"), (r"workshop", "workshop")]),
    "sjakoo": V("Boekhandel Fort van Sjakoo", "https://sjakoo.nl/en/events/", "talk", "Jodenbreestraat 24", link=r"/event/.", guess=False, empty=r"Geen Evenementen"),
    # sites allowed on 26 December 2026
    "rodehoed": V("Rode Hoed", "https://rodehoed.nl/programma/", "talk", "Keizersgracht 102", link=r"/programma/.", look=True,
                  cats=[(r"chanson|\bconcert\b|muziekmiddag", "live"), (r"cabaret|stand-?up", "comedy")]),
    "johnadams": V("John Adams Institute", "https://www.john-adams.nl/upcoming-events/", "talk", item=".events-table-upcoming", title="h2", date=".postdate", guess=False, facts=False, en=r"\d [ap]m\b",
                   only=r"[ap]m,[^,]{3,60},[^,]{4,60},\s*Amsterdam\b", at={r"[ap]m,\s*([^,]{3,60}),[^,]{4,60},\s*Amsterdam\b": r"\1"}),
    "slaa": V("SLAA", "https://slaa.nl/agenda", "talk", link=r"/agenda/(?!year).", at={r"\bOudeschans 15\b": "Oudeschans 15", r"\bDe Balie\b": "De Balie", r"de Richel": "Theater de Richel", r"Zonnehuis": "'t Zonnehuis"}),
    "erc": V("English Reformed Church", "https://www.erc.amsterdam/concerts", "classical", "Begijnhof 48", item="div[data-sqsp-text-block-content]", title="h3:not(:-soup-contains('Q.Festival'))", date="h4", guess=False),
    "meneerdewit": V("Meneer de Wit", "https://meneerdewit.com/agenda-kalender/?ical=1", "live", "Baarsjesweg 208", kind="ics", page="https://meneerdewit.com/agenda", cats=[(r"moet lachen|comedy", "comedy")]),
    "mozesaaron": V("Mozes en Aäronkerk", "https://mozesenaaronkerk.nl/kalender/?ical=1", "live", "Waterlooplein 207", kind="ics", page="https://mozesenaaronkerk.nl/agenda/", only=r"concert|orgel|\bkoor\b|muziek", empty=r"BEGIN:VCALENDAR"),
    "zone2source": V("Zone2Source", "https://zone2source.net/", "community", "Amstelpark 7", link=r"/(?:event|tentoonstelling)/.", museum=True, strip=r"\s*»$", cats=[(r"performance|geluid", "live")]),
    "atd": V("Academie voor Theater en Dans", "https://www.ahk.nl/actueel/agenda/", "theatre", "Jodenbreestraat 3", link=r"/agenda/20", only=r"Academie voor Theater en Dans", guess=False, facts=False,
             skip=r"open dag|toelating|meeloopdag|informatieavond", cats=[(r"\bdans|\bdance|choreo", "dance")]),
    "concertgemaal": V("Concertgemaal", "https://www.concertgemaal.nl/agenda", "classical", "Landsmeerderdijk 213", guess=False),
    "comedytrain": V("Comedytrain (Toomler)", "https://www.comedytrain.nl/tickets/", "comedy", "Pazzanistraat 1", link=r"/shows/", guess=False, cats=[]),
    "theateramsterdam": V("Theater Amsterdam", "https://www.theateramsterdam.nl/agenda", "theatre", "Danzigerkade 5", link=r"/agenda/."),
    "tobacco": V("TOBACCO Theater", "https://tobacco.nl/programma/", "theatre", "Nes 75", link=r"/evenementen/."),
    "marionettentheater": V("Amsterdams Marionetten Theater", "https://www.marionettentheater.nl/agenda/", "theatre", "Nieuwe Jonkerstraat 8"),
    "olympischstadion": V("Olympisch Stadion Amsterdam", "https://www.olympischstadion.nl/agenda/", "community", "Olympisch Stadion 2", link=r"/evenement/", skip=r"stembureau"),
    # bars and clubs
    "escape": V("Escape", "https://escape.nl/en/agenda/", "club", "Rembrandtplein 11", guess=False, cats=[], both=True, title="strong", open=30),
    "bourbonstreet": V("Bourbon Street", "https://bourbonstreet.nl/shows/", "live", "Leidsekruisstraat 6", link=r"/shows/", guess=False, cats=[]),
    "waterhole": V("The Waterhole", "https://waterhole.nl/gigs/", "live", "Korte Leidsedwarsstraat 49", item=".gig-item", skip=r"announced", guess=False),
    "pacific": V("Pacific Amsterdam", "https://www.pacificamsterdam.nl/events", "live", "Polonceaukade 23", link=r"/events/."),
    "zeppos": V("Kapitein Zeppos", "https://zeppos.nl/", "live", "Gebed Zonder End 5", skip=r"in paradiso|gesloten", guess=False),
    "jantjes": V("Jantjes Verjaardag", "https://jantjesverjaardag.nl/nl/agenda/", "club", "Reguliersdwarsstraat 114", door=True, guess=False, cats=[]),
    "heeren": V("De Heeren van Aemstel", "https://deheerenvanaemstel.nl/wp-json/wp/v2/agendas", "live", "Thorbeckeplein 5", kind="heeren", page="https://deheerenvanaemstel.nl/agenda/"),
    # museums, heritage, community
    "wittekerkje": V("Het Witte Kerkje", "https://witte-kerkje.nl/agenda/", "community", "Dorpsstraat 30", link=r"/agenda/.", skip=r"zondagsdienst|^kerkdienst", cats=[(r"concert|kwartet|koor|orgel", "classical")], guess=False),
    "embassyfreemind": V("Embassy of the Free Mind", "https://www.embassyofthefreemind.com/events", "talk", "Keizersgracht 123", link=r"/(?:events|academy-courses)/."),
    "vaneesteren": V("Van Eesteren Museum", "https://www.vaneesterenmuseum.nl/agenda", "talk", "Noordzijde 31", link=r"/events/", skip=r"^vaste tentoonstelling", recur=True),
    "imagineic": V("Imagine IC", "https://imagineic.nl/agenda/", "community", "Bijlmerplein 393", link=r"/agenda/."),
    "ihlia": V("IHLIA LGBTI Heritage", "https://ihlia.nl/wp-json/wp/v2/ajde_events", "community", "Oosterdokskade 143", kind="posts", page="https://ihlia.nl/programma/"),
    "studiokevents": V("Studio/K", "https://studio-k.nu/events/", "community", "Timorplein 62", link=r"/studiok-events/.", item=".events-lijst li", title=".title",
                       cats=[(r"feest|party|dj set", "club"), (r"jazz|concert|live muziek|live music", "live"), (r"debat|gesprek|lezing|talk", "talk"), (r"comedy", "comedy"), (r"quiz|bingo", "community")], look=True),   # films: studiok.py
    "geelvinck": V("Geelvinck Pianola Museum", "https://geelvinck.nl/wp-json/wp/v2/concerten-en-events", "classical", None, kind="geelvinck", page="https://geelvinck.nl/concerten-en-events/"),
    "cloud": V("Cloud", "https://www.cloudamsterdam.com/events-cge1I", "community", "Prinsengracht 276"),
    # bookshops
    "abc": V("American Book Center", "https://abc.nl/api/events_overview", "talk", "Spui 12", kind="abc", page="https://abc.nl/events", guess=False,
             skip=r"early bird sale", cats=[(r"dungeons|game night|sale\b|party", "community"), (r"workshop|course", "workshop")]),
    # art spaces and galleries
    "rijksmuseum": V("Rijksmuseum", "https://www.rijksmuseum.nl/nl/zien-en-doen", "exhibition", "Museumstraat 1", item="a.block-link", skip=r"vakantie"),
    "vangogh": V("Van Gogh Museum", "https://www.vangoghmuseum.nl/nl/bezoek/tentoonstellingen", "exhibition", "Museumplein 6", link=r"/tentoonstellingen/.", tpl=True),
    "rembrandthuis": V("Museum Het Rembrandthuis", "https://www.rembrandthuis.nl/nl/te-doen/tentoonstellingen-en-activiteiten/", "exhibition", "Jodenbreestraat 4", item=".ecs-post-loop",
                       strip=r"^(?:Tentoonstelling|Activiteit)\s+"),
    "hart": V("H'ART Museum", "https://www.hartmuseum.nl/tentoonstellingen/", "exhibition", "Amstel 51", item=".tentoonstellingen-card", title="h3"),
    "huismarseille": V("Huis Marseille", "https://huismarseille.nl/tentoonstellingen/", "exhibition", "Keizersgracht 401", link=r"/tentoonstellingen/."),
    "vanloon": V("Museum Van Loon", "https://museumvanloon.nl/tentoonstellingen", "exhibition", "Keizersgracht 672"),
    "luthermuseum": V("Luther Museum", "https://luthermuseum.nl/nl/agenda", "talk", "Nieuwe Keizersgracht 570", link=r"/agenda/.", museum=True),
    "hetschip": V("Museum Het Schip", "https://www.hetschip.nl/activiteiten", "community", "Oostzaanstraat 45", museum=True),
    "totzover": V("Museum Tot Zover", "https://www.totzover.nl/ontdek-de-dood/exposities_en_events/", "exhibition", "Kruislaan 124", link=r"/exposities_en_events/."),
    "nxt": V("Nxt Museum", "https://nxtmuseum.com/events", "community", "Asterweg 22", link=r"/event/."),
    "oudekerk": V("Oude Kerk Amsterdam", "https://www.oudekerk.nl/publieksprogramma", "community", "Oudekerksplein 23", link=r"/evenementen/.", museum=True, skip=r"^ook te zien", cats=[(r"^silence", "live")]),
    "scheepvaart": V("Het Scheepvaartmuseum", "https://www.hetscheepvaartmuseum.nl/doen/agenda", "kids", "Kattenburgerplein 1", link=r"/agenda/.", museum=True),
    "hortus": V("De Hortus", "https://www.dehortus.nl/activiteiten/", "community", "Plantage Middenlaan 2A", link=r"/activiteiten/.", museum=True, skip=r"routes?\b|seizoensbingo"),
    "arcam": V("Arcam", "https://arcam.nl/bezoek/agenda/", "community", "Prins Hendrikkade 600", link=r"/events/.", museum=True),
    "arti": V("Arti et Amicitiae", "https://arti.nl/agenda", "community", "Rokin 112", link=r"/agenda/\d", museum=True, only=r"^(?!.*exclusief voor leden)"),
    "w139": V("W139", "https://w139.nl/en/events/?ical=1", "community", "Warmoesstraat 139", kind="ics", page="https://w139.nl/en/events/"),
    "deappel": V("de Appel", "https://www.deappel.nl/nl/events/", "community", "Tolstraat 160", link=r"/events/\d+-", item=".holding__event", title=".holding__event-title"),
    "unknownart": V("UNKnowN Art Gallery", "https://www.unknownartgallery.com/whats-on", "exhibition", "Meeuwenlaan 126"),
    "onrust": V("Galerie Onrust", "https://www.galerieonrust.nl/", "exhibition", "Planciusstraat 7"),
    "upstream": V("Upstream Gallery", "https://www.upstreamgallery.nl/", "exhibition", "Kloveniersburgwal 95", link=r"/exhibitions/\d+"),
    "jaski": V("Jaski Gallery", "https://www.jaski.nl/", "exhibition", "Nieuwe Spiegelstraat 29", link=r"/exhibitions/."),
    # small venues found on 27 December 2026
    "theaterhuis": V("Het Amsterdams Theaterhuis", "https://amsterdamstheaterhuis.nl/events/", "theatre", "Marius van Bouwdijk Bastiaansestraat 54", link=r"/events/.", skip=r"besloten|auditie", guess=False),
    "noorderkerkconcerten": V("Noorderkerkconcerten", "https://noorderkerkconcerten.nl/agenda/", "classical", link=r"/concerten/.", empty=r"Geweest",
                              at={r"\bPosthoornkerk\b": "Posthoornkerk", r"\bWaalse kerk\b": "De Waalse Kerk", r"\bNoorderkerk\b": "Noorderkerk"}),
    "wesopa": V("City of Wesopa", "https://wesopa.nl/", "theatre", "Herengracht 23, Weesp", item=".elementor-image-carousel-caption", facts=False, empty=r"beleven", look=True,
                cats=[(r"film", "community")]),   # its front page names the next shows; the agenda itself only loads by script
    "zuiderkerk": V("Zuiderkerk", "https://zuiderkerkamsterdam.nl/events/", "classical", "Zuiderkerkhof 72", link=r"/event/.", empty=r"geen aankomende evenementen"),
    "muna": V("Muna", "https://muna.nl/events", "community", "Koningin Wilhelminaplein 1", link=r"/events/.", cats=[(r"concert", "live"), (r"haken|breien|linoprint|collage", "workshop")]),
    "flock": V("Flock Theatre", "https://flock-theatre.com/events/category/shows/list/?ical=1", "theatre", "tt. Neveritaweg 55-57", kind="ics", page="https://flock-theatre.com/events/category/shows/", empty=r"BEGIN:VCALENDAR", cats=[(r"\bimprov?\b|impro ", "comedy")]),
    "sloterkerk": V("Sloterkerk", "https://sloterkerk.nl/events/?ical=1", "classical", "Osdorperweg 28", kind="ics", page="https://sloterkerk.nl/events/", empty=r"BEGIN:VCALENDAR"),
    "helicopter": V("Helicopter", "https://helicopteramsterdam.nl/events/?ical=1", "live", "Helicopterstraat 8", kind="ics", page="https://helicopteramsterdam.nl/events/", empty=r"BEGIN:VCALENDAR", strip=r'^expo [^:]*:\s*|"|\s*@ Helicopter$'),
    "torpedo": V("Torpedo Theater", "https://www.torpedotheater.nl/", "theatre", "Sint Pieterspoortsteeg 33", item="li.voorstelling", title="h2", date=".event_date, .event_time", skip=r"gereserveerd|besloten", door=True,
                 strip=r"\s+op \w+dag \d{1,2} \w+$"),
    "crea": V("CREA", "https://creaamsterdam.bash.social/", "theatre", "Nieuwe Achtergracht 170", item="div:has(> [data-card-press-target])", title="h3", facts=False, strip=r"\s+-\s+CREA(?: café)?$", cats=[(r"cabaret|comedy|improv?", "comedy"), (r"open stage|\bjam\b|\bband\b", "live"), (r"latin night", "club")]),
    "easylaughs": V("easylaughs", "https://www.easylaughs.nl/watch-shows", "comedy", item='li:has([data-hook="title"])', title='[data-hook="title"]', strip=r"^SHOW\s*-\s*", guess=False, at={r"\bCREA\b": "CREA", r"\bPlein Theater\b": "Plein Theater"}),
    "kompaszaal": V("Kompaszaal", "https://www.kompaszaal.nl/en/events-calendar/", "live", "KNSM-Laan 311", item=".mec-toggle-item", title=".mec-toggle-title", date=".mec-toggle-item-col", link=r"^https://www\.kompaszaal\.nl/en/events/.", nold=True, facts=False,
                    skip=r"gesloten|closed|weekly classes", cats=[(r"danc|swing|salsa|tango|party|feest|\bbal\b", "dance")]),   # robots.txt keeps the event pages closed; the schema.org hours are an hour late
    "singelkerk": V("Singelkerk", "https://www.doopsgezindamsterdam.nl/programma/", "classical", "Singel 452", item="tr", title="h3", only=r"concert|lezing|theater|muziek|orgel|\bkoor\b", skip=r"kerkdienst|viering", empty=r"Kerkdienst"),
    "labyrinth": V("Labyrinth", "https://labyrinthamsterdam.nl/wp-json/wp/v2/ajde_events", "community", "Amstelveenseweg 53", kind="posts", page="https://labyrinthamsterdam.nl/events-directory/"),
    "bau": V("Bau", "https://bau.amsterdam/nl/", "dance", "Entrepotdok 4", item=".entry-calendar-event", title=".entry-calendar-event-item-text-project", date=".entry-calendar-event-item-text-datetime",
             only=r"\bBau (?:Oost|West|Studios)\b", skip=r"research session", at={r"\bBau (Oost|West)\b(?= \d)": r"Bau \1"}, guess=False, empty=r"entry-calendar"),   # what it shows elsewhere is on that theatre's own list
    # the woods: its own walks, workshops and children's afternoons on one page for the whole year
    "amsterdamsebos": V("Amsterdamse Bos", "https://www.amsterdamsebos.nl/boskalender", "community", kind="bos", cats=[(r"voor kids", "kids"), (r"workshop|excursie", "workshop")]),
}


# ---------------------------------------------------------------- fetching
def _facts_cache():
    try: return json.load(open(FACTS))
    except Exception: return {}


def _again(fact, today):
    try: return (today - datetime.date.fromisoformat(fact["chk"])).days >= FACTS_AGAIN
    except Exception: return True


def _wp_list(url, fields):
    posts = []
    for page in range(1, WP_PAGES + 1):
        batch = json.loads(_net.get(f"{url}{'&' if '?' in url else '?'}per_page=100&page={page}&_fields={fields}")[0])
        posts += batch
        if len(batch) < 100: break
    return posts


def fetch(path, key, today=None):
    """Download one venue into path (JSON). Raises when the answer is not what this kind of source looks like."""
    today = today or datetime.date.today()
    cfg, cache, out = VENUES[key], _facts_cache(), {"pages": [], "facts": {}}
    kind = cfg.get("kind")
    if kind in ("heeren", "geelvinck"):
        out["pages"].append([cfg["url"], json.dumps(_wp_list(cfg["url"], "title,link,acf"))])
    elif kind == "posts":
        out["pages"].append([cfg["url"], _posts(cfg, today, cache, out["facts"])])
    else:
        for url in _urls(cfg, today):
            try: text, final = _net.get(url, http1=bool(cfg.get("http1")))
            except _net.Refused: raise
            except RuntimeError as ex:
                if not out["pages"]: raise
                if "HTTP 4" not in str(ex): _net.cut(key)
                break                                         # a second page that is not there is no reason to lose the first
            if kind == "ics" and "BEGIN:VCALENDAR" not in text[:300]: raise RuntimeError("not a calendar")
            out["pages"].append([final, text])
        rest = cfg.get("paged") or (_pager.pattern(out["pages"][0][1], out["pages"][0][0]) if kind is None else None)      # a list that says it goes on
        if rest: _read_on(cfg, out["pages"], today, rest, key)
    if cfg.get("standing"): out["standing"] = _standing_pages(cfg, out["pages"], today)
    evs = parse(key, json.dumps(out), today, facts=False)
    if not evs and kind != "posts" and not re.search(cfg.get("empty") or r"$^", " ".join(t for _, t in out["pages"])): raise RuntimeError("page loaded, no upcoming events found")
    if cfg.get("facts", True) and kind is None:
        import pagetimes
        soon = (today + datetime.timedelta(days=FACTS_AHEAD)).isoformat()
        listing = {u.rstrip("/") for u, _ in out["pages"]}
        asked, nights = 0, {}
        for e in evs: nights.setdefault(e["u"], []).append(e["d"])
        for e in sorted(evs, key=lambda e: (e["d"] > soon, e["d"])):
            u = e["u"]
            if u.rstrip("/") in listing or u in out["facts"] or e.get("c") == "exhibition": continue
            old = cache.get(u)
            if old is not None:
                out["facts"][u] = old                          # stays when the page is not read again this time
                older = "p" in old and old.get("r", 0) < PRICES or "h" not in old and not e.get("h") and old.get("r") != READER
                moved = "h" in old and not e.get("h") and pagetimes.due(old.get("chk"), e["d"], today)          # the hour may have changed
                if not older and not moved and not (("h" not in old and not e.get("h") or "p" not in old and not e.get("p")) and _again(old, today)): continue
            if (e.get("ed") and not cfg.get("show")) or (e.get("h") and e.get("p")) or e["d"] > soon and e.get("h") or asked >= cfg.get("open", FACTS_MAX): continue
            asked += 1
            try: page, final = _net.get(u, timeout=30, tries=1, http1=bool(cfg.get("http1")))
            except _net.Refused: break
            except RuntimeError: continue
            out["facts"][u] = dict(_facts(page, u, today, e, max(nights[u])), chk=today.isoformat(), r=READER)
    with open(path, "w") as f: json.dump(out, f)
    return len(evs)


def _urls(cfg, today):
    """The agenda's pages. {ym}, {yyyymm} and {y/m} stand for a month: this one and the next few."""
    out = []
    for u in [cfg["url"], *cfg.get("more", [])]:
        if not re.search(r"\{(?:ym|yyyymm|y/m)\}", u): out.append(u); continue
        for i in range(cfg.get("span", 4)):
            y, m = divmod(today.year * 12 + today.month - 1 + i, 12)
            out.append(u.replace("{ym}", f"{y}-{m + 1:02d}").replace("{yyyymm}", f"{y}{m + 1:02d}").replace("{y/m}", f"{y}/{m + 1:02d}"))
    return out


def _read_on(cfg, pages, today, rest, name=None):
    """Page 2, 3, ... of a long agenda (rest: their address with {n}), until one brings nothing new that is still to come, or passes
    the dates we show. What comes after that is often an archive, where an old day without a year looks like a new one."""
    key = lambda e: (e["t"], e["d"], e.get("h"))
    seen = {key(e) for e in _page(cfg, pages, today)}
    last = (today + datetime.timedelta(days=DAYS)).isoformat()
    for n in range(2, MORE_PAGES + 1):
        try: text, final = _net.get(urljoin(cfg["url"], rest.replace("{n}", str(n))), http1=bool(cfg.get("http1")))
        except _net.Refused:
            if cfg.get("paged"): raise
            break                                             # found by itself: the pages before it are what this site gives
        except RuntimeError as ex:
            if "HTTP 4" not in str(ex): _net.cut(name)         # no page 7 is the end of the list, no answer is not
            break
        new = [e for e in _page(cfg, [[final, text]], today) if key(e) not in seen and (e.get("ed") or e["d"]) >= today.isoformat()]
        if not new: break
        pages.append([final, text]); seen |= {key(e) for e in new}
        if min(e["d"] for e in new) > last: break


def _standing_pages(cfg, pages, today):
    """The pages of the house's own shows, which the list names without a date."""
    dated, out = {_auto._norm(e["u"]) for e in _page(cfg, pages, today)}, {}
    for url, text in pages:
        for a in _auto.soup_of(text).find_all("a", href=True):
            u = urljoin(url, a["href"].split("#")[0])
            if re.search(cfg["standing"], u) and _auto._norm(u) not in dated: out.setdefault(_auto._norm(u), u)
    got = []
    for u in list(out.values())[:12]:
        try: got.append([u, _net.get(u, timeout=30, tries=1)[0]])
        except _net.Refused: break
        except RuntimeError: continue
    return got


SOME = re.compile(r"\b(?:select(?:ed)?|some|certain|most|various|check|except|not)\b", re.I)      # "Selected Fridays": which ones, it does not say
HOLIDAYS = {(12, 24), (12, 25), (12, 26), (12, 31), (1, 1)}


def _standing(cfg, pages, today, weeks=6):
    """A show whose page says "Calendar Day: Fridays and Saturdays ... Clock Time: 22:15" plays on those nights. Around Christmas and
    New Year a house changes its week without saying so there: those days are left out."""
    for url, html in pages:
        soup = _auto.soup_of(html)
        for t in soup(["script", "style"]): t.decompose()
        txt, h1 = _auto.text_of(soup), soup.find("h1")
        when = re.search(r"Calendar (?:Days?|Dates?):\s*(.{3,160}?)\s*(?:Info\b|Clock\b|Hour Glass|General Admission|$)", txt)
        if not when or not h1 or SOME.search(when.group(1)): continue
        title = re.split(r"\s+[•|]\s+", _auto.text_of(h1))[0]
        clock = re.search(r"Clock Time:\s*(\d{1,2}[:.]\d\d)", txt)
        days = [x[2] for x in _auto.dates_in(when.group(1), today)]
        if not days and clock:
            on = {n for w, n in _auto.WEEKDAYS.items() if len(w) > 5 and re.search(rf"\b{w}s?\b", when.group(1), re.I)}
            days = [d for d in (today + datetime.timedelta(days=i) for i in range(7 * weeks)) if d.weekday() in on and (d.month, d.day) not in HOLIDAYS]
        about = txt[when.start():when.start() + 500]
        for d in days:
            yield _shape(cfg, {"t": title, "u": url, "d": d, "txt": about, **({"h": clock.group(1).replace(".", ":").zfill(5)} if clock else {})}, today)


def _facts(page, url, today, e, last=None):
    day = datetime.date.fromisoformat
    got = _auto.page_facts(page, url, today, day(e["d"]))
    last = e.get("ed") or last or e["d"]
    if last > e["d"]:
        days = _auto.page_days(page, today, day(e["d"]), day(last))
        if days: got["days"] = [[d.isoformat(), h] for d, h in days[:60]]
    try:
        sys.path.insert(0, ROOT)
        import blurbs
        x = blurbs.tidy(blurbs.meta(page))
        if x: got["x"] = x
    except ImportError: pass
    return got


def _posts(cfg, today, cache, facts):
    """Event posts of a WordPress site (EventON and the like): each event page is read once for its date."""
    out = []
    for p in _wp_list(cfg["url"], "title,link,modified"):
        u = p["link"]
        if (today - datetime.date.fromisoformat(p["modified"][:10])).days > cfg.get("fresh", 200): continue
        old = cache.get(u)
        if old is None or old.get("mod") != p["modified"]:
            try: page, _ = _net.get(u, timeout=30, tries=1)
            except _net.Refused: raise
            except RuntimeError: continue
            evs = [e for e in (_auto._from_ld(x, u, True) for x in _auto.ld_events(_auto.soup_of(page))) if e and not e.get("off")]
            old = {"ld": [{**{k: v for k, v in e.items() if k in ("t", "h", "eh", "so", "price", "loc")}, "d": e["d"].isoformat(),
                           **({"ed": e["ed"].isoformat()} if e.get("ed") else {})} for e in evs[:20]], "mod": p["modified"], "chk": today.isoformat()}
        facts[u] = old
        out += [dict(e, u=u) for e in old.get("ld", [])]
    return json.dumps(out)


def keep_facts(files, today):
    """After a refresh: pages.json holds what the event pages of all venues said. Forgets pages nobody links to any more after 60 days."""
    cache, live = _facts_cache(), {}
    for f in files:
        try: live.update(json.load(open(f)).get("facts") or {})
        except Exception: pass
    old = (today - datetime.timedelta(days=60)).isoformat()
    cache = {u: v for u, v in cache.items() if u in live or v.get("chk", "") > old}
    cache.update(live)
    json.dump(dict(sorted(cache.items())), open(FACTS, "w"), ensure_ascii=False, indent=0)
    return len(live)


# ---------------------------------------------------------------- what kind of event is it
CATS = [
    ("exhibition", r"\b(?:expositie|tentoonstelling|exhibition|finissage|vernissage)\b"),
    ("kids", r"\b(?:kinder(?!neven)\w*|kids|kleuter\w*|peuter\w*|familievoorstelling|jeugdvoorstelling|baby\w*)\b|\([2-6]\+\)"),
    ("workshop", r"\b(?:workshop\w*|cursus|course|masterclass|yoga|class(?:es)?|lessen|les|leergang|training|rondleiding|guided (?:tour|walk)|wandeling)\b"),
    ("comedy", r"\b(?:comedy|stand-?up|cabaret|improv?|impro\w*)\b"),
    ("talk", r"\b(?:lezing|lecture|talk|debat|debate|in gesprek|symposium|boekpresentatie|book launch|book talk|panel|salon)\b"),
    ("club", r"\b(?:club ?night|clubnacht|techno|house|rave|dj'?s?|afterparty|after-party|dansavond)\b"),
    ("classical", r"\b(?:klassiek\w*|kamermuziek|strijkkwartet|symphon\w*|philharmonisch|opera|recital|requiem|koor|choir)\b"),
    ("live", r"\b(?:concert\w*|live muziek|live music|band|jazz|jam ?session|optreden|singer-songwriter)\b"),
    ("film", r"\b(?:film|documentaire|documentary|cinema)\b"),
    ("dance", r"\b(?:dansvoorstelling)\b"),
]
CATS = [(c, re.compile(rx, re.I)) for c, rx in CATS]


def _cat(cfg, title, txt=""):
    for rx, c in cfg.get("cats", []):
        if re.search(rx, title + (" " + txt if cfg.get("look") else ""), re.I): return c
    if cfg.get("guess", True):
        for c, rx in CATS:
            if c not in ("dance",) and rx.search(title): return "community" if c == "film" else c
    return cfg["c"]


def _t(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _short(s):
    s = _t(s)
    return (s[:217] + "...") if len(s) > 220 else s


def _window(e, today):
    last = e.get("ed") or e["d"]
    return last >= today.isoformat() and e["d"] <= (today + datetime.timedelta(days=DAYS)).isoformat()


def _permanent(e, today):
    """On view for years: part of the museum, not something that is on."""
    return bool(e.get("ed")) and (datetime.date.fromisoformat(e["ed"]) - today).days > 550


def _ics(cfg, text, today):
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", _unfold(text), re.S):
        f = {}
        for line in block.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                f.setdefault(k.split(";")[0], v)
        d, h = _stamp(f.get("DTSTART", ""))
        ed, eh = _stamp(f.get("DTEND", ""))
        title = _unesc(f.get("SUMMARY", ""))
        if cfg.get("strip"): title = re.sub(cfg["strip"], "", title).strip() or title
        if not d or not title: continue
        desc = _unesc(f.get("DESCRIPTION", ""))
        e = {"t": title, "d": d.isoformat(), "u": f.get("URL") or cfg["url"], "c": cfg["c"]}
        low = title.lower()
        long_run = ed and (ed - d).days > 1
        if long_run:
            e["ed"], e["c"] = ed.isoformat(), "exhibition"
        else:
            if h and h != "00:00":
                e["h"] = h
                if eh and eh != h: e["eh"] = eh
            if re.search(r"workshop", low): e["c"] = "workshop"
            elif re.search(r"\btalk\b|lecture|lezing", low): e["c"] = "talk"
            e["c"] = next((c for rx, c in cfg.get("cats", []) if re.search(rx, title + " " + _unesc(f.get("CATEGORIES", "")), re.I)), e["c"])
        price = price_from_text(desc)
        if price: e["p"] = price
        if re.search(r"in english|in het engels|in engels gehouden", desc, re.I): e["en"] = 1
        if desc: e["b"] = _short(desc)
        yield e


def _door_price(desc):
    """'€ 12,50 online · € 20 aan de deur' -> '€12,50 (door €20)'; 'Gratis entree tot 00:00, daarna € 10' -> 'up to €10'."""
    nums = re.findall(r"€\s*(\d+(?:[.,]\d\d)?)", desc)
    free = re.search(r"gratis entree", desc, re.I)
    if not nums: return "Free" if free else None
    if free: return clean_price(f"0-{nums[0]}")
    if len(nums) == 2 and "aan de deur" in desc:
        a, b = clean_price(nums[0]), clean_price(nums[1])
        if a and b: return f"{a} (door {b})"
    return clean_price(nums[0])


def _heeren(cfg, text, today):
    for x in json.loads(text):
        a = x.get("acf") or {}
        m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)", str(a.get("datum_ddmmjjjj") or ""))   # named ddmmjjjj, holds yyyymmdd
        title = _t((x.get("title") or {}).get("rendered"))
        if not m or not title: continue
        title = re.sub(r"(?i)^live muziek: band volgt$", "Live music: band to be announced", title)
        e = {"t": title, "d": "-".join(m.groups()), "u": x.get("link") or cfg["url"], "c": cfg["c"]}
        hours = re.findall(r"(\d{1,2})[:.](\d\d)", str(a.get("tijd") or ""))
        if hours:
            e["h"] = f"{int(hours[0][0]):02d}:{hours[0][1]}"
            if len(hours) > 1: e["eh"] = f"{int(hours[1][0]):02d}:{hours[1][1]}"
        yield e


def _in_amsterdam(loc):
    """The museum also programmes concerts in Midwoud, Geldrop and elsewhere: keep Amsterdam addresses only."""
    return bool(re.search(r"\b1[01]\d\d\s?[A-Z]{2}\b", _t(loc.get("post_content")))) or loc.get("post_title") == "Luther Museum"


def _geelvinck(cfg, text, today):
    for x in json.loads(text):
        a = x.get("acf") or {}
        when = str(a.get("datetime") or "")
        title = _t((x.get("title") or {}).get("rendered"))
        locs = [r.get("partnerlocatie") for r in (a.get("partnerlocatie_repeater") or []) if isinstance(r, dict)]
        locs = [l for l in locs if isinstance(l, dict) and _in_amsterdam(l)]
        if len(when) < 16 or not title or not locs: continue
        why = str(a.get("reden_geen_kaartverkoop") or "")
        if re.search(r"geannuleerd|afgelast|cancel", why + " " + title, re.I): continue
        venue = locs[0]["post_title"]
        e = {"t": title, "d": when[:10], "h": when[11:16], "u": x.get("link") or cfg["url"], "c": cfg["c"],
             "v": cfg["name"] if venue == "Pianola Museum" else venue}
        if re.search(r"jazz|soul|tango|flamenco|swing|blues", title, re.I): e["c"] = "live"
        low = str(a.get("minimale_toegangsprijs") or "").strip()
        price = clean_price(low + "+") if low else None      # the lowest of several ticket prices
        if price: e["p"] = price
        if re.search(r"uitverkocht|sold ?out", why, re.I): e["so"] = 1
        intro = a.get("inleiding_voor_concertagenda")
        if intro: e["b"] = _short(intro)
        yield e


PT = {"fev": "Feb", "abr": "Apr", "mai": "May", "ago": "Aug", "set": "Sep", "out": "Oct", "dez": "Dec"}
MONTHS_PT = re.compile(r"\b(\d{1,2}) (Fev|Abr|Mai|Ago|Set|Out|Dez)(?:\w+)?\b(?= 20\d\d)")


def _page(cfg, pages, today):
    """The common case: whatever _auto finds, in the site's own field names."""
    opt = {k: v for k, v in cfg.items() if k in ("link", "item", "title", "date", "skip", "scope", "nold", "dayfirst", "heads", "utc", "dates", "recur", "short", "months", "tpl", "stamp", "both")}
    for url, html in pages:
        if cfg.get("months_pt"): html = MONTHS_PT.sub(lambda m: f"{m.group(1)} {PT[m.group(2)[:3].lower()]}", html)
        for x in _auto.read(html, url, today, **opt):
            yield _shape(cfg, x, today)


KEEP_CAPS = re.compile(r"DJS?|MCS?|VJ|B[23]B|F2F|UK|USA?|EU|NL|BE|DE|FR|IT|ES|HU|SE|NO|DK|PL|CH|JP|AU|CA|EP|LP|TV|LGBTQ\w*|ADE|NYE|XL|AI|VR|II|III|IV|VI|VII|VIII|IX|OCCII|TBA|TBC|BMW|AAN|ABN|AMRO|AA|HIIT|NASA|UNESCO|OBA|EYE|DIY|AMA|IDFA|XOXO", re.I)


def _calm(title):
    """A title that shouts (all capitals) in normal writing: 'FRIDAY NIGHT WITH DJ X' -> 'Friday Night With DJ X'."""
    if not title.isupper() or len(title) <= 12: return title
    def word(m):
        w = m.group(0)
        if not re.search(r"[AEIOUYÀ-Þ]", w) or KEEP_CAPS.fullmatch(w) and w not in ("DE", "NO", "IT", "BE", "AAN", "CA", "SE", "ES") or title[max(0, m.start() - 1):m.start()] == "(" and len(w) <= 3 and (w not in ("DE", "DIE", "THE", "HET", "WAT", "AND", "ALL", "NEW", "DAY") or title[m.end():m.end() + 1] in (")", "/")): return w
        return w.lower() if len(w) <= 3 and m.start() and not re.search(r"[-–—:|]\s*$", title[:m.start()]) and w in ("OF", "THE", "AND", "TO", "IN", "ON", "AT", "VAN", "HET", "DE", "EN", "EEN", "MET", "OP", "FOR", "A", "TE", "DER", "DEN", "DIE", "DAT") else w.capitalize()
    return re.sub(r"\b(?:W/|VS\b)", lambda m: m.group(0).lower(), re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)*", word, title))


def _price(raw):
    """One clean price. A wide range (€19,50-250) is a normal ticket plus something else: 'from'."""
    p = clean_price(raw)
    m = re.fullmatch(r"€(\d+)(,\d\d)?-(\d+)(?:,\d\d)?", p or "")
    return clean_price(m.group(1) + (m.group(2) or "") + "+") if m and int(m.group(3)) > 5 * max(1, int(m.group(1))) else p


def _shape(cfg, x, today):
    txt = x.get("txt") or ""
    title = re.sub(rf"\s*(?:[·|–@-]|\bat\b|\bin\b)\s*{re.escape(cfg['name'])}\s*$", "", x["t"], flags=re.I) or x["t"]
    title = re.sub(cfg["strip"], "", title).strip() or title if cfg.get("strip") else title
    title = re.sub(r'^"\s*(.+?)\s*"$', r"\1", title)
    title = re.sub(r"\s*〇\s*", " · ", re.sub(r'"\s*([^"]+?)\s*"', r'"\1"', title))
    title = _calm(title)
    e = {"t": title, "u": re.sub(*cfg["moved"], x["u"]) if cfg.get("moved") else x["u"], "d": (x["d"] or today).isoformat(), "c": _cat(cfg, title, txt), "_txt": txt}
    if x.get("exh"): e["c"] = "exhibition"
    for k in ("h", "eh"):
        if x.get(k): e[k] = x[k]
    if x.get("ed") and x["ed"].isoformat() > e["d"]:
        e["ed"] = x["ed"].isoformat()
        if not cfg.get("show") and e["c"] not in ("workshop", "kids") and (cfg["c"] == "exhibition" or cfg.get("museum") and (x["ed"] - datetime.date.fromisoformat(e["d"])).days > 10): e["c"] = "exhibition"
    elif cfg["c"] == "exhibition" and e["c"] == "exhibition" and x["d"]: e["c"] = "community"          # one day at a museum: an opening, a talk
    for rx, place in (cfg.get("at") or {}).items():
        m = re.search(rx, txt, re.I)
        if m: e["v"] = m.expand(place); break
    if cfg.get("place") and x["t"] in txt:
        place = txt.rsplit(x["t"], 1)[1].strip(" ,·|-")
        if 3 < len(place) < 70 and cfg["name"].lower() not in place.lower(): e["v"] = place
    if x.get("so"): e["so"] = 1
    price = _price(x["price"]) if x.get("price") else _door_price(txt) if cfg.get("door") else price_from_text(txt)
    if price: e["p"] = price
    if re.search(r"\bin english\b|in het engels|voertaal:? engels|language:? english|english spoken|\bENG\b" + ("|" + cfg["en"] if cfg.get("en") else ""), x["t"] + " " + txt, re.I): e["en"] = 1
    elif re.search(r"nederlandstalig|voertaal:? nederlands|language:? dutch", txt, re.I): e["nl"] = 1
    return e


def _posted(cfg, pages, today):
    for _, text in pages:
        for x in json.loads(text):
            day = datetime.date.fromisoformat
            yield _shape(cfg, dict(x, d=day(x["d"]), **({"ed": day(x["ed"])} if x.get("ed") else {})), today)


def _one(fn):
    return lambda cfg, pages, today: (e for _, text in pages for e in fn(cfg, text, today))


def _abc(cfg, text, today):
    for x in json.loads(text)["events_overview"]:
        title = _t(x.get("event_title"))
        if re.search(cfg.get("skip") or r"$^", title, re.I) or re.search(r"cancel", x.get("status") or "", re.I): continue
        here = None                                            # ABC also has shops in The Hague and Leidschendam
        for line in re.split(r"<br\s*/?>", x.get("event_overview_locations") or ""):
            line = _t(line)
            if line.startswith("ABC Amsterdam"): here = cfg["name"]
            elif line.startswith("On Location:") and re.search(r"\bAmsterdam\s*$", line): here = line[len("On Location:"):].split(",")[0].strip()
        days = []
        for mon, day in re.findall(r"\b([A-Z][a-z]{2})[a-z]* (\d{1,2})\b", x.get("dates") or ""):
            d = _auto._year(int(day), _auto.MON[mon.lower()], today, None) if mon.lower() in _auto.MON else None
            if d: days.append(d)
        if not here or not days: continue
        e = {"t": title, "d": days[0].isoformat(), "v": here, "u": f"https://abc.nl/events/event-details/{x['event_slug']}/{x['eventid']}",
             "c": _cat(cfg, title + " " + (x.get("event_type") or ""))}
        if len(days) > 1 and days[-1] > days[0]: e["ed"] = days[-1].isoformat()
        hours = re.findall(r"\b\d\d:\d\d\b", x.get("times") or "")
        if hours: e["h"] = hours[0]
        if len(hours) > 1: e["eh"] = hours[1]
        fee = _t(x.get("fee"))
        price = "Free" if fee.lower().startswith("free") else clean_price(fee)
        if price: e["p"] = price
        blurb = re.sub(r"\s*(?:\.\.\.)?\s*more$", "", _t(x.get("blurbshort")))
        if blurb: e["b"] = _short(blurb)
        yield e


def _bos(cfg, text, today):
    """Amsterdamse Bos: a card has the kinds of event, the whole text, and "<time datetime=...> tot <time datetime=...> – De Boswinkel"."""
    for card in _auto.soup_of(text).select("article.ams-card"):
        link, times, lines = card.select_one(".ams-card__link"), [t.get("datetime") or "" for t in card.select("time")], card.select("p")
        if not link or not times or len(lines) < 3 or not re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", times[0]): continue
        title, kinds = _t(link.get_text()), _t(lines[0].get_text())
        e = {"t": title, "u": urljoin(cfg["url"], link["href"]), "d": times[0][:10], "h": times[0][11:16], "c": _cat(cfg, kinds, ""), "x": _short(_t(lines[1].get_text()))}
        if len(times) > 1 and times[1][:10] > e["d"]: e["ed"] = times[1][:10]
        elif len(times) > 1 and times[1][11:16] > e["h"]: e["eh"] = times[1][11:16]
        spot = _t(lines[-1].get_text()).rpartition(" – ")[2]
        if spot and spot != cfg["name"] and not re.search(r"\d\d\.\d\d", spot): e["v"] = f"{cfg['name']} · {spot}"
        if "Gratis" in kinds: e["p"] = "Free"
        yield e


KINDS = {"abc": _one(_abc), "bos": _one(_bos), None: _page, "posts": _posted, "ics": _one(_ics), "heeren": _one(_heeren), "geelvinck": _one(_geelvinck)}


def fact_price(raw):
    """The price of _auto.page_facts as the site shows it."""
    m = re.fullmatch(r"([\d.]+) \(door ([\d.]+)\)", raw or "")
    return f"{clean_price(m.group(1))} (door {clean_price(m.group(2))})" if m else _price(raw)


def _add_facts(e, fact, alone=True):
    """alone: the page is about this one night. A page shared by several nights only lends its price and text."""
    if not fact or e.get("c") == "exhibition": return
    if not alone: fact = {k: v for k, v in fact.items() if k in ("p", "x")}
    if fact.get("h") and not e.get("h") and not e.get("ed"): e["h"] = fact["h"]
    if fact.get("eh") and e.get("h") == fact.get("h") and not e.get("eh") and fact["eh"] != e["h"]: e["eh"] = fact["eh"]
    if fact.get("p") is not None and not e.get("p"):
        p = fact_price(fact["p"])
        if p: e["p"] = p
    if fact.get("so"): e["so"] = 1
    if fact.get("x") and not e.get("b"): e["x"] = fact["x"]


def _evenings(cfg, evs):
    """A house with a dozen twenty-minute shows a night: one line per evening that names them."""
    o, days = cfg["evening"], {}
    for e in evs: days.setdefault(e["d"], []).append(e)
    for d, some in sorted(days.items()):
        names = list(dict.fromkeys(e["t"] for e in some))
        sunday = datetime.date.fromisoformat(d).weekday() == 6
        yield {**{k: some[0][k] for k in ("d", "v", "s", "addr") if k in some[0]}, "t": o["t"] if len(names) > 1 else names[0], "h": o["sun"] if sunday else o["h"],
               **({"p": o["p"]} if len(names) > 1 else {}), "c": cfg["c"], "u": cfg["url"] if len(names) > 1 else some[0]["u"], "b": _short("With " + ", ".join(names))}


def _slots(evs):
    """A show or tour that starts five or more times a day (small groups, every quarter of an hour): one line, first to last start."""
    starts = {}
    for e in evs: starts.setdefault((e["t"], e["d"], e["v"]), []).append(e)
    out = []
    for some in starts.values():
        hours = sorted({e["h"] for e in some if e.get("h")})
        if len(hours) < 5: out += some; continue
        first = next(e for e in some if e.get("h") == hours[0])
        out.append(dict(first, eh=hours[-1], b=f"{len(hours)} starting times, from {hours[0]} to {hours[-1]}."))
    return out


def parse(key, text, today, facts=True):
    cfg, data, out, seen = VENUES[key], json.loads(text), [], set()
    known = data.get("facts") or {}
    found = list(KINDS[cfg.get("kind")](cfg, data["pages"], today))
    found += _standing(cfg, data.get("standing") or [], today)
    nights = Counter(e["u"] for e in found)
    for e in found:
        txt = e.pop("_txt", "")
        if cfg.get("only") and not re.search(cfg["only"], e["t"] + " " + txt, re.I): continue
        e.setdefault("v", cfg["name"])
        if cfg.get("addr") and e["v"] == cfg["name"]: e["addr"] = cfg["addr"]
        e["s"] = key
        k = (e["t"], e["d"], e.get("h"))
        if k in seen or not _window(e, today) or _permanent(e, today): continue
        seen.add(k)
        fact = known.get(e["u"]) if facts else None
        _add_facts(e, fact, nights[e["u"]] == 1)
        hours = [h for d, h in (fact or {}).get("days", []) if d == e["d"] and h]
        if hours and not e.get("h") and not e.get("ed"):       # one page for all nights of a show: each night its own hour
            out += [dict(e, h=h) for h in hours]; continue
        if fact and fact.get("days") and e.get("ed"):          # a run becomes its separate nights
            for d, h in fact["days"]:
                n = {k_: v for k_, v in e.items() if k_ not in ("ed", "h", "eh")}
                n.update({"d": d, **({"h": h} if h else {})})
                if _window(n, today): out.append(n)
        else: out.append(e)
    if cfg.get("evening"): out = list(_evenings(cfg, out))
    else: out = _slots(out)
    texts = {}
    for e in out:
        if e.get("x"): texts.setdefault(e["x"], set()).add(e["t"])
    for e in out:                                             # the same words on several events are about the venue
        if e.get("x") and len(texts[e["x"]]) > 2: del e["x"]
    return out


def sources():
    """For the Sources list: {key: (name, agenda page)}."""
    return {k: (c["name"], c.get("page") or c["url"]) for k, c in VENUES.items()}
