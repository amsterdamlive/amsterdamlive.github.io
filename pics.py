"""A picture for every exhibition, for the wall on the Exhibitions tab.

1. The picture the exhibition's own page offers for sharing, or else the first real photo on that page.
2. A picture that a museum puts on several exhibitions is about the museum: it becomes the backup for that museum.
3. Nothing found: the backup, taken from the museum's home page. Without that the site shows a tile with the title.

4. A picture over LIGHT gets a smaller version from the museum's own server (smaller), for any museum, in this order:
   a. sizes of the same picture that the page itself lists for phones and other screens (srcset and the like), or that
      the museum's front page and its other pages of this run show, such as the thumbnail in an agenda;
   b. the size in the address (w=2400, width=3840, 1500w), when the address is not signed;
   c. the sizes that WordPress and Webflow make of every picture.
   Every answer is measured: wide enough for our wall, clearly lighter, and the same cut unless only another cut is light.
5. No smaller version: the exhibition keeps its own picture, however heavy (Gil, 25 Dec 2026). Only for a museum's own photo,
   where any photo will do, one under HEAVY goes first.

Pictures are never copied: the site shows them from the museum's own server, and only where that server allows it
(no Cross-Origin-Resource-Policy, and it answers a visitor who comes from our site). Events get "im": [address, width / height],
with a third value 1 for a backup. Every page is read once and looked at again after AGAIN days. pics.json has per page:
picture, width, height, day, bytes, and the smaller version [address, width, height, bytes] or null.
"""
import collections, concurrent.futures as cf, datetime, html, json, os, re, struct, subprocess
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit

import blurbs, reading

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "pics.json")
SITE = "https://amsterdamlive.github.io/"
MAX_FETCH = int(os.environ.get("PICS_MAX", "200"))
AGAIN, RETRY, MIN_SIDE = 30, 7, 300
LIGHT, HEAVY = 150_000, 700_000          # bytes: fine as it is; slow on weak wifi
WIDE, TRIES = 600, 6                       # a smaller version is at least this wide on the wall; addresses tried per picture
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


EXT = re.compile(r"(.+?)\.(?:jpe?g|png|webp|avif)(?![a-z])", re.I)
SIZES = re.compile(r"(-scaled|-e\d{9,}|-\d{2,4}x\d{2,4}|-p-\d{3,4})+$")          # what WordPress and Webflow add to a name
PLAIN = re.compile(r"(?:[\W\d_]|header|hero|banner|image|img|dsc|photo|foto|cover|main|home|default|share|og|thumb(?:nail)?|poster|web(?:site)?)*$", re.I)      # says nothing: only the same folder counts
SIGNED = {"s", "sig", "signature", "hmac", "itok", "c", "token", "hash", "expires"}      # the server made this address: leave it alone


def _name(u):
    """(name, month folder) of the picture behind an address, the same for all its sizes. Name "" when that can't be told."""
    p = urlsplit(u)
    inner = dict(parse_qsl(p.query)).get("url")              # /_next/image?url=<the real address>&w=640
    if inner: p = urlsplit(inner)
    seg = unquote(p.path.rsplit("/", 1)[-1])
    m = EXT.match(seg)
    if not m and not re.fullmatch(r"[\w-]{16,}", seg): return "", ""
    month = re.search(r"/(20\d\d[/-]\d\d)/", p.path)
    return SIZES.sub("", m.group(1) if m else seg), month.group(1) if month else ""


def _said(u):
    """The width an address speaks of, or 0."""
    m = re.search(r"[?&](?:w|width)=(\d{2,4})\b|[/,]w(?:idth=|_)(\d{2,4})\b|-(\d{2,4})x\d{2,4}\.\w+$|-p-(\d{3,4})\.\w+$", u)
    return int(next(filter(None, m.groups()))) if m else 0


