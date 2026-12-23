"""The spare reader: when a source's own reader finds nothing although its page loaded, the shared reader (_auto)
has a look at the same saved page.

Its events are only used when they prove themselves against what the site already shows for that source: at least
3 of those events come back on the same day with clearly the same title, and at least half of the ones the page can
be expected to list. Anything less is only counted, so the health report can tell "their page changed, our reader
needs a fix" (sees > 0) from "they list nothing now" (sees == 0).
"""
import datetime, glob, os, re
from collections import Counter

import _auto

NOT_FOR = {"filmladder", "iamsterdam", "ra", "radar", "weekly"}        # agendas of the whole city and hand-made lists


def pages(data, key):
    """The saved page(s) of a source, whichever way it was fetched."""
    for pattern in (f"{key}.page.html", f"{key}.html", f"{key}/list.html", f"{key}/p*.html"):
        found = sorted(glob.glob(os.path.join(data, pattern)))
        if found: return [open(f, errors="ignore").read() for f in found[:12]]
    return []


def _words(t): return {w for w in re.findall(r"[^\W_]{2,}", t.lower())}


def _same(a, b):
    a, b = _words(a), _words(b)
    if not a or not b: return False
    return len(a & b) >= 0.6 * min(len(a), len(b)) and (len(a & b) > 1 or min(len(a), len(b)) == 1)


def look(key, html, url, previous, today):
    """(events to use or [], how many events the shared reader sees)."""
    if key in NOT_FOR or not html: return [], 0
    seen = []
    for page in html:
        try: seen += _auto.read(page, url, today)
        except Exception as ex: print(f"  spare reader failed on {key}: {ex}")
    seen = [x for x in seen if x["d"] and not x.get("exh") and (x.get("ed") or x["d"]) >= today]
    if not seen: return [], 0
    last = max(x["d"] for x in seen).isoformat()
    known = [e for e in previous if today.isoformat() <= e["d"] <= last]
    pairs, used = {}, set()
    for i, x in enumerate(seen):
        hit = next((n for n, e in enumerate(known) if n not in used and e["d"] == x["d"].isoformat() and _same(e["t"], x["t"])), None)
        if hit is not None: pairs[i] = known[hit]; used.add(hit)
    if len(pairs) < 3 or len(pairs) < 0.5 * len(known): return [], len(seen)
    usual = lambda f: Counter(e.get(f) for e in known).most_common(1)[0][0]
    out = []
    for i, x in enumerate(seen):
        e = dict(pairs.get(i) or {"t": x["t"], "d": x["d"].isoformat(), "u": x["u"], "c": usual("c"), "v": usual("v"), "s": key})
        for f in ("h", "eh"):
            if x.get(f): e[f] = x[f]
        if x.get("so"): e["so"] = 1
        if i not in pairs and x.get("ed"): e["ed"] = x["ed"].isoformat()
        for f in ("la", "lo", "ar", "a"): e.pop(f, None)
        out.append(e)
    return out, len(seen)
