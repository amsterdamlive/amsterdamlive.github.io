"""Read an agenda page by what is on it, not by how it is styled.

Every reader that names CSS classes breaks when a venue changes its design. This one looks for what an agenda always
has: a link to the event, with a date and a title next to it. It works like this:

  1. schema.org Event data in the page is used when there is any (nothing to guess).
  2. Otherwise every link to an event is grown to the largest block of the page that still belongs to that one link.
  3. In that block it reads the date (Dutch or English, most notations), the times, the title and the text.
     When the block has times but no date, the last date heading above it counts ("Friday 9 January", then the shows).

What keeps it honest: a weekday next to a date has to be right for that date, a past date without a year is not moved
to next year unless the weekday says so, and an item without a clear date or title is left out instead of guessed.

    read(html, url, today, **options) -> [{"t", "d", "h", "eh", "ed", "u", "txt", "so"}]

Options (all optional; most venues need none):
    link   regex the event link must match             item   CSS selector of one event, when a page has no event links
    title  CSS selector of the title inside a block    date   CSS selector of the date inside a block
    skip   regex on the title: not an event            scope  CSS selector of the part of the page that is the agenda
    recur  True: "every first Saturday" gives the coming dates; heads  True: an item without a time also belongs to the date heading above it
    tpl    True: the page keeps its content inside <template> tags (sites built with Vue)
    stamp  attribute of the item that holds its date (data-start="20261224")
    nold   True: ignore schema.org data in the page    dayfirst  False: 01/09 means January 9
"""
import json, re
from collections import Counter
from datetime import date, timedelta
from html import unescape
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

try:
    from _dates import MONTHS, WEEKDAYS, in_order, near
except ImportError:
    from parsers._dates import MONTHS, WEEKDAYS, in_order, near

MON = dict(MONTHS, mrt=3, maa=3)
_M = "|".join(sorted(MON, key=len, reverse=True))
_W = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
_WD = rf"(?:\b(?P<w{{0}}>{_W})\b\.?,?\s*(?:de\s+|the\s+)?)?"
# "vr 9 jan 2027", "9 januari", "9th of January '27"
DMY = re.compile(_WD.format("a") + rf"(?<![\d.:€/-])(?P<d>\d{{1,2}})(?:st|nd|rd|th|e)?\.?\s*(?:of\s+)?(?P<m>{_M})\b\.?,?(?:\s*(?P<y>20\d\d)\b|\s*['’](?P<yy>\d\d)\b)?", re.I)
# "Fri, January 9th, 2027"
MDY = re.compile(_WD.format("a") + rf"\b(?P<m>{_M})\b\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?![:.]\d\d)(?:,?\s*(?P<y>20\d\d)\b)?(?P<yy>)", re.I)
ISO = re.compile(r"\b(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)(?!\d)")
NUM = re.compile(_WD.format("a") + r"(?<![\d.:€/-])(?P<d>\d{1,2})(?P<sep>[-./])(?P<m>\d{1,2})(?:(?P=sep)(?P<y>20\d\d|\d\d))?(?![\d:]|[-./]\d|\s*(?:uur|u\b|h\b|hrs|am\b|pm\b))", re.I)
LIST = re.compile(rf"(?<![\d.:€])((?:\d{{1,2}}(?:st|nd|rd|th)?\s*(?:,|&|\+|en|and)\s*)+)(?=\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_M})\b)", re.I)
LIST_WD = re.compile(rf"\b((?:(?:{_W})\b\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s*(?:,|&|\+|en|and)\s*)+)(?=(?:{_W})\b\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_M})\b)", re.I)      # "dinsdag 29 & woensdag 30 december"; not "8+ vr 29 jan"
SPAN1 = re.compile(rf"(?<![\d.:€])(\d{{1,2}})\s*(?:-|–|—|t/m|tot en met|tot|until|till|to)\s*(?=\d{{1,2}}\s+(?:{_M})\b)", re.I)          # "9 - 12 januari"
AND_DAYS = re.compile(r"(?P<ds>(?:\s*,\s*\d{1,2}\b)*\s*(?:&|\band|\+)\s*\d{1,2})(?!\d|[:.]\d|\s*(?:[ap]\.?m\b|uur|u\b|h\b|hrs|years|jaar))(?:,?\s*(?P<y>20\d\d)\b)?", re.I)
TO = re.compile(r"^\s*(?:,?\s*\d{1,2}[:.]\d\d\s*(?:uur|u|h)?\s*)?(?:-|–|—|→|t/m|tot en met|tot|until|till|to|through)\s*(?:\w+\s+)?$", re.I)
UNTIL = re.compile(r"(?:\bt/m|\btot en met|\btot|\buntil|\btill|\bon view until|\bthrough|\bclos(?:es|ing)|\bends?)\s*:?\s*(?:\w+\s+)?$", re.I)
_AP = r"\s*(?P<ap{0}>[ap])\.?m\b\.?"
TIME = re.compile(r"(?<![\d.,:€/-])(?P<h>[01]?\d|2[0-4])\s?(?:[:.]|u|h)(?P<mi>[0-5]\d)(?![\d%]|[.,/-]\d)(?:\s*(?P<ap>[ap])\.?m\b)?", re.I)
TIME12 = re.compile(r"(?<![\d.,:€/-])(?P<h>1[0-2]|0?[1-9])(?P<mi>)\s?(?P<ap>[ap])\.?m\b", re.I)
HOURS = re.compile(r"(?<![\d.,:€/-])(?P<h>[01]?\d(?=\s?u)|2[0-4](?=\s?u)|(?:0?[89]|1\d|2[0-3])(?=\s?h))(?P<mi>)\s?(?:uur|u|h)\b(?P<ap>)", re.I)
UNTIL_H = re.compile(r"(?<!\d)(?<!\d )(?:until|till|tot)\s*(?:ca\.?\s*|about\s*)?$", re.I)
DOORS = re.compile(r"(?:doors?(?:\s*opens?)?|deur(?:en)?(?:\s*(?:open(?:en)?|gaan open))?|zaal\s*open|inloop|open|walk-?in)\s*:?\s*(?:vanaf|from|at|om)?\s*$", re.I)
OPEN = re.compile(r"(?<!door )(?<!doors )(?<!deur )(?<!deuren )(?<!zaal )(?<!\w)open\s*:\s*$", re.I)
DASH = re.compile(r"^\s*(?:uur|u|h|hrs|hours)?\.?\s*(?:-|–|—|→|tot|until|till|to|t/m)\s*(?:ca\.?\s*)?$", re.I)
CLOSED = re.compile(r"\bgeen (?:film|voorstelling|concert)\b|\b(?:zijn|is|are) (?:wij |we )?(?:gesloten|closed)\b|^\W*(?:gesloten|closed)\b", re.I)
SOLD = re.compile(r"\b(?:uitverkocht|sold[ -]?out)\b", re.I)
FAR = 150                                                     # days
OFF = re.compile(r"\b(?:geannuleerd|afgelast|cancell?ed|postponed|verplaatst)\b", re.I)
NOT_TITLE = re.compile(rf"^(?:\W*(?:(?:{_W}|{_M}|tickets?|ticketshop|google agenda|facebook|instagram|privacy policy|zaalverhuur|wachtlijst|waitlist|lees verder|lees (?:meer|verder)|read more|more info(?:rmation)?|meer info(?:rmatie)?|meer|more|info|reserve(?:er|ren|ring)?|"
                       r"bestel(?:len)?|koop|buy|book(?: now)?|tickets? (?:kopen|bestellen)|buy tickets?|koop tickets?|bekijk|view|details?|agenda|programma|program|events?|uitverkocht|sold out|vandaag|today|"
                       r"morgen|tomorrow|gratis|free|uur|hrs?|nieuw|new|van|tot|from|until|to|and|en|om|at|aanvang|start|deur(?:en)? open|doors?|online|try-?out|upcoming|future|past|current|coming up|nu te zien|now on(?: view)?|verwacht|binnenkort|extra|deel|share|ical|google calendar|prijs|price|aanmelden|sign up|rsvp)\b|[\d\W_]+)\W*)+$", re.I)
