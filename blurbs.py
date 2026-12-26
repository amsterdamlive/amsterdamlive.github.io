"""A short description for events that have none, from the summary each event page publishes in its header, or else from
its schema.org data or its first real paragraph.

One request per event page, ever: the text (or "nothing there") is kept in blurbs.json as
[text, day, [other texts]]. Without the third part it was read before story() existed: such a page is read once more if it gave nothing
of its own. The result goes in the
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
HOST_MAX_FAILS, RETRY_DAYS, LENGTH, SHARED = 3, 14, 300, 3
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
    t = re.sub(r"\\[nrt](?![a-z])", " ", t)                       # a line break written out: 'for 5,50. \n'
    t = re.sub(r"(?<!\w)(\*{1,3}|_{2,3})(?=\S)([^*_]{1,80}?)(?<=\S)\1(?!\w)", r"\2", t)         # '*kotekan*'
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
    t = re.sub(r"\s+([,.;:!?])(?=\s|$)", r"\1", t)
    for rx in LEAD: t = rx.sub("", t)
    t = re.sub(r"(?<=[a-z]{3})(?=[A-Z] [a-z])", " ", t)          # 'rhythmsA musical': a heading glued to the text
    t = " ".join(s for s in re.split(r"(?<=[.!?])\s+", t) if not FILLER.search(s)).strip()
    if len(t) < 40: return ""
    if len(t) > LENGTH: t = t[:LENGTH].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return t


# a paragraph that is about the tickets, the house or the website
NO_STORY = re.compile(r"\bcookies?\b|javascript|privacy|nieuwsbrief|newsletter|all rights|copyright|©|openingstijden|opening hours|doors? open|deuren open|servicekosten|service (?:fee|charge)"
                      r"|\btickets?\b.{0,60}(?:€|\d)|€\s?\d|\b1\d{3}\s?[A-Z]{2}\b|@\w+\.\w|\bkaart(?:en|verkoop)\b|\buitverkocht\b|sold out|wachtlijst|waiting list|\bstadspas\b|toegankelijk|wheelchair|rolstoel|log ?in\b|browser|ANBI|subsid", re.I)


def story(page):
    """The page's own words, best first, for when its header says nothing: schema.org, then the first paragraph that is a text."""
    import _auto
    soup, out = _auto.soup_of(page), []
    lds = _auto.ld_events(soup)
    if len(lds) == 1 or len({str(x.get("description")) for x in lds}) == 1:
        d = lds[0].get("description")
        if isinstance(d, dict): d = next((v for v in d.values() if isinstance(v, str)), "")
        if isinstance(d, str): out.append(d)
    for t in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "template"]): t.decompose()
    for p in soup.find_all("p"):
        t = _auto.text_of(p)
        if len(t) >= 80 and len(re.findall(r"[.!?](?:\s|$)", t)) and not NO_STORY.search(t[:LENGTH]) and len(re.findall(r"\b[a-zà-ÿ]{2,}\b", t)) >= 10: out.append(t); break
    return out


def options(page):
    """Texts from this page that could describe the event, the header's first."""
    try: more = story(page)
    except Exception: more = []
    return list(dict.fromkeys(x for x in (tidy(t) for t in [meta(page)] + more) if x))[:3]


def texts(hit):
    """What the saved answer of one page has to offer."""
    return [x for x in map(tidy, [hit[0]] + (hit[2] if len(hit) > 2 else [])) if x] if hit else []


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
    def shares():                                  # text -> the titles whose page has it
        out = collections.defaultdict(set)
        for e in want:
            for x in texts(cache.get(e["u"])): out[x].add(e["t"].lower())
        return out
    general = {x for x, ts in shares().items() if len(ts) >= SHARED}
    stale = (today - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    queue, seen, asked = collections.defaultdict(list), collections.defaultdict(list), 0
    for e in sorted(want, key=lambda e: max(e["d"], today.isoformat())):      # soonest first
        u = e["u"]
        hit = cache.get(u)
        if e.get("x") or len(titles[u]) > 2 or (hit and (hit[0] or hit[1] > stale) and (len(hit) > 2 or tidy(hit[0]) not in general | {""})): continue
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
                got[u] = ["", today.isoformat(), []]
                if fails >= HOST_MAX_FAILS: break
            else:
                fails = 0
                found = options(page)
                got[u] = [found[0] if found else "", today.isoformat(), found[1:]]
        return got

    read = 0
    with cf.ThreadPoolExecutor(12) as ex:
        for got in ex.map(site, [seen[h] + queue[h] for h in {**seen, **queue}]):
            cache.update(got); read += len(got)

    # the same words on several different titles are about the site or the venue, not the event
    shared, applied = shares(), 0
    for e in want:
        x = next((x for x in texts(cache.get(e["u"])) if len(shared[x]) < SHARED), "")
        if x and not e.get("x") and len(titles[e["u"]]) <= 2: e["x"] = x
        applied += bool(e.get("x"))
    live = {e["u"] for e in want}
    json.dump({u: v for u, v in sorted(cache.items()) if u in live}, open(path, "w"), ensure_ascii=False, indent=0)
    return {"wanted": len(want), "read": read, "applied": applied}
