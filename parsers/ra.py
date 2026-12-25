"""Resident Advisor: Amsterdam listings from RA's public event listing API (JSON, one file per page of 100).

fetch() is called by fetch.py and writes _data/ra/pNNN.json; parse_pages() is called by build.py.
RA times are local Amsterdam time already. Nights that run past midnight keep the start date.
"""
import datetime, html, json, os, re, subprocess, tempfile, time

try:
    from _price import clean as clean_price
except ImportError:
    from parsers._price import clean as clean_price
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lineups
from nights import tidy_sounds

URL = "https://ra.co/graphql"
AREA_AMSTERDAM = 29
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
QUERY = ("query GET_EVENT_LISTINGS($filters: FilterInputDtoInput, $filterOptions: FilterOptionsInputDtoInput, "
         "$page: Int, $pageSize: Int, $sort: SortInputDtoInput) { eventListings(filters: $filters, "
         "filterOptions: $filterOptions, pageSize: $pageSize, page: $page, sort: $sort) { data { id listingDate "
         "event { id title date startTime endTime contentUrl isTicketed cost tickets(queryType: AVAILABLE) { title priceRetail validType } venue { id name area { name } } "
         "artists { name } genres { name } } } totalResults } }")
QUERY_ADDR = QUERY.replace("venue { id name area { name } }", "venue { id name address area { name } }")   # address: for map pins
QUERY_FULL = QUERY_ADDR.replace("artists { name }", "lineup artists { name contentUrl soundcloud website }")   # links and the line-up as the club wrote it
AWAY = re.compile(r"\b(haarlem|alkmaar|beverwijk|hoorn|purmerend|hilversum|utrecht|bloemendaal|zandvoort|ijmuiden)\b", re.I)   # RA's Amsterdam area reaches this far
LIVE = re.compile(r"\b(live|concert|orchestra|choir|recital)\b", re.I)


def _post(payload, out):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f); body = f.name
    try:
        r = subprocess.run(["curl", "-sS", "-m", "60", "-X", "POST", URL, "-H", "Content-Type: application/json",
                            "-H", "Referer: https://ra.co/events/nl/amsterdam", "-A", UA, "--data", "@" + body,
                            "-o", out, "-w", "%{http_code}"], capture_output=True, text=True)
        return r.stdout.strip()
    finally:
        os.remove(body)


def _refused(path):
    try: d = json.load(open(path))
    except Exception: return False
    return bool(d.get("errors")) and not ((d.get("data") or {}).get("eventListings") or {}).get("data")


def fetch(out_dir, today, days=120, page_size=100, max_pages=30):
    """Download the next `days` days of Amsterdam listings, one page per second. Returns the number of listings."""
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir): os.remove(os.path.join(out_dir, f))
    to = today + datetime.timedelta(days=days)
    n, query = 0, QUERY_FULL
    for p in range(1, max_pages + 1):
        payload = {"operationName": "GET_EVENT_LISTINGS", "query": query, "variables": {
            "filters": {"areas": {"eq": AREA_AMSTERDAM},
                        "listingDate": {"gte": today.isoformat() + "T00:00:00.000Z", "lte": to.isoformat() + "T00:00:00.000Z"}},
            "filterOptions": {"genre": True}, "pageSize": page_size, "page": p,
            "sort": {"listingDate": {"order": "ASCENDING"}, "score": {"order": "DESCENDING"},
                     "titleKeyword": {"order": "ASCENDING"}}}}
        out = os.path.join(out_dir, f"p{p:03d}.json")
        code = _post(payload, out)
        for simpler in (QUERY_ADDR, QUERY):         # RA no longer knows one of the extra fields: carry on without them
            if query is simpler or query is QUERY or not _refused(out): continue
            query = payload["query"] = simpler; code = _post(payload, out)
        if code != "200": raise RuntimeError(f"RA returned {code} on page {p}")
        try: items = json.load(open(out))["data"]["eventListings"]["data"]
        except Exception: raise RuntimeError(f"RA page {p} was not valid data")
        if not items: os.remove(out); break
        n += len(items)
        if len(items) < page_size: break
        time.sleep(1.0)
    return n


def own_link(a):
    """A DJ's own SoundCloud, else their website, else their page on RA. Badly typed links on RA are repaired or skipped."""
    sc = a.get("soundcloud") or ""
    while True:
        cut = re.sub(r"^(?:https?:/*|(?:www\.|m\.)?soundcloud\.com/+)", "", sc.strip(), flags=re.I)
        if cut == sc: break
        sc = cut
    sc = re.split(r"[/?#]", sc)[0]
    if re.fullmatch(r"[\w-]{2,60}", sc, re.A) and sc.lower() not in ("discover", "you", "search"): return "https://soundcloud.com/" + sc.lower()
    web = (a.get("website") or "").strip()
    if re.fullmatch(r"https?://(?:[\w-]+\.)+[a-z]{2,}(?:/[\w./~%+-]*)?", web, re.I | re.A): return web
    page = a.get("contentUrl") or ""
    return "https://ra.co" + page if re.fullmatch(r"/dj/[^\s\"'<>]+", page) else ""


