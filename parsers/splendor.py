"""Splendor Amsterdam (splendoramsterdam.com/en/agenda): a musicians' collective in an old bathhouse; jazz,
classical, improvised and new music most nights. Server-rendered pages of 20; each div.event has a date line
("Thu. 26 nov 2026 / 20:00 uur"), an optional line above the title, the title and a short text. Prices come from
the Stager ticket shop through pageprices.py."""
import datetime, os, re, time
try:
    import _pager
    from _listpage import txt, fetch_to, NL_MON
except ImportError:
    from parsers import _pager
    from parsers._listpage import txt, fetch_to, NL_MON

LIST = "https://www.splendoramsterdam.com/en/agenda"
BASE = "https://www.splendoramsterdam.com"


def fetch(dirpath):
    today, first, key = datetime.date.today(), fetch_to(dirpath, LIST), lambda e: (e["t"], e["d"], e["h"])
    seen, rest = {key(e) for e in parse(first, today)}, _pager.pattern(first, LIST)
    for f in os.listdir(dirpath):
        if re.fullmatch(r"p\d+\.html", f): os.remove(os.path.join(dirpath, f))
    for n in range(2, 13) if rest else ():
        time.sleep(1.5)
        try: more = parse(fetch_to(dirpath, rest.replace("{n}", str(n)), f"p{n:02d}.html"), today)
        except RuntimeError: more = []
        new = {key(e) for e in more} - seen
        if not new:                                   # past the last page the site shows the first one again
            if os.path.exists(f := os.path.join(dirpath, f"p{n:02d}.html")): os.remove(f)
            break
        seen |= new
    return len(seen)


def load(dirpath):
    names = sorted(f for f in os.listdir(dirpath) if re.fullmatch(r"(?:list|p\d+)\.html", f)) if os.path.isdir(dirpath) else []
    return "\n".join(open(os.path.join(dirpath, f), errors="ignore").read() for f in names), {}


def parse(html, today):
    out, seen = [], set()
    for blk in html.split('<div class="event">')[1:]:
        a = re.search(r'<a class="text" href="([^"]+)">(.*?)</a>', blk, re.S)
        dt = re.search(r'class="date[^"]*">(.*?)</span>', blk, re.S)
        if not (a and dt): continue
        w = txt(dt.group(1))
        m = re.search(r"(\d{1,2})\s+([a-z]{3})\w*\s+(\d{4})\s+(\d{1,2}[:.]\d{2})", w, re.I)
        if not m or m.group(2).lower() not in NL_MON: continue
        try: d = datetime.date(int(m.group(3)), NL_MON[m.group(2).lower()], int(m.group(1)))
        except ValueError: continue
        if d < today: continue
        inner = a.group(2)
        title = re.search(r'class="title">(.*?)</span>', inner, re.S)
        if not title: continue
        t = txt(title.group(1))
        top = re.search(r'class="sub-title top">(.*?)</span>', inner, re.S)
        sub = re.search(r'class="sub-title">(.*?)</span>', inner, re.S)
        top, sub = (txt(top.group(1)).rstrip(": ") if top else ""), (txt(sub.group(1)) if sub else "")
        if re.search(r"geannuleerd|cancel+ed|afgelast", t + " " + sub, re.I): continue
        s = (t + " " + sub + " " + top).lower()
        c = "community" if re.search(r"kids|kinder|familie|family", s) else ("classical" if re.search(r"classical|klassiek|piano|strijk|string quartet|baroque|barok", s) else "live")
        top = re.sub(r"\s*member concert\s*", " ", top, flags=re.I).strip()
        who = re.sub(r"\s+(?:presents?|presenteert)$", "", top, flags=re.I)
        if who.lower() in t.lower() or re.match(r"splendor$|venue rental", who, re.I): top = ""        # "Vasile Nedea presents: Ledenconcert Vasile Nedea"
        e = {"t": (top + ": " + t) if top and len(top) < 40 else t, "d": d.isoformat(), "h": m.group(4).replace(".", ":").zfill(5),
             "v": "Splendor", "u": BASE + a.group(1) if a.group(1).startswith("/") else a.group(1), "c": c, "s": "splendor"}
        if re.search(r"member concert|ledenconcert|free for members", blk, re.I): e["lb"] = "Members' concert"
        if sub: e["b"] = sub[:220]
        k = (e["t"], e["d"], e["h"])
        if k in seen: continue
        seen.add(k); out.append(e)
    return out


def parse_pages(html, details, today):
    return parse(html, today)
