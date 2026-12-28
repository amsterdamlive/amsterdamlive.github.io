"""Things I amsterdam lists as one long run ("t/m 28 feb"): the listing gives only the last day, the event's own page gives
every date and time. A monthly dance afternoon or a five-day fair becomes one event per date on the Agenda. Something open
(nearly) every day for weeks stays one entry, for the Exhibitions tab under Ongoing. One page per run, no cache.
A short run ("28 dec - 4 jan", a film that plays on three of those days) is asked in the same way.
"""
import concurrent.futures as cf, datetime, os, re

MAX_PAGES = int(os.environ.get("RUNS_MAX", "600"))
NOT_AN_EVENT = re.compile(r"\baanbod\b|zwemles|cursus(?:sen)?\b|rondleiding", re.I)
MAX_DAYS, MAX_SPAN, MAX_SHARE, HORIZON = 20, 10, 0.6, 120


def sessions(data, today):
    """[(day, start, end)] still to come, or None when the run is open most days for weeks (or has no dates)."""
    got = set()
    for x in (data or {}).get("dates") or []:
        try: a, b = (datetime.datetime.fromisoformat(x[k][:19]) for k in ("from", "until"))
        except (KeyError, ValueError, TypeError): continue
        if today <= a.date() <= today + datetime.timedelta(days=HORIZON):
            h, eh = a.strftime("%H:%M"), b.strftime("%H:%M")
            got.add((a.date().isoformat(), "" if h == "00:00" else h, "" if h == "00:00" or eh in (h, "23:59") else eh))
    days = sorted({g[0] for g in got})
    if not days: return None
    span = (datetime.date.fromisoformat(days[-1]) - datetime.date.fromisoformat(days[0])).days + 1
    if span > MAX_SPAN and (len(days) > MAX_DAYS or len(days) / span >= MAX_SHARE): return None
    return sorted(got)


def found_later(data, today):
    return any(str(x.get("from"))[:10] >= today.isoformat() for x in data["dates"])


def split(e, data, today):
    """The run as one event per date, or None to leave it as it is."""
    from _price import clean
    if data and data.get("cancelled"): return []
    found = sessions(data, today)
    if not found: return [] if e.get("sr") and (data or {}).get("dates") and not found_later(data, today) else None
    base = {k: v for k, v in e.items() if k not in ("d", "ed", "h", "eh", "sr")}
    if not base.get("p"):
        lo, hi = data.get("lo"), data.get("hi")
        if data.get("free"): base["p"] = "Free"
        elif lo: base["p"] = clean(f"{lo:g}-{hi:g}€" if hi and hi > lo else f"{lo:g}€")
        if not base.get("p"): base.pop("p", None)
    if e.get("rn"):                                  # three short shows a night, a course with groups all day: one line a day
        per_day = {}
        for g in found: per_day.setdefault(g[0], []).append(g)
        found = [(d, g[0][1], max(x[2] for x in g)) if len(g) > 2 else x for d, g in per_day.items() for x in (g[:1] if len(g) > 2 else g)]
    out = []
    for d, h, eh in found:
        x = {**base, "d": d}
        if h: x["h"] = h
        if eh: x["eh"] = eh
        out.append(x)
    return out


def as_last_time(e, last, today):
    """The dates the site already shows for this run, for when its page was not read this time."""
    base = {k: v for k, v in e.items() if k not in ("d", "ed", "h", "eh", "sr")}
    out = [{**base, **{k: x[k] for k in ("d", "h", "eh") if x.get(k)}, **({"p": x["p"]} if x.get("p") and not base.get("p") else {})} for x in last if x["d"] >= today.isoformat()]
    return out or None


def expand(events, today, fetcher=None, last=()):
    """Replace the long runs in I amsterdam's events. Returns (events, how many runs were split).
    I amsterdam is slow at busy hours (five minutes on 28 Dec 2026, half a minute in the morning): after LIMITS["runs"] seconds
    the runs that are left keep the dates of the last refresh (last: the events now on the site)."""
    import blurbs, iamvenues, reading
    def read(u):
        if reading.known(u): return blurbs.get(u)
        page = blurbs.ask(u)
        reading.keep(u, page)
        return page
    fetcher, until, late = fetcher or read, reading.end("runs"), []
    def in_time(u):
        if reading.over(until): late.append(u); return None
        return fetcher(u)
    events = [e for e in events if not (e.get("rn") and NOT_AN_EVENT.search(e["t"]))]
    runs = {e["u"]: e for e in events if e.get("ed") and (e["ed"] != e["d"] and e.get("c") not in ("exhibition", "film") or e.get("sr"))}
    urls = sorted(runs, key=lambda u: runs[u]["d"])[:MAX_PAGES]
    if len(runs) > MAX_PAGES: print(f"  !! long runs: {len(runs)} pages wanted, only the first {MAX_PAGES} asked")
    with cf.ThreadPoolExecutor(3) as ex: pages = dict(zip(urls, ex.map(in_time, urls)))
    if late: print(f"  long runs: time was up, {len(late)} of {len(urls)} pages wait for the next refresh")
    done, before = {}, {}
    for x in last:
        if x.get("s") == "iamsterdam" and not x.get("ed"): before.setdefault(x.get("u"), []).append(x)
    for u, page in pages.items():
        got = split(runs[u], iamvenues._data(page), today) if page else as_last_time(runs[u], before.get(u, ()), today)
        if got is not None: done[u] = got
    out = []
    for e in events:
        if runs.get(e["u"]) is e and e["u"] in done:
            out += [{k: v for k, v in x.items() if k != "rn"} for x in done[e["u"]]] if e.get("sr") else done[e["u"]]
        elif e.get("sr"): out += [{k: v for k, v in e.items() if k not in ("ed", "rn", "sr")} | {"d": d} for d in e["sr"]]       # its page did not answer
        else: out.append(e)
    return [e for e in out if not (e.get("rn") and e.get("ed"))], len(done)          # "rn": of no use without its dates


def settle(per, same_venue):
    """A weekly or monthly evening makes way for what another source says is on there at that hour: 'Jazz on Sunday' for the band's name."""
    mine = [e for e in per.get("iamsterdam") or [] if e.get("rn")]
    if not mine: return
    days = {e["d"] for e in mine}
    there = {}
    for s, evs in per.items():
        for e in evs:
            if e["d"] in days and e.get("h") and not e.get("rn") and e.get("c") != "film": there.setdefault(e["d"], []).append(e)
    mins = lambda e: int(e["h"][:2]) * 60 + int(e["h"][3:5])
    gone = {id(e) for e in mine if e.get("h") and any(abs(mins(x) - mins(e)) <= 30 and same_venue(x, e) == 2 for x in there.get(e["d"], []))}
    per["iamsterdam"] = [e for e in per["iamsterdam"] if id(e) not in gone]
    for e in per["iamsterdam"]: e.pop("rn", None)
    print(f"  long runs: {len(mine)} dates of weekly and monthly events, {len(gone)} already listed by another source")
