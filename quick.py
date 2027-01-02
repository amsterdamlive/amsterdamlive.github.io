"""The short refreshes (see rhythm.py) read only the sources that change during the day. This puts the two halves together.

Everything the quick refresh did not read stays exactly as the last full refresh left it: same text, price, picture,
language and "also listed on". Only a full refresh sees all sources, so only a full refresh may change or drop those.
Events of the sources that were read are new; what this short run could not find out again about them (a price from the
venue's page, a picture, the other agendas that list it) comes from the last time they were on the site.
One thing does change on events that were not read: when its own page says so, an event is sold out, or cancelled and gone.
"""
NOT_KEPT = {"so"}                     # sold out: when the source no longer says it, it is no longer so
FULL_ONLY = ("sl", "nl", "im")        # need the pages only a full refresh opens: always as they were


def _index(events):
    by = {}
    for e in events:
        by.setdefault((e["s"], e["d"], e["t"], e.get("h")), []).append(e)
        by.setdefault((e["s"], e["d"], e["t"]), []).append(e)
    return by


def _find(by, e):
    """The same event of the same source, by its start time or, when only the time changed, by day and title."""
    hit = by.get((e["s"], e["d"], e["t"], e.get("h"))) or []
    if not hit:
        hit = by.get((e["s"], e["d"], e["t"])) or []
        if len(hit) != 1: return None
    return hit[0]


def _also(e, others):
    a = list(dict.fromkeys([*e.get("a", []), *(s for s in others if s != e["s"])]))
    if a: e["a"] = a


def settle(built, previous, read, today, same, fill_gaps, still_on=lambda e: False, off=()):
    """built: what this run made of all events; previous: the events on the site, untouched; read: the sources read just now.
    same(a, b): one event in two listings. off: events whose page says they are cancelled. Returns the events to publish."""
    iso = today.isoformat()
    was, now, dead = _index(previous), _index(built), _index(off)
    fresh = [e for e in built if e["s"] in read]
    new_by_day = {}                                   # only an event that was not on the site yet can have taken the place of another
    for e in fresh:
        old = _find(was, e)
        if not old: new_by_day.setdefault(e["d"], []).append(e); continue
        for f, v in old.items():
            if f not in e and f not in NOT_KEPT and f != "a": e[f] = v
        for f in FULL_ONLY:
            if f in old: e[f] = old[f]
            elif "sl" in old: e.pop(f, None)
        _also(e, old.get("a", []))
    out, replaced = list(fresh), 0
    for p in previous:
        if p["s"] in read or not ((p.get("ed") or p["d"]) >= iso or still_on(p)): continue
        if _find(dead, p): continue
        b = _find(now, p)
        if b:
            _also(p, b.get("a", []))                  # a new listing of a show we had: one more place that lists it
            if b.get("so"): p["so"] = 1; p.pop("dl", None)            # no same-day ticket for a full house
        else:
            twin = next((e for e in new_by_day.get(p["d"], []) if same(e, p)), None)
            if twin: fill_gaps(twin, p); replaced += 1; continue
        out.append(p)
    out.sort(key=lambda e: (e["d"], e.get("h") or "99"))
    print(f"  quick refresh: {len(fresh)} events from the {len(read)} sources read now, {len(out) - len(fresh)} as they were, {replaced} taken over by a new listing")
    return out