def listed(page, url, big):
    """[(width or 0, address)] of the other sizes of a picture that its page lists."""
    name, month = _name(big)
    if not name or not page: return []
    text = html.unescape(page).replace("\\/", "/")
    forms = "|".join(re.escape(f) for f in sorted({name, quote(name), quote(quote(name))}, key=len, reverse=True))
    out = {}
    for m in re.finditer(rf"""(?:(?<=["'(\s,]))([^\s"'<>]*(?:{forms})[^\s"'<>\\]*)(?:\s+(\d{{2,4}})w)?""", text):
        u = urljoin(url, re.sub(r"^\d+w,", "", m.group(1)).rstrip(",);"))
        if not u.startswith("https://") or u == big or _name(u) != (name, month): continue
        if PLAIN.match(name) and urlsplit(u).path.rsplit("/", 1)[0] != urlsplit(big).path.rsplit("/", 1)[0]: continue
        out[u] = max(out.get(u, 0), int(m.group(2) or 0) or _said(u))
    return [(w, u) for u, w in out.items()]


def asked(big, w, h):
    """Addresses that usually give a smaller version of a picture of w by h, best first."""
    p, out = urlsplit(big), []
    host, query = p.netloc, dict(parse_qsl(p.query))
    if host.endswith(".squarespace-cdn.com"): return [f"https://{host}{p.path}?format=750w"]
    if w > 1000 and not SIGNED & set(query):
        scale = lambda m: f"{m.group(1)}{round(int(m.group(2)) * 800 / w)}"           # width and height shrink together
        if re.search(r"[?&](w|width)=\d+", big): out.append(re.sub(r"([?&](?:w|width|h|height)=)(\d+)", scale, big))
        elif re.search(r"/cdn-cgi/image/[^/]*width=\d+", big): out.append(re.sub(r"(/cdn-cgi/image/(?:[^/]*,)?width=)(\d+)", r"\g<1>800", big))
        elif host in ("cdn.sanity.io", "www.datocms-assets.com", "images.ctfassets.net", "images.prismic.io") and not query: out.append(big + "?w=800")
    base, dot, ext = p.path.rpartition(".")
    base = f"https://{host}{base}"
    if host.endswith("website-files.com"): out += [f"{base}-p-{n}.{ext}" for n in (800, 1080) if n < w]
    elif re.search(r"/uploads/(20\d\d/\d\d/)?[^/]+$", p.path):
        base = re.sub(r"-scaled$|-\d{3,4}x\d{3,4}$", "", base)
        out += [f"{base}-{n}x{round(n * h / w)}.{ext}" for n in (768, 1024) if n < w]
    return out


