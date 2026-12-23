"""Stadsherstel Amsterdam's cultuuragenda: concerts, theatre, exhibitions and open days in the historic churches and
monuments it looks after (Noord, Oost, Centrum, Weesp). Read from the open JSON the agenda page itself loads.
Each post lists its dates ("speellijst") with time and location. A long exhibition becomes one dated span; everything
else is one event per date and location. The feed has no prices; pageprices.py reads them from each event page."""
import datetime, json, os, re

try:
    from _listpage import txt, fetch_to
except ImportError:
    from parsers._listpage import txt, fetch_to

API = "https://stadsherstel.nl/wp-json/shapi/v1/cultuuragenda"
DAYS = 120
OUTSIDE = {"Seinwezen", "Rosenstock-Huessy Huis"}    # its buildings in Haarlem


def fetch(dirpath):
    return len(parse(fetch_to(dirpath, API), datetime.date.today()))


def load(dirpath):
    p = os.path.join(dirpath, "list.html")
    return (open(p, errors="ignore").read() if os.path.exists(p) else ""), {}


def _cat(title, terms):
    t = title.lower()
    if "Film" in terms: return "film"
    if "Lezing" in terms: return "talk"
    if "Theater" in terms and "Muziek" not in terms: return "theatre"
    if "Kinderen" in terms: return "kids"
    if "Muziek" in terms:
        classical = r"candlelight|klassiek|kamermuziek|kamerkoor|orkest|ensemble|orgel|strijk|schubert|beethoven|mozart|bach|vivaldi|conservatorium|quartet|kwartet|trio"
        return "classical" if re.search(classical, t) else "live"
    if "Dans" in terms or "Spiritueel" in terms: return "workshop"
    if "Open huis" in terms or "Rondleiding" in terms or "Divers" in terms: return "community"
    return "other"


def parse(text, today):
    out, seen = [], set()
    end = today + datetime.timedelta(days=DAYS)
    for p in json.loads(text).get("posts") or []:
        title = txt(p.get("post_title"))
        if not title or re.search(r"geannuleerd|cancel+ed|afgelast", title, re.I): continue
        terms = p.get("terms") or []
        slots = []
        for s in p.get("speellijst") or []:
            try: d = datetime.datetime.strptime(s["date_str"], "%d-%m-%Y").date()
            except (KeyError, ValueError): continue
            slots.append((d, s.get("time_str") or "", txt(s.get("eventlocatie")) or txt(p.get("eventloc_title"))))
        slots = [x for x in slots if x[2] not in OUTSIDE]
        if not slots: continue
        slots.sort()
        first, last = slots[0][0], slots[-1][0]
        base = {"t": title, "u": p.get("permalink"), "s": "stadsherstel"}
        if (last - first).days > 10 and ("Expositie" in terms or len(slots) > 10):
            if last >= today and first <= end:
                out.append(dict(base, d=first.isoformat(), ed=last.isoformat(), v=slots[0][2], c="exhibition"))
            continue
        c = _cat(title, terms)
        for d, h, v in slots:
            if not today <= d <= end or not v or (title, d, h, v) in seen: continue
            seen.add((title, d, h, v))
            e = dict(base, d=d.isoformat(), v=v, c=c)
            if re.match(r"\d\d:\d\d$", h): e["h"] = h
            out.append(e)
    return out


def parse_pages(text, details, today):
    return parse(text, today)
