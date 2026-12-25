"""Same-day ticket deals: a cheap ticket for students or people under 30, sold only on the day itself.

Every full refresh reads the venue's own page about the deal. The price comes from that page and nowhere else: when the
page says something our reader does not recognise, the deal disappears from the site and the log says so. When the page
cannot be opened, the last price stays for KEEP days (deals.json).

An event gets  "dl": {"w": "student" or "u30", "p": "€20", "h": "13:00"}  = who, price, on sale from (on the day of the
event). Only events of the next DAYS days get it, never one that is free or sold out. The page shows it on the day itself,
with "if not sold out", because no venue says openly how many of these tickets are left.
"""
import datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "deals.json")
DAYS, KEEP = 3, 7


def _opera(text):
    """'When a performance isn't sold out, students can purchase a ticket online for just € 20 on the day of the performance starting from 13:00.'"""
    m = re.search(r"students can purchase a ticket online for just € ?(\d+(?:[.,]\d\d)?) on the day of the performance starting from (\d\d)[:.](\d\d)", text)
    return {"": [_euro(m[1]), f"{m[2]}:{m[3]}"]} if m else None


def _concertgebouw(text):
    """'For € 11 (Recital Hall) or € 18 (Main Hall) you can order sprint tickets 4 hours before the start of a concert.'"""
    m = re.search(r"For € ?(\d+(?:[.,]\d\d)?) \(Recital Hall\) or € ?(\d+(?:[.,]\d\d)?) \(Main Hall\) you can order sprint tickets (\d+) hours before the start", text)
    return {"Kleine Zaal": [_euro(m[1]), -int(m[3])], "Grote Zaal": [_euro(m[2]), -int(m[3])]} if m else None


def _euro(x): return "€" + x.replace(".", ",")


# who it is for, the page that says so, its reader, and which events it is about. A reader gives {hall: [price, on sale from]};
# "on sale from" is a time, or minus the number of hours before the start.
DEALS = {
    "operaballet": ("student", "https://www.operaballet.nl/en/program/young-audiences", _opera,
                    lambda e: e.get("v") == "Nationale Opera & Ballet" and e["s"] == "iamsterdam" and e.get("c") in ("music", "classical", "dance", "theatre", "kids")),
    "concertgebouw": ("u30", "https://www.concertgebouw.nl/en/tickets/discounts", _concertgebouw, lambda e: e["s"] == "concertgebouw"),
}


def words(html):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style", "svg"]): x.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" "))


def read(cache, today, get):
    """Today's prices from the venues' pages into the cache."""
    for k, (_, url, reader, _) in DEALS.items():
        try: text = words(get(url))
        except Exception as ex: print(f"  same-day deals: {k} not opened ({str(ex)[:60]})"); continue
        found = reader(text)
        if found: cache[k] = {"halls": found, "seen": today.isoformat()}
        else:
            cache.pop(k, None)
            print(f"  !! same-day deal of {k} not found on its page: taken off the site")
    old = (today - datetime.timedelta(days=KEEP)).isoformat()
    return {k: c for k, c in cache.items() if k in DEALS and c["seen"] > old}


def on_sale(start, when):
    """The time on the day of the event, or None when it cannot be on that day."""
    if isinstance(when, str): return when if not start or start > when else None      # a matinee before the sale opens
    if not start: return None
    mins = int(start[:2]) * 60 + int(start[3:5]) + 60 * when
    return f"{mins // 60:02}:{mins % 60:02}" if mins >= 0 else None


def mark(events, cache, today):
    """Put the deal on the events it is about. Returns how many."""
    last, n = (today + datetime.timedelta(days=DAYS)).isoformat(), 0
    for e in events:
        e.pop("dl", None)
        if e.get("so") or e.get("ed") or e.get("p") == "Free" or not today.isoformat() <= e["d"] <= last: continue
        for k, c in cache.items():
            who, _, _, about = DEALS[k]
            if not about(e): continue
            price, when = c["halls"].get(e.get("_hall", "")) or (None, None)
            at = on_sale(e.get("h"), when) if price else None
            if at: e["dl"] = {"w": who, "p": price, "h": at}; n += 1
    return n


def fill(events, today, path=CACHE, get=None):
    if get is None:
        sys.path.insert(0, os.path.join(HERE, "parsers"))
        import _net
        get = lambda u: _net.get(u)[0]
    try: cache = json.load(open(path))
    except Exception: cache = {}
    cache = read(cache, today, get)
    json.dump(cache, open(path, "w"), ensure_ascii=False, sort_keys=True)
    return mark(events, cache, today)
