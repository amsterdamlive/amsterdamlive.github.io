"""LatinWorld (www.latinworld.nl): salsa, bachata and kizomba nights. Organisers post their own events here, and few of them
are in any other agenda. One plain page per kind of dancing holds every date ahead, for a year or more.

The place is only an address, often without a name: a name is learned from other events at the same address.
"""
import datetime, json, re
from html import unescape
from zoneinfo import ZoneInfo

try: import _net
except ImportError: from parsers import _net

SITE = "https://www.latinworld.nl"
PAGES = ["latin-parties", "salsa-events", "bachata-events", "kizomba-events", "timba-events", "socials"]
AMS = ZoneInfo("Europe/Amsterdam")
DAYS = 240
HOUR = datetime.timedelta(hours=1)
KEEP = ("title", "slug", "status", "start_at", "end_at", "web_url", "external_min_price", "address_line")
CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
START = re.compile(r'\{"id":"[0-9a-f-]{36}","created_at":"[^"]*","updated_at":"[^"]*","title":')
CLASS = re.compile(r"workshop|bootcamp|class|course|lesson", re.I)                      # the kind of event: a lesson, not a night
LESSON = re.compile(r"\btry-?outs?\b|proefles|\bbeginners\b|\bcursus\b|\bbootcamp\b", re.I)
OUTSIDE = re.compile(r"badhoeve?dorp|nieuw-?\s?vennep|haarlem|hoofddorp|zaandam|purmerend|almere|utrecht|hilversum|amstelveen|diemen|schiphol|aalsmeer|weesp", re.I)
# a season in the name of a monthly night stays there all year: only shown in its own weeks
SEASON = [(re.compile(rx, re.I), ok) for rx, ok in (
    (r"christmas|x-?mas|kerst", lambda d: d.month == 12), (r"new year'?s?|nieuwjaars?|nye", lambda d: (d.month, d.day) >= (12, 26) or (d.month, d.day) <= (1, 31)),
    (r"halloween", lambda d: d.month == 10 or (d.month, d.day) <= (11, 3) and d.month == 11), (r"valentine'?s?", lambda d: d.month == 2))]
TAIL = r"\s*(?:[-–|:(]\s*)?(?:%s)(?:\s+(?:edition|editie|special|party))\)?"
# an address -> how the place is called; the others are learned from the page
PLACES = [(re.compile(rx, re.I), v) for rx, v in (
    (r"\bde kroon\b|rembrandtplein 1[57]\b", "De Kroon Café Restaurant"), (r"ndsm[- ]?plein 102\b", "Noorderlicht Café"), (r"klaprozenweg 19", "Salsa4Fun"),
    (r"rudi van dantzigstraat 1\b", "Baggerbeest"), (r"piet heinkade 3\b", "Bimhuis"))]
STREET = re.compile(r"[^\W\d][^\d,/]*?\s\d+\s?[a-z]?\b", re.I)


def rows(html):
    text, dec = "".join(json.loads(f'"{m}"') for m in CHUNK.findall(html)), json.JSONDecoder()
    for m in START.finditer(text):
        try: x, _ = dec.raw_decode(text, m.start())
        except ValueError: continue
        if x.get("start_at") and (x.get("city") or {}).get("name") == "Amsterdam":
            yield {**{k: x.get(k) for k in KEEP}, "kind": (x.get("event_type") or {}).get("name") or "", "by": (x.get("organization") or {}).get("name") or "",
                   "text": _txt(x["description"])[:500] if len(x.get("description") or "") > 20 else ""}


def fetch(out, today=None):
    got, bad = {}, 0
    for page in PAGES:
        try: html, _ = _net.get(f"{SITE}/nl/{page}/amsterdam")
        except _net.Refused: raise
        except RuntimeError: bad += 1; _net.cut("latinworld"); continue
        for x in rows(html): got.setdefault((x["slug"], x["start_at"]), x)
    if len(got) < 10 or bad > 2: raise RuntimeError(f"only {len(got)} events, {bad} pages failed")
    with open(out, "w") as f: json.dump(list(got.values()), f, ensure_ascii=False)
    return len(got)


