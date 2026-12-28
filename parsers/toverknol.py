"""Kindertheater De Toverknol (detoverknol.nl): one children's show at a time, for four to six weeks. The site has no list of dates:
the page of shows says from when to when each one runs and at what hours, the front page on which days of the week they play
("Elke woensdag (10.30 & 14.00 uur) , zaterdag en zondag (10.30, 12.15 & 14.00 uur)"). One line per playing day."""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import MONTHS, WEEKDAYS, in_order, near
except ImportError:
    from parsers import _net
    from parsers._dates import MONTHS, WEEKDAYS, in_order, near

SITE = "https://www.detoverknol.nl/"
SHOWS = SITE + "kindervoorstellingen-amsterdam"
AHEAD = 120
DAY = r"(?:maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag)"
WEEK = re.compile(rf"\bElke ((?:{DAY}[^.]*?\([^)]*\)[ ,]*(?:en )?)+)", re.I)
GROUP = re.compile(rf"((?:{DAY}(?:\s*,\s*|\s+en\s+|\s*&\s*|\s+)?)+)\(([^)]*)\)", re.I)
RUN = re.compile(rf"speelt van\s*{DAY},? (\d{{1,2}}) (\w+)(?: (20\d\d))?\s*t/m\s*{DAY},? (\d{{1,2}}) (\w+)(?: (20\d\d))?", re.I)
HOUR = re.compile(r"(\d{1,2})[.:](\d\d)")
AGES = re.compile(r"(\d{1,2})[.:](\d\d) uur \((\d+) t/m (\d+) jaar\)")
CLOSED = {(12, 25), (12, 26), (12, 31), (1, 1)}      # Christmas and New Year are not in its rule


def fetch(out, today=None):
    pages = [_net.get(SITE)[0], _net.get(SHOWS)[0]]
    n = len(parse(json.dumps(pages), today or datetime.date.today()))
    if not WEEK.search(_txt(pages[0])) or not RUN.search(_txt(pages[1])): raise RuntimeError("the days or the shows are written differently now")
    with open(out, "w") as f: json.dump(pages, f, ensure_ascii=False)
    return n


def _txt(html): return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ")).strip()


def _week(front):
    """{weekday: ["10:30", "14:00"]}"""
    out, m = {}, WEEK.search(_txt(front))
    for days, hours in GROUP.findall(m.group(1)) if m else []:
        for w in re.findall(DAY, days, re.I): out[WEEKDAYS[w.lower()]] = [f"{int(h):02d}:{mi}" for h, mi in HOUR.findall(hours)]
    return out


def _date(d, m, y, today):
    m = MONTHS.get(m.lower())
    if not m: return None
    return datetime.date(int(y), m, int(d)) if y else near(int(d), m, today)


def parse(text, today):
    front, shows = json.loads(text)
    week, out = _week(front), []
    for h2 in BeautifulSoup(shows, "html.parser").find_all("h2"):
        block = _txt(str(h2.parent))
        run = RUN.search(block)
        if not run: continue
        first, last = _date(*run.group(1, 2, 3), today), _date(*run.group(4, 5, 6), today)
        if not first or not last: continue
        if last < first: first, last = in_order(first, last, today)
        ages = {f"{int(h):02d}:{mi}": f"{a} to {b}" for h, mi, a, b in AGES.findall(block)}
        price = re.search(r"€\s*(\d+)(?:,(\d\d))?", block)
        day = max(first, today)
        while day <= min(last, today + datetime.timedelta(days=AHEAD)):
            hours = week.get(day.weekday())
            if hours and (day.month, day.day) not in CLOSED:
                at = [h + (f" (ages {ages[h]})" if h in ages else "") for h in hours]
                out.append({"t": _txt(str(h2)), "d": day.isoformat(), "h": hours[0], "v": "Kindertheater De Toverknol", "addr": "Kerkstraat 174", "u": SHOWS, "c": "kids", "s": "toverknol", "nl": 1,
                            "b": "Children's theatre in Dutch. Starts at " + (", ".join(at[:-1]) + " and " if len(at) > 1 else "") + at[-1] + ".",
                            **({"p": "€" + price.group(1) + (f",{price.group(2)}" if price.group(2) and price.group(2) != "00" else "")} if price else {})})
            day += datetime.timedelta(days=1)
    return out
