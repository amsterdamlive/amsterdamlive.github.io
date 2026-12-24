"""A picture for every exhibition, for the wall on the Exhibitions tab.

1. The picture the exhibition's own page offers for sharing, or else the first real photo on that page.
2. A picture that a museum puts on several exhibitions is about the museum: it becomes the backup for that museum.
3. Nothing found: the backup, taken from the museum's home page. Without that the site shows a tile with the title.

Pictures are never copied: the site shows them from the museum's own server, and only where that server allows it
(no Cross-Origin-Resource-Policy, and it answers a visitor who comes from our site). Events get "im": [address, width / height],
with a third value 1 for a backup. Every page is read once and looked at again after AGAIN days (pics.json).
"""
import collections, concurrent.futures as cf, datetime, html, json, os, re, struct, subprocess
from urllib.parse import urljoin, urlsplit

import blurbs, reading

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "pics.json")
SITE = "https://amsterdamlive.github.io/"
MAX_FETCH = int(os.environ.get("PICS_MAX", "200"))
AGAIN, RETRY, MAX_BYTES, MIN_SIDE = 30, 7, 3_000_000, 300
AGENDAS = {"www.iamsterdam.com"}          # their home page says nothing about the museum
NOT_PHOTO = re.compile(r"\.svg|\.gif|logo|placeholder|icon|loading|sprite|avatar|/flags?/|banner_cookie", re.I)
SMALL = {"app.thefeedfactory.nl": "?w=640"}      # servers that give a small version when asked


def _attr(tag, name):
    m = re.search(rf"\s{name}=([\"'])(.*?)\1", tag, re.S | re.I)
    return html.unescape(m.group(2)).strip() if m else ""


def candidates(page, url):
    """Addresses of pictures on a page, best first: the sharing picture, then the photos in the page."""
    out = []
    for want in ("og:image", "twitter:image"):
        for t in re.findall(r"<meta\b[^>]*>", page, re.I):
            if (_attr(t, "property") or _attr(t, "name")).lower() in (want, want + ":url", want + ":secure_url", want + ":src"): out.append(_attr(t, "content"))
    out += [_attr(t, "src") if not _attr(t, "src").startswith("data:") else _attr(t, "data-src") for t in re.findall(r"<img\b[^>]*>", page, re.I)][:12]
    seen, good = set(), []
    for u in out:
        u = urljoin(url, u) if u else ""
        if u.startswith("https://") and u not in seen and not NOT_PHOTO.search(urlsplit(u).path): seen.add(u); good.append(small(u))
    return good


def small(u):
    p = urlsplit(u)
    return u + SMALL[p.netloc] if p.netloc in SMALL and not p.query else u


def size(b):
    """(width, height) from the first bytes of a JPEG, PNG, GIF or WebP, or None."""
    try:
        if b[:8] == b"\x89PNG\r\n\x1a\n": return struct.unpack(">II", b[16:24])
        if b[:3] == b"GIF": return struct.unpack("<HH", b[6:10])
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            if b[12:16] == b"VP8X": return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
            if b[12:16] == b"VP8 ": w, h = struct.unpack("<HH", b[26:30]); return w & 0x3FFF, h & 0x3FFF
            if b[12:16] == b"VP8L": n = int.from_bytes(b[21:25], "little"); return (n & 0x3FFF) + 1, (n >> 14 & 0x3FFF) + 1
        if b[:2] == b"\xff\xd8":
            i, turned = 2, False
            while i + 9 < len(b):
                if b[i] != 0xFF: i += 1; continue
                m = b[i + 1]
                if m == 0xFF: i += 1; continue
                n = struct.unpack(">H", b[i + 2:i + 4])[0]
                if m == 0xE1 and b[i + 4:i + 8] == b"Exif": turned = _turned(b[i + 10:i + 2 + n])
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", b[i + 5:i + 9]); return (h, w) if turned else (w, h)
                i += 2 + n
    except (struct.error, IndexError): pass
    return None


def _turned(x):
    """True when a photo's Exif data says it lies on its side."""
    o = "<" if x[:2] == b"II" else ">"
    at = struct.unpack(o + "I", x[4:8])[0]
    for k in range(struct.unpack(o + "H", x[at:at + 2])[0]):
        tag, _, _, val = struct.unpack(o + "HHIH", x[at + 2 + 12 * k:at + 12 + 12 * k])
        if tag == 0x0112: return val >= 5
    return False


