"""UpNoord (upnoord.nl): what is on in Amsterdam-Noord, one page for each of about forty places, with the coming weeks as
schema.org data that links to the place's own site. The backup for the places in Noord, and the only source for some small
ones. Its list of places (sitemap) is read again each time, so a new place comes along by itself. robots.txt closes /api/ only.
"""
import datetime, json, re
from collections import Counter

from bs4 import BeautifulSoup
try:
    import _net
    from jamr import HOUSE, _cat
except ImportError:
    from parsers import _net
    from parsers.jamr import HOUSE, _cat

SITE = "https://upnoord.nl"
DAYS, MAX_PLACES = 240, 80
# sport for seniors and neighbourhood care, lessons, and things that are not for visitors
SKIP_LINK = re.compile(r"//(?:www\.)?gezond-noord\.nl", re.I)
SKIP = re.compile(r"\b(?:sportles|zumba|pilates|yoga\w*|chi kung|qi gong|tai chi|bootcamp|wandelgroep|spreekuur|repetitie|co-?work\w*|haircut|beweger\w*|mindful|ademworkshop|besloten|gesloten|closed|"
                  r"private event|cursus|huiswerk\w*|inloop|senior\w*|ouderen\w*|wandel\w*|eetclub|buurtmaaltijd|in beweging|rondleidingen|pop-up shop|vrijwilligers\w*|help je mee|\(full\)|members only)\b", re.I)
KINDS = [(c, re.compile(rx, re.I)) for c, rx in (("workshop", r"\b(?:craft\w*|creatief|ritual|healing|meditati\w+|sauna|maak je|make your|drawing|tekenen|painting|clay|for beginners)\b"),
                                                ("live", r"\b(?:jazz|trio|kwartet|band(?:s|jes)?\b.*|live|concert|jam ?sessie?\w*|muziek|music|zing mee|sing ?along|open podium)\b"), ("talk", r"^talk\b|\blezing\b|presentatie"))]
PLACES = {"IJ-hallen": "IJ-Hallen", "NDSM-werf": "NDSM"}


def _clock(s):
    """'2027-03-19T9:30:00+01:00' -> '09:30'; no hour, or midnight, -> ''."""
    m = re.search(r"T(\d{1,2}):(\d\d)", s)
    return "" if not m or m.group(1).zfill(2) + m.group(2) == "0000" else f"{m.group(1).zfill(2)}:{m.group(2)}"


def events(html):
    for tag in BeautifulSoup(html, "html.parser").select('script[type="application/ld+json"]'):
        try: data = json.loads(tag.string or "")
        except ValueError: continue
        for x in data if isinstance(data, list) else [data]:
            if x.get("@type") != "Event" or not x.get("startDate"): continue
            at = x.get("location") or {}
            yield {"t": x.get("name") or "", "a": x["startDate"], "b": x.get("endDate") or "", "v": at.get("name") or "", "addr": (at.get("address") or {}).get("streetAddress") or "",
                   "u": x.get("url") or "", "s": (x.get("eventStatus") or "").rsplit("/", 1)[-1]}


def fetch(out, today=None):
    places = re.findall(r"<loc>(https://upnoord\.nl/plek/[^<]+)</loc>", _net.get(SITE + "/sitemap.xml")[0])[:MAX_PLACES]
    if len(places) < 10: raise RuntimeError(f"only {len(places)} places in the sitemap")
    got, bad = {}, 0
    for url in places:
        try: html, _ = _net.get(url)
        except _net.Refused: raise
        except RuntimeError as ex:
            bad += 1
            if "404" not in str(ex): _net.cut("upnoord")                  # a place that left the site is no gap
            continue
        for x in events(html): got.setdefault((x["t"], x["a"], x["v"]), x)
    if len(got) < 50 or bad > len(places) / 4: raise RuntimeError(f"only {len(got)} events, {bad} of {len(places)} places failed")
    with open(out, "w") as f: json.dump(list(got.values()), f, ensure_ascii=False)
    return len(got)


def parse(text, today):
    out, seen, end = [], set(), today + datetime.timedelta(days=DAYS)
    for x in json.loads(text):
        day = datetime.date.fromisoformat(x["a"][:10])
        last = datetime.date.fromisoformat(x["b"][:10]) if x["b"] else day
        title = re.sub(r"\s+", " ", x["t"]).strip()
        if last < today or day > end or x["s"] in ("EventCancelled", "EventPostponed") or not title or not x["v"]: continue
        if SKIP_LINK.search(x["u"]) or SKIP.search(title): continue
        expo = re.match(r"(?:expo(?:sitie)?|tentoonstelling)\s*:\s*(.+)", title, re.I)
        e = {"t": expo.group(1) if expo else title, "d": day.isoformat(), "v": PLACES.get(x["v"], x["v"]), "u": x["u"] or SITE, "s": "upnoord", "c": _cat(title, x["v"])}
        if re.search(r"\d", x["addr"]): e["addr"] = x["addr"].split(",")[0]
        start, until = _clock(x["a"]), _clock(x["b"])
        if start: e["h"] = start
        if (last - day).days > 1 or expo and last > day: e["ed"] = last.isoformat(); e.pop("h", None)
        elif start and until not in ("", "23:59", start): e["eh"] = until
        if expo or e.get("ed") and ((last - day).days >= 10 or re.search(r"museum|galerie|gallery", x["v"], re.I)):
            if not e.get("ed"): continue                                 # an exhibition without its last day: nothing to go by
            e["c"] = "exhibition"
        elif e["c"] == "live": e["c"] = next((c for c, rx in KINDS if rx.search(title)), "other")
        k = (e["t"].lower(), e["d"], e.get("h"), e["v"])
        if k not in seen: seen.add(k); out.append(e)
    often = Counter((e["t"].lower(), e["v"]) for e in out)
    return [e for e in out if often[e["t"].lower(), e["v"]] < HOUSE]
