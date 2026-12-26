"""De Nieuwe Liefde (denieuweliefde.com/agenda): talks, literary evenings, philosophy and readings at Da Costakade.

The agenda page is server-rendered: one .event-list__item per programme with the title split into spans, a date
without year ("zo 13 dec"), a start time and a subtitle. Most programmes are in Dutch, so they carry nl=1.
"""
import datetime, re
from html import unescape
from _dates import near

MON = {"jan": 1, "feb": 2, "mrt": 3, "maa": 3, "apr": 4, "mei": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dec": 12}
ITEM = re.compile(r'<div class="event-list__item".*?(?=<div class="event-list__item"|$)', re.S)


def _txt(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _cat(t):
    t = t.lower()
    if re.search(r"voorlees|kinder|jaar\)", t): return "community"
    if re.search(r"workshop|schrijfles|cursus|masterclass", t): return "class"
    if re.search(r"concert|muziek|live", t): return "music"
    if re.search(r"film", t): return "film"
    return "talk"


def parse(text, today):
    out, seen = [], set()
    for blk in ITEM.findall(text):
        a = re.search(r'class="event-list__link[^"]*" href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        d = re.search(r'event-list__date">([^<]+)<', blk)
        if not (a and d): continue
        title = _txt(a.group(2))
        m = re.search(r"(\d{1,2})\s+([a-z]{3})", d.group(1).lower())
        if not (title and m and m.group(2) in MON): continue
        day = near(int(m.group(1)), MON[m.group(2)], today)
        if not day or day < today: continue
        tm = re.search(r'event-list__time">\s*(\d{1,2}[:.]\d{2})', blk)
        sub = re.search(r'event-list__subtitle">(.*?)</h4>', blk, re.S)
        if re.search(r"geannuleerd|afgelast", _txt(blk), re.I): continue
        e = {"t": title, "d": day.isoformat(), "v": "De Nieuwe Liefde", "u": a.group(1), "c": _cat(title + " " + (sub.group(1) if sub else "")),
             "s": "nieuweliefde", "nl": 1}
        if tm: e["h"] = tm.group(1).replace(".", ":").zfill(5)
        if sub and _txt(sub.group(1)): e["b"] = _txt(sub.group(1))[:220]
        if "uitverkocht" in _txt(blk).lower(): e["so"] = 1
        k = (e["t"], e["d"], e.get("h"))
        if k in seen: continue
        seen.add(k); out.append(e)
    return out


LIST = "https://denieuweliefde.com/agenda/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"


def fetch(dirpath):
    import os, subprocess
    os.makedirs(dirpath, exist_ok=True)
    path = os.path.join(dirpath, "list.html")
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", path, "-w", "%{http_code}", LIST], capture_output=True, text=True)
    if r.stdout.strip() != "200": raise RuntimeError("nieuweliefde agenda not reachable")
    return len(parse(open(path, errors="ignore").read(), datetime.date.today()))


def load(dirpath):
    import os
    p = os.path.join(dirpath, "list.html")
    return (open(p, errors="ignore").read() if os.path.exists(p) else ""), {}


def parse_pages(html, details, today):
    return parse(html, today)
