"""Description, picture and trailer for films and screenings that TMDB and Cineville don't cover.

Runs after filmmeta and cinevillelang, only for films (grouped like the Cinema tab) where no screening has a description.
Where it looks, in order:
  1. Filmladder's film page (the Pathe and Vue films; parsers/filmladder.py keeps the link in "fl"). Also used for the
     same film at another cinema ('NT Live 2026 – Fleabag' gets Filmladder's 'Fleabag').
  2. The cinema's own event page, the link the parser already gives ("u"): og:description, og:image, and a YouTube
     trailer only when the page itself embeds exactly one. Ticket shops and home pages are skipped. A text or picture
     that the same site gives for two different pages is the site's general blurb, not the film's, and is dropped.
Trailers are never searched for: a wrong trailer is worse than none.

Language (Gil, 8 Dec 2026): a Dutch text is shown in English (translate.py) only when the film has an English friendly
screening (ef: English spoken or English subtitles). Otherwise the Dutch text stays. English text is shown as is.

Each page is fetched once and kept in filmmeta.json under "_pages" (empty results are tried again after 14 days).
"""
import datetime, html as _html, re, subprocess, time
import saved

UA = "amsterdamlive-agenda (non-commercial hobby site; github.com/amsterdamlive/amsterdamlive)"
FL = "https://www.filmladder.nl/film/"
SKIP_URL = re.compile(r"(?i)//tickets?\.|ticketmatic|flow_configs|/kaartjes/|/tickets?/|eventbrite|^https?://[^/]+/?$|"
                      r"/agenda-het-documentaire-paviljoen|/programma/[a-z]+-\d{4}$|radar\.squat\.net")
ORDER = ("eye", "ketelhuis", "rialto", "studiok", "uitkijk", "melkwegcinema", "lab111", "filmhallen", "cinecenter", "thepulse",
         "omval", "iamsterdam", "amsterdamalternative", "cavia", "hyena", "offbeat")
NL = set("de het een en van voor met over wat hoe waarom jouw je jij niet ook naar uit bij als wordt worden zijn onze ons wij we "
         "zij ze hij haar hun die dat er nog maar dan door tegen zonder deze dit wie waar toen werd heeft hebben".split())
RETRY_DAYS = 14


def fkey(t):
    """The Cinema tab's film key (fk in template.html, films.key)."""
    t = re.sub(r"\s*\((?:OV|NL)\)\s*$", "", t or "", flags=re.I)
    k = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t.lower())
    return re.sub(r"[\W_]+", " ", k).strip() or t


def dutch(t):
    w = re.findall(r"[a-zà-ÿ]+", (t or "").lower())
    return bool(w) and sum(x in NL for x in w) / len(w) > 0.12


def _clean(t):
    t = _html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    t = " ".join(t.split())
    t = re.sub(r"([a-z\u00e0-\u00ff][.!?])([A-Z])", r"\1 \2", t)   # 'doek!Is' -> 'doek! Is'
    if re.search(r"(\.\.\.|…)$", t):                 # a cut-off summary: keep the whole sentences
        cut = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
        t = t[:cut + 1] if cut > 60 else t
    return t


