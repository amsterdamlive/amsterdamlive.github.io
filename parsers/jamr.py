"""Jamr (www.jamr.live): concerts, club nights and shows of about 200 Amsterdam venues, collected daily from the venues'
own sites and ticket shops. Read from its plain agenda pages for the Netherlands: 80 shows a page, sorted by date, one
line of text each ("Title - 2026-12-23 - 20:15 - Het Concertgebouw - Amsterdam"). robots.txt welcomes readers.

Here it is the backup for every music venue and the main source for small rooms without a readable agenda. It ranks last
in build.py, so any other listing of the same show wins (see agendas.py). Its pages have no prices or descriptions.
"""
import datetime, json, re
from collections import Counter

try: import _net
except ImportError: from parsers import _net

URL = "https://www.jamr.live/agenda/country/nl/{n}"
SITE = "https://www.jamr.live"
DAYS, MAX_PAGES = 120, 160
ROW = re.compile(r'<a\b[^>]*href="(/event/[^"]+)"[^>]*>([^<]+)</a>')
LINE = re.compile(r"^(?P<t>.+?) - (?P<d>20\d\d-\d\d-\d\d)(?: - (?P<h>\d\d:\d\d))? - (?P<v>.+) - (?P<city>[^-]+(?:-[^-\s][^-]*)*)$")

# tourist bars and ticket resellers: the same 'show' every night, or an advert instead of an event
SKIP_VENUE = re.compile(r"mulligans|coyote ugly|hard rock|soundgarden|kashmir lounge|^escape\b|club leidse|chin chin|club prime|aunt rosie|'t sluisje", re.I)
HOUSE = 5            # one title this often at a bar or club = its house night, not an event (long runs of a play or concert series stay)
SKIP_TITLE = re.compile(r"^tickets for\b|\bat escape amsterdam$|gift ?card|cadeaubon|gesloten|\bclosed\b|private event|besloten|guestlist|pub ?crawl|\btest\b", re.I)
# Jamr's name for a place -> ours
PLACES = {"Q-Café": "Q-Factory", "Q-Factory Hotel": "Q-Factory", "VolksYoga": "Volkshotel · Doka", "Toomler": "Comedytrain", "Cultural Centre VU": "Griffioen",
          "De (Roze) Tanker in Noord": "De Roze Tanker", "Internationaal Theater Amsterdam": "Stadsschouwburg Amsterdam", "Rabozaal Stadschouwburg Amsterdam": "Stadsschouwburg Amsterdam",
          "Badhuis Amsterdam | Restaurant Amsterdam": "Badhuis Amsterdam", "KZ - Kompaszaal": "Kompaszaal", "Club John Doe": "John Doe", "SUPPER Intimate": "Supperclub"}
NO_PLACE = re.compile(r"^stichting|orkest$|^the wormhole cult|^muziekschool|^events?$|^werkplaats$", re.I)          # an organiser, not a place
CATS = [
    ("kids", r"\b(?:kinder(?!en van)\w*|kids|peuter\w*|kleuter\w*|baby\w*)\b|\([2-9] ?\+"),
    ("comedy", r"\b(?:comedy|stand-?up|cabaret\w*)\b"),
    ("workshop", r"\b(?:workshop|masterclass|ecstatic dance|yoga|cacao)\b"),
    ("talk", r"\b(?:lezing|lecture|podcast live|in gesprek)\b"),
    ("classical", r"\b(?:orkest|orchestra|philharmoni\w*|kwartet|quartet|kamermuziek|recital|requiem|messiah|bach|mozart|beethoven|schubert|mahler|orgel\w*|koor|opera)\b"),
    ("club", r"\b(?:techno|house|rave|club ?night|clubnacht|dj'?s?|afterparty|amapiano|afro|hardcore|klubnacht|disco|hiphop party)\b"),
]
CATS = [(c, re.compile(rx, re.I)) for c, rx in CATS]
VENUE_CATS = [
    (re.compile(r"concertgebouw|muziekgebouw|orgelpark|splendor|\bkerk|kerk\b|synagoge|sjoel|noorderkerk|de duif|conservatorium", re.I), "classical"),
    (re.compile(r"^club |\bclub$|soulkitchen|escape|prime|john doe|shelter|noir|parallel|radion|garage noord|tilla tec|jimmy woo|tequila club|bitterzoet nights", re.I), "club"),
    (re.compile(r"theater|delamar|schouwburg|kleine komedie|bellevue|frascati|mascini", re.I), "theatre"),
]