def _txt(s): return re.sub(r"\s+", " ", unescape(unescape(re.sub(r"<[^>]+>", " ", s or "")))).strip()
def _street(line):
    m = next((m for part in re.split(r"[,/]|\s-\s", line) for m in [STREET.search(part)] if m), None)
    return re.sub(r"^CanDance (?:Studios )?", "", re.sub(r"\s+", " ", m.group(0)).strip()) if m else ""
def _name(line):
    """The name before or after the street, if the address has one."""
    for part in re.split(r"[,/]|\s-\s", line):
        part = part.strip()
        if part and not re.search(r"\d|^amsterdam$|^nederland$|^netherlands$", part, re.I): return part
    return ""


def _title(t, day):
    for rx, ok in SEASON:
        if rx.search(t) and not ok(day): t = re.sub(TAIL % rx.pattern, "", t, flags=re.I)
    t = re.sub(r"\s*[-–|]\s*amsterdam(?=\s*(?:$|[-–|]))", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -–|")


def _local(s): return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(AMS)


def _late(items):
    """Monthly nights typed in during winter are often listed an hour late from April to October: the site repeats the same
    world time. True when the night's winter dates are at that same world time, or its own text says the hour before."""
    winter = {(x["slug"], x["start_at"][11:16]) for x in items if not _local(x["start_at"]).dst()}
    late = set()
    for x in items:
        at = _local(x["start_at"])
        if not at.dst(): continue
        says = lambda h: re.search(rf"\b{h.hour:02}[.:]{h.minute:02}\b", x["text"])
        if (x["slug"], x["start_at"][11:16]) in winter or says(at - HOUR) and not says(at): late.add((x["slug"], x["start_at"]))
    return late


def parse(text, today):
    items, names = json.loads(text), {}
    for x in items:
        line = _txt(x["address_line"])
        if _name(line) and _street(line): names.setdefault(_street(line).lower(), _name(line))
    late = _late(items)
    out, seen = [], set()
    for x in items:
        start, end = _local(x["start_at"]), _local(x["end_at"]) if x.get("end_at") else None
        if (x["slug"], x["start_at"]) in late: start, end = start - HOUR, end and end - HOUR
        title, line = _txt(x["title"]), _txt(x["address_line"])
        if x["status"] != "published" or not line or not today <= start.date() <= today + datetime.timedelta(days=DAYS): continue
        if CLASS.search(x["kind"]) and not re.search(r"\b(?:social|party|feest)\b", title, re.I) or LESSON.search(title): continue
        if OUTSIDE.search(line) or OUTSIDE.search(x["slug"] or "") or OUTSIDE.search(title):
            if not re.search(r"\bin amsterdam\b", x["text"], re.I): continue          # a Haarlem club that says it dances in Amsterdam this time
            title = re.sub(r"\s*" + OUTSIDE.pattern.join(("(?:", ")")), "", title, flags=re.I)
        street = _street(line)
        place = next((v for rx, v in PLACES if rx.search(line)), None) or _name(line) or names.get(street.lower()) or (x["by"] if re.match(r"dansschool\b", x["by"], re.I) else street)
        if not place: continue
        link = x.get("web_url") or ""
        e = {"t": _title(title, start.date()), "d": start.date().isoformat(), "h": start.strftime("%H:%M"), "v": place, "s": "latinworld", "c": "live" if x["kind"] == "Live Music" else "club",
             "u": link if re.match(r"https?://[^\s;]+$", link) and x["kind"] != "Festival" and len(link.split("/")) > 4 else f"{SITE}/nl/events/{x['slug']}/{start.date()}"}
        if street and street != place: e["addr"] = street
        if end and end > start:
            last = (end - datetime.timedelta(hours=8)).date()                    # until 01:30 belongs to the night before
            if (last - start.date()).days >= 1: e["ed"], e["c"] = last.isoformat(), "dance"
            else: e["eh"] = end.strftime("%H:%M")
        try: price = float(x["external_min_price"])
        except (TypeError, ValueError): price = None
        if price is not None: e["p"] = "Free" if price == 0 else "from €" + (f"{price:.2f}".replace(".", ",").replace(",00", ""))
        k = (e["d"], e["h"], e["v"])
        if k in seen: continue
        seen.add(k); out.append(e)
    return out
