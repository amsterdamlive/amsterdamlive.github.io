"""I amsterdam's calendar of the year: the festivals and city days everybody waits for (Pride, Roots, the Fringe, Open Monumentendag),
with their dates long before their programmes are out. One page that the city keeps for the current or the coming year, so
next year's editions come in by themselves. A line per event: "13–22 August – Grachtenfestival: classical music and jazz".

Only lines with real dates count ("End of May" and "dates TBC" wait until the city knows). The name and dates stand in for a
programme: settle() takes a line out again as soon as other sources cover the days themselves.
"""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net, iamvenues
    from _dates import MONTHS
except ImportError:
    from parsers import _net, iamvenues
    from parsers._dates import MONTHS

URL = "https://www.iamsterdam.com/en/whats-on/annual-event-calendar"
SITE = "https://www.iamsterdam.com"
MAX_PAGES = 40
MON = "|".join(m for m in sorted(MONTHS, key=len, reverse=True) if len(m) > 2)
DASH = r"[-–—]"
WHEN = re.compile(rf"^\s*(?:(\d{{1,2}})\s*(?:({MON})\s*)?{DASH}\s*)?(\d{{1,2}})\s+({MON})\b(?!\s*onwards)\s*(?:{DASH}|:)?\s*", re.I)
# Days that are no event by themselves, and things the page itself puts outside the city
SKIP = re.compile(r"new year.s (?:day|eve)|valentine|ramadan|\beid\b|lunar new year|\bexhibition$|easter|halloween|sinterklaas|christmas (?:markets?|day)|years of the|keukenhof|bollenstreek", re.I)
OUTSIDE = re.compile(r"(?:north|south|east|west|outside) of (?:the city|amsterdam)|just outside|bulb-growing", re.I)
KINDS = [(r"film|cinema|\bmovies?\b", "film"), (r"\bswim|marathon|\brunning|\browing|walking event|\bpolo\b", "sport"), (r"\bwine|\bfood|\btast|\bcoffee", "food"),
         (r"electronic music|house and techno|dance music|queer dance", "club"), (r"\bart fair|\bart week|\bart\b.*\b(?:fair|event)|based art", "exhibition"),
         (r"theatre|performing arts|contemporary dance|storytell", "theatre"), (r"jazz|classical|concert|open air$|global sounds", "music")]
PLACES = [(rf"(?<![\w-]){rx}(?!\w)", v) for rx, v in (     # said in the text of a line without a page of its own
    ("NDSM", "NDSM"), ("Amsterdamse Bos", "Amsterdamse Bos"), ("H.ART Museum", "H'ART Museum"), ("(?:De )?Kromhouthal", "Kromhouthal"), ("(?:Het )?Stenen Hoofd", "Stenen Hoofd"),
    ("LAB111", "LAB111"), ("RAI", "RAI Amsterdam"), ("Olympic Stadium", "Olympic Stadium Amsterdam"), ("Nelson Mandela Park", "Nelson Mandelapark"), ("Buurtwerkplaats Noorderhof", "Buurtwerkplaats Noorderhof"),
    ("Westerpark", "Westerpark"), ("Oosterpark", "Oosterpark"), ("Vondelpark", "Vondelpark"), ("Museumplein", "Museumplein"), ("Amstelveld", "Amstelveld"), ("Prinsengracht\\w*", "Prinsengracht"),
    ("Sloterplas\\w*", "Sloterplas"), ("Weesp(?:.s)?", "Weesp"))]
CITY = re.compile(r"\bking.s (?:day|night)|liberation day|monumentendag|museumnacht|canal parade", re.I)      # the whole city: one party by that name is not the day itself
SOMEWHERE = "Various locations"


def _t(x): return re.sub(r"\s+", " ", x if isinstance(x, str) else x.get_text(" ")).strip()


def lines(html):
    """(year, first day, last day, name, text, link) of every line with a full date. The headings give the year ("Events in March 2027");
    a heading that was not brought up to date ("December 2026" below November 2027) follows the one above it."""
    s = BeautifulSoup(html, "html.parser")
    for x in s(["script", "style", "svg"]): x.decompose()
    year = month = None
    for x in s.select("h2, li"):
        if x.name == "h2":
            m = re.search(rf"\b({MON})\s+(20\d\d)\b", _t(x), re.I)
            if m:
                y, mon = int(m[2]), MONTHS[m[1].lower()]
                year, month = (year if year and y < year and mon > month else y), mon
            continue
        txt = _t(x)
        m = WHEN.match(txt)
        if not year or not m: continue
        try:
            mon = MONTHS[m[4].lower()]
            last = datetime.date(year + (mon < month - 6), mon, int(m[3]))      # "28 December – 3 January" below December ends next year
            first = last.replace(month=MONTHS[(m[2] or m[4]).lower()], day=int(m[1])) if m[1] else last
        except ValueError: continue
        if first > last: first = first.replace(year=first.year - 1)
        name, _, about = txt[m.end():].partition(":")
        name = re.sub(r"\s+opens?$", "", name).strip(f" -–—")
        a = next((a["href"] for a in x.select("a[href]") if _t(a) and _t(a).strip(" :") in name), "") if name else ""
        a = re.sub(r"^/en/iamsterdam\.com/", "/", a)                         # their own mistyped link
        if name and len(name) < 70: yield first, last, name, about.strip(), SITE + a if a.startswith("/") else a


