"""Queer Kalender (queer-kalender.nl): a volunteer-run calendar of queer events in Amsterdam, from community centres and
sports hours to parties. One page holds every event ahead, with start and end time, venue, address, tags and text.
The title links to the organiser's own page. Every event here gets "qr": 1, the queer label."""
import datetime, re

from bs4 import BeautifulSoup
try:
    import _net
    from _price import from_text as price_from_text
except ImportError:
    from parsers import _net
    from parsers._price import from_text as price_from_text

URL = "https://queer-kalender.nl/en/"
DAYS = 300
# tag on the site -> our type, first match wins
TAGS = [("Talk", "talk"), ("Book club", "talk"), ("Workshop", "workshop"), ("Arts & Crafts", "workshop"), ("Play party", "club"), ("Party", "club"),
        ("Sports", "sport"), ("Theatre", "theatre"), ("Performance", "theatre"), ("Drag", "theatre"), ("Voku", "food"), ("Food", "food"), ("Kink", "club")]
NAMES = {"rita community center": "RITA Community Center", "podium mozaiek": "Podium Mozaïek", "queens head": "The Queen's Head", "the other side": "The Other Side",
         "club church": "Club Church", "café saarein": "Café Saarein"}


def fetch(out, today=None):
    html, _ = _net.get(URL)
    n = html.count('<article class="c-calendar-item')
    if n < 5: raise RuntimeError(f"only {n} events on the page")
    with open(out, "w") as f: f.write(html)
    return n


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def parse(html, today):
    out, seen = [], set()
    for art in BeautifulSoup(html, "html.parser").select("article.c-calendar-item"):
        a, tm = art.select_one("h3 a"), art.select_one("time[datetime]")
        title = _t(art.select_one(".c-calendar-item__title") or art.select_one("h3"))
        if not title or not tm: continue
        start = datetime.datetime.fromisoformat(tm["datetime"])                # local time, with its offset
        if not today <= start.date() <= today + datetime.timedelta(days=DAYS): continue
        where = art.select_one("address")
        name = _t(where.select_one("a")) if where else ""
        parts = [p.strip() for p in _t(where).split(",") if p.strip()]
        if not name: name = parts[0] if len(parts) > 1 else ""
        if parts and parts[-1].lower() != "amsterdam": continue                # Amsterdam only
        host = re.match(r"By .+? @ (.+)$", name)                               # 'By WERQ @ Klup': who organises it, then the place
        name = host.group(1) if host else name
        name = NAMES.get(name.lower(), name)
        text = _t(art.select_one("dialog p"))
        tags = [_t(x) for x in art.select(".c-keyword-list__item")]
        e = {"t": title, "d": start.date().isoformat(), "h": start.strftime("%H:%M"), "v": name or "Amsterdam", "s": "queerkalender", "qr": 1,
             "c": next((c for tag, c in TAGS if tag in tags), "community")}
        if len(parts) == 3: e["addr"] = parts[1]
        page = art.select_one("a.js-share")
        e["u"] = a["href"] if a and a.get("href", "").startswith("http") else "https://queer-kalender.nl" + (page["href"] if page else "/en/")
        if e["h"] == "00:00": del e["h"]
        times = [_t(x) for x in tm.select(".c-calendar-item__date__time")]
        if len(times) == 2 and re.fullmatch(r"\d\d:\d\d", times[1]) and times[1] != times[0]: e["eh"] = times[1]
        price = "Free" if "Free" in tags else price_from_text(text)
        if price: e["p"] = price
        if text: e["b"] = text if len(text) <= 220 else text[:217] + "..."
        if re.search(r"language: ?english|in english|english[- ]spoken", text, re.I): e["en"] = 1
        k = (title, e["d"], e.get("h"))
        if k in seen: continue
        seen.add(k); out.append(e)
    return out