SKIP_LINK = re.compile(r"^(?:mailto|tel|javascript|whatsapp|data):|\.(?:pdf|jpe?g|png|webp|gif|svg|mp4|ics|zip)(?:\?|$)|/(?:wp-content|wp-json|feed|tag|category|categorie|author|page|cart|login|account|privacy\S*|cookie\S*|contact|over-ons|about(?:-us)?)(?:/|$)"
                       r"|(?:facebook|instagram|twitter|x|linkedin|youtube|spotify|tiktok|google|whatsapp|pinterest|vimeo|soundcloud|apple|mailchimp)\.com|youtu\.be|wa\.me|maps\.app|outlook\.(?:live|office)|google\.com/calendar|format=ical|ical=1|outlook-ical", re.I)


def squash(s):
    return re.sub(r"[\s\u00a0\u200b]+", " ", unescape(s or "")).strip()


def text_of(node, sep=" "):
    if isinstance(node, NavigableString): return squash(str(node))
    return squash(node.get_text(sep))


# ---------------------------------------------------------------- dates and times
def _year(day, month, today, wd):
    """The year for a date without one. A weekday decides; without a weekday a date up to 60 days back is simply past."""
    d = near(day, month, today, wd)
    return d if d and (wd is None or d.weekday() == wd) else None


def _date(m, today, dayfirst=True):
    g = m.groupdict()
    mo = g["m"]
    mo = MON[mo.lower()] if not mo.isdigit() else int(mo)
    day = int(g["d"])
    if not dayfirst and "sep" in g and g.get("sep"): day, mo = mo, day
    if not 1 <= mo <= 12 or not 1 <= day <= 31: return None
    wd = WEEKDAYS.get((g.get("wa") or "").lower())
    y = g.get("y") or g.get("yy")
    if y:
        try: d = date(int(y) if len(y) == 4 else 2000 + int(y), mo, day)
        except ValueError: return None
        return d if abs(d.year - today.year) <= 6 else None
    return _year(day, mo, today, wd)


SPACED = re.compile(r"(?<![\d/])(\d{1,2}) ?/ ?(\d{1,2}) ?/ ?(20\d\d)(?!\d)")
WD_NUM = re.compile(rf"\b({_W})\b(\.?,? +)(\d\d) (\d\d) (\d\d)(?![\d:.]| \d)", re.I)


def _joined(txt):
    """"07 / 01 / 2027" and "Sun 10 01 27" as 07/01/2027 and 10/01/27, at the same places in the text. Bare numbers only count when the weekday agrees."""
    txt = SPACED.sub(lambda m: "/".join(m.groups()).ljust(len(m.group(0))), txt)
    def bare(m):
        wd, gap, d, mo, y = m.groups()
        good = _ok(2000 + int(y), int(mo), int(d)) and date(2000 + int(y), int(mo), int(d)).weekday() == WEEKDAYS[wd.lower()]
        return f"{wd}{gap}{d}/{mo}/{y}" if good else m.group(0)
    return WD_NUM.sub(bare, txt)


def dates_in(txt, today, dayfirst=True):
    """[(position, end, date, is_end_of_a_run)] in reading order."""
    if dayfirst: txt = _joined(txt)
    sure = {}
    hits, taken, also = [], [], []
    for rx in (ISO, DMY, MDY, NUM):
        for m in rx.finditer(txt):
            if rx is NUM:
                if not m.group("y") and not m.group("wa") and m.group("sep") == ".": continue        # 20.15 is a time
                if not m.group("y") and m.group("sep") == "-" and not m.group("wa"): continue        # 5-10 is a range of something
            if any(a < m.end() and m.start() < b for a, b in taken): continue
            d = _date(m, today, dayfirst)
            end = m.end()
            more = AND_DAYS.match(txt, end) if rx is MDY and d and not m.group("y") else None      # "May 2 & 3, 2027"
            if more:
                end = more.end()
                if more.group("y") and _ok(int(more.group("y")), d.month, d.day): d = d.replace(year=int(more.group("y")))
                for n in re.findall(r"\d{1,2}", more.group("ds")):
                    if _ok(d.year, d.month, int(n)) and int(n) > d.day: also.append([m.start(), m.start(), d.replace(day=int(n)), False])
            taken.append((m.start(), end))
            if d:
                hits.append([m.start(), end, d, False])
                g = m.groupdict()
                sure[m.start()] = 2 if g.get("y") or g.get("yy") or more and more.group("y") else 1 if g.get("wa") else 0
    hits.sort()
    for a, b in zip(hits, hits[1:]):                          # "19 september - 20 december 2026": the year at the end counts for both
        if sure[a[0]] < 2 and sure[b[0]] == 2 and TO.match(txt[a[1]:b[0]]):
            y = b[2].year if (a[2].month, a[2].day) <= (b[2].month, b[2].day) else b[2].year - 1
            try: a[2] = a[2].replace(year=y); sure[a[0]] = 2
            except ValueError: pass
        elif not sure[a[0]] and not sure[b[0]] and b[2] < a[2] and TO.match(txt[a[1]:b[0]]):      # "1 januari - 31 december", read in December or January
            a[2], b[2] = in_order(a[2], b[2], today)
    # no year and no weekday to check it by: only believed for the coming months, an old page must not turn into next year's programme
    hits = [x for i, x in enumerate(hits) if sure[x[0]] or x[2] <= today + timedelta(days=FAR) or (i and TO.match(txt[hits[i - 1][1]:x[0]]))]
    for i, h in enumerate(hits):
        between = txt[hits[i - 1][1]:h[0]] if i else ""
        if i and TO.match(between) and h[2] > hits[i - 1][2]: h[3] = True
        elif i and not between.strip() and sure[h[0]] == sure[hits[i - 1][0]] == 2 and h[2] > hits[i - 1][2]: h[3] = True      # "17.09.2026 21.03.2027"
        elif UNTIL.search(txt[max(0, h[0] - 30):h[0]]): h[3] = True
    extra = [x for x in also if x[0] in {h[0] for h in hits}]
    for h in hits:                                           # "22, 23 & 24 oktober" and "9 - 12 januari"
        for rx, span in ((LIST, False), (LIST_WD, False), (SPAN1, True)):
            for m in rx.finditer(txt):
                if m.end() != h[0] and not (h[0] <= m.start() and False): continue
                for n in re.findall(r"\d{1,2}", m.group(1)):
                    try: d = h[2].replace(day=int(n))
                    except ValueError: continue
                    if d > h[2]: d = (h[2].replace(day=1) - timedelta(days=1)).replace(day=min(int(n), 28))
                    extra.append([m.start(), m.start(), d, False])
                if span and extra: h[3] = True
    return sorted(hits + extra)


