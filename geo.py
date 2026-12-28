"""Venue locations and Amsterdam districts.

venues.json is the cache: {venue name: {"lat":..,"lon":..,"area":..,"q":"how it was found"}}
or {"skip": true} for names that can't be placed (e.g. "Various locations").
New names are looked up with Photon (photon.komoot.io, OpenStreetMap data), at most
MAX_LOOKUPS per run and one request per second. A found place is never looked up again; to
correct one by hand, add it under "venues" in fixes.json. A name that could not be placed and
has not been on the agenda for 30 days is forgotten.
"""
import datetime, difflib, json, os, re, subprocess, time, unicodedata, urllib.parse
import reading, saved

HERE = os.path.dirname(os.path.abspath(__file__))
VENUES = os.path.join(HERE, "venues.json")
DISTRICTS = json.load(open(os.path.join(HERE, "districts.json")))
BBOX = (4.72, 52.27, 5.08, 52.43)  # lon/lat box around Amsterdam
MAX_LOOKUPS = 120
AREA_NAMES = {"Westpoort": "West", "Weesp": "Weesp"}
# I amsterdam / offbeat neighbourhood tags -> district, used when there are no coordinates
TAG_AREAS = {"centrum": "Centrum", "citycentre": "Centrum", "noord": "Noord", "zuid": "Zuid", "south": "Zuid",
             "west": "West", "oost": "Oost", "nieuwwest": "Nieuw-West", "zuidoost": "Zuidoost",
             "amsterdam-centrum": "Centrum", "amsterdam-noord": "Noord", "amsterdam-zuid": "Zuid",
             "amsterdam-west": "West", "amsterdam-oost": "Oost", "amsterdam-nieuw-west": "Nieuw-West",
             "amsterdam-zuidoost": "Zuidoost", "jordaan": "Centrum", "de pijp": "Zuid", "depijp": "Zuid"}
SKIP = re.compile(r"(?i)(^stations? |^protest|^stilte|^landelijke|^explore the|, zaandam|diverse locaties|various locations|online|livestream|^amsterdam( \(various\))?$|op locatie|\btba\b|\bn\.?n\.?b\b)")

# Free-text places that name a well-known spot: what to look up instead
SPOTS = [(re.compile(rx, re.I), q) for rx, q in [
    (r"\blieverdje\b|\bspui(?:plein)?\b", "Spui"), (r"\bde dam\b|(?<![\w-])Dam(?:plein)?(?![\w-]| *\d)", "Dam"), (r"roeterseiland", "Roetersstraat 11"),
    (r"^vu\b|vrije universiteit", "De Boelelaan 1105"), (r"^stadhuis\b|stopera|\bamstel ?1\b", (52.36768, 4.90252)), (r"\bplein\s*['‘’]?40", "Plein '40-'45"),
    (r"\b(?:amsterdam centraal|centraal station|central station|^station amsterdam(?: cs)?$)\b", "Stationsplein")]]
STREET = re.compile(r"\b([A-ZÀ-Ý][\w'’-]*(?: (?:van|de|den|der|het|[A-ZÀ-Ý][\w'’-]*)){0,3}(?:(?:straat|weg|laan|kade|gracht|dijk|pad) \d+[a-z]?|(?:plein|markt)))\b")      # a street alone is too long for a pin

# Pages of agendas that give the address of the place, often with its exact spot. Used for venues we could not find, and to
# check a pin that was only found by name (on 24 Dec 2026 about 1 in 10 of those pointed at another place with a similar name).
PAGES = re.compile(r"^https://www\.(?:iamsterdam\.com/|jamr\.live/event/|qmeet\.nl/in/)")
PAGES_MAX, PAGES_AGAIN = int(os.environ.get("PLACE_PAGES_MAX", "90")), 90     # pages per run; days before a page is asked again
WEAK = re.compile(r"^(?:(?:own )?name|text|street|not found)")          # a guess, which a real address or spot may replace


def _inside(lon, lat, ring):
    c = False; j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi: c = not c
        j = i
    return c

def area_of(lat, lon):
    for d in DISTRICTS:
        for poly in d["polys"]:
            if _inside(lon, lat, poly[0]) and not any(_inside(lon, lat, h) for h in poly[1:]):
                return AREA_NAMES.get(d["name"], d["name"])
    return None

