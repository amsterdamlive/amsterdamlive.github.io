"""Bimhuis (bimhuis.nl/agenda): jazz and improvised music on the IJ.

The agenda page is server-rendered: one tile per concert with <time dateTime="YYYY-MM-DD">, the start time in a span,
title, a one-line blurb and labels such as "Uitverkocht". Each concert's own page gives the end time ("Einde 22:00")
and prices ("Zitplaats € 25", "Staanplaats € 21", service costs included), so those pages are fetched once
(one per second) for the next DAYS days.
"""
import datetime, os, re, subprocess, time
from html import unescape

try:
    from _price import clean as clean_price
except ImportError:
    from parsers._price import clean as clean_price

BASE = "https://www.bimhuis.nl"
LIST = BASE + "/agenda"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
DAYS = 45
TILE = re.compile(r'<time class="agenda-tile__dates" date[Tt]ime="(\d{4}-\d{2}-\d{2})">[^<]*<span>(\d{1,2}:\d{2})</span></time>'
                  r'<div><a class="agenda-tile__link" href="([^"]+)"><h3[^>]*>(.*?)</h3></a>(?:<p[^>]*>(.*?)</p>)?', re.S)


def _curl(url, out):
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()


def _txt(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _slug(url):
    return url.rstrip("/").rsplit("/", 1)[-1]


def _tiles(html):
    out = []
    for li in html.split('agenda-tile-overview__item')[1:]:
        m = TILE.search(li)
        if not m: continue
        lab = re.search(r'agenda-tile__labels"><div[^>]*>([^<]*)', li)
        out.append({"d": m.group(1), "h": m.group(2).zfill(5), "u": m.group(3), "t": _txt(m.group(4)),
                    "b": _txt(m.group(5)), "label": (lab.group(1) if lab else "").strip()})
    return out


def fetch(dirpath, today=None):
    """The plain page (the first 20 concerts) and the concerts' own pages. The rest of the list: SCROLL in fetch.py."""
    today = today or datetime.date.today()
    os.makedirs(os.path.join(dirpath, "detail"), exist_ok=True)
    path = os.path.join(dirpath, "list.html")
    if _curl(LIST, path) != "200": raise RuntimeError("bimhuis agenda not reachable")
    tiles = _tiles(open(path, errors="ignore").read())
    if not tiles: raise RuntimeError("bimhuis: no concerts on the page (layout change?)")
    limit = (today + datetime.timedelta(days=DAYS)).isoformat()
    for t in tiles:
        if today.isoformat() <= t["d"] <= limit:
            _curl(t["u"], os.path.join(dirpath, "detail", _slug(t["u"]) + ".html"))
            time.sleep(1)
    return len(tiles)


def _detail(html):
    x = _txt(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S))
    eh = re.search(r"Einde\s+(\d{1,2}:\d{2})", x)
    prices = [float(p.replace(",", ".")) for p in re.findall(r"(?:Zitplaats|Staanplaats|Ticket|Entree|Kaart)\w*\s*€\s*(\d+(?:[.,]\d{1,2})?)", x)]
    p = None
    if prices:
        lo, hi = min(prices), max(prices)
        p = clean_price(f"{lo:g}")
        if p and hi > lo: p = "from " + p
    elif re.search(r"\bgratis\b|\bfree entrance\b|vrije toegang", x, re.I):
        p = "Free"
    return (eh.group(1).zfill(5) if eh else None), p


def parse_pages(list_html, details, today):
    out, seen = [], set()
    for t in _tiles(list_html):
        if t["d"] < today.isoformat() or not t["t"]: continue
        if re.search(r"geannuleerd|afgelast|cancel", t["label"] + " " + t["t"], re.I): continue
        k = (t["t"], t["d"], t["h"])
        if k in seen: continue
        seen.add(k)
        e = {"t": t["t"], "d": t["d"], "h": t["h"], "v": "Bimhuis", "u": t["u"], "c": "music", "s": "bimhuis"}
        det = details.get(_slug(t["u"]))
        if det:
            eh, p = _detail(det)
            if eh and eh != t["h"]: e["eh"] = eh
            if p: e["p"] = p
        if re.search(r"uitverkocht|sold out", t["label"], re.I): e["so"] = 1
        if t["b"]: e["b"] = t["b"][:220]
        out.append(e)
    return out


def load(dirpath):
    lp = os.path.join(dirpath, "list.html")
    lh = open(lp, errors="ignore").read() if os.path.exists(lp) else ""
    more = os.path.join(dirpath, "more.html")         # the whole list: fetch.py scrolls down in a browser, as the plain page stops after 20 concerts
    if os.path.exists(more): lh += open(more, errors="ignore").read()
    dd = os.path.join(dirpath, "detail")
    det = {f[:-5]: open(os.path.join(dd, f), errors="ignore").read() for f in os.listdir(dd) if f.endswith(".html")} if os.path.isdir(dd) else {}
    return lh, det