def _hm(m):
    h, mi, ap = int(m.group("h")), m.group("mi") or "00", (m.group("ap") or "").lower()
    if ap == "p" and h < 12: h += 12
    if ap == "a" and h == 12: h = 0
    return f"{h % 24:02d}:{mi}"


# "20:30-22:30" without spaces: a hyphen is refused elsewhere (dates, phone numbers), so it becomes a dash of the same length
TIGHT = re.compile(r"(?<![\d.,:/-])((?:[01]?\d|2[0-4])(?::[0-5]\d|\.[0134][05]))-(?=(?:[01]?\d|2[0-4])(?::[0-5]\d|\.[0134][05])(?!\d|[.,/-]\d))")


def times_in(txt, dates=()):
    """(start, end) from a text; door times only count when nothing else is given."""
    txt = TIGHT.sub("\\1–", txt)
    spans = [(a, b) for a, b, *_ in dates]
    hits = []
    for rx in (TIME, TIME12, HOURS):
        for m in rx.finditer(txt):
            if any(a < m.end() and m.start() < b for a, b in spans): continue
            if any(a < m.end() and m.start() < b for a, b, *_ in hits): continue
            hits.append((m.start(), m.end(), _hm(m), bool(DOORS.search(txt[max(0, m.start() - 24):m.start()])), bool(UNTIL_H.search(txt[max(0, m.start() - 14):m.start()]))))
    hits.sort()
    if not hits: return None, None
    for i, x in enumerate(hits[:-1]):                         # "Open: 17:00 - 19:00" are the hours themselves, "Doors open 19:30 - 20:00 start" are not
        if x[3] and OPEN.search(txt[max(0, x[0] - 30):x[0]]) and DASH.match(txt[x[1]:hits[i + 1][0]]): hits[i] = x[:3] + (False, x[4])
    start = next((i for i, x in enumerate(hits) if not x[3] and not x[4]), next((i for i, x in enumerate(hits) if not x[4]), None))
    if start is None: return None, None                       # only "until 22:00"
    h, eh = hits[start][2], None
    if start + 1 < len(hits) and (hits[start + 1][4] or DASH.match(txt[hits[start][1]:hits[start + 1][0]])): eh = hits[start + 1][2]
    else:                                                     # "20 - 23 uur" and "8 - 11 pm" write the unit once
        m = re.search(r"(?<![\d.,:€/-])(\d{1,2})\s*(?:-|–|tot|to)\s*$", txt[:hits[start][0]])
        if m and int(m.group(1)) < 24:
            first = int(m.group(1))
            if int(h[:2]) >= 12 and first < 12 and re.search(r"p\.?m", txt[hits[start][0]:hits[start][1] + 3], re.I): first += 12
            h, eh = f"{first:02d}:00", h
    return h, (eh if eh != h else None)


# ---------------------------------------------------------------- schema.org
def ld_events(soup):
    out = []
    def walk(x):
        if isinstance(x, list):
            for y in x: walk(y)
        elif isinstance(x, dict):
            kind = str(x.get("@type"))
            if ("Event" in kind or "Festival" in kind) and x.get("startDate"): out.append(x)
            for k in ("@graph", "itemListElement", "item", "event", "events", "subEvent", "mainEntity"):
                if isinstance(x.get(k), (list, dict)): walk(x[k])
    for tag in soup.find_all("script", type=re.compile("ld\\+json")):
        raw = tag.string or tag.get_text()
        try: walk(json.loads(raw))
        except ValueError:
            try: walk(json.loads(re.sub(r"[\x00-\x1f]+", " ", raw)))
            except ValueError: pass
    return out


def _offset(s, zone_shift):
    """Clock time as people in Amsterdam read it: a time in UTC is moved, one with an offset or none is already local."""
    m = re.match(r"(20\d\d)-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d))?.*?(Z|\+00:?00)?$", s)
    if not m: return None, None
    d = date(int(m[1]), int(m[2]), int(m[3]))
    if not m[4]: return d, None
    h, mi = int(m[4]), m[5]
    if m[6] and zone_shift:
        h += 2 if _summer(d) else 1
        if h >= 24: h -= 24; d += timedelta(days=1)
    return d, f"{h:02d}:{mi}"


def _summer(d):
    last = lambda y, mo: max(date(y, mo, x) for x in range(25, 32) if date(y, mo, x).weekday() == 6)
    return last(d.year, 3) <= d < last(d.year, 10)


DONATION = re.compile(r"donat|donneer|scholarship|steun", re.I)
def _tickets(offers):
    """The tickets themselves: a shop that sums them up ("lowPrice": 10) may count a donation in, which is no way to get in."""
    each = offers.get("offers") if isinstance(offers, dict) else offers
    if not isinstance(each, list) or not any(isinstance(o, dict) and DONATION.search(str(o.get("name"))) for o in each): return offers
    real = [o for o in each if isinstance(o, dict) and not DONATION.search(str(o.get("name"))) and str(o.get("price") or "").replace(".", "").isdigit()]
    return sorted(real, key=lambda o: float(o["price"])) or offers


def _all_sold(offers):
    """Sold out only when no kind of ticket is left: at Meervaart the pass tickets go first."""
    said = [str(o["availability"]) for o in (offers if isinstance(offers, list) else [offers]) if isinstance(o, dict) and o.get("availability")]
    return bool(said) and all("SoldOut" in x for x in said)


def _from_ld(x, url, utc):
    d, h = _offset(str(x.get("startDate")).strip(), utc)
    ed, eh = _offset(str(x.get("endDate") or "").strip(), utc)
    t = squash(re.sub(r"<[^>]+>", " ", str(x.get("name") or "")))
    if not d or not t: return None
    link = x.get("url") if isinstance(x.get("url"), str) else url
    e = {"t": t, "d": d, "u": urljoin(url, link), "txt": squash(re.sub(r"<[^>]+>", " ", str(x.get("description") or "")))}
    if h and not (h == "00:00" and (not eh or eh in ("00:00", "23:59"))): e["h"] = h
    if eh and e.get("h") and eh != h and (ed - d).days <= 1: e["eh"] = eh
    if ed and (ed - d).days > 1: e["ed"] = ed
    offers = _tickets(x.get("offers"))
    if _all_sold(offers): e["so"] = 1
    for o in offers if isinstance(offers, list) else [offers]:
        if isinstance(o, dict):
            p = o.get("lowPrice") or o.get("price")
            if p not in (None, ""): e.setdefault("price", str(p))
    if x.get("isAccessibleForFree") in (True, "true", "True"): e["price"] = "0"; e["free"] = 1
    if "Cancelled" in str(x.get("eventStatus")) or "Postponed" in str(x.get("eventStatus")): e["off"] = 1
    if "Exhibition" in str(x.get("@type")): e["exh"] = 1
    loc = x.get("location")
    if isinstance(loc, list): loc = loc[0] if loc else None
    if isinstance(loc, dict): e["loc"] = squash(str(loc.get("name") or ""))
    return e


# ---------------------------------------------------------------- blocks
def _family(u):
    p = urlsplit(u)
    parts = [x for x in p.path.split("/") if x]
    return p.netloc.replace("www.", ""), "/".join(parts[:-1])


def _norm(u):
    p = urlsplit(u)
    return p.netloc.replace("www.", "") + p.path.rstrip("/") + ("?" + p.query if p.query else "")


