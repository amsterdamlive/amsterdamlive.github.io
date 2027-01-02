"""Culture.Amsterdam (culture.amsterdam): a volunteer agenda that gathers about 230 Amsterdam places by itself, one page a day,
about 60 things on each, with a link to the place's own page. The widest backup there is: it lists four in five of our venues.

It is gathered by a machine and holds everything a place puts on its site, church services and homework help included. So it
ranks last (any other listing of the same evening wins, see agendas.py) and only its shows, talks and nights are taken.
"""
import datetime, json, re
from collections import Counter

from bs4 import BeautifulSoup
try:
    import _net
    from jamr import HOUSE, PLACES as JAMR_PLACES, SKIP_TITLE, SKIP_VENUE, _cat
except ImportError:
    from parsers import _net
    from parsers.jamr import HOUSE, PLACES as JAMR_PLACES, SKIP_TITLE, SKIP_VENUE, _cat

SITE = "https://culture.amsterdam"
DAYS = 75
WHEN = re.compile(r"(20\d\d-\d\d-\d\d)(?: (\d\d:\d\d))?(?:\s*-\s*(?:(20\d\d-\d\d-\d\d)\s*)?(\d\d:\d\d)?)?")
# not a place, a place outside the city, libraries and offices, and clubs where every night is the house's own
SKIP_PLACE = re.compile(r"^(?:amsterdam|online|various.*|diverse.*|onbekend|unknown|location|tba|tbc)$|buiten amsterdam|\bp60\b|cobra|amstelveen|\boba\b|bibliotheek|flexbieb|"
                        r"^(?:oliva|jimmy woo|chicago social club)\b|universiteit|university|hogeschool van amsterdam|startup village|institute for advanced study|\bsporthal|jeugdland|equals|\bvu\b|\buva\b", re.I)
SKIP_KIND = re.compile(r"co-?work|cursus|course|\bles\b|taalles|huiswerk|kerkdienst|church service|vergadering|vrijwillig|volunteer|sport(?:les)?\b|voetbal|yoga|voorlezen|ontmoeten|closed|gesloten|"
                       r"private|bordspel|boardgame|kaartspel|spelletjes|rondleiding|guided tour|wandeling|\bfilms?\b|movie|cinema|expo|tentoonstelling|exhibition|residentie|toelating|open huis|open dag|"
                       r"information event|advice|office hours|street medics|speciaal|binnenkring|restaurant|bar/caf|sociale activiteiten|buitenactiviteit|excursie|proeverij|tasting|networking|bijeenkomst", re.I)
SKIP_NAME = re.compile(r"gesloten|\bclosed?\b|besloten|private (?:event|party)|kerkdienst|church service|sunday service|vergadering|kerkraad|\bcursus|taalles|spreekuur|repetitie|open dag|co-?work\w*|"
                       r"huiswerk|vrijwillig\w*|\bles(?:sen)?\b|\btest\b|^club ?nights?$|^saturday$|^sunday$|^friday$|klaverjassen|zumba|\byoga|dine & dj|opleiding|residentie|pub ?crawl|nieuwjaarsborrel|to be announced|\blj ?\d|schoolfeest|speurtocht|save the date", re.I)
KINDS = [(c, re.compile(rx, re.I)) for c, rx in (
    ("comedy", r"comedy|cabaret|stand-?up|kleinkunst"), ("kids", r"\bkids|kinder|children|jeugd|poppen|famil|\([1-9] ?\+"), ("classical", r"classical|klassiek|opera|kamermuziek|candlelight"),
    ("dance", r"ballet|\bdans\b|\bdance\b(?! ?party| ?music)"), ("theatre", r"theat|toneel|musical|circus|storytelling|improv|performance|sprookjes"), ("talk", r"lezing|lecture|\btalk|debat|symposium|politiek|presentatie|leesclub|po[eë]zie|panel"),
    ("workshop", r"workshop|masterclass|crafts|creatief"), ("club", r"club|techno|\bhouse\b|\bparty|feest|\bdj\b|electronic|afrobeat|amapiano|r&b|reggaeton|jungle"),
    ("live", r"concert|muziek|music|jazz|\bpop\b|rock|live|folk|flamenco|jam ?session|koor|choir|sing-?along"), ("food", r"dinner|diner|lunch|eten|culinair|food"))]
