"""Opening hours and websites of the venues on the agenda, from the same I amsterdam pages access.py reads (no AI involved).

What we typed in ourselves always wins: static/venue_hours.json and static/venues_info.json, checked on the venue's own
site. When I amsterdam disagrees with our own hours the build log says so, because one of the two is then out of date.
Hours are only used for museums, galleries, libraries and places with an exhibition: there you walk in during the day.

The descriptions in static/venues_info.json are written by hand: one or two plain sentences, "text" in English and "nl"
in Dutch, facts only, nothing that goes out of date soon. A venue that sources spell in several ways needs one entry, see key(). The build log names
the busiest venues that have none yet.
"""
import collections, html, json, os, re, unicodedata

DAYS = {"monday": "mon", "maandag": "mon", "tuesday": "tue", "dinsdag": "tue", "wednesday": "wed", "woensdag": "wed", "thursday": "thu",
        "donderdag": "thu", "friday": "fri", "vrijdag": "fri", "saturday": "sat", "zaterdag": "sat", "sunday": "sun", "zondag": "sun"}
WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WALK_IN = re.compile(r"/(museums-and-galleries|musea-en-galeries)/|/oba-[^/]+$")


def base(v): return (v or "").split(" · ")[0].strip()


def key(v):
    """The same for every way sources spell one venue: "Theater de Krakeling", "theater De Krakeling Amsterdam"."""
    s = unicodedata.normalize("NFKD", base(v).lower().replace("&", " ")).encode("ascii", "ignore").decode().replace("'", "")
    words = re.findall(r"[a-z0-9]+", s)
    return " ".join(w for w in words if w not in ("de", "het", "the", "t", "theater", "cafe", "amsterdam")) or " ".join(words)


def spread(entries, shown):
    """Entries for the exact names on the agenda, taken over from the entry with the same key()."""
    have, by = {base(k) for k in entries}, {}
    for k, v in entries.items(): by.setdefault(key(k), v)
    return {**entries, **{n: by[key(n)] for n in sorted(shown) if n not in have and key(n) in by}}


def hours(page):
    """{"mon": "10:00-17:00", ...} with "closed" for days the page leaves out, or {} when it lists no plain hours."""
    m = re.search(r">\s*(?:Opening hours|Openingstijden)\s*</h\d>(.*?)<h\d", page, re.S)
    if not m: return {}
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1)))
    out = {}
    for day, a, b in re.findall(r"([A-Za-z]+)\s+(\d{1,2}:\d\d)\s*[-–]\s*(\d{1,2}:\d\d)", text):
        k = DAYS.get(day.lower())
        if not k or k in out: return {}                # two shifts a day, or a word we do not know: better nothing than half
        out[k] = f"{a.zfill(5)}-{b.zfill(5)}"
    if not out or any(v.startswith("00:") for v in out.values()): return {}      # a club night cut at midnight
    return {k: out.get(k, "closed") for k in WEEK}


def website(page):
    """The venue's own site: only the button that says so."""
    for u, label in re.findall(r'<a\b[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        if re.search(r"(?i)^\s*(visit|bezoek) website\s*$", re.sub(r"<[^>]+>", " ", label)): return html.unescape(u)
    return ""


def _json(path):
    try: return json.load(open(path))
    except Exception: return {}


def merge(events, pages, own_hours, own_info):
    """(hours, info) for the site: our own entries plus what the pages add."""
    shows = {base(e.get("v")) for e in events if e.get("c") == "exhibition"}
    h, i = dict(own_hours), dict(own_info)
    have_h, have_i = {base(k): k for k in own_hours}, {}
    for k in own_info: have_i.setdefault(base(k), []).append(k)
    differ = []
    for n, p in pages.items():
        if p.get("h") and (n in shows or WALK_IN.search(p["u"])):
            if n in have_h:
                mine = own_hours[have_h[n]]
                days = [d for d in WEEK if mine.get(d) and mine[d] != p["h"][d]]
                if days: differ.append(f"{n} ({', '.join(d + ' ' + mine[d] + ' / ' + p['h'][d] for d in days[:2])})")
            else: h[n] = {**p["h"], "src": p["u"]}
        if p.get("site") and not any(own_info[k].get("url") for k in have_i.get(n, ())): i[n] = {**i.get(n, {}), "url": p["site"]}
    if differ: print("  opening hours to check (ours / I amsterdam): " + "; ".join(differ))
    return h, i


def publish(events, pages, out):
    """pages: what access.py remembers, {venue: {"u": page, "h": hours, "site": website}}. Adds to the two files the site reads."""
    paths = [os.path.join(out, f) for f in ("venue_hours.json", "venues_info.json")]
    count = collections.Counter(base(e.get("v")) for e in events if e.get("v"))
    h, i = merge(events, {n: p for n, p in pages.items() if n in count}, *(spread(_json(p), count) for p in paths))
    for p, d in zip(paths, (h, i)):
        with open(p, "w") as f: json.dump(d, f, ensure_ascii=False, indent=0)
    bare = [f"{n} ({c})" for n, c in count.most_common() if c > 9 and not i.get(n, {}).get("text")]
    if bare: print("  venues without a description (events): " + ", ".join(bare[:25]))
    return sum(1 for v in h.values() if v.get("src", "").startswith("https://www.iamsterdam.com/")), sum(1 for v in i.values() if v.get("text"))