def base_name(v):
    return re.split(r"\s+·\s+", v)[0].strip()

def _norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]{3,}", s)) - {"amsterdam", "the", "het", "theater", "zaal"}

# words that say what a place is, not which one: "Club Royal" is not any other club
KIND = {"club", "cafe", "eetcafe", "bar", "restaurant", "gallery", "galerie", "art", "museum", "studio", "studios", "hotel", "cinema", "bioscoop", "kerk", "huis", "buurthuis",
        "buurtkamer", "buurtcentrum", "house", "place", "podium", "station", "schip", "boot", "van", "aan", "and", "voor", "oba", "weesp", "amstelveen", "noord", "oost", "zuid", "west",
        "zuidoost", "centrum", "stichting", "vereniging", "school", "sporthal", "social", "grand"}
def _own(s):
    """The words of a name that tell it apart; all its words when it has no others ("Amsterdam Museum")."""
    return _norm(s) - KIND or _norm(s)

def clashes(venues, names):
    """Names on one and the same spot that share no word of their own ("Club Noir" and "Club Royal"): found by the word "club" alone."""
    spots = {}
    for n in names:
        v = venues.get(n) or {}
        if v.get("q") == "name": spots.setdefault((v["lat"], v["lon"]), []).append(n)
    return [n for group in spots.values() for n in group if any(not _own(n) & _own(o) for o in group)]

def _photon(q):
    url = "https://photon.komoot.io/api/?" + urllib.parse.urlencode({"q": q, "limit": 3, "bbox": ",".join(map(str, BBOX))})
    for attempt in range(3):                          # Photon sometimes resets the connection: try again after a pause
        r = subprocess.run(["curl", "-sS", "-m", "20", "-A", "amsterdam-agenda (hobby site)", url], capture_output=True, text=True)
        try: return json.loads(r.stdout).get("features", [])
        except Exception: time.sleep(3 * (attempt + 1))
    return []

ADDR = re.compile(r"^[A-Za-zÀ-ÿ][\w.'’ \-]*? \d+[\w\-]*(?: ?[A-Za-z]{1,2})?$")

def _segments(name):
    """Free-text places ('Lineausstraat 112, vlakbij Jumbo', 'Spui, bij het Lieverdje'): the parts worth trying, street + number first."""
    parts = [re.sub(r"\s*\(.*$", "", p).strip(" -*") for p in re.split(r",|\s/\s", name)]
    parts = [p for p in parts if 3 <= len(p) <= 60 and not re.match(r"(?i)^(amsterdam|nl|bij|vlakbij|nabij)\b", p)]
    return sorted(dict.fromkeys(parts), key=lambda p: 0 if ADDR.match(p) else 1)[:2]

def _try(q, want, need_name):
    for f in _photon(q):
        lon, lat = f["geometry"]["coordinates"]; time.sleep(0)
        if not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]): continue
        p = f["properties"]
        if need_name and not (want & _norm(p.get("name", "") + " " + p.get("street", ""))): continue
        return {"lat": round(lat, 5), "lon": round(lon, 5)}
    return None

def _same_street(addr, p):
    """Is this the street that was asked for? Photon gives the nearest thing it knows: 'Amstel 1' came back in the Amstelkade."""
    flat = lambda x: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", x.lower()).encode("ascii", "ignore").decode())
    want = flat(re.split(r"\s\d", addr.split(",")[0].strip())[0])
    for got in (flat(p.get("street") or ""), flat(p.get("name") or "")):
        if got and (difflib.SequenceMatcher(None, want, got).ratio() >= 0.8 or min(len(want), len(got)) >= 7 and (want in got or got in want)): return True
    return False

def _same_number(addr, p):
    """The house number itself, not just somewhere in the street: the Jan van Galenstraat is 2 km long."""
    want = re.search(r"\s(\d+)", addr)
    return bool(want) and want.group(1) in re.findall(r"\d+", f"{p.get('housenumber') or ''} {p.get('name') or ''}")

