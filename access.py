"""Getting in and around: what each venue offers wheelchair users and hard-of-hearing visitors, for the venue page.

From the venue's page on I amsterdam, which lists what is there and what is not (filled in with Stichting Accessibility).
A venue is matched on its name and its place on the map; no match or no list means the site says nothing. Kept in
venue_access.json and checked again every RECHECK days, at most MAX pages per refresh. The same page gives the opening
hours and the venue's own website, used by venueinfo.py.
"""
import concurrent.futures as cf, datetime, html, json, math, os, re, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "venue_access.json")
SITEMAP = "https://www.iamsterdam.com/sitemap/locations.xml"
MAX = int(os.environ.get("ACCESS_MAX", os.environ.get("BLURBS_MAX", "400"))) // 10
RECHECK, FAR = 60, 400          # days, metres
READS = 2                       # raise this when read() learns something new: every page is then read once more

# what I amsterdam calls it: our word (the order on the page)
WORDS = {"Rolstoeltoegankelijke entree": "wheelchair entrance", "Aangepast toilet": "accessible toilet", "Lift": "lift",
         "Lus voor slechthorende (vast of mobiel)": "hearing loop", "Gebarentaalinterpretatie": "sign language",
         "Prikkelarme uren of voorstellingen": "quiet hours"}
SMALL = re.compile(r"^(?:de|het|the|cafe|theater|club|museum)-|-(?:amsterdam|filmmuseum)$")
TOO_VAGUE = {"", "amsterdam", "dam", "museumplein", "vondelpark"}


def slug(name):
    s = unicodedata.normalize("NFKD", name.lower().replace("'", "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def core(s):
    while True:
        t = SMALL.sub("", s)
        if t == s: return s
        s = t


def index(sitemap):
    """{name in the address: page} for the Dutch venue pages."""
    full, short = {}, {}
    for u in re.findall(r"<loc>([^<]+)</loc>", sitemap):
        if "/en/" in u: continue
        s = u.rstrip("/").rsplit("/", 1)[1]
        full.setdefault(s, u); short.setdefault(core(s), u)
    return full, short


def find(venue, pages):
    s = slug(venue.split(" · ")[0])
    if core(s) in TOO_VAGUE: return None
    return pages[0].get(s) or pages[1].get(core(s))


def read(page):
    """(facilities the venue has, (lat, lon)). Things the page strikes through are not there."""
    starts = [i for i in (page.find("Algemene voorzieningen en -informatie"), page.find("Voorzieningen voor mensen die minder mobiel zijn")) if i > 0]
    have = []
    if starts:
        items = re.findall(r'role="listitem">.*?<span class="leading-6([^"]*)">(.*?)</span>', page[min(starts):min(starts) + 30000], re.S)
        there = {html.unescape(t).strip() for cls, t in items if "line-through" not in cls}
        have = [en for nl, en in WORDS.items() if nl in there]
    m = re.search(r'"(?:latitude|lat)":"?([\d.]+)"?,"(?:longitude|lng|lon)":"?([\d.]+)', page.replace('\\"', '"'))
    return have, (float(m.group(1)), float(m.group(2))) if m else None


def near(a, b):
    return math.hypot((a[0] - b[0]) * 111300, (a[1] - b[1]) * 111300 * math.cos(math.radians(a[0]))) <= FAR


def update(events, today, path=CACHE, fetcher=None):
    """Refresh the file. Returns (venues with something to show, pages read)."""
    import blurbs, venueinfo
    get = fetcher or blurbs.get
    try: known = json.load(open(path))
    except Exception: known = {}
    places = {}
    for e in events:
        v = (e.get("v") or "").split(" · ")[0]
        if v and e.get("la"): places.setdefault(v, (e["la"], e["lo"]))
    old = (today - datetime.timedelta(days=RECHECK)).isoformat()
    sitemap = (get(SITEMAP) or "") if MAX > 0 else ""
    pages = index(sitemap)
    last = lambda v: known.get(v, {}).get("d", "") if known.get(v, {}).get("n") == READS else ""
    todo = sorted(((last(v), v, find(v, pages)) for v in places if last(v) < old), key=lambda x: x[0])
    todo = [x for x in todo if x[2]][:MAX]

    def one(x):
        page = get(x[2])
        if fetcher is None: time.sleep(0.5)
        return x, page
    with cf.ThreadPoolExecutor(3) as ex:
        for (_, v, u), page in ex.map(one, todo):
            if not page: continue
            have, at = read(page)
            ok = at and near(at, places[v])
            facts = {"u": u, "f": have, "h": venueinfo.hours(page), "site": venueinfo.website(page)} if ok else {}
            known[v] = {"d": today.isoformat(), "n": READS, **({k: x for k, x in facts.items() if x} if have or facts.get("h") or facts.get("site") else {})}
    json.dump(dict(sorted(known.items())), open(path, "w"), ensure_ascii=False, indent=0)
    return sum(1 for x in known.values() if x.get("f")), len(todo)


def publish(path, out):
    """The site's copy: only the venues with something to show."""
    known = json.load(open(path))
    json.dump({v: {"u": x["u"], "f": x["f"]} for v, x in known.items() if x.get("f")}, open(out, "w"), ensure_ascii=False, separators=(",", ":"))
