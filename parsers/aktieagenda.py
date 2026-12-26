"""Aktie Agenda (aktieagenda.nl): national calendar of actions, protests, meetings and markets from the grassroots
movement (environment, peace, housing, refugees, anti-nuclear and more).

The full list is one server-rendered page (/bin/). Each entry has a date line ("Zaterdag 28 november @ Willem
Fenengastraat 19-23, Amsterdam - 10:00-16:00", sometimes with a year or "t/m" end day), a kind (Fietstocht, Webinar),
a title, a description with the price and an organiser link. Only entries whose place is Amsterdam are kept. They are
shown as protest and activism, reclassified in build.py like the other protest agendas, and Dutch text is translated.
"""
import datetime, html, re, subprocess
from _dates import make_date

URL = "https://www.aktieagenda.nl/bin/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
MON = {"januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7, "augustus": 8, "september": 9,
       "oktober": 10, "november": 11, "december": 12}
DATE = re.compile(r"(\d{1,2})\s+(" + "|".join(MON) + r")(?:\s+(20\d\d))?", re.I)
AMS = re.compile(r"\bamsterdam(?:-[a-z]+)?\b", re.I)


def fetch(out):
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", out, "-w", "%{http_code}", URL], capture_output=True, text=True)
    if r.stdout.strip() != "200": raise RuntimeError(f"aktieagenda answered {r.stdout.strip()}")
    return len(parse(open(out, errors="ignore").read(), datetime.date.today()))


def _t(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _day(m, today):
    return make_date(int(m.group(1)), MON[m.group(2).lower()], m.group(3), today)


def parse(text, today):
    out, seen = [], set()
    for blk in text.split('<div class="middenblok">')[1:]:
        dl = re.search(r'class="datum">(.*?)</span>', blk, re.S)
        ti = re.search(r'class=titel>(.*?)</span>', blk, re.S)
        if not (dl and ti): continue
        line = _t(dl.group(1))
        when, _, rest = line.partition("@")
        place, _, times = rest.rpartition(" - ") if " - " in rest else (rest, "", "")
        if not AMS.search(place): continue
        ds = list(DATE.finditer(when))
        if not ds: continue
        d = _day(ds[0], today)
        if not d: continue
        end = _day(ds[1], today) if len(ds) > 1 else None
        if (end or d) < today: continue
        title = _t(ti.group(1))
        kind = re.search(r'class=vorm>(.*?)</span>', blk, re.S); kind = _t(kind.group(1)) if kind else ""
        desc = re.search(r'class=omschrijving>(.*?)</span>', blk, re.S); desc = _t(desc.group(1)) if desc else ""
        link = re.search(r'class=adres>.*?href="([^"]+)"', blk, re.S)
        e = {"t": title[:1].upper() + title[1:], "d": d.isoformat(), "u": link.group(1) if link else URL, "c": "protest",
             "s": "aktieagenda", "tl": 1}
        if end and end > d: e["ed"] = end.isoformat()
        tm = re.findall(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", times)
        if tm and not e.get("ed"):
            e["h"] = f"{int(tm[0][0]):02d}:{tm[0][1]}"
            if len(tm) > 1: e["eh"] = f"{int(tm[1][0]):02d}:{tm[1][1]}"
        elif tm: e["h"] = f"{int(tm[0][0]):02d}:{tm[0][1]}"
        pl = re.sub(r",?\s*\d{4}\s?[A-Z]{2}\b", "", place).strip(" ,")
        pl = re.sub(r",?\s*Amsterdam(?:-[a-z]+)?\s*$", "", pl, flags=re.I).strip(" ,")
        parts = [x.strip() for x in pl.split(",") if x.strip()]
        if len(parts) > 1 and re.search(r"\d", parts[1]) and not re.search(r"\d", parts[0]): pl = parts[0]   # "Café de Ceuvel, Korte Papaverweg 4"
        e["v"] = pl or "Amsterdam"
        e["u"] = re.sub(r"[?&](?:utm|act)_[^&]*", "", e["u"]).rstrip("?&")
        if re.search(r"\bgratis\b|\bfree\b", desc, re.I): e["p"] = "Free"
        else:
            pm = re.search(r"€\s*(\d+(?:,\d{2})?)", desc)
            if pm: e["p"] = "€" + pm.group(1).replace(",00", "")
        b = " · ".join(x for x in (kind, desc) if x)
        if b: e["b"] = b[:220]
        k = (e["t"], e["d"])
        if k in seen: continue
        seen.add(k); out.append(e)
    return out