def _txt(s):
    from html import unescape
    return re.sub(r"\s+", " ", unescape(s)).strip()


def _mins(h): return int(h[:2]) * 60 + int(h[3:5])


def rows(html):
    for href, text in ROW.findall(html):
        m = LINE.match(_txt(text))
        if m: yield href, m.groupdict()


def fetch(out, today=None):
    today = today or datetime.date.today()
    end = (today + datetime.timedelta(days=DAYS)).isoformat()
    got, seen = [], set()
    for n in range(1, MAX_PAGES + 1):
        try: html, _ = _net.get(URL.format(n=n))
        except _net.Refused: raise
        except RuntimeError:
            if n < 3: raise
            break
        page = list(rows(html))
        if n == 1 and len(page) < 40: raise RuntimeError("agenda page changed")
        got += [[href, r] for href, r in page if r["city"].strip() == "Amsterdam" and href not in seen]
        seen.update(h for h, _ in page)
        if not page or min(r["d"] for _, r in page) > end: break
    if len(got) < 50: raise RuntimeError(f"only {len(got)} Amsterdam shows")
    with open(out, "w") as f: json.dump(got, f, ensure_ascii=False)
    return len(got)


def _cat(title, venue):
    for c, rx in CATS:
        if rx.search(title): return c
    for rx, c in VENUE_CATS:
        if rx.search(venue): return c
    return "live"


def parse(text, today):
    out, seen, end = [], set(), (today + datetime.timedelta(days=DAYS)).isoformat()
    for href, r in json.loads(text):
        t, v = _txt(r["t"]), _txt(r["v"])
        if not today.isoformat() <= r["d"] <= end or SKIP_VENUE.search(v) or NO_PLACE.search(v) or SKIP_TITLE.search(t): continue
        t = re.sub(r"\s+(?:@|at|in|\||-)\s+" + re.escape(v) + r"$", "", t, flags=re.I)
        v = PLACES.get(v, v)
        k = (r["d"], t.lower(), v.lower(), r["h"])
        if k in seen: continue
        seen.add(k)
        e = {"t": t, "d": r["d"], "v": v, "u": SITE + href, "c": _cat(t, v), "s": "jamr"}
        if r["h"] and r["h"] != "00:00": e["h"] = r["h"]
        if e["c"] == "live" and (r["h"] or "12:00") >= "22:30": e["c"] = "club"      # starts that late: a night, not a concert
        out.append(e)
    times = {}                                    # one show listed twice: without a time, or with the doors and the start
    for e in out: times.setdefault((e["d"], e["t"].lower(), e["v"]), []).append(e.get("h"))
    def twice(e):
        others = [h for h in times[e["d"], e["t"].lower(), e["v"]] if h and h != e.get("h")]
        return bool(others) and (not e.get("h") or any(0 < _mins(e["h"]) - _mins(h) <= 60 for h in others))
    out = [e for e in out if not twice(e)]
    first = lambda t: " ".join(t.lower().split()[:2])             # a church's whole season of lunch concerts, each soloist on every date: only the one with a time is on
    timed = {(e["d"], e["v"], first(e["t"])) for e in out if e.get("h")}
    out = [e for e in out if e.get("h") or (e["d"], e["v"], first(e["t"])) not in timed]
    often = Counter((e["t"].lower(), e["v"]) for e in out if e["c"] in ("live", "club"))
    return [e for e in out if often[e["t"].lower(), e["v"]] < HOUSE]
