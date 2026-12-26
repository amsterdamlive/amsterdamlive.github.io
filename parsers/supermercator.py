"""Supermercator (supermercator.nl): a self-run cultural space with two weekly programmes on its Google Sites pages,
which only show their text in a browser (fetch.py renders them to markdown).

- CiNEMercator: four cinephiles each pick one film a month. Entries are "18-11", director, TITLE, year, then a
  description. Doors 19:30, film 20:00, ticket €3 (stated at the top of the page).
- 60/40 playspace: a workshop every Thursday, 19:00 to 21:00. Entries are "Nov 26", the title linked to the ticket
  shop and a description. Fee €20, with a sliding scale for those who can't afford it.
"""
import datetime, re
from _dates import near

VENUE = "Supermercator"
CINE = "https://www.supermercator.nl/cinemercator"
PLAY = "https://www.supermercator.nl/6040-playspace/6040-playspace-agenda"
EN_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _date(day, mon, today):
    return near(day, mon, today)


def _clean(s):
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    return re.sub(r"\s+", " ", s.replace("\\*", "*")).strip()


def parse_cine(md, today):
    out = []
    price = re.search(r"ticket\s*(\d+(?:[.,]\d{2})?)\s*€|ticket\s*€\s*(\d+(?:[.,]\d{2})?)", md, re.I)
    p = "€" + (price.group(1) or price.group(2)).replace(".", ",") if price else None
    start = re.search(r"start\s*(\d{1,2})[:.](\d{2})", md, re.I)
    h = f"{int(start.group(1)):02d}:{start.group(2)}" if start else "20:00"
    blocks = re.split(r"\n\s*(\d{1,2})-(\d{1,2})\s*\n", md)
    for i in range(1, len(blocks) - 2, 3):
        d = _date(int(blocks[i]), int(blocks[i + 1]), today)
        lines = [l.strip() for l in blocks[i + 2].split("\n") if l.strip()]
        if not d or d < today or len(lines) < 2: continue
        director, title = lines[0], lines[1]
        year = lines[2] if len(lines) > 2 and re.fullmatch(r"(19|20)\d\d", lines[2]) else ""
        if not re.search(r"[A-Za-z]", title): continue
        e = {"t": title.title() if title.isupper() else title, "d": d.isoformat(), "h": h, "v": VENUE, "u": CINE,
             "c": "film", "s": "supermercator"}
        if p: e["p"] = p
        desc = " ".join(_clean(l) for l in lines[3 if year else 2:] if not l.startswith("This film is chosen"))
        e["b"] = (f"{director}{', ' + year if year else ''}. " + desc)[:220]
        out.append(e)
    return out


DATE_LINE = re.compile(r"(?im)^\s*([a-z]{3})[a-z]*\.?\s+(\d{1,2})\s*$")
STOP = re.compile(r"(?im)^\s*(\[tickets\]|to keep our space running|page updated)")


def parse_play(md, today):
    """Entries are a date line ("Nov 26" or "DEC 3"), a title (plain or linked to the ticket shop) and a description.
    The ticket link may also sit under the description as [tickets](...)."""
    out = []
    marks = [m for m in DATE_LINE.finditer(md) if m.group(1).lower() in EN_MON]
    for i, m in enumerate(marks):
        d = _date(int(m.group(2)), EN_MON[m.group(1).lower()], today)
        if not d or d < today: continue
        chunk = md[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(md)]
        tick = re.search(r"\[tickets?\]\(([^)]+)\)", chunk, re.I)
        stop = STOP.search(chunk)
        lines = [l.strip() for l in (chunk[:stop.start()] if stop else chunk).split("\n") if l.strip()]
        if not lines: continue
        lm = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", lines[0])
        title = _clean(lm.group(1) if lm else lines[0])
        if not re.search(r"[A-Za-z]", title): continue
        url = (lm.group(2) if lm else None) or (tick.group(1) if tick else PLAY)
        out.append({"t": title.title() if title.isupper() else title, "d": d.isoformat(), "h": "19:00", "eh": "21:00",
                    "v": VENUE, "u": url, "c": "workshop", "s": "supermercator", "p": "€20, pay what you can",
                    "b": _clean(" ".join(lines[1:]))[:220]})
    return out


def parse(md, today):
    """md holds both rendered pages, each starting with its SOURCE line."""
    parts = re.split(r"(?m)^SOURCE: (\S+)\s*$", md)
    out = []
    for i in range(1, len(parts) - 1, 2):
        out += parse_cine(parts[i + 1], today) if "cinemercator" in parts[i] else parse_play(parts[i + 1], today)
    return out
