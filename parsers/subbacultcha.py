"""Subbacultcha (subbacultcha.nl/events): its own nights and the partner shows its members get into, experimental music and
art in small rooms (filth, POS, Garage Noord). Amsterdam only. The list has no start times; ticket prices are on the event pages."""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import find_dates
    from _price import clean as clean_price
except ImportError:
    from parsers import _net
    from parsers._dates import find_dates
    from parsers._price import clean as clean_price

URL = "https://subbacultcha.nl/events/"
MAX_PAGES = 25


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def _cards(html):
    for c in BeautifulSoup(html, "html.parser").select("article.events-card"):
        a = c.select_one("h2 a")
        if a: yield a["href"], _t(a), _t(c.select_one(".category")), _t(c.select_one(".date")), _t(c.select_one(".location"))


def fetch(out, today=None):
    html, _ = _net.get(URL)
    cards = list(_cards(html))
    if not cards and "events-card" not in html and "Events" not in html: raise RuntimeError("events page changed")
    pages = {}
    for u, _, _, _, loc in cards[:MAX_PAGES]:
        if "amsterdam" not in loc.lower(): continue
        try: pages[u] = _net.get(u, tries=1)[0]
        except _net.Refused: break
        except RuntimeError: pass
    with open(out, "w") as f: json.dump({"list": html, "pages": pages}, f, ensure_ascii=False)
    return len(cards)


def _facts(html):
    s = BeautifulSoup(html, "html.parser")
    for x in s.select("script, style, nav, footer, article.events-card"): x.decompose()
    body = _t(s)
    m = re.search(r"- [^-€]{2,60}, Amsterdam (.{0,60})", body)
    head, got = (m.group(1) if m else ""), {}
    p = re.search(r"€ ?(\d+(?:[.,]\d\d?)?)", head)
    if p: got["p"] = clean_price(p.group(1))
    elif re.match(r"\s*free\b", head, re.I): got["p"] = "Free"
    h = re.search(r"\b(?:doors?(?: open)?|starts?|time|aanvang)\b:? ?(?:at )?(\d\d?)[:.](\d\d)\b|(?<!\d)(\d\d)[:.](\d\d) ?[-–] ?\d\d[:.]\d\d", body, re.I)
    if h:
        hh, mm = (h.group(1), h.group(2)) if h.group(1) else (h.group(3), h.group(4))
        if int(hh) < 24 and int(mm) < 60: got["h"] = f"{int(hh):02d}:{mm}"
    return got


def parse(text, today):
    data, out = json.loads(text), []
    for u, title, cats, when, loc in _cards(data["list"]):
        venue, _, city = loc.rpartition(",")
        days = find_dates(when, today)
        if city.strip().lower() != "amsterdam" or not days or days[0] < today or "Film" in cats: continue
        e = {"t": title, "d": days[0].isoformat(), "v": venue.strip(), "u": u, "s": "subbacultcha",
             "c": "club" if "Club" in cats else "live" if re.search(r"Music|Sound", cats) else "community"}
        e.update(_facts(data["pages"].get(u, "")) if u in data["pages"] else {})
        out.append(e)
    return out
