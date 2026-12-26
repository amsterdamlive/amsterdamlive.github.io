"""Parser for De Hallen Amsterdam (dehallen-amsterdam.nl/en/agenda, markdown dump).

Cards: '[Category / ### Title / Space / , / date text / blurb](/en/agenda/slug)'. The page repeats cards (a featured
block and the full agenda), so duplicates are dropped. Cinema (De Filmhallen has its own source) and shop pop-ups are
skipped, and so are standing programmes that run for weeks (e.g. the weekly talk-show audience).
Dates come in many styles: '14.10.2026', '16 & 17 October 2026', 'October 17', 'October 29 to November 8',
'9 oktober t/m 29 oktober', 'Sunday, November 1st', 'Vandaag'. The cards give no start times.
"""
import re
from datetime import date, timedelta

try:
    from _dates import find_dates, in_order, lead_days, make_date, span
except ImportError:  # pragma: no cover
    from parsers._dates import find_dates, in_order, lead_days, make_date, span

BASE = "https://www.dehallen-amsterdam.nl"
CARD = re.compile(r"\[([^\n\]]+)\n\s*###\s*([^\n]+)\n\s*([^\n]+)\n\s*,\n\s*([^\n]+)\n(.*?)\]\((/en/agenda/[^)]+)\)", re.S)
SKIP_CAT = re.compile(r"^(film|shops?)$", re.I)
CAT = [
    (r"expo", "exhibition"), (r"market", "community"), (r"music", "music"), (r"workshop", "workshop"),
    (r"famil|kids", "kids"), (r"talk|lecture", "talk"), (r"food", "food"), (r"theat|perform", "theatre"),
]


def _category(raw):
    for rx, c in CAT:
        if re.search(rx, raw, re.I):
            return c
    return "other"


def _dates(dl, today):
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(20\d\d)\b", dl)
    if m:
        try:
            return [date(int(m.group(3)), int(m.group(2)), int(m.group(1)))], False
        except ValueError:
            return [], False
    if re.search(r"\b(vandaag|today)\b", dl, re.I):
        return [today], False
    lead = lead_days(dl, today)
    if lead:
        return lead, False
    ds = find_dates(dl, today)
    ranged = bool(re.search(r"\bt/m\b|\bto\b|\buntil\b|\btill\b|–", dl, re.I)) and len(ds) >= 2
    return ds, ranged


MON3 = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
LIST = re.compile(r"\[(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(\d{1,2})\s+([A-Z][a-z]{2})\s+[A-Z][a-z]{2}\s+\d{1,2}\s+up to\s+(\d{1,2})\s+([A-Z][a-z]{2})\s+"
                  r"([^\n#\]]+?)\s+###\s+([^\n]+)\s+([^\n]+)\s+,\s+([^\]]*)\]\((/en/agenda/[^)]+)\)\s*\n?\s*([^\n\[]*)")
TIME = re.compile(r"(\d{1,2})[:.](\d{2})\s*([AP]M)?\s*(?:-|\u2013|to)\s*(\d{1,2})[:.](\d{2})\s*([AP]M)?", re.I)


def _hm(h, m, ap):
    h = int(h)
    if ap: h = h % 12 + (12 if ap.upper() == "PM" else 0)
    return f"{h:02d}:{m}"


def parse_list(text, today):
    """The paged agenda list (Webflow): 'Wed 9 Dec / Dec 9 up to 9 Dec / Category / ### Title / Space , 3:00 PM - 3:30 PM'."""
    out = []
    for m in LIST.finditer(text):
        d1, m1, d2, m2, raw_cat, title, space, tm, path, dates = m.groups()
        if SKIP_CAT.match(raw_cat.strip()) or m1.lower() not in MON3 or m2.lower() not in MON3: continue
        yr = re.search(r"(20\d\d)", dates); y = yr.group(1) if yr else None
        start, end = make_date(int(d1), MON3[m1.lower()], y, today), make_date(int(d2), MON3[m2.lower()], y, today)
        if not start or not end: continue
        if y and end < start: end = end.replace(year=end.year + 1)
        start, end = in_order(start, end, today)
        if end < today or start > today + timedelta(days=240): continue
        cat = _category(raw_cat)
        title = title.strip()
        venue = "De Hallen" + (f" · {space.strip()}" if space.strip() and not space.strip().startswith("De Hallen") else "")
        e = {"t": title, "c": cat, "v": venue, "u": BASE + path, "s": "dehallen"}
        if (end - start).days > 1:
            if cat != "exhibition" and (end - start).days > 14: continue     # standing programmes (weekly talk-show audience)
            sp = span(start, end, today) if cat == "exhibition" else (max(start, today), end)
            if not sp: continue
            e["d"] = sp[0].isoformat()
            if sp[1] and sp[1] != sp[0]: e["ed"] = sp[1].isoformat()
        else:
            e["d"] = max(start, today).isoformat() if start < today else start.isoformat()
            t = TIME.search(tm)
            if t:
                e["h"] = _hm(t.group(1), t.group(2), t.group(3) or t.group(6))
                eh = _hm(t.group(4), t.group(5), t.group(6))
                if eh != e["h"]: e["eh"] = eh
        out.append(e)
    return out


def parse(text, today):
    out, seen = [], set()
    listed = parse_list(text, today)
    for m in CARD.finditer(text):
        raw_cat, title, space, dl, _rest, path = m.groups()
        if SKIP_CAT.match(raw_cat.strip()):
            continue
        cat = _category(raw_cat)
        ds, ranged = _dates(dl, today)
        if not ds:
            continue
        title = title.strip()
        venue = "De Hallen" + (f" · {space.strip()}" if space.strip() and not space.strip().startswith("De Hallen") else "")
        url = BASE + path
        if ranged or (re.search(r"vanaf|from", dl, re.I) and len(ds) >= 2):
            start, end = ds[0], ds[-1]
            if cat == "exhibition":
                sp = span(start, end, today)
                if not sp or (title, sp[0]) in seen:
                    continue
                seen.add((title, sp[0]))
                e = {"t": title, "d": sp[0].isoformat(), "c": cat, "v": venue, "u": url, "s": "dehallen"}
                if sp[1]:
                    e["ed"] = sp[1].isoformat()
                out.append(e)
            elif (end - start).days <= 14 and end >= today:
                d0 = max(start, today)
                key = (title, d0)
                if key not in seen:
                    seen.add(key)
                    out.append({"t": title, "d": d0.isoformat(), "ed": end.isoformat(), "c": cat, "v": venue,
                                "u": url, "s": "dehallen"})
            continue
        for d in ds:
            if d < today or d > today + timedelta(days=240) or (title, d) in seen:
                continue
            seen.add((title, d))
            out.append({"t": title, "d": d.isoformat(), "c": "exhibition" if cat == "exhibition" else cat, "v": venue,
                        "u": url, "s": "dehallen"})
    have = {(e["u"], e["d"]) for e in listed}
    return listed + [e for e in out if (e["u"], e["d"]) not in have]