def _links(scope, url, opt):
    here, out = _norm(url), []
    rx = re.compile(opt["link"]) if opt.get("link") else None
    for a in scope.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith("#"): continue
        u = urljoin(url, href.split("#")[0])
        if rx:
            if rx.search(u): out.append((a, u))
            continue
        if SKIP_LINK.search(href) or not u.startswith("http"): continue
        if _norm(u) == here or not urlsplit(u).path.strip("/") and not urlsplit(u).query: continue
        out.append((a, u))
    return out


def _grow(a, members, limit):
    """The largest ancestor of a link that holds no other event link."""
    node = a
    while node.parent is not None and node.parent is not limit and node.parent.name not in ("body", "main", "html", "[document]"):
        inside = {u for x in node.parent.find_all("a", href=True) for u in (members.get(id(x)),) if u}
        if len(inside) > 1 or _repeats(node, members): break
        node = node.parent
    return node


WHENISH = re.compile(rf"\b\d{{1,2}}\s*(?:{_M})\b|\b\d{{1,2}}[:.][0-5]\d\b|\b\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}\b", re.I)


def _repeats(node, members):
    """A show listed on every day it plays: twins next to each other, each with the same link and its own date or time."""
    if not node.get("class") or not WHENISH.search(text_of(node)): return False
    return any(c is not node and getattr(c, "name", None) == node.name and c.get("class") == node.get("class")
               and any(id(x) in members for x in ([c] if c.name == "a" else []) + c.find_all("a", href=True)) and WHENISH.search(text_of(c))
               for c in node.parent.children if getattr(c, "name", None))


FROM_TO = re.compile(r"^(?:[01]?\d|2[0-3])[:.][0-5]\d\s*[-–—]\s*(?:[01]?\d|2[0-4])[:.][0-5]\d\s+(?=\S)")      # "12:00–18:00 Opening" -> "Opening"


def _title(block, opt, today):
    if opt.get("title"):
        x = block.select_one(opt["title"])
        t = text_of(x) if x else ""
        if len(t) > 160: t = next((squash(n) for n in x.stripped_strings), "")       # tags left open: the title holds the whole description too
        return FROM_TO.sub("", t)
    for name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        for x in block.find_all(name):
            t = _strip_when(text_of(x), today)
            if t and not NOT_TITLE.match(t): return t
    for x in block.find_all(class_=re.compile(r"(?:^|[-_ ])(?:title|titel|name|naam|heading)(?:$|[-_ ])", re.I)):
        t = _strip_when(text_of(x), today)
        if t and not NOT_TITLE.match(t) and len(t) < 160: return t
    for x in block.find_all(["strong", "b"]):
        t = _strip_when(text_of(x), today)
        if len(t) > 3 and not NOT_TITLE.match(t) and len(t) < 120: return t
    links = [block] if block.name == "a" else block.find_all("a", href=True)
    for x in links:
        t = _strip_when(text_of(x), today)
        if t and not NOT_TITLE.match(t) and len(t) < 160: return t
        if x.get("title") and not NOT_TITLE.match(x["title"]): return squash(x["title"])
    for s in block.stripped_strings:
        t = _strip_when(squash(s), today)
        if len(t) > 3 and not NOT_TITLE.match(t): return t if len(t) < 160 else ""
    return ""


LEAD = re.compile(r"^(?:lees (?:meer|verder)|verder lezen|meer lezen|read more|more info(?:rmation)?(?: about)?|meer info(?:rmatie)?(?: over)?|bekijk|view)\b[\s:»>-]*", re.I)


def _strip_when(t, today):
    """A title without the date and time that some sites put in the same heading: 'Vr 9 jan 20:30 | Quartet' -> 'Quartet'."""
    t = FROM_TO.sub("", LEAD.sub("", t))
    ds = dates_in(t, today)
    if ds:
        for a, b, *_ in sorted(ds, reverse=True): t = t[:a] + " \u0001 " + t[b:]
        t = re.sub(r"(?:(?<!\S)\d{1,2}(?:st|nd|rd|th)?\s*(?:-|–|—|t/m|&|,|\+|en|and)\s*)+\u0001", "\u0001", t)      # "23 - 27 december"
        t = re.sub(rf"\b(?:{_W})\b\.?\s+(?=\u0001)", " ", t, flags=re.I)                    # "dinsdag 29 & woensdag 30 december"
        t = re.sub(r"\u0001\s*(?:-|–|t/m|tot|until|to)\s*\u0001", "\u0001", t)
        t = TIME.sub(" ", t) if re.search(TIME, t) else t
        t = re.sub(r"\b(?:uur|hrs)\b", " ", t)
        t = squash(t.replace("\u0001", " "))
        t = re.sub(rf"^(?:{_W})\b\s*(?:[|:,.–—-]\s*|$)", "", t, flags=re.I)
        t = re.sub(r"^[\s|:,.;–—\-/•·]+|[\s|:,;–—\-/•·]+$", "", t)
        t = re.sub(r"\(\s*\)", "", t).strip()
    return t


SHORT = re.compile(r"(?<![\d.:€])(\d{1,2})\.(0?[1-9]|1[0-2])(?![\d:]|[.,]\d)")
MNAME = ["", "januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"]


def _when_text(block, opt, today=None):
    if opt.get("when"): return opt["when"] + " " + text_of(block)
    txt = " ".join(text_of(x) for x in block.select(opt["date"])) if opt.get("date") else text_of(block)
    if opt.get("short"):                                      # a site that writes 23.12 for 23 December; it only lists what is to come, so months ahead can be believed too
        def named(m):
            d = near(int(m.group(1)), int(m.group(2)), today or date.today())
            return f"{d.day} {MNAME[d.month]} {d.year}" if d else m.group(0)
        txt = SHORT.sub(named, txt)
    return txt


NTH = {"eerste": 0, "first": 0, "1e": 0, "tweede": 1, "second": 1, "2e": 1, "derde": 2, "third": 2, "3e": 2, "vierde": 3, "fourth": 3, "4e": 3, "laatste": -1, "last": -1}
EVERY = re.compile(rf"\b(?:elke|iedere|every)\s+(?:({'|'.join(NTH)})\s+)?({_W})(?:en)?\b(?:\s+(?:van de|of the|van elke|of every) (?:maand|month))?", re.I)


def _every(txt, today, months=3, weeks=6):
    """'Elke eerste zaterdag van de maand' -> the coming dates."""
    m = EVERY.search(txt)
    if not m: return []
    wd, nth = WEEKDAYS[m.group(2).lower()], NTH.get((m.group(1) or "").lower())
    if nth is None: return [today + timedelta(days=(wd - today.weekday()) % 7 + 7 * i) for i in range(weeks)]
    out = []
    for i in range(months + 1):
        y, mo = today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1
        days = [date(y, mo, x) for x in range(1, 32) if _ok(y, mo, x) and date(y, mo, x).weekday() == wd]
        if days[nth] >= today: out.append(days[nth])
    return out[:months]


def _ok(y, m, d):
    try: date(y, m, d); return True
    except ValueError: return False


def _machine_dates(block):
    """<time datetime="2027-01-09T20:30"> says it exactly, when it is there."""
    out = []
    for t in block.find_all("time", datetime=True):
        when = re.sub(r"[T ]\d\d:\d\d:(?!00)\d\d.*", "", t["datetime"].strip())      # "T19:52:28" is the clock of the moment the page was made, nobody starts at 28 seconds past
        m = re.match(r"(20\d\d)-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d))?", when)
        if m:
            try: out.append((date(int(m[1]), int(m[2]), int(m[3])), f"{m[4]}:{m[5]}" if m[4] and m[4] + m[5] != "0000" else None))
            except ValueError: pass
    return out


