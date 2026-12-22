"""Venues that publish their dates as data: an iCal feed, schema.org events in the page, or WordPress's JSON API.
One reader for all of them. To add a venue with a feed or schema.org events, add a line to SITES (plus its name in
build.py SOURCES); only a new WordPress site needs its own few lines, because each names its date field differently.

Kinds:  ics     iCal feed (The Events Calendar and most calendar plugins)
        jsonld  <script type="application/ld+json"> with Event objects (MusicEvent, ExhibitionEvent, ...)
        heeren  De Heeren van Aemstel: custom WordPress post type, date and hours in "acf"
        geelvinck  Museum Geelvinck: custom WordPress post type, date, price and location in "acf"

Each venue is its own source: a failed fetch keeps that venue's previous events (see build.py).
"""
import datetime, json, os, re, subprocess, time
from html import unescape

try:
    from _price import clean as clean_price, from_text as price_from_text
    from ruigoord import _unfold, _unesc, _stamp
except ImportError:
    from parsers._price import clean as clean_price, from_text as price_from_text
    from parsers.ruigoord import _unfold, _unesc, _stamp

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
SITES = {
    "w139": {"kind": "ics", "url": "https://w139.nl/en/events/?ical=1", "v": "W139", "c": "community"},
    "jantjes": {"kind": "jsonld", "url": "https://jantjesverjaardag.nl/nl/agenda/", "v": "Jantjes Verjaardag", "c": "club"},
    "unknownart": {"kind": "jsonld", "url": "https://www.unknownartgallery.com/whats-on", "v": "UNKnowN Art Gallery", "c": "exhibition"},
    "heeren": {"kind": "heeren", "url": "https://deheerenvanaemstel.nl/wp-json/wp/v2/agendas", "v": "De Heeren van Aemstel", "c": "live"},
    "geelvinck": {"kind": "geelvinck", "url": "https://geelvinck.nl/wp-json/wp/v2/concerten-en-events", "v": "Geelvinck Pianola Museum", "c": "classical"},
}
WP_PAGES = 3          # pages of 100, newest post first: enough to reach every date still to come
DAYS = 240


