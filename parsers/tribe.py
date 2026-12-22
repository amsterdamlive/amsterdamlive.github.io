"""Venues that publish their agenda with The Events Calendar for WordPress, read through its public events API
(/wp-json/tribe/events/v1/events). The API gives title, start and end time in the venue's own time zone, price,
venue name and link, so no page scraping is needed. Add a site to SITES to add a venue.

Each entry: key (source id), base URL, default category, default venue name, and a category rule.
"""
import datetime, json, os, re, subprocess, time
from html import unescape

try:
    from _price import clean as clean_price
except ImportError:
    from parsers._price import clean as clean_price

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
SITES = {
    "comedycafe": {"base": "https://www.comedycafe.nl", "c": "comedy", "v": "Comedy Café Amsterdam", "name": "Comedy Café Amsterdam"},
    "maloemelo": {"base": "https://www.maloemelo.com", "c": "live", "v": "Maloe Melo", "name": "Maloe Melo"},
    # Plantage Dok: artist-run former squat near Artis; Thursday Dok Nights (vegan dinner plus art, music or film) and
    # one-off concerts, workshops and festivals. Its halls (Dokhuis, Dokzaal) are shown as Plantage Dok.
    # de Brug: the neighbourhood paper for Oost. Its agenda also lists a few Muiden events, which are left out.
    "debrug": {"base": "https://debrugkrant.nl", "c": "community", "v": "Amsterdam Oost", "name": "de Brug", "skip_city": r"muiden"},
    "plantagedok": {"base": "https://plantagedok.nl", "c": "community", "v": "Plantage Dok", "name": "Plantage Dok", "own": r"dok|plantage"},
}
MAX_PAGES = 4
NL = set("de het een en van voor met over wat hoe jouw je jij niet ook maar naar bij zijn wordt worden deze dit die onze avond tijd beste komen jouw maken grappen".split())
DAYS = 75


def _curl(url, out):
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()


def fetch(dirpath, keys=None, today=None):
    today = today or datetime.date.today()
    os.makedirs(dirpath, exist_ok=True)
    got = {}
    for k, cfg in SITES.items():
        if keys and k not in keys: continue
        evs = []
        end = (today + datetime.timedelta(days=DAYS)).isoformat()
        for page in range(1, MAX_PAGES + 1):
            url = f"{cfg['base']}/wp-json/tribe/events/v1/events?per_page=50&page={page}&start_date={today.isoformat()}&end_date={end}"
            tmp = os.path.join(dirpath, f"{k}_{page}.json")
            if _curl(url, tmp) != "200": break
            try: d = json.load(open(tmp))
            except ValueError: break
            evs += d.get("events") or []
            if page >= int(d.get("total_pages") or 1): break
            time.sleep(1)
        json.dump(evs, open(os.path.join(dirpath, f"{k}.json"), "w"))
        for f in os.listdir(dirpath):
            if re.match(rf"{k}_\d+\.json$", f): os.remove(os.path.join(dirpath, f))
        got[k] = len(evs)
    if not any(got.values()): raise RuntimeError("no events from any Events Calendar site")
    return sum(got.values())


def _t(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _cat(k, title, cats):
    s = (title + " " + " ".join(cats)).lower()
    base = SITES[k]["c"]
    if base == "comedy":
        if re.search(r"workshop|class|cursus", s): return "class"
        return "comedy"
    if re.search(r"\bjam\b|jamsess", s): return "live"
    if base == "community":
        if re.search(r"workshop|cursus|\bclass\b", s): return "class"
        if re.search(r"concert|live music|livemuziek|\bjazz\b|\bband\b|improvis", s): return "live"
        if re.search(r"dinner|diner|\beten\b|kitchen|keuken|soup|soep", s): return "food"
    return base


def parse_pages(data, details, today):
    out, seen = [], set()
    for k, evs in data.items():
        cfg = SITES[k]
        for e in evs:
            title = _t(e.get("title"))
            st = e.get("start_date") or ""
            if not title or len(st) < 16: continue
            d, h = st[:10], st[11:16]
            vd = e.get("venue") if isinstance(e.get("venue"), dict) else {}
            if cfg.get("skip_city") and re.search(cfg["skip_city"], f"{vd.get('city')} {vd.get('venue')}", re.I): continue
            if d < today.isoformat(): continue
            if re.search(r"cancel+ed|geannuleerd|afgelast", title, re.I): continue
            ven = _t((e.get("venue") or {}).get("venue") if isinstance(e.get("venue"), dict) else "") or cfg["v"]
            if re.search(r"comedy cafe|maloe", ven, re.I) or not ven or re.search(cfg.get("own", "^$"), ven, re.I): ven = cfg["v"]
            so = bool(re.search(r"\[?sold out\]?|uitverkocht", title, re.I))
            title = re.sub(r"\s*\[(?:sold out|uitverkocht)\]\s*", " ", title, flags=re.I).strip()
            cats = [c.get("name", "") for c in (e.get("categories") or []) if isinstance(c, dict)]
            ev = {"t": title, "d": d, "h": h if not e.get("all_day") else None, "v": ven, "u": e.get("url") or cfg["base"],
                  "c": _cat(k, title, cats), "s": k}
            if not ev["h"]: ev.pop("h")
            en = e.get("end_date") or ""
            if len(en) >= 16 and en[:10] in (d, (datetime.date.fromisoformat(d) + datetime.timedelta(days=1)).isoformat()) and en[11:16] != h:
                ev["eh"] = en[11:16]
            cost = (e.get("cost") or "").replace("€", "").strip()
            if cost:
                p = clean_price(cost.split("–")[0].split("-")[0].strip())
                if p: ev["p"] = p
            if so: ev["so"] = 1
            ex = _t(e.get("excerpt") or e.get("description") or "").lstrip("@ ")
            words = re.findall(r"[a-zà-ÿ]+", (title + " " + ex).lower())
            dutch = words and sum(w in NL for w in words) / len(words) > 0.12
            if cfg["c"] in ("live", "club"): pass   # music: language does not matter
            elif not re.search(r"\((?:en|eng|english)\)|english", title, re.I) and (dutch or re.search(r"\((?:nl|dutch)\)|nederlandstalig", title, re.I)):
                ev["nl"] = 1
            elif not dutch: ev["en"] = 1     # English listing: build.py keeps it unmarked
            if ex: ev["b"] = ex[:220]
            key = (title, d, h)
            if key in seen: continue
            seen.add(key); out.append(ev)
    return out


def load(dirpath):
    data = {}
    for k in SITES:
        p = os.path.join(dirpath, f"{k}.json")
        if os.path.exists(p):
            try: data[k] = json.load(open(p))
            except ValueError: pass
    return data, {}
