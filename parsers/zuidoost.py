"""Zuidoost.nl, the agenda of Amsterdam Zuidoost: Bijlmer Parktheater (whose own site refuses our refresh), the festivals in the
Nelson Mandelapark and at the Gaasperplas, and what small places like The Extra Mile and The Open Space send in.

The agenda page shows four events and loads the rest by script; the site's own WordPress list has them all. Day, hours and place
are on the event's page: "9 januari - 10 januari 2027 / 20:00 - 21:00" and "Bijlmer Parktheater / Anton de Komplein 240 / ...".
"""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import MONTHS
except ImportError:
    from parsers import _net
    from parsers._dates import MONTHS

SITE = "https://zuidoost.nl"
LISTS = ("evenement", "zo_event")          # sent in by the venues, and picked by the site itself
OLD = 150                                  # days since the last change: such a post is about something that has been
DATE = re.compile(r"(\d{1,2}) ([a-z]+)(?: (20\d\d))?", re.I)
HOURS = re.compile(r"\b(\d\d:\d\d)(?:\s*-\s*(\d\d:\d\d))?")
CATS = [("kids", r"\(\d+\s*\+\)|\(\d+ t/m \d+ jaar\)|kinder|familie"), ("comedy", r"comedy|cabaret|stand-?up"), ("sport", r"\brun\b|marathon|toernooi"), ("workshop", r"workshop|masterclass"),
        ("classical", r"philharmoni|\bkoor\b|\bchoir\b|orkest")]
KINDS = [("tentoonstelling", "exhibition"), ("voorstelling", "theatre"), ("concert", "live"), ("film", "community")]


def fetch(out, today=None):
    today = today or datetime.date.today()
    got = []
    for kind in LISTS:
        for p in json.loads(_net.get(f"{SITE}/wp-json/wp/v2/{kind}?per_page=100&_fields=title,link,modified,excerpt,class_list")[0]):
            if (today - datetime.date.fromisoformat(p["modified"][:10])).days > OLD: continue
            try: info = BeautifulSoup(_net.get(p["link"], timeout=30, tries=1)[0], "html.parser").select_one(".event-info")
            except _net.Refused: raise
            except RuntimeError: continue
            words = p.get("class_list") or []
            if info: got.append({"t": p["title"]["rendered"], "u": p["link"], "x": (p.get("excerpt") or {}).get("rendered") or "", "k": list(words.values() if isinstance(words, dict) else words), "i": str(info)})
    if len(got) < 5: raise RuntimeError(f"only {len(got)} events")
    with open(out, "w") as f: json.dump(got, f, ensure_ascii=False)
    return len(got)


def _txt(html): return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ")).strip()


def _days(when):
    """First and last day; the year is written once, at the end."""
    found = [(int(d), MONTHS[m.lower()], y) for d, m, y in DATE.findall(when) if m.lower() in MONTHS][:2]
    year = next((int(y) for *_, y in reversed(found) if y), None)
    if not found or not year: return None, None
    last = datetime.date(int(found[-1][2] or year), found[-1][1], found[-1][0])
    first = datetime.date(int(found[0][2] or year), found[0][1], found[0][0])
    if first > last: first = first.replace(year=first.year - 1)
    return first, last


def _cat(title, kinds, days):
    known = next((c for word, c in KINDS if f"trefwoord-{word}" in kinds and (c != "exhibition" or days > 2)), "community")
    return known if known == "exhibition" else next((c for c, rx in CATS if re.search(rx, title, re.I)), known)


def parse(text, today):
    out = []
    for x in json.loads(text):
        info = BeautifulSoup(x["i"], "html.parser")
        when, where = info.select_one(".date"), info.select_one(".location")
        if not when or not where: continue
        lines = [s for s in (re.sub(r"\s+", " ", s).strip() for s in where.get_text("\n").split("\n")) if s]
        if re.search(r"onder voorbehoud", x["x"], re.I): continue                 # next summer's date is a guess ("nog niet bekend of het terugkeert")
        if not lines or re.match(r"diverse|various", lines[0], re.I) or not re.search(r"\bAmsterdam\b", lines[-1]): continue      # no place to go to, or another town
        when = _txt(str(when)).split("Openingstijden")
        first, last = _days(when[0])
        if not first or last < today: continue
        v = re.sub(r"\s*\|.*", "", lines[0])
        title = re.sub(rf"\s+(?:in|@|at)\s+{re.escape(v)}$", "", _txt(x["t"]), flags=re.I)
        e = {"t": title, "v": v, "u": x["u"], "c": _cat(title, x["k"], (last - first).days), "s": "zuidoost"}
        if len(lines) > 2 and re.search(r"\d", lines[1]): e["addr"] = lines[1]
        if _txt(x["x"]): e["b"] = _txt(x["x"])[:220]
        hours = HOURS.search(when[0]) if len(when) == 1 else None
        if (last - first).days > 2 or e["c"] == "exhibition":
            out.append({**e, "d": max(first, today).isoformat() if e["c"] == "exhibition" else first.isoformat(), "ed": last.isoformat()}); continue
        for i in range((last - first).days + 1):          # two evenings: the page gives the hour of the first, the second is often a matinee
            day = first + datetime.timedelta(days=i)
            if day < today: continue
            out.append({**e, "d": day.isoformat(), **({"h": hours.group(1), **({"eh": hours.group(2)} if hours.group(2) else {})} if hours and not i else {})})
    return out