def lookup(name, addr=None, text_only=False, only_addr=False):
    """Return {"lat","lon","q"} or None. Prefer an address when the source gave one."""
    tries = []
    if addr: tries.append(("addr", f"{addr}, Amsterdam", None))
    if not only_addr: tries.append(("name", f"{name} Amsterdam", None))
    want = _own(name)
    for how, q, _ in ([] if text_only else tries):
        feats = _photon(q); time.sleep(1.1)
        street = None
        for f in feats:
            lon, lat = f["geometry"]["coordinates"]
            if not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]): continue
            p = f["properties"]
            if how == "name":
                # only accept a place whose own name shares a real word with the venue name
                if not want or not (want & _norm(p.get("name", ""))): continue
            elif re.search(r"\d", addr):
                if not _same_street(addr, p): continue
                if not _same_number(addr, p): street = street or {"lat": round(lat, 5), "lon": round(lon, 5), "q": "street"}; continue
            return {"lat": round(lat, 5), "lon": round(lon, 5), "q": "own name" if how == "name" else how}
        if street: return street
    if only_addr: return None
    for seg in _segments(name):                       # last try: the street and number, or the place name, from free text
        hit = _try(f"{seg} Amsterdam", _own(seg), True); time.sleep(1.1)
        if hit: hit["q"] = "text"; return hit
    return None

def _in_box(lat, lon):
    return BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]

def place_on_page(html):
    """(pin or None, street and number or None) from the hidden event data of an agenda page: the first address on it is the event's own."""
    m = re.search(r'"streetAddress"\s*:\s*"([^"]{4,80})"', html)
    if not m: return None, None
    street = re.sub(r"\b(\d+\w*) \1$", r"\1", re.sub(r"\s*\(.*$", "", m.group(1)).strip())      # 'Da Costakade 160 160'
    near = html[max(0, m.start() - 500):m.end() + 600]
    pc = re.search(r'"postalCode"\s*:\s*"\s*(\d{4})', near)
    if not re.search(r"\d", street) or pc and not 1000 <= int(pc.group(1)) <= 1109: return None, None      # no number, or outside Amsterdam
    la, lo = (re.search(rf'"{k}"\s*:\s*"?(-?\d+\.\d{{3,}})', near) for k in ("latitude", "longitude"))
    if la and lo and _in_box(float(la.group(1)), float(lo.group(1))): return {"lat": round(float(la.group(1)), 5), "lon": round(float(lo.group(1)), 5)}, street
    return None, street

def ask_pages(urls, get=None):
    """{venue: (pin, street)} from one agenda page per venue, one request at a time per site."""
    import concurrent.futures as cf, sys
    from urllib.parse import urlsplit
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import _net
    get = get or (lambda u: reading.page(u, lambda: _net.get(u, timeout=25, tries=1)[0]))
    sites, out, until = {}, {}, reading.end("pin pages")
    for n, u in list(urls.items())[:PAGES_MAX]: sites.setdefault(urlsplit(u).netloc, []).append((n, u))
    def one(todo):
        for n, u in todo:
            if reading.over(until): return
            try: out[n] = place_on_page(get(u))
            except _net.Refused: return
            except Exception: continue
    if sites:
        with cf.ThreadPoolExecutor(len(sites)) as ex: list(ex.map(one, sites.values()))
    return out

def load():
    try: v = json.load(open(VENUES))
    except Exception: v = {}
    return {**v, **saved.fixes("venues")}

def save(v):
    json.dump(dict(sorted(v.items())), open(VENUES, "w"), ensure_ascii=False, indent=0)

