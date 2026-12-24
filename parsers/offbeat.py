"""offbeat amsterdam (offbeat.amsterdam): agenda of small, alternative and community places, about 75 of them.

The site runs on Gancio, open agenda software with a public list of all events ahead (/api/events, one request). The front
page shows only the first week of it. settle() in agendas.py takes out what a venue's own site already lists.
"""
import datetime, json, re
from zoneinfo import ZoneInfo

try: import _net
except ImportError: from parsers import _net

SITE = "https://offbeat.amsterdam"
AMS = ZoneInfo("Europe/Amsterdam")
DAYS = 240
NAMES = {"MKZ": "MKZ (Binnenpret)"}      # the name we use elsewhere, so the same evening from two sources is one event

# Priority-ordered keyword -> category. Checked against title first, then tags.
CATEGORY_RULES = [
    (("workshop", "masterclass", "cursus"), "workshop"),
    (("comedy", "cabaret", "stand-up", "standup"), "comedy"),
    (("dinner", "food", "vegan", "restaurant", "lunch", "eetcafe", "borrel"), "food"),
    (("club", "rave", "dj", "techno", "house", "all night"), "club"),
    (("film", "cinema", "documentary", "movie"), "film"),
    (("talk", "discussion", "lecture", "q&a"), "talk"),
    (("dance", "choreography", "ballet"), "dance"),
    (("theatre", "theater", "storytelling", "performance"), "theatre"),
    (("kids", "children", "family"), "kids"),
    (("exhibition", "expo", "gallery"), "exhibition"),
    (("community", "meetup", "social"), "community"),
    (("music", "concert", "live", "band", "gig", "festival", "festivals"), "music"),
]


def _has(text: str, keywords) -> bool:
    """Whole words only: 'travels' is not 'rave', 'technology' is not 'techno'."""
    return any(re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", text) for k in keywords)


def _classify(title: str, tags: list[str]) -> str:
    low_title = title.lower()
    low_tags = [t.lower() for t in tags]
    for keywords, cat in CATEGORY_RULES:
        if _has(low_title, keywords):
            return cat
    for keywords, cat in CATEGORY_RULES:
        if any(_has(t, keywords) for t in low_tags):
            return cat
    return "other"


def fetch(out, today=None):
    day = datetime.datetime.combine(today or datetime.date.today(), datetime.time(), AMS)
    text = _net.get(f"{SITE}/api/events?start={int(day.timestamp())}", timeout=90)[0]
    n = len(json.loads(text))
    if n < 20: raise RuntimeError(f"only {n} events in the list")
    with open(out, "w") as f: f.write(text)
    return n


def _title(t):
    t = re.sub(r"^[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\s]+", "", t.strip())
    return re.sub(r"[:\s]*0000-00-00\s*$", "", t).strip()


def parse(text, today):
    out, seen = [], set()
    last = today + datetime.timedelta(days=DAYS)
    for x in json.loads(text):
        place, tags = x.get("place") or {}, [t.lower() for t in x.get("tags") or []]
        start = datetime.datetime.fromtimestamp(x["start_datetime"], AMS)
        end = datetime.datetime.fromtimestamp(x["end_datetime"], AMS) if x.get("end_datetime") else None
        run = bool(end) and end - start > datetime.timedelta(hours=24)          # an exhibition or festival, not one long night
        day = start.date()
        if day > last or (end.date() if run else day) < today: continue
        e = {"t": _title(x["title"]), "d": day.isoformat(), "v": NAMES.get(place.get("name"), place.get("name") or ""), "u": f"{SITE}/event/{x['slug']}",
             "c": _classify(x["title"], tags), "s": "offbeat", "tags": tags}
        if run:
            e["ed"] = end.date().isoformat()
            if "exhibition" in tags: e["c"] = "exhibition"
        elif start.strftime("%H:%M") != "00:00" or (end and end.strftime("%H:%M") != "23:59"):      # midnight without an end = no time given
            e["h"] = start.strftime("%H:%M")
            if end and end > start: e["eh"] = end.strftime("%H:%M")
        if "free" in tags: e["p"] = "Free"
        elif "donation-based" in tags: e["p"] = "Donation"
        if place.get("latitude") and place.get("longitude"): e["la"], e["lo"] = round(float(place["latitude"]), 5), round(float(place["longitude"]), 5)
        k = (e["t"], e["d"], e.get("h"), e["v"])
        if e["t"] and k not in seen: seen.add(k); out.append(e)
    return out