def parse_pages(pages, today):
    out, seen = [], set()
    for page in pages:
        try: items = page["data"]["eventListings"]["data"]
        except Exception: continue
        for it in items:
            v = it.get("event") or {}
            if not v.get("title") or v.get("id") in seen: continue
            seen.add(v["id"])
            try:
                start = datetime.datetime.fromisoformat((v.get("startTime") or v["date"])[:19])
            except Exception:
                continue
            if start.date() < today: continue
            title = re.sub(r"\s+", " ", v["title"]).strip()
            ev = {"t": title, "d": start.date().isoformat(), "v": (v.get("venue") or {}).get("name") or "",
                  "u": "https://ra.co" + (v.get("contentUrl") or ""), "c": "music" if LIVE.search(title) else "club", "s": "ra"}
            if v.get("startTime") and start.strftime("%H:%M") != "00:00": ev["h"] = start.strftime("%H:%M")
            try:
                end = datetime.datetime.fromisoformat(v["endTime"][:19]) if v.get("endTime") else None
            except Exception:
                end = None
            if end and "h" in ev and end > start and end - start < datetime.timedelta(hours=24):
                ev["eh"] = end.strftime("%H:%M")
            # RA's own ticket tiers (fees and VAT included) beat the free-text "cost"; group tickets are left out
            tiers = [float(t["priceRetail"]) for t in v.get("tickets") or []
                     if t.get("priceRetail") is not None and t.get("validType", "VALID") == "VALID" and not re.search(r"group|groep|\btable\b|vip", t.get("title") or "", re.I)]
            price = None
            if tiers:
                lo, hi = min(tiers), max(tiers)
                fmt = lambda x: clean_price(f"{x:.2f}".replace(".", ","))
                if hi == 0: price = "Free"
                elif lo == 0: price = "Free to " + fmt(hi)
                else: price = fmt(lo) if hi == lo else "from " + fmt(lo)
            if not price: price = clean_price(v.get("cost"))
            if price: ev["p"] = price
            line = [[re.sub(r"\s*\(\d+\)$", "", re.sub(r"\s+", " ", a["name"]).strip()), own_link(a)] for a in v.get("artists") or [] if (a.get("name") or "").strip()]
            if line: ev["dj"] = line[:40]
            wrote = v.get("lineup") or ""                  # known artists stand in tags; what is left are the names RA has no page for
            if re.search(r"\bplease\b|\blocation\b|\b\d{4} ?[A-Z]{2}\b", wrote, re.I) or len(wrote) > 6000: wrote = ""      # an advert with addresses in it
            wrote = re.sub(r"</artist>([\s\xa0]*[(\[][^()\[\]]*[)\]])?", r"\1\n", re.sub(r"(?<=[\w)\]])[\s\xa0]+(?=<artist)", "\n", wrote))
            told = lineups.in_list(html.unescape(re.sub(r"</?artist[^>]*>", "", wrote)))
            if told and [lineups.key(n) for n in told] != [lineups.key(title)]: ev["_ln"] = told[:60]
            sounds = tidy_sounds(g.get("name") for g in v.get("genres") or [])
            if sounds: ev["g"] = sounds
            artists = [a["name"] for a in v.get("artists") or [] if a.get("name")]
            if artists: ev["b"] = ", ".join(artists[:4])[:120]
            addr = re.sub(r"\s+", " ", (v.get("venue") or {}).get("address") or "").strip(" ,;")
            if AWAY.search(" ".join((addr, ev["v"]))) and not re.search(r"(?i)\bamsterdam\b", addr): continue
            if addr and not re.search(r"(?i)\b(tba|tbc|secret|announced)\b", addr): ev["addr"] = addr
            out.append(ev)
    return out


# ---------- the page of a DJ, by name ----------
FIND = "search(searchTerm: %s, limit: 16, indices: [ARTIST], includeNonLive: false) { id value countryName }"
PAGE = "artist(id: %s) { name contentUrl soundcloud website }"
HOME = "Netherlands"


def _ask(fields):
    """Several questions in one request. Returns {alias: answer}, or None when RA does not answer."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f: out = f.name
    try:
        code = _post({"query": "query { " + " ".join(f"{a}: {q}" for a, q in fields.items()) + " }"}, out)
        d = json.load(open(out)).get("data") if code == "200" else None
        return d if isinstance(d, dict) else None
    except Exception: return None
    finally: os.remove(out)


def the_one(name, hits):
    """The artist with exactly this name. More than one, or a short name from abroad ('Della'): probably somebody else, so nobody."""
    same = [h for h in hits or [] if lineups.key(re.sub(r"\s*\(\d+\)$", "", h.get("value") or "")) == lineups.key(name)]
    here = [h for h in same if h.get("countryName") == HOME]
    if len(here) == 1: return here[0]
    full = len(re.sub(r"^dj ", "", name.lower()).split()) > 1 and len(lineups.key(name)) > 7
    return same[0] if len(same) == 1 and (full or re.search(r"\d\d", name)) else None


def find(names, ten=10, gap=1.0):
    """{name: link or ""} for DJs without a link. Names that could not be asked are left out."""
    out = {}
    for i in range(0, len(names), ten):
        some = names[i:i + ten]
        got = _ask({f"n{k}": FIND % json.dumps(n, ensure_ascii=False) for k, n in enumerate(some)})
        time.sleep(gap)
        if got is None: break
        one = {n: the_one(n, got.get(f"n{k}")) for k, n in enumerate(some)}
        pages = {}
        if any(one.values()):
            pages = _ask({f"n{k}": PAGE % json.dumps(str(one[n]["id"])) for k, n in enumerate(some) if one[n]})
            time.sleep(gap)
            if pages is None: break
        for k, n in enumerate(some): out[n] = own_link(pages.get(f"n{k}") or {})
    return out