DAYS_ONLY = re.compile(r"[\s\[\]\"',;]*(?:20\d\d-\d\d-\d\d[\s\[\]\"',;]*)*")


def _own_days(block):
    """Days that an item carries in its code: data-date="2026-12-27" or data-dates='["2027-01-11", "2027-01-25"]'. None when it carries none.
    De Appel keeps its whole archive as hidden items under the heading of the next open day; only this tells them apart."""
    for x in [block] + block.find_all(True):
        for name in ("data-dates", "data-date"):
            v = x.get(name)
            if isinstance(v, str) and v.strip() and DAYS_ONLY.fullmatch(v):
                return sorted({date(*map(int, m)) for m in re.findall(r"(20\d\d)-(\d\d)-(\d\d)", v) if _ok(*map(int, m))})
    return None


def _on_own_days(base, days, when, today, limit):
    """One event per day still to come; open nearly every day for weeks is one run."""
    ahead = [d for d in days if d >= today]
    if len(ahead) > 12 and (ahead[-1] - ahead[0]).days <= 3 * len(ahead):
        first = ahead[0]
        for d in reversed(days):                              # back to where this run began
            if d < first and (first - d).days <= 14: first = d
        return [dict(base, d=first, ed=ahead[-1])]
    h, eh = times_in(when)
    return [dict(base, d=d, **({"h": h} if h else {}), **({"eh": eh} if h and eh else {})) for d in ahead[:limit]]


def _day_headings(scope, today, blocks):
    """Date headings between the events: {id of a block: the date above it}."""
    owner = {}
    for b in blocks:
        owner[id(b)] = b
    cur, out, inside = None, {}, None
    def walk(node):
        nonlocal cur
        if isinstance(node, Tag) and id(node) in owner:
            out[id(node)] = cur
            return
        for c in node.children:
            if isinstance(c, Tag): walk(c)
            elif isinstance(c, NavigableString):
                s = squash(str(c))
                if 3 < len(s) < 60:
                    near = text_of(c.parent) if len(text_of(c.parent)) < 60 else s
                    ds = dates_in(near, today)
                    if len(ds) == 1 and len(re.sub(r"\W", "", near)) < 34: cur = ds[0][2]
    walk(scope)
    return out


MONTH_HEAD = re.compile(rf"^\W*({_M})\W{{0,3}}(\d{{4}})?\W*$", re.I)


def _under_months(scope, today, blocks):
    """"Februari, 2027" as a heading and only day numbers in the list below it: {id of a block: "10 februari 2027 - 11 februari 2027"}."""
    ours, cur, out = {id(b) for b in blocks}, None, {}
    for x in scope.find_all(True):
        if id(x) in ours and cur:
            days = [t for t in (squash(str(n)) for n in x.find_all(string=True)) if t][:3]
            nums = []
            for t in days:
                if not re.fullmatch(r"\d{1,2}", t) or not 1 <= int(t) <= 31: break
                nums.append(int(t))
            if nums: out[id(x)] = " - ".join(f"{n} {cur[0]} {cur[1]}" for n in nums[:2])
        elif not x.find(True) or x.name in ("h1", "h2", "h3", "h4"):
            m = MONTH_HEAD.match(text_of(x)) if len(x.get_text()) < 60 else None
            if m: cur = (m.group(1).lower(), m.group(2) or _year(15, MON[m.group(1).lower()], today, None).year)
    return out


def _marked_hours(block):
    """Start and end in elements that say so (class "event-time-localized-start" and the like)."""
    out = []
    for rx in (r"time\S*start|start\S*time", r"time\S*end|end\S*time"):
        x = block.find(["time", "span", "div"], class_=re.compile(rx, re.I))
        out.append(times_in(text_of(x))[0] if x is not None and len(text_of(x)) < 20 else None)
    return out


def _events_from(block, link, opt, today, heading):
    evs = _dated(block, link, opt, today, heading)
    h, eh = _marked_hours(block) if evs else (None, None)
    if h and eh and h != eh:
        for e in evs:
            if e.get("h") in (None, h): e["h"] = h; e.setdefault("eh", eh)
    return evs


def _dated(block, link, opt, today, heading):
    whole = text_of(block)
    if OFF.search(whole[:400]): return []
    title = _title(block, opt, today)
    title = re.sub(r"\s*[-–|:(\[]*\s*\b(?:uitverkocht|sold[ -]?out)\b\W*$|^\W*(?:uitverkocht|sold[ -]?out)\b\W*", "", title, flags=re.I)
    if not title or len(title) < 2 or not re.search(r"[^\W\d_]", title): return []
    if CLOSED.search(title) or CLOSED.search(whole[:300]): return []
    if opt.get("skip") and re.search(opt["skip"], title, re.I): return []
    when = _when_text(block, opt, today)
    ds = dates_in(when, today, opt.get("dayfirst", True))
    exact = _machine_dates(block)
    base = {"t": title, "u": link, "txt": whole}
    if SOLD.search(whole): base["so"] = 1
    out = []
    if exact and (not ds or exact[0][0] in [x[2] for x in ds]):
        h, eh = times_in(when, ds)
        days = sorted({d for d, _ in exact})
        clock = {d: t for d, t in exact if t}
        if len(days) == 2 and not any(clock.values()) and (days[1] - days[0]).days > 1 and any(x[3] for x in ds): return [dict(base, d=days[0], ed=days[1])]
        for d in days:
            e = dict(base, d=d)
            hh = h or clock.get(d)
            if hh:
                e["h"] = hh
                if eh: e["eh"] = eh
            out.append(e)
        return out
    if not ds and opt.get("recur") and _every(when, today):
        h, eh = times_in(when)
        return [{**base, "d": d, **({"h": h} if h else {}), **({"eh": eh} if h and eh else {})} for d in _every(when, today)]
    own = None if ds else _own_days(block)
    if own is not None: return _on_own_days(base, own, when, today, opt.get("dates", 12))
    if not ds:
        if heading is None or any(rx.search(when) for rx in (ISO, DMY, MDY)): return []      # its own date was not believable
        h, eh = times_in(when)
        if not h and not opt.get("heads"): return []          # a block without date and time is not clearly an event
        e = dict(base, d=heading)
        if h: e["h"] = h
        if h and eh: e["eh"] = eh
        return [e]
    # a date written twice (desktop and mobile) counts once; a run is start + end
    runs = [(ds[i - 1][2], x[2]) for i, x in enumerate(ds) if x[3] and i and not ds[i - 1][3]]
    if runs and (runs[0][1] - runs[0][0]).days >= 1:
        a, b = runs[0]
        e = dict(base, d=a, ed=b)
        if (b - a).days <= 3:                                 # a weekend: keep the hours
            h, eh = times_in(when, ds)
            second = next(x for x in ds if x[3])
            if h and not eh and times_in(when[:second[0]])[0]: eh = times_in(when[second[1]:])[0]      # "09 jan 2027, 17:00 - 10 jan 2027, 02:30"
            if h: e["h"] = h
            if h and eh and (b - a).days == 1 and eh < h: e.pop("ed"); e["eh"] = eh
        return [e]
    if ds[0][3] and len({x[2] for x in ds}) == 1:             # only "until 5 March"
        return [dict(base, d=None, ed=ds[0][2])]
    seen = []
    limit = opt.get("dates", 12)
    for i, x in enumerate(ds):
        if x[2] in seen: continue
        seen.append(x[2])
        nxt = next((y[0] for y in ds[i + 1:] if y[0] > x[1]), len(when))
        h, eh = times_in(when[x[1]:nxt])                      # the time right after this date
        if not h: h, eh = times_in(when, ds)
        e = dict(base, d=x[2])
        if h: e["h"] = h
        if h and eh: e["eh"] = eh
        out.append(e)
        if len(seen) >= limit: break
    return out


