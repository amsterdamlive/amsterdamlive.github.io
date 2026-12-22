"""Uitpas: the residents' pass (EUR 2.50 a month) with up to 40% off at 60+ places.

The I amsterdam agenda tags every activity the discount applies to with "discountuitpas". No extra pages are fetched:
the tagged entries are picked from the I amsterdam listing we already read, and the mark ("up": 1) also goes on the
same event from the venue's own site. The discount has conditions (last-minute from 4 hours before the start, museums
and cinemas on weekdays before 13:00), so no pass price is worked out.
"""
import re

TAG = "discountuitpas"


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _venue(s):
    return _norm(re.split(r" [·|] ", s or "")[0])


def collect(listing):
    """The tagged entries of the I amsterdam listing, copied before duplicates are merged."""
    return [{k: e.get(k) for k in ("t", "v", "u", "d", "ed")} for e in listing if TAG in (e.get("tags") or [])]


def _same_place(a, b):
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b + " ") or b.startswith(a + " "))))


def apply(events, items):
    """Mark events the Uitpas discount applies to: same page, or same title and place on an overlapping date."""
    urls = {(i["u"], i["d"]) for i in items}
    by_title = {}
    for i in items: by_title.setdefault(_norm(i["t"]), []).append(i)
    n = 0
    for e in events:
        if e.get("c") == "film": continue            # Cinema has its own passes
        hit = (e.get("u"), e["d"]) in urls
        if not hit:
            end, v = e.get("ed") or e["d"], _venue(e.get("v"))
            hit = any(i["d"] <= end and (i["ed"] or i["d"]) >= e["d"] and _same_place(v, _venue(i["v"])) for i in by_title.get(_norm(e.get("t")), []))
        if hit: e["up"] = 1; n += 1
    return n