def smaller(page, url, big, dims, looker, guess=True):
    """[address, width, height, bytes] of a lighter version of a picture, or None. dims = its own [width, height, bytes]."""
    w, h, n = dims
    if n <= LIGHT: return None
    on_wall = lambda s: min(s[0], 1.9 * s[1])                 # the wall cuts a picture that is wider than 1.9 times its height
    off = lambda a, b: abs(a / b / (w / h) - 1)               # how different the cut is
    def cut(u):                                               # an address that says it is another cut goes to the back
        m = re.search(r"[?&]w=(\d+)&h=(\d+)|[-_](\d{3,4})x(\d{3,4})(?!\d)", u)
        a, b = [int(x) for x in m.groups() if x] if m else (w, h)
        return round(off(a, b or a), 1) if a and b else 0
    lst = sorted((cut(u), x or 9999, ".webp" not in u and "format=webp" not in u, u) for x, u in listed(page, url, big) if not x or x >= WIDE)
    best, tried = None, set()
    for u in [u for *_, u in lst[:TRIES]] + (asked(big, w, h) if guess else []):
        if u in tried or len(tried) >= 2 * TRIES: continue
        tried.add(u)
        s = looker(u)
        if not s or on_wall(s) < min(WIDE, .95 * on_wall(dims)) or s[2] > .7 * n: continue
        d = off(s[0], s[1]); same = d < .04
        rank = (s[2] > HEAVY / 2, 0 if same else round(d, 1), s[2])
        if (same or n > 2 * LIGHT and d < .4 and s[2] < n / 2) and (not best or rank < best[0]): best = rank, [u, *s]
        if same and s[2] <= LIGHT: break
    return best and best[1]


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
    """[width, height, bytes] of a picture that a visitor of our site can load, or None."""
    from pagetimes import UA
    r = subprocess.run(["curl", "-sS", "-L", "-m", "20", "-r", "0-262143", "--max-filesize", "4000000", "-A", UA, "-H", "Accept: image/webp,*/*;q=0.8", "-e", SITE,
                        "-D", "-", "-o", "-", "--", url], capture_output=True)
    head, body = b"", r.stdout
    while body.startswith(b"HTTP/"): head, _, body = body.partition(b"\r\n\r\n")
    h = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in head.decode("latin1").split("\r\n")[1:])}
    if r.returncode not in (0, 63) or not re.match(rb"HTTP/\S+ 20[06]", head): return None
    if h.get("cross-origin-resource-policy", "cross-origin") != "cross-origin": return None
    total = int((h.get("content-range", "").rpartition("/")[2] or h.get("content-length") or "0").replace("*", "0") or 0)
    s = size(body)
    return [*s, max(total, len(body))] if s and min(s) >= MIN_SIDE and .4 < s[0] / s[1] < 3.6 else None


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
    old = lambda u: len(cache[u]) < 6 and cache[u][0]          # saved before sizes were measured
    due = lambda u: u not in cache or old(u) or cache[u][3] <= (today - datetime.timedelta(days=AGAIN if cache[u][0] else RETRY)).isoformat()
    left, until = [MAX_FETCH], reading.end("side by side")

    def read(urls, front=False):
        by = collections.defaultdict(list)
        for u in dict.fromkeys(urls):
            if u and due(u) and left[0] > 0: by[urlsplit(u).netloc].append(u); left[0] -= 1

        def site(us):
            got, fails = {}, 0
            def best(u, page, c, s):
                """The saved line for picture c of page u, with its smaller version if there is one."""
                less = smaller(page, u, c, s, looker)
                if s[2] > LIGHT and not less:
                    front = _home({"u": u}, {})
                    if s[2] > 2 * LIGHT and front and not reading.known(front) and not reading.over(until): fetcher(front)
                    for v, text in reading.of_site(urlsplit(u).netloc):
                        if v != u and (less := smaller(text, v, c, s, looker, False)): break
                return [c, s[0], s[1], iso, s[2], less]
            for u in us:
                if reading.over(until): break
                if u in cache and old(u) and (s := looker(cache[u][0])) and s[2] <= LIGHT:      # light enough: no need to visit the page
                    got[u] = [cache[u][0], s[0], s[1], cache[u][3], s[2], None]; continue
                page = fetcher(u)
                fails = fails + 1 if page is None else 0
                if page is None and u in cache and old(u) and (s := looker(cache[u][0])):      # page closed to us, picture not
                    got[u] = best(u, None, cache[u][0], s)
                elif page is None: got[u] = [*(c := cache.get(u) or ["", 0, 0, iso, 0, None])[:3], iso, *c[4:]]      # not reachable today: keep what we had
                else:
                    got[u] = ["", 0, 0, iso, 0, None]
                    for c in candidates(page, u)[:4]:
                        if not (s := looker(c)): continue
                        hit = best(u, page, c, s)
                        light = min(s[2], hit[5][3] if hit[5] else s[2]) <= HEAVY
                        if light or not got[u][0]: got[u] = hit
                        if light or not front: break                    # on a front page any photo of the museum will do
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
    read((_home(e, info) for e in bare), True)
    for e in bare:
        c = cache.get(_home(e, info))
        if c and c[0]: backup.setdefault(e.get("v"), c)
    n, light = collections.Counter(), {}         # one page may list a small version of a picture and another page not
    for c in cache.values():
        if len(c) > 5 and c[5] and (c[0] not in light or c[5][3] < light[c[0]][3]): light[c[0]] = c[5]
    shown = {}
    for e in want:
        c = cache[e["u"]] if own(e) else backup.get(e.get("v"))
        if c:
            s = light.get(c[0]) or [*c[:3], c[4] if len(c) > 4 else 0]
            e["im"] = [s[0], round(s[1] / s[2], 2)] + ([] if own(e) else [1])
            shown[s[0]] = s[3]
        n["own" if own(e) else "backup" if c else "none"] += 1
    keep = {e["u"] for e in want} | {_home(e, info) for e in want}
    with open(path, "w") as f: json.dump({u: v for u, v in sorted(cache.items()) if u in keep}, f, ensure_ascii=False, indent=0)
    n["mb"], n["heavy"] = round(sum(shown.values()) / 1e6, 1), sum(b > 2 * LIGHT for b in shown.values())
    print(f"  exhibition pictures: {n['mb']} MB together, {n['heavy']} over 300 KB")
    return dict(n)
