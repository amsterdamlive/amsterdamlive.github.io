"""Weeknights (weeknights.com): small clubs that sell places at their own evenings: origami, book clubs, language tables, crafts.

The Amsterdam page links the coming events (about 30, five to six weeks ahead); each event page carries schema.org data with
the time, place and price. The pages are read one by one, at the pace _net.py keeps."""
import datetime, json, re

try:
    import _net
    from _price import clean as clean_price
except ImportError:
    from parsers import _net
    from parsers._price import clean as clean_price

URL = "https://weeknights.com/discover"
MAX_PAGES = 60
LD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
KINDS = [(r"book club|conversation|language", "talk"), (r"workshop|making|make your own|origami|pottery|craft", "workshop"), (r"\b(run|running|yoga|tennis|padel|hike)\b", "sport"),
         (r"brunch|dinner|supper|lunch|wine|coffee", "food"), (r"\bparty\b|\brave\b", "club")]


def _blocks(page, kind):
    for raw in LD.findall(page):
        try: x = json.loads(raw)
        except ValueError: continue
        if isinstance(x, dict) and x.get("@type") == kind: yield x


def fetch(out, today=None):
    urls = [i["url"] for x in _blocks(_net.get(URL)[0], "ItemList") for i in x.get("itemListElement") or [] if "/events/" in (i.get("url") or "")]
    if not urls: raise RuntimeError("no events on the page")
    got = []
    for u in dict.fromkeys(urls[:MAX_PAGES]):
        try: got += _blocks(_net.get(u, timeout=30, tries=1)[0], "Event")
        except _net.Refused: raise
        except RuntimeError: continue
    if len(got) < len(urls[:MAX_PAGES]) / 2: raise RuntimeError(f"only {len(got)} of {len(urls)} event pages could be read")
    with open(out, "w") as f: json.dump(got, f)
    return len(got)


def _place(loc):
    """(place, street): the name is often a whole address, or a word that is no place at all."""
    name = _t(loc.get("name"))
    if not name or re.match(r"(amsterdam|coming soon|tba|tbc|tbd|to be)\b[^a-z]*(netherlands)?$", name, re.I): return "Amsterdam", None
    name = re.sub(r"^oba cc amstel$", "OBA CC Amstel", name.split(",")[0].strip(), flags=re.I)
    street = re.sub(r",?\s*(?:Amsterdam|Netherlands|Nederland)\b", "", _t((loc.get("address") or {}).get("streetAddress")))
    if street.lower().startswith(name.lower()): street = street[len(name):].split(",", 1)[-1].strip(" ,-")
    return name, street if re.search(r"\d", street) else None


def _t(s): return re.sub(r"\s+", " ", s or "").strip()


def parse(text, today):
    out, seen = [], set()
    for x in json.loads(text):
        at, end, loc = x.get("startDate") or "", x.get("endDate") or "", x.get("location") or {}
        addr = loc.get("address") or {}
        if at[:10] < today.isoformat() or "Cancelled" in (x.get("eventStatus") or "") or (addr.get("addressLocality") or "").lower() != "amsterdam": continue
        title, club = _t(x.get("name")), _t((x.get("organizer") or {}).get("name"))
        place, street = _place(loc)
        e = {"t": re.sub(rf"\s*\|\s*{re.escape(club.replace(' Amsterdam', ''))}\s*$", "", title) or title, "d": at[:10], "v": place, "u": x["url"], "s": "weeknights",
             "c": next((c for rx, c in KINDS if re.search(rx, title + " " + club, re.I)), "community")}
        if at[11:16]: e["h"] = at[11:16]
        if end[11:16] and (datetime.date.fromisoformat(end[:10]) - datetime.date.fromisoformat(at[:10])).days <= 1: e["eh"] = end[11:16]
        if street: e["addr"] = street
        geo, offer = loc.get("geo") or {}, x.get("offers") or {}
        if isinstance(offer, list): offer = offer[0] if offer else {}
        if geo.get("latitude") and place != "Amsterdam": e["la"], e["lo"] = round(geo["latitude"], 5), round(geo["longitude"], 5)
        if x.get("isAccessibleForFree"): e["p"] = "Free"
        elif offer.get("price") and offer.get("priceCurrency") == "EUR":
            p = clean_price(f"{float(offer['price']):.2f}")
            if p: e["p"] = p
        if "SoldOut" in (offer.get("availability") or ""): e["so"] = 1
        if x.get("inLanguage") == "en": e["en"] = 1
        words = _t(x.get("description"))
        if club and club.lower() not in e["t"].lower(): words = f"By {club}. {words}"
        if words: e["b"] = words if len(words) <= 220 else words[:217].rsplit(" ", 1)[0] + "..."
        k = (e["t"], e["d"], e.get("h"))
        if k not in seen: seen.add(k); out.append(e)
    return out
