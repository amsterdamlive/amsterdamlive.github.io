"""A short description for events that have none, from the summary each event page publishes in its header.

One request per event page, ever: the text (or "nothing there") is kept in blurbs.json. The result goes in the
event's "x" field, which is only shown and searched; filters (queer, Christmas, language) keep reading "b".

Politeness: identifies itself, one second between requests to the same site (reading.py), at most MAX_FETCH pages per run and
HOST_MAX per site. A site that refuses HOST_MAX_FAILS times in a row is left alone for the rest of the run.
"""
import collections, concurrent.futures as cf, datetime, html, json, os, re, subprocess
from urllib.parse import urlsplit

import reading

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "blurbs.json")
MAX_FETCH = int(os.environ.get("BLURBS_MAX", "400"))
HOST_MAX = int(os.environ.get("BLURBS_HOST_MAX", "150"))
HOST_MAX_FAILS, RETRY_DAYS, LENGTH = 3, 14, 300
SKIP_SOURCES = {"activismeagenda"}          # their page summary is only the address

METAS = [r'(?:property|name)=["\']og:description["\']', r'name=["\']description["\']']
# a sentence that says nothing about the event
FILLER = re.compile(r"click here|more (info|information|details)\b|meer info|discover events|get tickets|koop (hier )?(je )?tickets"
                    r"|\b(performs|will (be )?(perform(ing)?|play(ing)?|take place|be hosting))\b.{0,60}\b(at|in) (the )?(paradiso|parallel|tolhuistuin|amsterdam)\b|\btre(edt|den) .{0,60}\bop in\b", re.I)
_MONTH = r"(?:jan|feb|mar|mrt|apr|may|mei|jun|jul|aug|sep|oct|okt|nov|dec)[a-z]*"
# date and time stamps that some sites glue to the front
LEAD = [re.compile(rf"^(?:\w+day, {_MONTH} \d{{1,2}}, \d{{4}}.{{0,90}}[ap]m\s*-\s*)", re.I),
        re.compile(rf"^\d{{1,2}} {_MONTH} \d{{4}}(?:\s*\d{{1,2}}(?:[.:]\d\d)?\s*-\s*\d{{1,2}}(?:[.:]\d\d)?h)?\s*", re.I)]


def meta(page):
    for attr in METAS:
        for tag in re.finditer(r"<meta\b[^>]*>", page, re.I):
            t = tag.group(0)
            if not re.search(attr, t, re.I): continue
            m = re.search(r'content=(["\'])(.*?)\1', t, re.S | re.I)
            if m and m.group(2).strip(): return m.group(2)
    return ""


def tidy(text):
    t = html.unescape(html.unescape(text or ""))
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
    for rx in LEAD: t = rx.sub("", t)
    t = re.sub(r"(?<=[a-z]{3})(?=[A-Z] [a-z])", " ", t)          # 'rhythmsA musical': a heading glued to the text
    t = " ".join(s for s in re.split(r"(?<=[.!?])\s+", t) if not FILLER.search(s)).strip()
    if len(t) < 40: return ""
    if len(t) > LENGTH: t = t[:LENGTH].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return t


def ask(url):
    """Page text, or None if the site did not give it."""
    from pagetimes import UA
    r = subprocess.run(["curl", "-sS", "-L", "--compressed", "-m", "15", "--max-filesize", "3000000",
                        "-A", UA, "-w", "\n%{http_code}", "--", url], capture_output=True)
    body, _, code = r.stdout.decode("utf-8", "replace").rpartition("\n")
    return body if r.returncode == 0 and code == "200" else None


def get(url):
    """The same, but only when no other step read this page yet, and at one pace per site."""
    return reading.page(url, lambda: ask(url))


def _wanted(events, today):
    iso = today.isoformat()
    return [e for e in events if e.get("c") != "film" and not e.get("b") and e.get("s") not in SKIP_SOURCES
            and (e.get("u") or "").startswith("http") and (e.get("ed") or e["d"]) >= iso]


def fill(events, today, path=CACHE, fetcher=get):
    try: cache = json.load(open(path))
    except Exception: cache = {}
    want = _wanted(events, today)
    titles = collections.defaultdict(set)          # a page listing several events is not an event page
    for e in want: titles[e["u"]].add(e["t"].lower())
    stale = (today - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    queue, seen, asked = collections.defaultdict(list), collections.defaultdict(list), 0
    for e in sorted(want, key=lambda e: max(e["d"], today.isoformat())):      # soonest first
        u = e["u"]
        hit = cache.get(u)
        if e.get("x") or len(titles[u]) > 2 or (hit and (hit[0] or hit[1] > stale)): continue
        host = urlsplit(u).netloc
        if MAX_FETCH and reading.known(u):         # read by an earlier step of this run: costs no visit
            if u not in seen[host]: seen[host].append(u)
            continue
        if asked < MAX_FETCH and len(queue[host]) < HOST_MAX and u not in queue[host]:
            queue[host].append(u); asked += 1

    until = reading.end("side by side")

    def site(urls):
        got, fails = {}, 0
        for u in urls:
            if reading.over(until): break
            page = fetcher(u)
            if page is None:
                fails += 1
                got[u] = ["", today.isoformat()]
                if fails >= HOST_MAX_FAILS: break
            else:
                fails = 0
                got[u] = [tidy(meta(page)), today.isoformat()]
        return got

    read = 0
    with cf.ThreadPoolExecutor(12) as ex:
        for got in ex.map(site, [seen[h] + queue[h] for h in {**seen, **queue}]):
            cache.update(got); read += len(got)

    # the same words on three or more different titles are about the site or the venue, not the event
    shared = collections.defaultdict(set)
    for e in want:
        x = tidy(cache.get(e["u"], [""])[0])
        if x: shared[x].add(e["t"].lower())
    applied = 0
    for e in want:
        x = tidy(cache.get(e["u"], [""])[0])
        if x and not e.get("x") and len(shared[x]) < 3 and len(titles[e["u"]]) <= 2: e["x"] = x
        applied += bool(e.get("x"))
    live = {e["u"] for e in want}
    json.dump({u: v for u, v in sorted(cache.items()) if u in live}, open(path, "w"), ensure_ascii=False, indent=0)
    return {"wanted": len(want), "read": read, "applied": applied}
