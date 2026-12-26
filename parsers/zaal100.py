"""Zaal 100 (zaal100.nl/programma): volunteer-run stage in De Baarsjes for improvised music, jazz, poetry and vegan
community dinners. One server-rendered page; each article.agenda-item has day, date (dd mm), time, price, a line above
the title, the title and a line below it. The gallery's exhibition ("tot 30 januari") and the column with standing nights
("Elke dinsdag", "Eten op maandag woensdag en donderdag") are read from the same page: a standing night makes way for a
dated listing of that evening, also when that one is cancelled, and goes when the page stops naming it."""
import datetime, re
try:
    from _listpage import txt, fetch_to, load, year_for
    from _price import clean as clean_price
    from _dates import find_dates, span
except ImportError:
    from parsers._listpage import txt, fetch_to, load, year_for
    from parsers._price import clean as clean_price
    from parsers._dates import find_dates, span

LIST = "https://www.zaal100.nl/programma/"
DAYS = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
HOLIDAYS = {(12, 24), (12, 25), (12, 26), (12, 31), (1, 1)}      # "every Thursday" says nothing about these: only a dated listing counts
WEEKS = 4                                     # how far ahead a standing night is shown


def fetch(dirpath):
    return len(parse(fetch_to(dirpath, LIST), datetime.date.today()))


def _cat(s):
    s = s.lower()
    if re.search(r"restaurant|dinner|eten|koken|food", s): return "food"
    if re.search(r"stand-?up|comedy", s): return "comedy"
    if re.search(r"po[eë]zie|poetry|open mic", s): return "talk"
    if re.search(r"workshop|meedoen|cursus", s): return "class"
    return "live"


def _exhibitions(html, today):
    for art in re.findall(r'<article class="agenda-item galerie">(.*?)</article>', html, re.S):
        a, title = re.search(r'<a href="([^"]+)"', art), re.search(r'class="titel">(.*?)</h2>', art, re.S)
        pre, post = re.search(r'class="voor-titel">(.*?)</h4>', art, re.S), re.search(r'class="na-titel">(.*?)</h5>', art, re.S)
        ds = find_dates(txt(pre.group(1)), today) if pre else []
        sp = span(ds[0] if len(ds) > 1 else None, ds[-1], today) if ds else None
        if not (a and title and sp): continue
        e = {"t": txt(title.group(1)), "d": sp[0].isoformat(), "v": "Zaal 100", "u": a.group(1), "c": "exhibition", "s": "zaal100"}
        if sp[1]: e["ed"] = sp[1].isoformat()
        if post and txt(post.group(1)): e["b"] = txt(post.group(1))[:220]
        yield e


def _standing(html, today, taken):
    """The column "elkedag": per block a line with the days, a title and a line with price and time."""
    col = re.search(r'<div class="elkedag">(.*?)</aside>', html, re.S)
    for block in re.split(r"<hr\b[^>]*>", col.group(1)) if col else []:
        title, when = re.search(r"<h4\b[^>]*>(.*?)</h4>", block, re.S), re.search(r"<h5\b[^>]*>(.*?)</h5>", block, re.S)
        if not (title and when) or not re.search(r"\b(?:elke|op)\b", txt(when.group(1)), re.I): continue
        wds = [i for i, w in enumerate(DAYS) if re.search(rf"\b{w}\b", txt(when.group(1)), re.I)]
        if not wds or re.search(r"\d|eerste|tweede|derde|laatste", txt(when.group(1)), re.I): continue      # "elke 3e donderdag" is not every week
        note = ", ".join(txt(x) for x in re.findall(r"<p\b[^>]*>(.*?)</p>", block, re.S))
        tm, pr = re.search(r"(?<!\d)(\d{1,2}[:.]\d{2})(?!\d)", note), re.search(r"€\s?(\d+(?:[.,]\d{2})?)(?!\d)", note)
        a, t = re.search(r'<a href="([^"]+)"', title.group(1)), txt(title.group(1))
        e = {"t": t, "v": "Zaal 100", "u": a.group(1) if a else LIST, "c": _cat(t), "s": "zaal100"}
        if tm: e["h"] = tm.group(1).replace(".", ":").zfill(5)
        if re.search(r"\bgratis\b", note, re.I): e["p"] = "Free"
        elif pr: e["p"] = clean_price(pr.group(1))
        b = re.sub(r"\s*\|?\s*(?<!\d)\d{1,2}[:.]\d{2}(?!\d)", "", note).strip(" ,|")
        if re.search(r"[a-z]{3}", b): e["b"] = b[:220]
        for i in range(7 * WEEKS):
            d = today + datetime.timedelta(days=i)
            if (d.month, d.day) in HOLIDAYS: continue
            if d.weekday() in wds and not (e["c"] != "food" and d in taken): yield {**e, "d": d.isoformat()}


def parse(html, today):
    out, seen, taken = [], set(), set()       # taken: evenings with a dated listing
    for art in re.findall(r'<article class="agenda-item">(.*?)</article>', html, re.S):
        a = re.search(r'<a href="([^"]+)"', art)
        dd = re.search(r'class="datum">(\d{1,2})</span><span class="maand">(\d{1,2})<', art)
        title = re.search(r'class="titel">(.*?)</h2>', art, re.S)
        if not (a and dd and title): continue
        d = year_for(today, int(dd.group(2)), int(dd.group(1)))
        if not d or d < today: continue
        t = txt(title.group(1))
        pre = re.search(r'class="voor-titel">(.*?)</h4>', art, re.S); post = re.search(r'class="na-titel">(.*?)</h5>', art, re.S)
        pre, post = txt(pre.group(1)) if pre else "", txt(post.group(1)) if post else ""
        if _cat(" ".join([t, pre, post])) != "food": taken.add(d)
        if re.search(r"afgelast|geannuleerd|moest afzeggen", t + " " + pre + " " + post, re.I): continue
        e = {"t": t, "d": d.isoformat(), "v": "Zaal 100", "u": a.group(1), "c": _cat(" ".join([t, pre, post])), "s": "zaal100"}
        tm = re.search(r'class="tijd[^"]*">(\d{1,2}[:.]\d{2})', art)
        if tm: e["h"] = tm.group(1).replace(".", ":").zfill(5)
        pr = re.search(r'class="prijs">(.*?)</div>', art, re.S)
        if pr:
            p = txt(pr.group(1))
            if re.search(r"gratis|free", p, re.I): e["p"] = "Free"
            elif re.search(r"sliding|pay what|donati", p, re.I):
                m = re.search(r"(\d+)\s*-\s*(\d+)", p); e["p"] = f"€{m.group(1)}–{m.group(2)}, pay what you can" if m else "Pay what you can"
            else:
                m = re.search(r"(\d+(?:[.,]\d{1,2})?)", p)
                if m: e["p"] = clean_price(m.group(1))
        b = " · ".join(x for x in (pre, post) if x)
        if b: e["b"] = b[:220]
        k = (e["t"], e["d"], e.get("h"))
        if k in seen: continue
        seen.add(k); out.append(e)
    return out + list(_exhibitions(html, today)) + list(_standing(html, today, taken))


def parse_pages(html, details, today):
    return parse(html, today)