def _get(url, out):
    r = subprocess.run(["curl", "-sS", "-L", "-m", "60", "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    if r.stdout.strip() != "200":
        raise RuntimeError(f"HTTP {r.stdout.strip()}")
    with open(out, errors="ignore") as f:
        return f.read()


def fetch(path, key):
    """Download one venue into path. Raises when the answer is not what this kind of source looks like."""
    cfg = SITES[key]
    tmp = path + ".part"
    try:
        if cfg["kind"] in ("heeren", "geelvinck"):
            posts = []
            for page in range(1, WP_PAGES + 1):
                batch = json.loads(_get(f"{cfg['url']}?per_page=100&page={page}&_fields=title,link,acf", tmp))
                posts += batch
                if len(batch) < 100: break
                time.sleep(1)
            text, n = json.dumps(posts), len(posts)
        else:
            text = _get(cfg["url"], tmp)
            if cfg["kind"] == "ics":
                if "BEGIN:VCALENDAR" not in text[:200]: raise RuntimeError("not a calendar")
                n = text.count("BEGIN:VEVENT")
            else:
                n = len(_ld_events(text))
        if not n: raise RuntimeError("no events in the answer")
        with open(path, "w") as f:
            f.write(text)
        return n
    finally:
        if os.path.exists(tmp): os.remove(tmp)


def _t(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _short(s):
    s = _t(s)
    return (s[:217] + "...") if len(s) > 220 else s


def _ld_events(html):
    out = []
    def walk(x):
        if isinstance(x, list):
            for y in x: walk(y)
        elif isinstance(x, dict):
            if "Event" in str(x.get("@type")) and x.get("startDate"): out.append(x)
            else: walk(x.get("@graph") or [])
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html, re.S):
        try: walk(json.loads(block))
        except ValueError: pass
    return out


def _window(e, today):
    last = e.get("ed") or e["d"]
    return last >= today.isoformat() and e["d"] <= (today + datetime.timedelta(days=DAYS)).isoformat()


def _ics(cfg, text, today):
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", _unfold(text), re.S):
        f = {}
        for line in block.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                f.setdefault(k.split(";")[0], v)
        d, h = _stamp(f.get("DTSTART", ""))
        ed, eh = _stamp(f.get("DTEND", ""))
        title = _unesc(f.get("SUMMARY", ""))
        if not d or not title: continue
        desc = _unesc(f.get("DESCRIPTION", ""))
        e = {"t": title, "d": d.isoformat(), "u": f.get("URL") or cfg["url"], "c": cfg["c"]}
        low = title.lower()
        long_run = ed and (ed - d).days > 1
        if long_run:
            e["ed"], e["c"] = ed.isoformat(), "exhibition"
        else:
            if h and h != "00:00":
                e["h"] = h
                if eh and eh != h: e["eh"] = eh
            if re.search(r"workshop", low): e["c"] = "workshop"
            elif re.search(r"\btalk\b|lecture|lezing", low): e["c"] = "talk"
        price = price_from_text(desc)
        if price: e["p"] = price
        if re.search(r"in english|in het engels|in engels gehouden", desc, re.I): e["en"] = 1
        if desc: e["b"] = _short(desc)
        yield e


def _door_price(desc):
    """'€ 12,50 online · € 20 aan de deur' -> '€12,50 (door €20)'; 'Gratis entree tot 00:00, daarna € 10' -> 'up to €10'."""
    nums = re.findall(r"€\s*(\d+(?:[.,]\d\d)?)", desc)
    free = re.search(r"gratis entree", desc, re.I)
    if not nums: return "Free" if free else None
    if free: return clean_price(f"0-{nums[0]}")
    if len(nums) == 2 and "aan de deur" in desc:
        a, b = clean_price(nums[0]), clean_price(nums[1])
        if a and b: return f"{a} (door {b})"
    return clean_price(nums[0])


def _jsonld(cfg, text, today):
    for x in _ld_events(text):
        if "Cancel" in str(x.get("eventStatus")) or "Postponed" in str(x.get("eventStatus")): continue
        start, end = str(x.get("startDate")), str(x.get("endDate") or "")
        title = _t(x.get("name"))
        title = re.sub(rf"\s*[·|–-]\s*{re.escape(cfg['v'])}\s*$", "", title, flags=re.I)
        if not title or len(start) < 10: continue
        e = {"t": title, "d": start[:10], "u": x.get("url") or cfg["url"], "c": cfg["c"]}
        if "Exhibition" in str(x.get("@type")):
            e["c"] = "exhibition"
            if end[:10] > start[:10]: e["ed"] = end[:10]
        elif len(start) >= 16:
            e["h"] = start[11:16]
            if len(end) >= 16 and end[11:16] != e["h"]: e["eh"] = end[11:16]
        desc = _t(x.get("description"))
        price = _door_price(desc) or ("Free" if x.get("isAccessibleForFree") is True else None)
        if price: e["p"] = price
        # keep the line-up, drop the ticket part
        about = " · ".join(p for p in desc.split(" · ") if not re.search(r"€|entree", p, re.I))
        if about: e["b"] = _short(about)
        yield e


def _heeren(cfg, text, today):
    for x in json.loads(text):
        a = x.get("acf") or {}
        m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)", str(a.get("datum_ddmmjjjj") or ""))   # named ddmmjjjj, holds yyyymmdd
        title = _t((x.get("title") or {}).get("rendered"))
        if not m or not title: continue
        title = re.sub(r"(?i)^live muziek: band volgt$", "Live music: band to be announced", title)
        e = {"t": title, "d": "-".join(m.groups()), "u": x.get("link") or cfg["url"], "c": cfg["c"]}
        hours = re.findall(r"(\d{1,2})[:.](\d\d)", str(a.get("tijd") or ""))
        if hours:
            e["h"] = f"{int(hours[0][0]):02d}:{hours[0][1]}"
            if len(hours) > 1: e["eh"] = f"{int(hours[1][0]):02d}:{hours[1][1]}"
        yield e


def _in_amsterdam(loc):
    """The museum also programmes concerts in Midwoud, Geldrop and elsewhere: keep Amsterdam addresses only."""
    return bool(re.search(r"\b1[01]\d\d\s?[A-Z]{2}\b", _t(loc.get("post_content")))) or loc.get("post_title") == "Luther Museum"


def _geelvinck(cfg, text, today):
    for x in json.loads(text):
        a = x.get("acf") or {}
        when = str(a.get("datetime") or "")
        title = _t((x.get("title") or {}).get("rendered"))
        locs = [r.get("partnerlocatie") for r in (a.get("partnerlocatie_repeater") or []) if isinstance(r, dict)]
        locs = [l for l in locs if isinstance(l, dict) and _in_amsterdam(l)]
        if len(when) < 16 or not title or not locs: continue
        why = str(a.get("reden_geen_kaartverkoop") or "")
        if re.search(r"geannuleerd|afgelast|cancel", why + " " + title, re.I): continue
        venue = locs[0]["post_title"]
        e = {"t": title, "d": when[:10], "h": when[11:16], "u": x.get("link") or cfg["url"], "c": cfg["c"],
             "v": cfg["v"] if venue == "Pianola Museum" else venue}
        if re.search(r"jazz|soul|tango|flamenco|swing|blues", title, re.I): e["c"] = "live"
        low = str(a.get("minimale_toegangsprijs") or "").strip()
        price = clean_price(low + "+") if low else None      # the lowest of several ticket prices
        if price: e["p"] = price
        if re.search(r"uitverkocht|sold ?out", why, re.I): e["so"] = 1
        intro = a.get("inleiding_voor_concertagenda")
        if intro: e["b"] = _short(intro)
        yield e


KINDS = {"ics": _ics, "jsonld": _jsonld, "heeren": _heeren, "geelvinck": _geelvinck}


def parse(key, text, today):
    cfg, out, seen = SITES[key], [], set()
    for e in KINDS[cfg["kind"]](cfg, text, today):
        e.setdefault("v", cfg["v"])
        e["s"] = key
        k = (e["t"], e["d"], e.get("h"))
        if k in seen or not _window(e, today): continue
        seen.add(k); out.append(e)
    return out