def enrich(events):
    """Add lat/lon/area ('la','lo','ar') to events in place; look up unknown venues.
    Best first: a correction by hand, the exact spot a source gives ("pin"), its address, the place's name, a street in free text."""
    venues = load(); looked = 0
    today = datetime.date.today()
    by_hand = saved.fixes("addresses")
    addr_hint, pin_hint, page, count = {}, {}, {}, {}
    for e in events:
        n = base_name(e.get("v") or "")
        if not n: continue
        count[n] = count.get(n, 0) + 1
        if e.get("addr"): addr_hint.setdefault(n, e["addr"])
        if e.get("pin") and _in_box(*e["pin"]) and not SKIP.search(n): pin_hint.setdefault(n, e["pin"])
        for u in (e.get("u") or "", e.get("_j") or ""):
            if PAGES.match(u): page.setdefault(n, u)
    addr_hint.update({n: a for n, a in by_hand.items() if n in count})
    no_pin = {n for n, v in saved.fixes("venues").items() if v.get("skip")}        # said by hand: no pin, so nothing to look up
    names = sorted(count.keys() - no_pin, key=lambda n: (-count[n], n))
    weak = lambda v: not v or bool(WEAK.match(v.get("q") or "")) or v.get("skip")
    def pin(n, at, q): venues[n] = {"lat": round(at[0], 5), "lon": round(at[1], 5), "q": q, "area": area_of(at[0], at[1])}
    for n in clashes(venues, names): del venues[n]          # looked up again below, by a word of their own
    for n in names:
        if n in pin_hint and weak(venues.get(n)): pin(n, pin_hint[n], "pin of the source")
    fresh = lambda v: (v or {}).get("pg", "") > (today - datetime.timedelta(days=PAGES_AGAIN)).isoformat()
    ask = {n: page[n] for n in names if n in page and weak(venues.get(n)) and not SKIP.search(n) and n not in by_hand and not fresh(venues.get(n))}
    ask = dict(sorted(ask.items(), key=lambda x: bool((venues.get(x[0]) or {}).get("lat"))))        # places without a pin first
    for n, (at, street) in ask_pages(ask).items():
        if at: pin(n, (at["lat"], at["lon"]), "pin on an agenda page")
        else:
            venues.setdefault(n, {"skip": True, "q": "not found"})["pg"] = today.isoformat()
            if street: addr_hint[n] = street
    until = reading.end("pins")
    for n in sorted(names, key=lambda n: (n not in by_hand, bool((venues.get(n) or {}).get("lat")))):        # put right by hand first, then places without a pin, then the second look at a guess
        old = venues.get(n)
        hint = addr_hint.get(n) if re.search(r"\d", addr_hint.get(n) or "") or n in by_hand else None
        known = bool(old and old.get("lat"))
        if known and not (hint and (weak(old) or n in by_hand) and old.get("ad") != hint): continue                   # a pin found by name, or an address put right by hand: once more
        spot = next((q for rx, q in SPOTS if rx.search(n)), None) if not known else None
        street = STREET.search(n) if not known else None
        extra = spot or (street and street.group(1))
        tried = (old or {}).get("q") == "not found (text)"
        if old and not known and not hint and tried and (not extra or old.get("ex") == extra or old.get("ex") == list(extra)): continue    # nothing new to try
        if old and not known and hint and old.get("ad") == hint: continue
        if SKIP.search(n) and not (hint or extra): venues[n] = {"skip": True}; continue
        if looked >= MAX_LOOKUPS or reading.over(until): break
        looked += 1
        if known:
            hit = lookup(n, hint, only_addr=True)
            if hit: hit["area"] = area_of(hit["lat"], hit["lon"]); venues[n] = {**hit, "ad": hint}
            else: old["ad"] = hint
            continue
        hit = None if SKIP.search(n) else lookup(n, hint or addr_hint.get(n), text_only=bool(old) and not hint)
        if not hit and isinstance(extra, tuple): hit = {"lat": extra[0], "lon": extra[1], "q": "text"}
        if not hit and extra:
            hit = lookup(n, extra, only_addr=True)
            if hit: hit["q"] = "text"
        if hit: hit["area"] = area_of(hit["lat"], hit["lon"]); venues[n] = hit
        else: venues[n] = {"skip": True, "q": "not found (text)", **({"ad": hint} if hint else {}), **({"ex": extra} if extra else {}), **({"pg": old["pg"]} if old and old.get("pg") else {})}
    now = datetime.date.today()
    old = (now - datetime.timedelta(days=30)).isoformat()
    for n, v in list(venues.items()):
        if v.get("skip"):
            if n in names: v["used"] = now.isoformat()
            elif v.setdefault("used", now.isoformat()) < old: del venues[n]
    save(venues)
    for e in events:
        info = venues.get(base_name(e.get("v", "")), {})
        if info.get("lat"):
            e["la"], e["lo"] = info["lat"], info["lon"]
            if info.get("area"): e["ar"] = info["area"]
        elif e.get("pin") and _in_box(*e["pin"]):           # no place by that name ("Amsterdam"), but this one event says where it is
            e["la"], e["lo"] = e["pin"]
            if area_of(*e["pin"]): e["ar"] = area_of(*e["pin"])
        if "ar" not in e:
            for t in e.pop("tags", []) or []:
                if t in TAG_AREAS: e["ar"] = TAG_AREAS[t]; break
        e.pop("tags", None); e.pop("addr", None); e.pop("pin", None)
    return looked