def look(url):
    """[width, height] of a picture that a visitor of our site can load, or None."""
    from pagetimes import UA
    r = subprocess.run(["curl", "-sS", "-L", "-m", "20", "-r", "0-262143", "--max-filesize", str(MAX_BYTES), "-A", UA, "-e", SITE,
                        "-D", "-", "-o", "-", "--", url], capture_output=True)
    head, body = b"", r.stdout
    while body.startswith(b"HTTP/"): head, _, body = body.partition(b"\r\n\r\n")
    h = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in head.decode("latin1").split("\r\n")[1:])}
    if r.returncode not in (0, 63) or not re.match(rb"HTTP/\S+ 20[06]", head): return None
    if h.get("cross-origin-resource-policy", "cross-origin") != "cross-origin": return None
    total = int((h.get("content-range", "").rpartition("/")[2] or h.get("content-length") or "0").replace("*", "0") or 0)
    s = size(body)
    return list(s) if s and total <= MAX_BYTES and min(s) >= MIN_SIDE and .4 < s[0] / s[1] < 3.6 else None


def _home(e, info):
    """The museum's own front page: from our venue list, or from the exhibition's address."""
    p = urlsplit(e["u"])
    return (info.get(e.get("v")) or {}).get("url") or (f"{p.scheme}://{p.netloc}/" if p.netloc not in AGENDAS else "")


def fill(events, today, path=CACHE, fetcher=blurbs.get, looker=look, info=None):
    try: cache = json.load(open(path))
    except Exception: cache = {}
    if info is None:
        try: info = json.load(open(os.path.join(HERE, "static", "venues_info.json")))
        except Exception: info = {}
    iso = today.isoformat()
    want = [e for e in events if e.get("c") == "exhibition" and e.get("ed") and e["ed"] >= iso and (e.get("u") or "").startswith("http")]
    for e in want: e.pop("im", None)                 # an event kept from last time brings its old picture along
    due = lambda u: u not in cache or cache[u][3] <= (today - datetime.timedelta(days=AGAIN if cache[u][0] else RETRY)).isoformat()
    left, until = [MAX_FETCH], reading.end("side by side")

    def read(urls):
        by = collections.defaultdict(list)
        for u in dict.fromkeys(urls):
            if u and due(u) and left[0] > 0: by[urlsplit(u).netloc].append(u); left[0] -= 1

        def site(us):
            got, fails = {}, 0
            for u in us:
                if reading.over(until): break
                page = fetcher(u)
                fails = fails + 1 if page is None else 0
                if page is None: got[u] = [*(cache.get(u) or ["", 0, 0])[:3], iso]          # not reachable today: keep what we had
                else:
                    hit = next(((c, *s) for c in candidates(page, u)[:4] if (s := looker(c))), ("", 0, 0))
                    got[u] = [*hit, iso]
                if fails >= blurbs.HOST_MAX_FAILS: break
            return got
        with cf.ThreadPoolExecutor(12) as ex:
            for got in ex.map(site, by.values()): cache.update(got)

    read(e["u"] for e in want)
    of = lambda u: (cache.get(u) or [""])[0]
    titles, backup = collections.defaultdict(set), {}
    for e in want: titles[of(e["u"])].add(e["t"].lower())
    own = lambda e: of(e["u"]) and len(titles[of(e["u"])]) == 1
    for e in want:
        if of(e["u"]) and not own(e): backup.setdefault(e.get("v"), cache[e["u"]])
    bare = [e for e in want if not own(e) and e.get("v") not in backup]
    read(_home(e, info) for e in bare)
    for e in bare:
        c = cache.get(_home(e, info))
        if c and c[0]: backup.setdefault(e.get("v"), c)
    n = collections.Counter()
    for e in want:
        c = cache[e["u"]] if own(e) else backup.get(e.get("v"))
        if c: e["im"] = [c[0], round(c[1] / c[2], 2)] + ([] if own(e) else [1])
        n["own" if own(e) else "backup" if c else "none"] += 1
    keep = {e["u"] for e in want} | {_home(e, info) for e in want}
    with open(path, "w") as f: json.dump({u: v for u, v in sorted(cache.items()) if u in keep}, f, ensure_ascii=False, indent=0)
    return dict(n)
