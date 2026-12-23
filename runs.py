"""Things I amsterdam lists as one long run ("t/m 28 feb"): the listing gives only the last day, the event's own page gives
every date and time. A monthly dance afternoon or a five-day fair becomes one event per date on the Agenda. Something open
(nearly) every day for weeks stays one entry, for the Exhibitions tab under Ongoing. One page per run, no cache.
"""
import concurrent.futures as cf, datetime, os

MAX_PAGES = int(os.environ.get("RUNS_MAX", "80"))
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


def split(e, data, today):
    """The run as one event per date, or None to leave it as it is."""
    from _price import clean
    if data and data.get("cancelled"): return []
    found = sessions(data, today)
    if not found: return None
    base = {k: v for k, v in e.items() if k not in ("d", "ed", "h", "eh")}
    if not base.get("p"):
        lo, hi = data.get("lo"), data.get("hi")
        if data.get("free"): base["p"] = "Free"
        elif lo: base["p"] = clean(f"{lo:g}-{hi:g}€" if hi and hi > lo else f"{lo:g}€")
        if not base.get("p"): base.pop("p", None)
    out = []
    for d, h, eh in found:
        x = {**base, "d": d}
        if h: x["h"] = h
        if eh: x["eh"] = eh
        out.append(x)
    return out


def expand(events, today, fetcher=None):
    """Replace the long runs in I amsterdam's events. Returns (events, how many runs were split)."""
    import blurbs, iamvenues
    fetcher = fetcher or blurbs.get
    runs = {e["u"]: e for e in events if e.get("ed") and e["ed"] != e["d"] and e.get("c") not in ("exhibition", "film")}
    urls = list(runs)[:MAX_PAGES]
    with cf.ThreadPoolExecutor(3) as ex: pages = dict(zip(urls, ex.map(fetcher, urls)))
    done = {}
    for u, page in pages.items():
        got = split(runs[u], iamvenues._data(page), today) if page else None
        if got is not None: done[u] = got
    out = []
    for e in events:
        if runs.get(e["u"]) is e and e["u"] in done: out += done[e["u"]]
        else: out.append(e)
    return out, len(done)
