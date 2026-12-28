"""How the build reads event pages: one visit per page, one pace per site, and a time limit per step.

Prices, start times, descriptions, pictures, pins and languages all come from event pages. Each step has its own list of
pages and its own saved answers; what they share is here:

  * a page that one step opened is kept until the end of the run, so the next step does not visit it again;
  * requests to one site keep their distance, also when two steps run at the same time;
  * every step stops after its number of seconds in LIMITS. Pages it did not reach wait for the next refresh, the soonest
    events first. So a batch of new sources makes the first refreshes fuller, not longer.
"""
import threading, time, zlib
from urllib.parse import urlsplit

LIMITS = {          # seconds; together this is the longest that reading pages can take
    "runs": 150,        # the dates of I amsterdam's long runs (runs.py)
    "times": 60,        # start times (pagetimes.py)
    "prices": 240,      # prices, first round, with a browser for some sites (pageprices.fill)
    "pin pages": 60,    # addresses on agenda pages (geo.ask_pages)
    "pins": 90,         # the map service (geo.enrich)
    "side by side": 180,    # prices second round, descriptions and pictures, all three at once
    "language": 60,     # spoken language (spoken.py)
}
_lock, _sites, _pages = threading.Lock(), {}, {}
again = 0           # visits saved


def end(step):
    """The moment (time.monotonic) at which this step has to stop."""
    return time.monotonic() + LIMITS[step]


def over(until):
    return until is not None and time.monotonic() > until


def keep(url, text):
    if text: _pages[url] = zlib.compress(text.encode("utf-8", "replace"), 1)


def known(url):
    return url in _pages


def of_site(host, most=40):
    """(address, text) of the pages of one site that this run has opened, the last ones first."""
    for u in [u for u in list(_pages) if urlsplit(u).netloc == host][-most:][::-1]:
        yield u, zlib.decompress(_pages[u]).decode("utf-8")


def page(url, ask, gap=1.0):
    """The page from this run's memory, or else ask(): one request at a time per site, gap seconds apart.
    ask gives the text, or None when the site did not give it; what it raises is passed on. Only a good page is kept."""
    global again
    host = urlsplit(url).netloc.lower()
    with _lock: site = _sites.setdefault(host, {"lock": threading.Lock(), "last": 0.0})
    if url not in _pages:
        with site["lock"]:
            if url not in _pages:           # another step may have read it while we waited
                time.sleep(max(0, site["last"] + gap - time.monotonic()))
                try: text = ask()
                finally: site["last"] = time.monotonic()
                keep(url, text)
                return text
    with _lock: again += 1
    return zlib.decompress(_pages[url]).decode("utf-8")