ORGANISER = re.compile(r"^(?:candlelight concerts|festival|dichtbij concerten|rk amsterdam.*|externe? locatie)$", re.I)       # 'Candlelight Concerts - Zuiderkerk': the place comes second
STREET = re.compile(r"[^\W\d][^\d,]*?\s\d+(?:-\d+)?\s?[a-z]?\b", re.I)
PLACES = {**JAMR_PLACES, "Podium Mozaiek": "Podium Mozaïek", "RAI": "RAI Amsterdam", "ITA": "Stadsschouwburg Amsterdam", "Hal West Amsterdam": "Hal West", "Hans Brinker": "Onder Hans", "Kompaszaal Amsterdam": "Kompaszaal",
          "Koninklijk Theater Tuschinski": "Pathé Tuschinski"}


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def _place(said):
    """'OT301 - Studios', 'Black Cat Theatre - Schakelstraat 2 1014 AW', 'Festival - Thuishaven terrein' -> (name, street)."""
    name, _, more = said.partition(" - ")
    street = STREET.search(more)
    if ORGANISER.match(name): name = "" if street or not more else re.sub(r"\s+terrein$", "", more)
    return PLACES.get(name, name).strip(), street.group(0).strip() if street and name else ""


def cards(html):
    for c in BeautifulSoup(html, "html.parser").select("mdui-card[data-id]"):
        said = {i["name"]: _t(i.parent) for i in c.select("mdui-icon[name]")}
        yield {"id": c["data-id"], "t": _t(c.h4), "w": said.get("calendar_month", ""), "v": said.get("location_on", ""), "k": said.get("category", ""),
               "u": re.sub(r"[?&]utm_source=culture\.amsterdam.*$", "", c.get("href") or "")}


def fetch(out, today=None):
    today, got, bad = today or datetime.date.today(), {}, 0
    for n in range(DAYS):
        day = (today + datetime.timedelta(days=n)).isoformat()
        try: html, _ = _net.get(f"{SITE}/?date={day}")
        except _net.Refused: raise
        except RuntimeError:
            bad += 1
            if bad > 5: raise
            _net.cut("culture"); continue
        for c in cards(html): got.setdefault(c.pop("id"), c)
        if n == 6 and len(got) < 40: raise RuntimeError(f"only {len(got)} events in a week")
    with open(out, "w") as f: json.dump(list(got.values()), f, ensure_ascii=False)
    return len(got)


def _kind(x):
    if re.search(r"\((?:vanaf )?[1-9] ?(?:\+|t/m)", x["t"]): return "kids"
    for text in (x["k"], x["t"]):
        for c, rx in KINDS:
            if rx.search(text): return c
    return None


def parse(text, today):
    out, seen, end = [], set(), today + datetime.timedelta(days=DAYS)
    for x in json.loads(text):
        m = WHEN.match(x["w"])
        if not m or not x["u"].startswith("http") or not x["t"] or not x["v"]: continue
        day, hour, last, until = m.groups()
        start = datetime.date.fromisoformat(day)
        if not today <= start <= end: continue
        if last and (datetime.date.fromisoformat(last) - start).days > 1: continue             # a run: exhibitions have better sources
        if SKIP_PLACE.search(x["v"]) or SKIP_VENUE.search(x["v"]) or SKIP_KIND.search(x["k"]) or SKIP_NAME.search(x["t"]) or SKIP_TITLE.search(x["t"]): continue
        kind, (place, street) = _kind(x), _place(x["v"])
        if not kind or not place: continue                                                                  # nothing says what it is
        own = re.search(r"(?<!\d)([0-3]\d)-([01]\d)-(20\d\d)(?!\d)", x["u"])                                   # the ticket page names its day: '.../cada-vez-09-01-2027-6XZP', listed here as the 8th at 22:00
        if own and own.expand(r"\3-\2-\1") == (start + datetime.timedelta(days=1)).isoformat(): day, hour = own.expand(r"\3-\2-\1"), None
        e = {"t": x["t"], "d": day, "v": place, "u": x["u"], "s": "culture", "c": kind}
        if hour and hour != "00:00":
            e["h"] = hour
            if until and until not in ("00:00", "23:59", hour): e["eh"] = until
        if street: e["addr"] = street
        k = (e["t"].lower(), day, e.get("h"))                                                  # one night on the pages of two places: the club and the hotel above it
        if k not in seen: seen.add(k); out.append(e)
    timed = {(e["t"].lower(), e["d"], e["v"]) for e in out if e.get("h")}
    out = [e for e in out if e.get("h") or (e["t"].lower(), e["d"], e["v"]) not in timed]
    often = Counter((e["t"].lower(), e["v"]) for e in out if e["c"] in ("club", "live", "food", "workshop"))
    return [e for e in out if often[e["t"].lower(), e["v"]] < HOUSE]
