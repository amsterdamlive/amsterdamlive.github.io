"""Friday Night Skate (fridaynightskate.com): the free weekly skate from the Vondelpark. The agenda page carries schema.org data.
Its times say "+00:00" but are Amsterdam times (20:30 on the page itself). Only dates the crew has planned are listed."""
import json, re

try: import _net
except ImportError: from parsers import _net

URL = "https://fridaynightskate.com/agenda"
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def fetch(out, today=None):
    page = _net.get(URL)[0]
    if "SportsEvent" not in page: raise RuntimeError("no dates on the agenda page")
    with open(out, "w") as f: f.write(page)
    return page.count('"@type":"SportsEvent"')


def parse(text, today):
    out = []
    for block in LD.findall(text):
        try: data = json.loads(block)
        except ValueError: continue
        for x in data.get("itemListElement") or []:
            x = x.get("item") or {}
            at = x.get("startDate") or ""
            if x.get("@type") != "SportsEvent" or at[:10] < today.isoformat() or "Cancelled" in (x.get("eventStatus") or ""): continue
            geo = (x.get("location") or {}).get("geo") or {}
            e = {"t": "Friday Night Skate" if re.match(r"Friday Night Skate Amsterdam(?: #\d+)?$", x["name"]) else x["name"], "d": at[:10], "h": at[11:16], "eh": (x.get("endDate") or "")[11:16], "v": "Vondelpark",
                 "u": x.get("url") or URL, "c": "sport", "s": "nightskate",
                 "b": "About 20 km on inline skates through the city, from Het Ronde Bankje. For people who can brake and skate in a group. Only in dry weather: the crew decides on the day, see their site."}
            if x.get("isAccessibleForFree"): e["p"] = "Free"
            if geo.get("latitude"): e["la"], e["lo"] = round(geo["latitude"], 5), round(geo["longitude"], 5)
            out.append(e)
    return out
