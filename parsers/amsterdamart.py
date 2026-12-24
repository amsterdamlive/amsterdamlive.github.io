"""Amsterdam Art (amsterdamart.com/agenda): what about 95 galleries and art spaces show, in two lists: "on view now" (with
the last day) and "upcoming" (with first and last day). Titles link to the gallery's own page. A gallery's own reader wins;
this fills in the many small galleries and is the backup for the rest. Its page of locations has a map with the exact spot of
each gallery: that gives the pins."""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import MONTHS
except ImportError:
    from parsers import _net
    from parsers._dates import MONTHS

URL = "https://amsterdamart.com/agenda/"
LISTS = {"now": URL + "?status=now", "upcoming": URL}
PLACES = "https://amsterdamart.com/en/locations/"
SPOT = re.compile(r'"latitude":"(\d\d\.\d+)","longitude":"(\d\.\d+)","name":("(?:[^"\\]|\\.)*")')
SKIP = re.compile(r"\bclosed\b|gesloten|^\W*$", re.I)
KIDS = re.compile(r"kinder|speurtocht|\bkids\b|vakantie", re.I)
TALK = re.compile(r"\b(?:talk|symposium|lezing|gesprek|lecture|screening)\b", re.I)
WORKSHOP = re.compile(r"workshop|bootcamp|rondleiding|\btour\b", re.I)
SMALL = re.compile(r"kinderspeurtocht|instaprondleiding|krijtafdruk|maak een afdruk", re.I)    # things to do inside a museum, without own dates


def fetch(out, today=None):
    data = {k: _net.get(u)[0] for k, u in LISTS.items()}
    n = sum(h.count('class="art-ahead-event-tile"') for h in data.values())
    if n < 10: raise RuntimeError(f"only {n} items on the agenda")
    try: data["places"] = json.dumps(spots(_net.get(PLACES)[0]))
    except RuntimeError as ex: print(f"    Amsterdam Art: no map today ({ex})")          # the agenda itself is fine
    with open(out, "w") as f: json.dump(data, f, ensure_ascii=False)
    return n


def _name(v):
    v = re.sub(r"[^a-z0-9]", "", v.lower())
    return re.sub(r"gallery|galerie|amsterdam|^stichting|^dof", "", v) or v


def spots(html):
    """{gallery: [lat, lon]} from the map on the page of locations."""
    from html import unescape
    return {_name(unescape(json.loads(n))): [float(la), float(lo)] for la, lo, n in SPOT.findall(html)}


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def _next(day, month, start):
    """The first such day on or after start."""
    for y in (start.year, start.year + 1):
        try: d = datetime.date(y, month, day)
        except ValueError: continue
        if d >= start: return d


def _last_day(day, weekday, head, today):
    """'On view now' only shows '9 za' under 'Tot januari': the first 9th that is a Saturday, checked against the month."""
    m = re.search(r"[a-z]+$", head.lower())
    month = MONTHS.get(m.group(0)) if m else None
    for i in range(0, 540):
        d = today + datetime.timedelta(days=i)
        if d.day == day and "ma di wo do vr za zo".split()[d.weekday()] == weekday and (not month or d.month == month or i < 14): return d


def _title(t, venue):
    t = re.sub(r"^(?:kunst)?tentoonstelling:?\s+(?=['\"‘“A-Z])", "", t, flags=re.I)
    t = re.sub(r"\s*\|\s*exhibition\s*\|.*$", "", t, flags=re.I)
    return t.strip(" '\"‘’“”.") if re.match(r"^['\"‘“].*['\"’”]\.?$", t) else t.strip()


def parse(text, today):
    out, seen, data = [], set(), json.loads(text)
    pins = json.loads(data.pop("places", None) or "{}")
    for kind, html in data.items():
        s = BeautifulSoup(html, "html.parser")
        for group in s.select(".art-ahead-event-grid-group"):
            head = _t(group.select_one("h2"))
            for tile in group.select("article.art-ahead-event-tile"):
                venue, title, meta, a = _t(tile.select_one(".art-ahead-event-tile-venue")), _t(tile.select_one("h3")), _t(tile.select_one(".art-ahead-event-tile-meta")), tile.select_one("a[href]")
                if not venue or not title or not a or not meta.endswith("Amsterdam") or SKIP.search(title) or SMALL.search(title): continue
                if kind == "now":
                    last = _last_day(int(_t(tile.select_one(".art-ahead-event-tile-day")) or 0), _t(tile.select_one(".art-ahead-event-tile-weekday")), head, today)
                    if not last: continue
                    first = today
                else:
                    m = re.match(r"(\d{1,2})(?: ([a-z]{3}))?(?: t/m (\d{1,2}) ([a-z]{3}))?", meta)
                    if not m or not (m.group(2) or m.group(4)): continue
                    first = _next(int(m.group(1)), MONTHS.get(m.group(2) or m.group(4), 0), today)
                    last = _next(int(m.group(3)), MONTHS.get(m.group(4), 0), first) if first and m.group(3) else first
                    if not first or not last: continue
                e = {"t": _title(title, venue), "d": first.isoformat(), "v": venue, "u": a["href"], "s": "amsterdamart"}
                days = (last - first).days
                if kind == "now" or days > 10: e["c"] = "exhibition"
                else: e["c"] = "kids" if KIDS.search(title) else "talk" if TALK.search(title) else "workshop" if WORKSHOP.search(title) else "exhibition" if days > 1 else "community"
                if last > first or e["c"] == "exhibition": e["ed"] = last.isoformat()
                if _name(venue) in pins: e["pin"] = pins[_name(venue)]
                k = (e["t"].lower(), venue)
                if k in seen: continue
                seen.add(k); out.append(e)
    return out
