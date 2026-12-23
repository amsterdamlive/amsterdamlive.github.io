"""Venues whose own site is out of reach, read from their page on I amsterdam (the city's Uitagenda).

Muziekgebouw, Bijlmer Parktheater, Theater Bellevue and De Kleine Komedie went behind a bot check on 9 Dec 2026;
Melkweg blocks plain requests from GitHub's servers on and off. The venues send their programme to the city's
event database, and I amsterdam shows it openly: each venue page lists the coming productions, and each
production page carries every date (eventDates), the price range, sold out and cancelled flags, and the link to
the show on the venue's own site. One source key per venue (ia_<key>), so a venue that fails keeps its previous
events (see build.py). The I amsterdam listing reader drops shows that run longer than a week; this one does not.
Not everything is in there (tours, school shows and some one-off concerts are often missing), so the events the
venue's own reader kept stay until their date passes, and build.py drops only their copies.
"""
import datetime, json, os, re, subprocess, time

try:
    from _price import clean as clean_price
except ImportError:
    from parsers._price import clean as clean_price

BASE = "https://www.iamsterdam.com"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
HORIZON = 240
# key: (venue page on I amsterdam, venue name as the site shows it, address, the venue's own agenda)
VENUES = {
    "ia_muziekgebouw": ("/uit/agenda/concerten-en-muziek/concerten/muziekgebouw-aan-t-ij", "Muziekgebouw aan 't IJ", "Piet Heinkade 1", "https://www.muziekgebouw.nl/agenda"),
    "ia_bijlmerparktheater": ("/uit/agenda/voorstellingen/theater-en-podiumkunsten/bijlmer-parktheater", "Bijlmer Parktheater", "Anton de Komplein 240", "https://www.bijlmerparktheater.nl/agenda"),
    "ia_bellevue": ("/uit/agenda/voorstellingen/theater-en-podiumkunsten/theater-bellevue", "Theater Bellevue", "Leidsekade 90", "https://www.theaterbellevue.nl/agenda"),
    "ia_kleinekomedie": ("/uit/agenda/voorstellingen/theater-en-podiumkunsten/de-kleine-komedie", "De Kleine Komedie", "Amstel 56-58", "https://www.dekleinekomedie.nl/agenda"),
    "ia_melkweg": ("/uit/agenda/nachtleven/clubbing/melkweg", "Melkweg", "Lijnbaansgracht 234A", "https://www.melkweg.nl/en/agenda/"),
}
SKIP_CATS = {"film", "exhibition"}   # films come from the cinema readers, exhibitions from the museum ones


def _curl(url, out):
    r = subprocess.run(["curl", "-sS", "-L", "--compressed", "-m", "45", "-A", UA, "-o", out, "-w", "%{http_code}", url],
                       capture_output=True, text=True)
    return r.stdout.strip()


def _card_start(p):
    """First date on a listing card ('27', "sep '26", ...) or None."""
    import iamsterdam
    i = 1 if p and p[0] == "t/m" else 0
    if len(p) < i + 2 or not re.fullmatch(r"\d{1,2}", p[i]): return None
    m = re.fullmatch(r"(\w+) '(\d\d)", p[i + 1])
    if not m or m.group(1) not in iamsterdam.MON: return None
    try: return datetime.date(2000 + int(m.group(2)), iamsterdam.MON[m.group(1)], int(p[i]))
    except ValueError: return None


def fetch(dirpath, today=None, keys=None):
    """Venue pages, then every production page on them (one at a time, half a second apart).
    Returns {key: status}. A venue whose page fails gets no folder, so build.py keeps its previous events."""
    import iamsterdam
    today = today or datetime.date.today()
    end = today + datetime.timedelta(days=HORIZON)
    status = {}
    for key, (path, *_rest) in VENUES.items():
        if keys and key not in keys: continue
        d = os.path.join(dirpath, key); os.makedirs(d, exist_ok=True)
        lst = os.path.join(dirpath, key + ".list.html")
        code = _curl(BASE + path, lst)
        cards = iamsterdam.cards(open(lst, errors="ignore").read()) if code == "200" and os.path.exists(lst) else []
        if not cards:
            status[key] = f"error: venue page HTTP {code}, no productions"
            if os.path.exists(lst): os.remove(lst)
            continue
        got = bad = 0
        for href, p, _t in cards:
            st = _card_start(p)
            if not href or (st and st > end): continue
            out = os.path.join(d, href.rstrip("/").rsplit("/", 1)[1] + ".html")
            if _curl(BASE + href, out) == "200": got += 1
            else:
                bad += 1
                if os.path.exists(out): os.remove(out)
            time.sleep(0.5)
        status[key] = f"ok ({got} productions{f', {bad} failed' if bad else ''})"
        if not got:
            os.remove(lst); status[key] = f"error: {bad} production pages failed"
    return status