def fetch(out, today=None):
    html, _ = _net.get(URL)
    got = list(lines(html))
    if not got: raise RuntimeError("the calendar of the year changed")
    pages = {}
    for u in dict.fromkeys(g[4] for g in got if re.match(re.escape(SITE) + r"/en/whats-on/calendar/", g[4])):
        if len(pages) >= MAX_PAGES: break
        try: pages[u] = _facts(_net.get(u, tries=1)[0])                             # where it is, the exact days, the hour of a single day
        except _net.Refused: break
        except RuntimeError: pass
    main = BeautifulSoup(html, "html.parser").select("main h2, main li")
    with open(out, "w") as f: json.dump({"list": "\n".join(str(x) for x in main) or html, "pages": pages}, f, ensure_ascii=False)
    return len(got)


def _where(html):
    """(place, town) on the event's own page. A page that gives the festival's office as its place says nothing."""
    for x in BeautifulSoup(html, "html.parser").select('script[type="application/ld+json"]'):
        try: d = json.loads(x.string or "")
        except ValueError: continue
        at = d.get("location") if isinstance(d, dict) else None
        if isinstance(at, dict) and at.get("name"): return at["name"].strip(), ((at.get("address") or {}).get("addressLocality") or "").strip()
    return "", ""


def _dates(html):
    """[[day, hour]] on the event's own page."""
    got = set()
    for x in (iamvenues._data(html) or {}).get("dates") or []:
        try: a = datetime.datetime.fromisoformat(x["from"][:19])
        except (KeyError, ValueError, TypeError): continue
        got.add((a.date().isoformat(), a.strftime("%H:%M") if a.hour or a.minute else ""))
    return [list(x) for x in sorted(got)]


def _facts(html): return {"at": _where(html), "dates": _dates(html)}


def parse(text, today):
    data, out = json.loads(text), []
    for first, last, name, about, link in lines(data["list"]):
        if last < today or SKIP.search(name) or OUTSIDE.search(about): continue
        place, town = (data["pages"].get(link) or {}).get("at") or ("", "")
        if town and town.lower() not in ("amsterdam", "weesp", "amsterdam-duivendrecht"): continue
        place = re.sub(r"^(?:start|finish)\s*:\s*", "", place, flags=re.I)
        if not place or _bare(place) == _bare(name) or re.search(r"various|diverse", place, re.I):
            place = next((v for rx, v in PLACES if re.search(rx, f"{about} | {name}")), SOMEWHERE)
        days = [(datetime.date.fromisoformat(d), h) for d, h in (data["pages"].get(link) or {}).get("dates") or []]
        if days and abs((days[0][0] - first).days) <= 3: first, last = days[0][0], days[-1][0]      # the page knows better: a fair of a week that the list gives its first day
        what = f"{name} {about}"
        e = {"t": name, "d": max(first, today).isoformat(), "v": place, "u": link or URL, "s": "yearly", "c": next((c for rx, c in KINDS if re.search(rx, what, re.I)), "community")}
        if last > first: e["ed"] = last.isoformat()
        elif len(days) == 1 and days[0][1]: e["h"] = days[0][1]
        if about: e["b"] = about[0].upper() + about[1:300]
        out.append(e)
    return out


# ---------- next to the other sources ----------
def _full(t):
    t = re.sub(r"\(.*?\)|20\d\d|\b(?:amsterdam|the|de|het|edition|editie)\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", " ", t.lower())
    return re.sub(r"[^\w]|_", "", t)


def _bare(t): return re.sub(r"(?:film)?festival$|^festival", "", _full(t))
def _names(t): return {n for n in (_bare(x) for x in [re.sub(r"\(.*?\)", "", t), *re.findall(r"\((.+?)\)", t)]) if len(n) > 2}


def _days(e):
    a, b = datetime.date.fromisoformat(e["d"]), datetime.date.fromisoformat(e.get("ed") or e["d"])
    return {a + datetime.timedelta(n) for n in range(min((b - a).days, 400) + 1)}


def settle(events):
    """Without the lines that others cover: the festival itself in another agenda, or its shows, on at least half of its days."""
    mine = [e for e in events if e["s"] == "yearly"]
    gone = set()
    for y in mine:
        names, days, seen = _names(y["t"]), _days(y), set()
        for x in events:
            if x["s"] == "yearly" or x["d"] > (y.get("ed") or y["d"]) or (x.get("ed") or x["d"]) < y["d"]: continue
            if y["v"] != "Various locations" and x.get("v") == y["v"] and x.get("c") in ("community", "food", "other", "music", "sport") and (y.get("h") and x.get("h") == y["h"] or "/festivals/" in x["u"]):
                seen |= _days(x) & days; continue                          # the same festival in Dutch: Rollende Keukens, Rolling Kitchens
            if CITY.search(y["t"]) and x.get("v") and not re.search(r"various|diverse|city|amsterdam$", x["v"], re.I): continue
            full = _full(x["t"])
            if _names(x["t"]) & names or _names(x.get("fest") or "") & names or any(len(n) > 5 and full.startswith(n) for n in names): seen |= _days(x) & days
        if len(seen) * 2 >= len(days): gone.add(id(y))
    print(f"  calendar of the year: {len(mine)} festivals and city days, {len(gone)} already covered by other sources")
    return [e for e in events if id(e) not in gone]
