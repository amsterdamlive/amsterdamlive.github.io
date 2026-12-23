"""qMeet (qmeet.nl): queer events in the Netherlands, put together by hand. Reads the Amsterdam list, 50 events a page:
title, tags, date, start time, place and a line of text. Films are left out (the cinemas are read directly).
The list is of queer interest in the wide sense (also a musical or a singer at a big venue), so only events whose tags,
place or text say so get "qr": 1, the queer label."""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _price import from_text as price_from_text
except ImportError:
    from parsers import _net
    from parsers._price import from_text as price_from_text

URL = "https://www.qmeet.nl/events/amsterdam"
DAYS, MAX_PAGES = 300, 8
# tag on the site -> our type, first match wins
TAGS = [("exhibition", "exhibition"), ("comedy", "comedy"), ("theater", "theatre"), ("drag", "theatre"), ("workshop", "workshop"), ("lecture", "talk"), ("talk", "talk"),
        ("sport", "sport"), ("party", "club"), ("club", "club"), ("fetish", "club"), ("kink", "club"), ("concert", "live"), ("music", "live"), ("dance", "club"), ("food", "food")]
QUEER = re.compile(r"\b(queer|gay|lesb\w*|lgbt\w*|lhbt\w*|trans\w{0,6}|drag|dyke\w*|homo\w*|bisexual|non-?binary|pride|fetish\w*|roze|flinta|sapphic|church|klup|trut|prik|saarein)\b", re.I)
WHEN = re.compile(r"(\d\d)-(\d\d)-(\d{4})(?:,\s*(\d\d:\d\d))?\s*,\s*(.+)$")


def fetch(out, today=None):
    pages = []
    for n in range(1, MAX_PAGES + 1):
        html, _ = _net.get(URL + (f"?city=amsterdam&page={n}" if n > 1 else ""))
        pages.append(html)
        if f"page={n + 1}#" not in html: break
    n = sum(p.count('<article class="post') for p in pages)
    if n < 5: raise RuntimeError(f"only {n} events on the page")
    with open(out, "w") as f: json.dump(pages, f)
    return n


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def parse(text, today):
    out, seen = [], set()
    for html in json.loads(text):
        for art in BeautifulSoup(html, "html.parser").select("article.post"):
            a, when = art.select_one("h4 a[href]"), WHEN.search(_t(art.select_one(".icon-calendar + i") or art.select_one("i i")))
            if not a or not when: continue
            dd, mm, yy, h, where = when.groups()
            d = datetime.date(int(yy), int(mm), int(dd))
            if not today <= d <= today + datetime.timedelta(days=DAYS): continue
            parts = [p.strip() for p in where.split(",") if p.strip()]
            if parts[-1].lower() != "amsterdam": continue
            tags = (art.get("data-tags") or "").lower()
            if re.search(r"\b(film|movie|cinema)", tags): continue
            e = {"t": _t(a), "d": d.isoformat(), "v": parts[0] if len(parts) > 1 else "Amsterdam", "s": "qmeet",
                 "c": next((c for tag, c in TAGS if tag in tags), "community"), "u": "https://www.qmeet.nl" + a["href"]}
            if h and h != "00:00": e["h"] = h
            if e["c"] == "club" and "music" in tags and "06:00" < (h or "") < "22:00": e["c"] = "live"      # an evening show, not a night
            blurb = _t(art.select_one("p.card-text"))
            if QUEER.search(" ".join((e["t"], tags, parts[0], blurb))): e["qr"] = 1
            if blurb: e["b"] = blurb if len(blurb) <= 220 else blurb[:217] + "..."
            price = price_from_text(blurb)
            if price: e["p"] = price
            k = (e["t"], e["d"], h)
            if k in seen: continue
            seen.add(k); out.append(e)
    return out