def _clock(evs, txt):
    """Sites get the hour wrong in their hidden data (13:30 there, 12:30 on the page). The page people read is right: when hardly any
    hidden time is on it and nearly all of them are one or two hours off, move them."""
    shown = {f"{int(h):02d}:{m}" for h, m in re.findall(r"(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)", txt)}
    hours = {e["h"] for e in evs if e.get("h")}
    if not hours or len(hours & shown) > 0.3 * len(hours): return
    def move(h, by): return "%02d:%02d" % divmod((int(h[:2]) * 60 + int(h[3:]) + by) % 1440, 60)
    summer = lambda d: date(d.year, 3, 31 - (date(d.year, 3, 31).weekday() + 1) % 7) <= d < date(d.year, 10, 31 - (date(d.year, 10, 31).weekday() + 1) % 7)
    zone = lambda e: 120 if summer(e["d"]) else 60
    for by in (lambda e: -zone(e), zone, lambda e: -60, lambda e: 60):      # taken for GMT and converted once too often, or once too little
        if len({move(e["h"], by(e)) for e in evs if e.get("h")} & shown) >= 0.8 * len(hours):
            for e in evs:
                for f in ("h", "eh"):
                    if e.get(f): e[f] = move(e[f], by(e))
            return


def _free(evs, txt=None):
    """Many sites leave the price in their hidden data at 0. Free only counts when words say so too."""
    for e in evs:
        if e.get("price") and re.fullmatch(r"0+(?:[.,]0+)?", e["price"]) and not e.pop("free", None) and not SAYS_FREE.search(txt if txt is not None else e["t"] + " " + e.get("txt", "")): del e["price"]


def soup_of(html):
    s = BeautifulSoup(html, "html.parser")
    for t in s.find_all(class_=lambda c: bool(c) and c in ("w-condition-invisible", "w-dyn-bind-empty", "hide")): t.decompose()   # template parts nobody sees
    return s


def read(html, url, today, **opt):
    """The events of a page. opt "both": the hidden data covers only the first part of the list, the page itself names the rest."""
    if opt.pop("both", None):
        sure = read(html, url, today, **opt)
        have = {_norm(e["u"]) for e in sure}
        return _dedupe(sure + [e for e in read(html, url, today, **opt, nold=True) if _norm(e["u"]) not in have])
    if opt.get("tpl") and isinstance(html, str): html = re.sub(r"<(/?)template\b", r"<\1div", html)
    soup = html if isinstance(html, BeautifulSoup) else soup_of(html)
    if not opt.get("nold"):
        lds = ld_events(soup)
        utc = bool(opt.get("utc", True))
        evs = [e for e in (_from_ld(x, url, utc) for x in lds) if e and not e.get("off") and not CLOSED.search(e["t"])
               and not (opt.get("skip") and re.search(opt["skip"], e["t"], re.I))]
        if len({(e["t"], e["d"]) for e in evs if (e.get("ed") or e["d"]) >= today}) >= 2:
            _free(evs)
            for t in soup(["script", "style", "noscript", "svg", "template"]): t.decompose()
            _clock(evs, text_of(soup))
            return _dedupe(evs)
    for t in soup(["script", "style", "noscript", "svg", "iframe", "template", "form", "nav"]): t.decompose()
    for t in soup.find_all(["header", "footer"]):
        if t.attrs is not None and not t.find_parent(["article", "li"]) and len(t.find_all("a")) > 1: t.decompose()
    scope = (soup.select_one(opt["scope"]) if opt.get("scope") else None) or soup.body or soup
    if opt.get("item"):
        found, blocks = [], scope.select(opt["item"])
        heads = _day_headings(scope, today, blocks)
        months = _under_months(scope, today, blocks) if opt.get("months") else {}
        for b in blocks:
            if id(b) in months: opt = dict(opt, when=months[id(b)])
            if opt.get("stamp"):                              # data-start="20261224": the date in an attribute of the item
                m = re.match(r"(\d{4})-?(\d\d)-?(\d\d)", str(b.get(opt["stamp"]) or ""))
                if not m or not 1 <= int(m.group(2)) <= 12: continue
                opt = dict(opt, when=f"{int(m.group(3))}-{int(m.group(2))}-{m.group(1)}")
            a = b if b.name == "a" and b.get("href") else next((x for x, _ in _links(b, url, opt)), None) or b.find_parent("a", href=True)
            found += _events_from(b, urljoin(url, a["href"]) if a is not None else url, opt, today, heads.get(id(b)))
        return _outside_runs(_dedupe(found))
    links = _links(scope, url, opt)
    best = _dedupe(_from_links(scope, links, opt, today))
    if not opt.get("link"):                                   # a ticket link next to the event link splits its block: try the site's own links alone, then each family of them
        home = _family(url)[0]
        own = [(a, u) for a, u in links if _family(u)[0] == home]
        size = Counter(_family(u) for u in {u for _, u in own})
        tries = [own] + [[(a, u) for a, u in own if _family(u) == f] for f, n in size.most_common(3) if n >= 3]
        for some in tries:
            if not some or len(some) == len(links): continue
            evs = _dedupe(_from_links(scope, some, opt, today))
            now, new = ({(e["t"], e["d"]) for e in x} for x in (best, evs))
            if len(new) > 1.2 * len(now) or new > now: best = evs      # clearly more, or the same ones and then some
    return best


