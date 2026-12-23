"""Orgelpark (orgelpark.nl/en/agenda): organ and new music concerts in a former church at the Vondelpark.
Server-rendered list; each article.listitem has a link, a <time datetime="2026-11-26T20:15"> and a title."""
import datetime, re
try:
    from _listpage import txt, fetch_to
except ImportError:
    from parsers._listpage import txt, fetch_to

LIST = "https://www.orgelpark.nl/en/agenda"


def fetch(dirpath):
    return len(parse(fetch_to(dirpath, LIST), datetime.date.today()))


def load(dirpath):
    from os.path import join, exists
    p = join(dirpath, "list.html")
    return (open(p, errors="ignore").read() if exists(p) else ""), {}


def parse(html, today):
    out, seen = [], set()
    for art in re.findall(r'<article class="listitem".*?</article>', html, re.S):
        a = re.search(r'<a href="([^"]+)"', art); tm = re.search(r'datetime="(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})"', art)
        t = re.search(r'class="listitem-title">(.*?)</h2>', art, re.S)
        if not (a and tm and t): continue
        if tm.group(1) < today.isoformat(): continue
        title = txt(t.group(1))
        if re.search(r"geannuleerd|cancel+ed|afgelast", title, re.I): continue
        h = tm.group(2)
        e = {"t": title, "d": tm.group(1), "v": "Orgelpark", "u": a.group(1).replace("#", "%23"),   # "festival-#5" is part of the address; a bare # gives a 404
             "c": "classical", "s": "orgelpark"}
        if h != "13:13": e["h"] = h      # 13:13 is a placeholder the site uses when the time is not set yet
        k = (title, e["d"], h)
        if k in seen: continue
        seen.add(k); out.append(e)
    return out


def parse_pages(html, details, today):
    return parse(html, today)