def load(dirpath, key):
    """{href: html} for one venue, or {} when its fetch failed."""
    d = os.path.join(dirpath, key)
    if not os.path.exists(os.path.join(dirpath, key + ".list.html")) or not os.path.isdir(d): return {}
    path = VENUES[key][0].rsplit("/", 1)[0]
    return {f"{path}/{f[:-5]}": open(os.path.join(d, f), errors="ignore").read() for f in sorted(os.listdir(d)) if f.endswith(".html")}


def _data(html):
    """The production's own data block from the page (the page also carries related events: anchor on eventDates)."""
    s = html.replace('\\"', '"')
    i = s.find('"eventDates":[')
    if i < 0: return None
    out = {}
    try: out["dates"], _ = json.JSONDecoder().raw_decode(s[i + len('"eventDates":'):])
    except ValueError: return None
    before = s[max(0, i - 6000):i]
    pr = re.findall(r'"pricing":\[(.*?)\]', before)
    if pr:
        lo = re.search(r'"rateFrom":(\d+(?:\.\d+)?)', pr[-1]); hi = re.search(r'"rateUntil":(\d+(?:\.\d+)?)', pr[-1])
        out["lo"], out["hi"] = (float(lo.group(1)) if lo else None), (float(hi.group(1)) if hi else None)
        out["free"] = '"freeEntrance":true' in pr[-1]
    after = s[i:i + 8000]
    tm = re.search(r'"freeTags":\[(.*?)\]', after)
    out["tags"] = re.findall(r'"body":"([^"]+)"', tm.group(1)) if tm else []
    fl = re.search(r'"soldOut":(true|false),"cancelled":(true|false)', after)
    out["sold"], out["cancelled"] = (fl.group(1) == "true", fl.group(2) == "true") if fl else (False, False)
    # the show's link on the venue's own site: the urls right after the event's address
    um = re.search(r'"eventAddress":[^{}]{0,200}?"urls":\[(.*?)\]', s)
    links = re.findall(r'"url":"(https?://[^"]+)"', um.group(1)) if um else []
    out["link"] = next((u for u in links if re.search(r"https?://[^/]+/.+", u)), None)
    return out


def _title(html, venue):
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
    t = t.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
    # I amsterdam adds the venue to many titles: 'Stilzitten is voor stoelen (7+) in Bijlmer Parktheater'
    return re.sub(r"\s*[-–]?\s*\b(in|bij|at)\s+(het\s+|de\s+)?%s\s*$" % re.escape(re.sub(r"^(De|Het) ", "", venue)), "", t, flags=re.I).strip()


def _whole(evs):
    """A festival entered as "every day from 08:00" is one run, not a show on each of its days."""
    days = sorted({e["d"] for e in evs})
    if len(days) < 8 or any(e.get("h") not in (None, "08:00") for e in evs): return evs
    first, last = (datetime.date.fromisoformat(x) for x in (days[0], days[-1]))
    if (last - first).days + 1 != len(days): return evs
    return [dict({k: v for k, v in evs[0].items() if k not in ("h", "eh")}, d=days[0], ed=days[-1])]


def parse_venue(key, pages, today):
    """One event per date in the next HORIZON days."""
    import blurbs, iamsterdam
    _path, venue, addr, agenda = VENUES[key]
    end = today + datetime.timedelta(days=HORIZON)
    out = []
    for href, html in pages.items():
        d = _data(html); title = _title(html, venue)
        if not d or not title:
            print(f"  {key}: no dates or title on {href}")
            continue
        if d["cancelled"]: continue
        c = iamsterdam.cat(d["tags"])
        if c in SKIP_CATS: continue
        price = "Free" if d.get("free") else None
        if not price and d.get("lo") is not None:
            lo, hi = d["lo"], d.get("hi")
            price = clean_price(f"{lo:g}-{hi:g}€" if hi and hi > lo else f"{lo:g}€") if (lo or hi) else None
        mine = []
        for dd in d["dates"]:
            try:
                a = datetime.datetime.fromisoformat(dd["from"][:19]); b = datetime.datetime.fromisoformat(dd["until"][:19])
            except (KeyError, ValueError, TypeError): continue
            if not (today <= a.date() <= end): continue
            link = re.sub(r"(melkweg|muziekgebouw)\.nl/nl/agenda/", r"\1.nl/en/agenda/", d["link"] or "")   # both have English pages
            e = {"t": title, "d": a.date().isoformat(), "v": venue, "addr": addr, "u": link or BASE + href, "c": c, "s": key}
            if a.strftime("%H:%M") != "00:00": e["h"] = a.strftime("%H:%M")
            if b > a and b.date() == a.date() and b.strftime("%H:%M") not in ("23:59", e.get("h")): e["eh"] = b.strftime("%H:%M")
            if price: e["p"] = price
            x = blurbs.tidy(blurbs.meta(html))        # the venue's own page often refuses us; this one has the text
            if x: e["x"] = x
            if d["sold"]: e["so"] = True
            if "dutchlanguage" in d["tags"]: e["nl"] = 1
            mine.append(e)
        out += _whole(mine)
    return out