def _from_links(scope, links, opt, today):
    by_url = {}
    for a, u in links: by_url.setdefault(_norm(u), []).append((a, u))
    members = {id(a): _norm(u) for a, u in links}
    blocks, seen = [], set()
    for k, group in by_url.items():
        for a, u in group:
            b = _grow(a, members, scope)
            if id(b) in seen or any(id(p) in seen for p in b.parents): continue
            seen.add(id(b)); blocks.append((b, u))
    heads = _day_headings(scope, today, [b for b, _ in blocks])
    good = []
    for b, u in blocks:
        if len(text_of(b)) > 4000: continue
        evs = _events_from(b, u, opt, today, heads.get(id(b)))
        if evs: good.append((_family(u), evs))
    if not opt.get("link"):                                   # links that hang together (/agenda/...) are the agenda; a lone dated link elsewhere is not
        size = Counter()
        for fam, evs in good: size[fam] += 1
        top = max(size.values()) if size else 0
        good = [(f, e) for f, e in good if size[f] >= max(1, min(3, top // 4))]
    return [e for _, evs in good for e in evs]


def _outside_runs(evs):
    """A page can show the next opening day of a run next to the run itself: that one day is no event of its own."""
    same = lambda a, b: a["t"] == b["t"] and a["u"] == b["u"]
    runs = [e for e in evs if e.get("ed") and e.get("d")]
    lone = [e for e in evs if not e.get("ed") and sum(same(e, x) for x in evs if not x.get("ed")) == 1]
    return [e for e in evs if not any(e is x for x in lone) or not any(same(r, e) and r["d"] <= e["d"] <= r["ed"] for r in runs)]


def _dedupe(evs):
    out, seen = [], {}
    for e in evs:
        k = (re.sub(r"\W", "", e["t"].lower())[:40], e["d"], e.get("h"))
        if k in seen: continue
        half = next((x for kk, x in seen.items() if kk[:2] == k[:2] and (kk[2] is None or k[2] is None)), None)
        if half is not None:                                  # the same show once with and once without its time
            for f in ("h", "eh", "price", "so"):
                if e.get(f) and not half.get(f): half[f] = e[f]
            continue
        seen[k] = e; out.append(e)
    return out


# ---------------------------------------------------------------- one event's own page
START = re.compile(r"(?:aanvang|(?:start|begin)\s*(?:show|voorstelling|concert|programma)?|show|start(?:tijd|s|ing)?|begin(?:t|tijd)?|(?<!opening )(?<!openings)(?:times?|tijd(?:en)?)|showtime|van|from|at|om)\s*:?\s*$", re.I)
SALE_AT = re.compile(r"(?:verkoop|\b(?:pre-?|on |ticket )?sale)\b(?:(?!aanvang|show|deur|door|concert)[^.!?|]){0,60}$", re.I)          # 'de kaartverkoop start vrijdag 5 februari om 10:00'
DOORS_AT = re.compile(r"\b(?:doors?|deur(?:en)?|zaal open|inloop|walk-?in|check-?in|registrati(?:on|e)|inschrijv\w+|aanmelden|omkleden|verzamelen)\b[^.!?|\d]{0,24}$", re.I)
EURO = re.compile(r"(?:€|\beur\b)\s*(\d{1,3}(?:[.,]\d{2})?)(?!\d)", re.I)
NOT_ENTRY = re.compile(r"lid|member|donateur|vriend|pas\b|servicekosten|service ?fee|transactie|drank|drink|diner|dinner|borg|deposit|kind|child|student|cjp|jaar|per maand|per month|cadeau|gift", re.I)
FREE = re.compile(r"\b(?:gratis toegang|toegang(?: is)? gratis|entree(?: is)? gratis|gratis entree|vrij(?:e)? (?:entree|toegang)|free entr(?:y|ance)|free admission|admission(?: is)? free|entrance(?: is)? free|entrance:? free|entree:? gratis|toegang:? gratis)\b", re.I)


def page_days(html, today, a, b):
    """The separate performances inside a run (3 to 5 March), from the event's own page: [(date, start time)]."""
    soup = soup_of(html)
    found = {(e["d"], e.get("h")) for e in (_from_ld(x, "", True) for x in ld_events(soup)) if e and a <= e["d"] <= b and not e.get("ed")}
    if len({d for d, _ in found}) < 2:
        for t in soup(["script", "style", "noscript", "svg", "iframe", "template", "nav", "header", "footer"]): t.decompose()
        for t in soup("aside"):                                   # "you may also like" goes, a box with this event's hours and price stays
            if len(t.find_all("a")) > 2: t.decompose()
        txt = text_of(soup.body or soup)[:12000]
        ds, found = dates_in(txt, today), set()
        for i, x in enumerate(ds):
            if x[3] or not a <= x[2] <= b or (i + 1 < len(ds) and ds[i + 1][3]): continue      # the run itself is not a performance
            nxt = ds[i + 1][0] if i + 1 < len(ds) else x[1] + 60
            h, _ = times_in(txt[x[1]:min(nxt, x[1] + 60)])
            if h: found.add((x[2], h))
    return sorted(found, key=lambda x: (x[0], x[1] or ""))


SAYS_FREE = re.compile(FREE.pattern + r"|\bgratis\b|\bfree (?:event|concert|show|tickets?|entry)\b|\bvrije inloop\b|\bkosteloos\b", re.I)
DOOR = re.compile(r"€\s*(\d{1,3}(?:[.,]\d{2})?)\s*(?:,-)?\s*\(?(?:pre-?sale|voorverkoop|vvk|online)\)?[\s|/,;·+-]*€\s*(\d{1,3}(?:[.,]\d{2})?)\s*(?:,-)?\s*\(?(?:at the |aan de )?(?:door|deur|dvk)\b", re.I)
PRICE_LEAD = re.compile(r"(?:tickets?|entree|entrance|toegang|prijs|prijzen|price|kaarten|admission|rang)[^€]{0,40}$", re.I)


_N = r"(\d{1,3}(?:[.,]\d{2})?)(?:,-)?(?!\d)"
BETWEEN = re.compile(rf"(?:prijzen tussen|prices? between|entree[^€]{{0,60}}?\bvan)\s*€\s*{_N}\s*(?:en|and|tot)\s*€\s*{_N}", re.I)
RANKS = re.compile(rf"\brang \d\+?\s*:?\s*€\s*{_N}", re.I)
ADULT = re.compile(rf"(?:\b(?:volwassenen|adults?|regulier(?:e prijs)?|normaal tarief|regular|standard)(?: (?:tickets?|kaarten|entree))?\s*:?\s*€\s*{_N}|€\s*{_N}\s*\|?\s*(?:standard|regular) ticket)", re.I)
ENTRY = re.compile(rf"\b(?:(?:entree|toegang)\s*:?|(?:prijs|price)\s*:)\s*€\s*{_N}(?=\s*(?:\||$|[A-Z]))", re.I)      # the label right before it, and nothing after it that changes it
NO_EURO = re.compile(r"\bentree\s*:?\s*(\d{1,2}(?:,-|,\d{2}))(?!\d)", re.I)          # Huis de Pinto: 'entree 7,-', without a euro sign
FREE_UNTIL = re.compile(rf"\b(?:gratis|free)\b[^€]{{0,25}}(?:\btot|before|until|voor)\s*\d\d?[:.]\d\d\b[^€]{{0,30}}€\s*{_N}", re.I)


def _price_table(txt):
    """What a page with more than one price says: "10 (door 12)", "33+" (from 33) or "11.5-46" (cheapest to dearest seat).
    Also the lines that need no guessing: prices between two amounts, the adult ticket, free until midnight."""
    num = lambda x: float(x.replace(",-", "").replace(",", "."))
    m = BETWEEN.search(txt)
    if m and 0 < num(m.group(1)) <= num(m.group(2)) <= 300: return f"{num(m.group(1)) if num(m.group(1)) >= 2 else 0:g}-{num(m.group(2)):g}"      # €1 is a pass or a child: "up to"
    m = FREE_UNTIL.search(txt)
    if m and num(m.group(1)) >= 2: return f"0-{num(m.group(1)):g}"
    ranks = [num(x) for x in RANKS.findall(txt)]
    if len(set(ranks)) > 1 and min(ranks) >= 2: return f"{min(ranks):g}-{max(ranks):g}"
    m = DOOR.search(txt)
    if m and 2 <= num(m.group(1)) <= num(m.group(2)) <= 150: return f"{num(m.group(1)):g} (door {num(m.group(2)):g})"
    m = re.search(r"(?:tickets?|kaarten|prijs|price|toegang)\W{0,3}(?:vanaf|from)\s*€\s*(\d{1,3}(?:[.,]\d{2})?)", txt, re.I)
    if m and num(m.group(1)) >= 2: return f"{num(m.group(1)):g}+"
    m = next((x for x in ADULT.finditer(txt) if not re.search(r"\d\s*-\s*$", txt[max(0, x.start() - 4):x.start()])), None)      # not '€225 - Regulier €175 - Student'
    if m and 2 <= num(m.group(1) or m.group(2)) <= 500: return f"{num(m.group(1) or m.group(2)):g}"
    m = next((x for x in ENTRY.finditer(txt) if not NOT_ENTRY.search(txt[max(0, x.start() - 14):x.start()])), None)
    if m and 2 <= num(m.group(1)) <= 500: return f"{num(m.group(1)):g}"
    m = None if EURO.search(txt) else NO_EURO.search(txt)
    if m and num(m.group(1)) >= 2: return f"{num(m.group(1)):g}"
    ms = list(EURO.finditer(txt))
    if len(ms) < 3 or not PRICE_LEAD.search(txt[max(0, ms[0].start() - 60):ms[0].start()]): return None
    row = [num(ms[0].group(1))]
    for a, b in zip(ms, ms[1:]):                             # one table: prices right behind each other
        if b.start() - a.end() > 30: break
        if not NOT_ENTRY.search(txt[a.end():b.start()]): row.append(num(b.group(1)))
    return f"{min(row):g}-{max(row):g}" if len(row) >= 3 and 2 <= min(row) < max(row) <= 300 else None


NOT_ALL = re.compile(r"(?:stadspas\w*|leden|vrienden|members?|museumkaart|jaar|kinderen|children|pas|introduc\w+|students?|studenten)\b[^.!?)]{0,25}$", re.I)


def _free_for_all(txt):
    """Free entrance, and not only for members, children or people with a pass ('Stadspas: gratis Entree 0-18 jaar')."""
    return any(not NOT_ALL.search(txt[max(0, m.start() - 40):m.start()]) and not re.match(r"\s*(?:voor (?:leden|vrienden)|for members|met\b|with\b)", txt[m.end():m.end() + 20], re.I)
               for m in FREE.finditer(txt))


SPAN_H = re.compile(r"(?<![\d.,:€/-])(?:[01]?\d|2[0-3])\s?(?:[:.]|u|h)[0-5]\d\s*(?:uur\s*)?(?:[-–—]|tot|to|until|til)\s*(?:[01]?\d|2[0-4])\s?(?:[:.]|u|h)[0-5]\d(?!\d)", re.I)
FRENCH_H = re.compile(r"(?<![\w.,:€])([01]?\d|2[0-3])H([0-5]\d)?\b")          # '17H30-19H30'
OPENING = re.compile(r"openingstijden|opening hours|geopend van|open from|dagelijks geopend|open daily", re.I)


EACH_WEEK = r"\b(?:every|each|elke|iedere)\s+(?:%s)\w*(?:\W{1,3}(?:vanaf|starting|as of|sinds|since|from)\b[^.!?]{5,25})?\W{1,3}(?:(?:van|from|at|om)\s+)?$"
DAY_WORDS = ("mon|maandag", "tue|dinsdag", "wed|woensdag", "thu|donderdag", "fri|vrijdag", "sat|zaterdag", "sun|zondag")


def _plain_hours(txt, today, day):
    """Hours that stand on a page without a word: 'Every Thursday 18.00 – 20.00' for an event on a Thursday, or the one range
    the page names. Not next to another date (last year's edition), and not on a page that gives opening hours."""
    ds, found = dates_in(txt, today), []
    for m in SPAN_H.finditer(txt):
        if any(a < m.end() and m.start() < b for a, b, *_ in ds): continue
        h, eh = times_in(m.group(0))
        if not h or not eh: continue
        if day and re.search(EACH_WEEK % DAY_WORDS[day.weekday()], txt[max(0, m.start() - 70):m.start()], re.I): return {"h": h, "eh": eh}
        near = [x for x in ds if x[1] <= m.start() and m.start() - x[1] < 40]
        found.append((h, eh, bool(near and day and day not in [x[2] for x in near])))
    if len({x[:2] for x in found}) != 1 or any(x[2] for x in found) or OPENING.search(txt): return {}
    return {"h": found[0][0], "eh": found[0][1]}


def page_facts(html, url, today, day=None):
    """What an event's own page says that the agenda left out: {"h", "eh", "p", "so"}. Only what is stated plainly."""
    soup = soup_of(html)
    out = {}
    lds = [e for e in (_from_ld(x, url, True) for x in ld_events(soup)) if e]
    pick = next((e for e in lds if day and e["d"] == day), lds[0] if len(lds) == 1 and (not day or lds[0]["d"] <= day) else None)
    for t in soup(["script", "style", "noscript", "svg", "iframe", "template", "nav", "header", "footer"]): t.decompose()
    for t in soup("aside"):                                   # "you may also like" goes, a box with this event's hours and price stays
        if len(t.find_all("a")) > 2: t.decompose()
    txt = FRENCH_H.sub(lambda m: f"{m.group(1)}:{m.group(2) or '00'}", text_of(soup.body or soup)[:6000])
    txt = TIGHT.sub("\\1–", txt)                              # '11:30-17:30' without spaces
    if pick:
        _clock([pick], txt); _free([pick], txt)
        for f in ("h", "eh", "so"):
            if pick.get(f): out[f] = pick[f]
        if pick.get("price"): out["p"] = pick["price"]
    if not out.get("h"):
        ds = dates_in(txt, today)
        spots = [x for x in ds if day and x[2] == day]
        for x in spots:                                       # the time right behind the event's own date
            nxt = next((y[0] for y in ds if y[0] > x[1]), x[1] + 90)
            h, eh = times_in(txt[x[1]:min(nxt, x[1] + 90)])
            if h:
                out["h"] = h
                if eh: out["eh"] = eh
                break
        else:                                                 # or a time with a word that says what it is
            said = [m for m in TIME.finditer(txt) if not any(a < m.end() and m.start() < b for a, b, *_ in ds) and START.search(txt[max(0, m.start() - 16):m.start()]) and not SALE_AT.search(txt[max(0, m.start() - 80):m.start()])]
            for m in [m for m in said if not DOORS_AT.search(txt[max(0, m.start() - 34):m.start()])] + said:      # 'deuren openen om 18:00, de show start om 20:30'
                out["h"], eh = times_in(txt[m.start():m.start() + 40])
                if eh: out["eh"] = eh
                break
    if not out.get("h"): out.update(_plain_hours(txt[:2500], today, day))
    if out.get("h") and not out.get("eh"):
        m = re.search(r"(?:einde?(?:\s*(?:show|voorstelling|concert|programma))?|eindtijd|ends?(?:\s*(?:show|time))?|afgelopen|sluit)\s*:?\s*(?:ca\.?\s*|om\s*|at\s*)?((?:[01]?\d|2[0-3])[:.][0-5]\d)(?!\d)", txt, re.I)
        if m and times_in(m.group(1))[0] != out["h"]: out["eh"] = times_in(m.group(1))[0]
    table = _price_table(txt)
    if table: out["p"] = table
    elif "p" not in out:
        found = []
        for m in EURO.finditer(txt):
            if not NOT_ENTRY.search(txt[max(0, m.start() - 28):m.start()] + " " + txt[m.end():m.end() + 14]):
                n = float(m.group(1).replace(",", "."))
                if 2 <= n <= 150: found.append(n)
        lead = re.search(r"(?:tickets?|entree|entrance|toegang|prijs|price|kaarten|admission)[^€]{0,40}$", txt[:next((m.start() for m in EURO.finditer(txt)), 0)][-60:], re.I)
        if found and lead: out["p"] = f"{found[0]:g}"
        elif not found and _free_for_all(txt): out["p"] = "0"
    return out
