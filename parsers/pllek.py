"""Pllek (pllek.nl/agenda): live music, film, yoga, workshops and specials at NDSM.

The agenda is one server-rendered page. Each item is a link, a Dutch date without year ("vr 27 nov"), a time range,
a heading with the title and a short text. The recurring restaurant background music ("Dine & DJ") is a dinner
setting rather than an event, so it is left out. Kids' afternoons (Ruige Rakkers) count as community.
"""
import datetime, os, re, subprocess
from html import unescape
from _dates import near

LIST = "https://pllek.nl/agenda/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
MON = {"jan": 1, "feb": 2, "mrt": 3, "apr": 4, "mei": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dec": 12}
ITEM = re.compile(r"\[L:(https://pllek\.nl/[^\]]+)\]\s*(?:ma|di|wo|do|vr|za|zo)\s+(\d{1,2})\s+([a-z]{3})\s+(\d{1,2}:\d{2})(?:\s*-\s*(\d{1,2}:\d{2}))?"
                  r"\s*##H\s*(?:\[L:[^\]]+\]\s*)?(.*?)##/H(.*?)(?=Tickets|Lees meer|\[L:|$)")
SKIP = re.compile(r"^dine\s*&\s*dj", re.I)


def _flat(html):
    x = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
    x = re.sub(r"<h[1-6][^>]*>", " ##H ", x)
    x = re.sub(r"</h[1-6]>", " ##/H ", x)
    x = re.sub(r'<a [^>]*href="(https://pllek\.nl/[^"]+)"[^>]*>', r" [L:\1] ", x)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", x)))


def _cat(url, t):
    u = url.split("/")[3] if url.count("/") > 3 else ""
    s = (u + " " + t).lower()
    if "film" in s: return "film"
    if "yoga" in s or "workshop" in s: return "class"
    if "ruige-rakkers" in s or "kids" in s: return "community"
    if "live" in s or "concert" in s: return "live"
    if re.search(r"\bdj\b|party|feest", s): return "club"
    return "other"


def parse(html, today):
    out, seen = [], set()
    for m in ITEM.finditer(_flat(html)):
        url, day, mon, h, eh, title, blurb = m.groups()
        title = re.sub(r"\s*\[L:[^\]]+\]\s*", " ", title).strip()
        if not title or SKIP.search(title) or mon not in MON: continue
        d = near(int(day), MON[mon], today)
        if not d or d < today: continue
        k = (title, d, h)
        if k in seen: continue
        seen.add(k)
        e = {"t": title, "d": d.isoformat(), "h": h.zfill(5), "v": "Pllek", "u": url, "c": _cat(url, title), "s": "pllek", "nl": 1}
        if eh and eh != h: e["eh"] = eh.zfill(5)
        b = re.sub(r"\s*\[\.\.\.\]\s*$", "...", re.sub(r"\[L:[^\]]+\]", "", blurb)).strip()
        if b: e["b"] = b[:220]
        if re.search(r"english|engels", title + " " + b, re.I): e.pop("nl")
        out.append(e)
    return out


def fetch(dirpath):
    os.makedirs(dirpath, exist_ok=True)
    path = os.path.join(dirpath, "list.html")
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", path, "-w", "%{http_code}", LIST], capture_output=True, text=True)
    if r.stdout.strip() != "200": raise RuntimeError("pllek agenda not reachable")
    return len(parse(open(path, errors="ignore").read(), datetime.date.today()))


def load(dirpath):
    p = os.path.join(dirpath, "list.html")
    return (open(p, errors="ignore").read() if os.path.exists(p) else ""), {}


def parse_pages(html, details, today):
    return parse(html, today)