def _meta(r, name):
    m = (re.search(r'<meta[^>]+(?:property|name)="%s"[^>]*content="([^"]*)"' % name, r)
         or re.search(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="%s"' % name, r))
    return _html.unescape(m.group(1)).strip() if m else ""


def read_filmladder(r):
    m = re.search(r'itemprop="description"[^>]*>(.*?)</p>', r, re.S)
    st = re.search(r'<img[^>]+class="still"[^>]+src="([^"]+)"', r) or re.search(r'<img[^>]+src="([^"]+)"[^>]+class="still"', r)
    out = {"d": _clean(m.group(1)) if m else "", "ps": _meta(r, "og:image")}
    if st: out["st"] = st.group(1)
    return {k: v for k, v in out.items() if v}


BOILER = re.compile(r"(?i)onderdeel van de cineville previewdagen|©|cookie|privacy|nieuwsbrief|newsletter|javascript")


def _paragraph(r):
    """The first real paragraph of the page body, for pages without a summary tag (Griffioen, Cavia)."""
    body = re.sub(r"(?is)<(script|style|nav|header|footer|form)\b.*?</\1>", " ", r)
    for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", body):
        t = _clean(p)
        if len(t) >= 120 and len(t.split()) >= 18 and re.search(r"[.!?]", t) and not BOILER.search(t): return t
    return ""


def read_page(r):
    raw = _meta(r, "og:description") or _meta(r, "description")
    if re.search(r"\S\s{3,}\S", raw): raw = re.split(r"\s{3,}", raw.strip())[-1]   # Filmhallen: director and cast, a gap, then the synopsis
    d = _clean(raw)
    if BOILER.search(d) or len(d) < 60: d = _paragraph(r)
    img = _meta(r, "og:image")
    if not re.match(r"https?://", img) or re.search(r"(?i)\.svg|logo|placeholder|default", img): img = ""
    yt = {m for m in re.findall(r"(?:youtube(?:-nocookie)?\.com/embed/|youtu\.be/)([\w-]{11})", r)}
    out = {"d": d if len(d) >= 60 else "", "st": img, "y": next(iter(yt)) if len(yt) == 1 else ""}
    return {k: v for k, v in out.items() if v}


def _fetch(url):
    r = subprocess.run(["curl", "-sSL", "-m", "20", "-A", UA, "-H", "Accept-Language: en,nl;q=0.8", url], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def enrich(events, cache, today, fetch=True, max_fetch=150, translate=None):
    """Fill e["sy"] on screenings and leave xsf/xps/xst/xtr for films.build. cache is the filmmeta.json dict."""
    pages = cache.setdefault("_pages", {})
    films = {}
    for e in events:
        if e.get("c") != "film" or (e.get("ed") and e["ed"] != e["d"]): continue
        films.setdefault(fkey(e["t"]), []).append(e)
    # Filmladder pages by title, so the same film at another cinema can use them too
    import filmmeta
    by_title = {}
    for e in events:
        if e.get("fl"): by_title.setdefault(filmmeta.norm(e["t"]), e["fl"])
    now, fetched = today.isoformat(), 0

    def get(url, reader):
        nonlocal fetched
        c = pages.get(url)
        if c: c["used"] = now
        if c and (c.get("d") or c.get("ps") or c.get("st") or (today - datetime.date.fromisoformat(c["tried"])).days < RETRY_DAYS):
            return c
        if not fetch or fetched >= max_fetch: return c or {}
        fetched += 1
        r = _fetch(url)
        time.sleep(0.4)
        c = {**(reader(r) if r else {}), "tried": now, "used": now}
        pages[url] = c
        return c

    todo, need = {}, {}
    for k, evs in films.items():
        m = [cache.get(filmmeta.norm(e["t"])) or {} for e in evs]
        nd = not any(e.get("sy") for e in evs)
        npic = not any(e.get("ps") or e.get("st") for e in evs) and not any(x.get("pp") or x.get("bd") for x in m)
        ntr = not any(e.get("tr") for e in evs) and not any(x.get("yt") for x in m)
        if not (nd or npic or ntr): continue
        need[k] = (nd, npic, ntr)
        urls = []
        fl = next((e["fl"] for e in evs if e.get("fl")), None)
        if not fl:
            t0 = evs[0]["t"]
            tail = [x.strip() for x in re.split(r"\s+[–—-]\s+|:\s+", t0)[1:] if len(x.strip()) >= 4]   # 'NT Live 2026 – Fleabag' -> 'Fleabag'
            for v in filmmeta.variants(t0) + tail:
                fl = by_title.get(filmmeta.norm(v))
                if fl: break
        if fl: urls.append((FL + fl, "fl"))
        own = sorted({(e["u"], e["s"]) for e in evs if e.get("u") and e["s"] != "filmladder" and not SKIP_URL.search(e["u"])},
                     key=lambda x: ORDER.index(x[1]) if x[1] in ORDER else len(ORDER))
        urls += [(u, s) for u, s in own[:3]]
        if urls: todo[k] = urls

    # fetch first: each film's pages in order until one gives a text and a picture
    for k, urls in todo.items():
        for u, s in urls:
            c = get(u, read_filmladder if s == "fl" else read_page)
            nd, npic, ntr = need[k]
            if (not nd or c.get("d")) and (not npic or c.get("ps") or c.get("st")) and (not ntr or c.get("y")): break

    pages = cache["_pages"] = saved.forget(pages, (), today)     # films gone from the cinemas for 30 days

    # the same text or picture on two different pages of one site is the site's blurb: drop it
    host = lambda u: re.sub(r"^https?://([^/]+).*", r"\1", u)
    seen = {}
    for u, c in pages.items():
        if u.startswith(FL): continue
        for f in ("d", "st", "y"):
            if c.get(f): seen.setdefault((host(u), f, c[f]), set()).add(u)

    found = {}
    for k, urls in todo.items():
        got = {}
        for u, s in urls:
            c = pages.get(u) or {}
            for f in ("d", "ps", "st", "y"):
                if c.get(f) and not got.get(f):
                    if s != "fl" and len(seen.get((host(u), f, c[f]), ())) > 1: continue
                    got[f] = c[f]
        if got: found[k] = got

    for k, got in found.items():                     # a film that has a description keeps it
        if not need[k][0]: got.pop("d", None)
    # language rule
    tl = []
    for k, got in found.items():
        if got.get("d") and dutch(got["d"]) and any(e.get("ef") for e in films[k]):
            got["d"] = got["d"][:1200]; tl.append(got)
    if tl and translate:
        fake = [{"b": g["d"], "tl": 1} for g in tl]
        try:
            translate(fake)
            for g, f in zip(tl, fake): g["d"] = f["b"]
        except Exception as ex: print(f"  !! film text translation skipped ({ex})")

    from filmmeta import _short
    n = {"sy": 0, "pic": 0, "tr": 0}
    for k, got in found.items():
        for e in films[k]:
            if got.get("d"): e["sy"] = _short(got["d"])
        e0 = films[k][0]
        if got.get("d"): e0["xsf"] = _short(got["d"], 900); n["sy"] += 1
        if got.get("ps"): e0["xps"] = got["ps"]
        if got.get("st"): e0["xst"] = got["st"]
        if got.get("ps") or got.get("st"): n["pic"] += 1
        if got.get("y"): e0["xtr"] = got["y"]; n["tr"] += 1
    for e in events: e.pop("fl", None)
    print(f"  film pages: {len(todo)} films missing a description, picture or trailer; {n['sy']} got a description, {n['pic']} a picture, "
          f"{n['tr']} a trailer ({fetched} pages fetched, {len(tl)} texts for English)")
    return n
