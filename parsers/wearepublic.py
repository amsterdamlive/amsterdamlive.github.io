"""We Are Public (wearepublic.nl): the programme its members get into for free, picked from about 60 Amsterdam venues, including
Bellevue, De Kleine Komedie, Muziekgebouw and Bijlmer Parktheater, whose own sites refuse us. Every event carries
"pa": ["wap"] (the pass), which also goes to the venue's own listing of the same show. Films are left out (Cinema tab).

The site's list page only shows the first 20, so: the sitemap says which events there are, the overview per discipline gives
about a hundred of them in one request, and every other event page is read once and kept in wearepublic.json (repository)."""
import datetime, json, os, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import MONTHS, in_order, make_date, near
except ImportError:
    from parsers import _net
    from parsers._dates import MONTHS, in_order, make_date, near

SITE = "https://www.wearepublic.nl"
SITEMAP, OVERVIEW = SITE + "/__sitemap__/events.xml", SITE + "/disciplines"
CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wearepublic.json")
READ_MAX = 80                                 # event pages per run; the rest follows in the next runs
CATS = [("Theater", "theatre"), ("Performance", "theatre"), ("Dans", "dance"), ("Cabaret", "comedy"), ("Muziek", "live"), ("Opera", "classical"),
        ("Literatuur", "talk"), ("Opinie", "talk"), ("Beeldende Kunst", "exhibition")]
CLASSICAL = re.compile(r"kwartet|quartet|orkest|orchest|bach|mozart|beethoven|schubert|mahler|brahms|chopin|liszt|poulenc|klassiek|requiem|sonat|kamermuziek|ensemble|recital", re.I)
CLASSICAL_PLACE = re.compile(r"concertgebouw|kerk|de duif|orgelpark", re.I)


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).replace("⭑", "").strip() if x else ""


def _day(text, today):
    """'Vrijdag 25 dec. om 14:30', 'Zondag 3 jan. 2027 om 16:00', 'Vandaag om 18:00' -> (date, 'HH:MM' or None)"""
    h = re.search(r"\b(\d\d):(\d\d)\b", text)
    h = h.group(0) if h else None
    if re.search(r"\bvandaag\b|\bvanavond\b", text, re.I): return today, h
    if re.search(r"\bmorgen\b", text, re.I): return today + datetime.timedelta(days=1), h
    m = re.search(r"(?:\b([a-z]+dag) )?(\d{1,2}) ([a-z]{3})[a-z]*\.?(?: (20\d\d))?", text, re.I)
    if not m or m.group(3).lower() not in MONTHS: return None, h
    day, month = int(m.group(2)), MONTHS[m.group(3).lower()]
    return make_date(day, month, m.group(4), today) if m.group(4) else near(day, month, today, m.group(1)), h


def _when(text, today):
    first, sep, last = re.sub(r"\s+", " ", text).partition(" tot ")
    d, h = _day(first, today)
    if not d: return None
    got = {"d": d.isoformat()}
    if sep:
        ed, eh = _day(last, today)
        if ed and h and eh and (ed - d).days == 1 and eh <= "12:00": return dict(got, h=h, eh=eh)             # 'Zaterdag 9 jan. 23:00 tot zondag 10 jan. 03:00' is one night
        if ed and ed < d: got["d"] = in_order(d, ed, today, end_sure=True)[0].isoformat()          # 'Zaterdag 5 dec. tot 3 jan. 2027'
        if ed: got["ed"] = ed.isoformat()
    elif h: got["h"] = h
    return got


def _read(box, today):
    """An event card or the top of an event page: both use the same labels."""
    title = _t(box.select_one(".event-meta__title") or box.select_one("h1"))
    when = _when(_t(box.select_one(".event-date")), today)
    place = _t(box.select_one(".event-venue"))
    if not title or not when or not place: return None
    venue, _, city = place.rpartition(", ")
    return dict(when, t=title, v=venue or place, city=city or place, k=[_t(x) for x in box.select(".event-disciplines")][:1],
                by=_t(box.select_one(".event-meta__artists")))


def fetch(out, today=None):
    today = today or datetime.date.today()
    try: cache = json.load(open(CACHE))
    except Exception: cache = {}
    listed = {}
    for loc, mod in re.findall(r"<loc>\s*([^<\s]+/programma/[^<\s]+)\s*</loc>\s*(?:<lastmod>([^<]*)</lastmod>)?", _net.get(SITEMAP)[0]):
        m = re.search(r"/programma/[^/]+/(\d+)$", loc)
        if m: listed[m.group(1)] = (loc, mod)
    if len(listed) < 20: raise RuntimeError(f"only {len(listed)} events in the sitemap")
    day = datetime.date.fromisoformat
    def fresh(i):
        x = cache.get(i)
        if not x or x.get("mod") != listed[i][1]: return False
        return bool(x.get("n")) or not x.get("ed") or (day(x["ed"]) - day(x["d"])).days != 1               # two days, saved before nights were read as nights: once more
    for card in BeautifulSoup(_net.get(OVERVIEW)[0], "html.parser").select(".event-card"):
        a = card.select_one('a[href*="/programma/"]')
        m = re.search(r"/(\d+)$", a["href"]) if a else None
        got = _read(card, today) if m else None
        if got and m.group(1) in listed: cache[m.group(1)] = dict(got, n=1, mod=listed[m.group(1)][1])
    asked = 0
    for i in sorted((i for i in listed if not fresh(i)), key=lambda i: (i in cache, int(i))):       # never read before first, then the changed ones
        if asked >= READ_MAX: break
        asked += 1
        try: page = BeautifulSoup(_net.get(listed[i][0], tries=1)[0], "html.parser")
        except _net.Refused: break
        except RuntimeError: continue
        got = _read(page, today)
        cache[i] = dict(got or {}, n=1, mod=listed[i][1])
    cache = {i: v for i, v in cache.items() if i in listed}
    with open(CACHE, "w") as f: json.dump(dict(sorted(cache.items())), f, ensure_ascii=False, indent=0)
    got = [dict(v, u=listed[i][0]) for i, v in cache.items() if v.get("t")]
    with open(out, "w") as f: json.dump(got, f, ensure_ascii=False)
    return sum(1 for v in got if v["city"] == "Amsterdam")


def parse(text, today):
    out = []
    for x in json.loads(text):
        kinds = ", ".join(x.get("k") or [])
        if x.get("city") != "Amsterdam" or (x.get("ed") or x["d"]) < today.isoformat() or "Film" in kinds.split(", ")[:1]: continue
        c = next((c for name, c in CATS if name in kinds), "community")
        if c == "live" and (CLASSICAL.search(x["t"] + " " + x["by"]) or CLASSICAL_PLACE.search(x["v"])): c = "classical"
        if c == "exhibition" and not x.get("ed"): c = "community"
        e = {"t": x["t"], "d": x["d"], "v": x["v"], "u": x["u"], "c": c, "s": "wearepublic", "pa": ["wap"]}
        for f in ("h", "eh", "ed"):
            if x.get(f): e[f] = x[f]
        if x.get("by") and x["by"].lower() not in x["t"].lower() and len(x["by"]) < 120: e["b"] = "With " + x["by"] + "."
        out.append(e)
    return out
