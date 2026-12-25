"""Het Concertgebouw, from its own concert agenda (about 390 concerts, 15 a page). Every card gives the exact start,
the end time, the hall, the lowest ticket price and whether it is sold out. Was only covered through I amsterdam."""
import datetime, json, re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
try:
    import _net
    from _price import clean as clean_price
except ImportError:
    from parsers import _net
    from parsers._price import clean as clean_price

SITE = "https://www.concertgebouw.nl"
URL = SITE + "/concerten-en-tickets"
VENUE, ADDR = "Het Koninklijk Concertgebouw Amsterdam", "Concertgebouwplein 10"
MAX_PAGES, DAYS = 40, 365
AMS = ZoneInfo("Europe/Amsterdam")
KIDS = re.compile(r"familieconcert|kinder|peuter|kleuter|baby|\b\d ?\+|jeugd", re.I)
LIVE = re.compile(r"\bjazz|soul|gospel|\bpop\b|tribute|in concert\b|musical|fado|flamenco|singer|ben folds|tony ann|sing-?along|hits\b|film ?muziek|swing|blues|abba|queen\b", re.I)


def _cards(html):
    return BeautifulSoup(html, "html.parser").select('article[data-component="CardEventAndSeries"]')


def fetch(out, today=None):
    pages, seen = [], set()
    for n in range(1, MAX_PAGES + 1):
        try: html, _ = _net.get(URL + (f"?page={n}" if n > 1 else ""))
        except _net.Refused: raise
        except RuntimeError:
            if n == 1: raise
            break
        new = {a["href"] for c in _cards(html) for a in c.select('a[href*="/concerten/"]')} - seen
        if not new: break
        seen |= new
        pages.append("".join(str(c) for c in _cards(html)))
    if len(seen) < 15: raise RuntimeError(f"only {len(seen)} concerts on the page")
    with open(out, "w") as f: json.dump(pages, f, ensure_ascii=False)
    return len(seen)


def parse(text, today):
    out, seen = [], set()
    for c in (c for page in json.loads(text) for c in _cards(page)):
        a, h3, tm = c.select_one('a[href*="/concerten/"]'), c.select_one("h3"), c.select_one("time[datetime]")
        if not a or not h3 or not tm or a["href"] in seen: continue
        seen.add(a["href"])
        start = datetime.datetime.fromisoformat(tm["datetime"].replace("Z", "+00:00")).astimezone(AMS)
        if not today <= start.date() <= today + datetime.timedelta(days=DAYS): continue
        title, body = re.sub(r"\s+", " ", h3.get_text(" ")).strip(), re.sub(r"\s+", " ", c.get_text(" "))
        e = {"t": title, "d": start.date().isoformat(), "h": start.strftime("%H:%M"), "v": VENUE, "addr": ADDR, "u": SITE + a["href"], "s": "concertgebouw",
             "c": "kids" if KIDS.search(title) else "live" if LIVE.search(title) else "classical"}
        hall = re.search(r"\b(?:Grote|Kleine) Zaal\b", body)
        if hall: e["_hall"] = hall[0]                 # the same-day tickets have a price per hall (deals.py)
        ends = re.findall(r"(\d\d)\.(\d\d)", tm.get_text())
        if len(ends) == 2 and ends[1] != ends[0]: e["eh"] = ":".join(ends[1])
        m = re.search(r"(vanaf )?€ ?(\d+(?:,\d\d)?)", body)
        if m: e["p"] = clean_price(m.group(2) + ("+" if m.group(1) else ""))
        elif re.search(r"\bgratis\b", body, re.I): e["p"] = "Free"
        if re.search(r"\buitverkocht\b", body, re.I): e["so"] = 1
        if re.search(r"\b(?:geannuleerd|afgelast)\b", body, re.I): continue
        out.append(e)
    return out
