"""UA Local (www.ualocal.eu): Ukrainian concerts, comedy and theatre on tour. Its Amsterdam page has every date ahead, with
day, hour and place on each card. Most of these evenings are hired halls, so the venue's own site often leaves them out."""
import datetime, re

from bs4 import BeautifulSoup
try: import _net
except ImportError: from parsers import _net

SITE = "https://www.ualocal.eu"
URL = SITE + "/en/events/city/amsterdam"
DAYS = 300
KINDS = {"concert": "live", "film and theatre": "theatre", "children and family": "kids", "exhibition": "exhibition", "party": "club", "sport": "sport", "talk": "talk", "lecture": "talk",
         "workshop": "workshop", "festival": "community", "community": "community"}
WHEN = re.compile(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2} [A-Z][a-z]{2} 20\d\d)$")
HOURS = re.compile(r"^(\d\d:\d\d)(?:\s*[–-]\s*(\d\d:\d\d))?$")
SKIP = re.compile(r"information meeting|webinar|\bcourse\b", re.I)
PLACES = {"RAI Theatre": "RAI Amsterdam", "RAI Theater": "RAI Amsterdam", "De Thomas Kerk": "De Thomas"}


def fetch(out, today=None):
    html, _ = _net.get(URL)
    n = len(BeautifulSoup(html, "html.parser").select('a[href*="/en/event/"]'))
    if n < 1 and not re.search(r"no (?:upcoming )?events", html, re.I): raise RuntimeError("no events on the page")
    with open(out, "w") as f: f.write(re.sub(r"<(script|style)\b.*?</\1>|<img\b[^>]*>", "", html, flags=re.S))
    return n


def parse(html, today):
    out, seen = [], set()
    for a in BeautifulSoup(html, "html.parser").select('a[href*="/en/event/"]'):
        words = [w for w in (re.sub(r"\s+", " ", s).strip() for s in a.stripped_strings) if w and w != "·"]
        at = next((i for i, w in enumerate(words) if WHEN.match(w)), None)
        if at is None or at < 1 or "In person" not in words: continue
        day = datetime.datetime.strptime(WHEN.match(words[at]).group(1), "%d %b %Y").date()
        after = words[at + 1:]
        hours = HOURS.match(after[0]) if after else None
        if hours: after = after[1:]
        title = re.sub(r"\s*(?:—|–|-)\s*(?:in\s+)?Amsterdam(?: solo concert)?$", "", words[at - 1]).strip()
        if len(after) < 2 or after[1] != "Amsterdam" or SKIP.search(title) or not today <= day <= today + datetime.timedelta(days=DAYS): continue
        kind = words[words.index("In person") - 1].lower()
        e = {"t": title, "d": day.isoformat(), "v": PLACES.get(after[0], after[0]), "u": SITE + a["href"], "s": "ualocal", "c": KINDS.get(kind, "other")}
        if re.search(r"\bstand-?up\b|\bcomedy\b", " ".join([title, *after[2:]]), re.I): e["c"] = "comedy"
        if hours:
            e["h"] = hours.group(1)
            if hours.group(2): e["eh"] = hours.group(2)
        if len(after) > 2: e["b"] = after[2]
        k = (e["t"], e["d"], e.get("h"))
        if k not in seen: seen.add(k); out.append(e)
    return out
