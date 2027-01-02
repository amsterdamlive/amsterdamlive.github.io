"""The last look at the details of every event, the same for all sources, so a new venue gets it too.

    film_titles(events)   first of all: 'ENG SUBS' and the like leave a film's title and become its subtitles
    clean(per)            before the merge: titles without "SOLD OUT", their own date or the venue's name; what a title or text says about
                          sold out and cancelled; one evening under two names ("Festival X" next to the shows that play there)
    check(events, today)  while other pages are read: the own page of events in the coming days, for sold out, cancelled and moved
    settle(events)        after that: marks what is sold out, takes out what is cancelled or moved elsewhere, and gives events without a
                          time, or with one borrowed from another agenda, the hours their own page names. What has no time there keeps none: nothing is guessed.

Only what is stated plainly about this event on this day counts. A page also says "after a sold-out tour", "early birds: sold out" or
shows the next show as sold out; those say nothing. What a page said is kept in status.json, so an answer lasts between refreshes.
"""
import collections, concurrent.futures as cf, datetime, json, os, re, unicodedata
from urllib.parse import urlsplit

import reading

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "status.json")       # {"page|day|hour": ["so" | "off" | "", day checked, {hours, for an event without a time}]}
SOON, LATER, NO_TIME = 3, 30, 150               # days ahead: every refresh, once a week, once a week for an event without a time
WEEK, KEEP = 7, 30
HOST_MAX, THREADS, FAILS = 60, 16, 3
NO_VISIT = {"ra.co", "www.melkweg.nl", "www.instagram.com", "www.facebook.com"}        # refuse, or have no text without a browser

# ---------------------------------------------------------------- titles
_SOLD = r"(?:sold[ -]?out|uitverkocht|volgeboekt|fully[ -]booked)"
_NEARLY = r"(?:almost|nearly|bijna|nagenoeg|vrijwel|not|niet|never|nooit|until|tot|early ?birds?)"
SOLD_BOX = re.compile(rf"\s*[(\[]\s*{_SOLD}\s*!*\s*[)\]]\s*", re.I)
FULL_BOX = re.compile(r"\s*[(\[](?:FULL|VOL)!*[)\]]\s*")
SOLD_LEAD = re.compile(rf"^\W*{_SOLD}\s*(?:[!:|/–—•·-]+\s*|$)", re.I)
SOLD_TAIL = re.compile(rf"(?P<n>\b{_NEARLY}\s+)?\b{_SOLD}\W*$", re.I)
NEW_DATE = re.compile(r"\s*(?:[-–—|:•(]\s*)?\b(?:new date|nieuwe datum)\b\W*$", re.I)
EDGE = " \t-–—|:•·/,;"
_MONTHS = ["jan(?:uar[iy])?", "feb(?:ruar[iy])?", "m(?:ar(?:ch)?|rt|aart)", "apr(?:il)?", "ma?(?:y|ei)", "jun[ei]?", "jul[iy]?", "aug(?:ust(?:us)?)?", "sept?(?:ember)?",
           "o[ck]t(?:ober)?", "nov(?:ember)?", "dec(?:ember)?"]
_DAY = r"(?:(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|(?:maan|dins|woens|donder|vrij|zater|zon)dag|ma|di|wo|do|vr|za|zo)"
NAMED_DAYS = {(5, 4), (5, 5), (5, 1), (3, 8), (4, 27), (12, 31)}        # '4 mei herdenking' is a name, not a stamp


def _pictures(c):
    return unicodedata.category(c) == "So" or c in "\ufe0f\u200d\u200b" or "\U0001f3fb" <= c <= "\U0001f3ff"


def _no_pictures(t):
    """Emoji at the start and the end of a title go; inside, and in a name such as '¥ØU$UK€', everything stays."""
    a, b = 0, len(t)
    while a < b and (_pictures(t[a]) or t[a].isspace()): a += 1
    while b > a and (_pictures(t[b - 1]) or t[b - 1].isspace()): b -= 1
    return t[a:b] if re.search(r"\w", t[a:b]) else t


def _no_date(t, day):
    """'COMMUNITY KITCHEN 04/01' on 4 January: the row already says which day it is. Only the event's own day, and only at the
    start, at the end or before a colon; '4-7 March', '9 & 10 jan' and '(4-12 jaar)' stay."""
    y, m, d = (int(x) for x in day.split("-"))
    num, word = rf"0?{d}[/.-]0?{m}(?:[/.-](?:20)?{y % 100})?", rf"0?{d}(?:st|nd|rd|th|e)?\s+(?:of\s+)?{_MONTHS[m - 1]}\b\.?(?:\s+'?(?:20)?{y % 100}\b)?"
    back = rf"{_MONTHS[m - 1]}\.?\s+0?{d}(?:st|nd|rd|th)?(?![\d:.])(?:,?\s+20{y % 100}\b)?"
    if (m, d) in NAMED_DAYS: word = back = num
    when = rf"(?:{_DAY}\b\.?,?\s*)?(?:{num}|{word}|{back})"
    for rx, new in ((rf"^\W*{when}\s*[-–—|:•]\s*", ""), (rf"(?<![-–&+/\d])(?<![-–&+/]\s)\s*[-–—|:•,(]?\s*(?<![\w-]){when}\s*\)?(?:\s*[-–—|:•,]\s*\d\d?[:.]\d\d)?\s*$", ""), (rf"(?<=[^\W\d])\s+{when}(?=\s*:)", "")):
        x = re.sub(rx, new, t, count=1, flags=re.I).strip()
        if x != t and len(re.findall(r"[^\W\d_]", x)) >= 4 and not re.search(r"\b(?:op|on|vanaf|from|t/m|until|tot|and|en|&)$", x, re.I): return x
    return t


def _no_venue(t, venue):
    """'Aufguss Sauna Ritual bij Stoom' at Stoom, 'Marco Melissen – Basement Amsterdam': the place is on the row. Short titles keep it."""
    house = re.split(r" · |, ", venue or "")[0].strip()
    if len(house) < 4: return t
    name = r"(?:de |het |the )?" + re.escape(re.sub(r"(?i)^(?:de|het|the) ", "", house))
    m = re.search(rf"\s*(?P<sep>[|–—•]|\s-|@|(?<=[”»])(?=\s)|\b(?:at|in|bij)\b)\s*{name}(?:,? amsterdam)?\W*$", t, re.I)
    if not m: return t
    rest = t[:m.start()].rstrip(EDGE)
    words, last = re.findall(r"[^\W_]+", rest), re.findall(r"[^\W_]+", rest.rsplit("|", 1)[-1])
    if len(words) < (3 if re.match(r"\w|@", m.group("sep")) else 2) or "|" in rest and len(last) < 2 or re.search(r"(?<![-–\d])\d+(?:e|th|st|nd|rd)? (?:jaar|jubileum|years?|anniversary)\b(?!\s*\))", rest, re.I) or re.search(r"\b(?:de|het|een|the|a|of|van|in|at|and|en)$", rest, re.I): return t
    return rest


def _once(t):
    """A page that has its heading twice, the second time for phones: 'Ecstatic Dance | Samaya Ecstatic Dance Samaya (dj)'. What starts
    again with the same words, and says nothing new, goes."""
    words = [(m.group(0).lower(), m.start()) for m in re.finditer(r"[^\W_]+", t)]
    w = [x for x, _ in words]
    for i in range(2, len(w) - 1):
        if w[i:i + 2] == w[:2] and len(w[0] + w[1]) >= 8 and set(w[i:]) - {"dj", "djs", "live", "livemuziek", "band"} <= set(w[:i]) and re.search(r"[^\W_]\s+$", t[:words[i][1]]):
            return t[:words[i][1]].rstrip(EDGE)
    return t


def title(t, day=None, venue=""):
    """(clean title, 'so' when the title says it is sold out)"""
    old, said = t, None
    for rx in (SOLD_BOX, FULL_BOX):
        if rx.search(t): t, said = rx.sub(" ", t).strip(), "so"
    if SOLD_LEAD.search(t): t, said = SOLD_LEAD.sub("", t), "so"
    m = SOLD_TAIL.search(t)
    if m:
        said = said if m.group("n") else "so"
        t = t[:m.start()]
    t = NEW_DATE.sub("", t)
    if day: t = _no_date(t, day)
    t = _once(_no_venue(_no_pictures(t), venue))
    if t != old or t[-1:] in ":|,": t = t.rstrip(EDGE).lstrip(EDGE)
    if t.count("(") > t.count(")") and old.count("(") == old.count(")"): t = t.rstrip("( ")
    return (t, said) if len(re.findall(r"\w", t)) >= 2 else (old, None)


# ---------------------------------------------------------------- subtitles in a film title
_LANG = {"en": r"eng?|english|engelse?", "nl": r"nl|dutch|nederlandse?", "fr": r"fr|french|franse?", "de": r"german|duitse?", "es": r"spanish|spaanse?"}
_LANGS = "(?:" + "|".join(_LANG.values()) + ")"
_SUBS = r"(?:subs?|subtitles?|subtitled|subtitling|ondertite(?:ld|ling|ls?))"
_HEARD = {**_LANG, "it": r"italian|italiaans", "ja": r"japanese|japans", "zh": r"chinese|chinees|mandarin", "ko": r"korean|koreaans", "ar": r"arabic|arabisch", "tr": r"turkish|turks",
          "pt": r"portuguese|portugees", "pl": r"polish|pools", "ru": r"russian|russisch", "uk": r"ukrainian|oekraïens", "sv": r"swedish|zweeds", "da": r"danish|deens", "no": r"norwegian|noors",
          "he": r"hebrew|hebreeuws", "fa": r"persian|farsi|perzisch", "hi": r"hindi"}
_SPOKEN = r"\b(?:" + "|".join(_HEARD.values()) + r")\b(?:\s+(?:spoken|gesproken|audio))?"      # a language we do not know stays in the title: nothing is lost
_NOTE = (rf"(?:{_SPOKEN}\s*,?\s+(?=(?:with|met|w/)\s))?(?:(?:with|met|w/)\s+)?"
         rf"(?:\b{_LANGS}\.?(?:\s*(?:[/&+,]|and|en)\s*{_LANGS}\.?)*[\s-]*{_SUBS}|{_SUBS}(?:\s+in(?:\s+het)?\s+|\s*:\s*){_LANGS})\b\.?")
_HEARD_LEAD = re.compile(rf"^\W*({_SPOKEN})\s*,?\s+(?=(?:with|met|w/)\s)", re.I)
_HEARD_PART = re.compile(rf"(?:^|\s*[,;|/+&•·–—-])\s*({_SPOKEN})\s*(?=$|[,;|/+&•·–—-])", re.I)
_BOX = re.compile(r"\s*(?P<a>[(\[])(?P<in>[^()\[\]]*)[)\]]")
_IN_BOX = re.compile(rf"(?:^|\s*[,;|/+&•·–—-])\s*{_NOTE}\s*(?=$|[,;|/+&•·–—-])", re.I)
_SUBS_LEAD = re.compile(rf"^\s*{_NOTE}\s*[:|–—-]\s*", re.I)
_SUBS_TAIL = re.compile(rf"\s*(?:[|:•·,–—]|\s-)\s*{_NOTE}\s*(?=$|\s[|•+–—-]\s)", re.I)
_SUBS_BARE = re.compile(rf"\s+(?:(?:with|met|w/)\s+)?\b(?:EN|NL|(?i:eng|english|engelse?|dutch|nederlandse?))\.?[\s-]*(?i:{_SUBS})\s*$")


def film_title(t):
    """(title, subtitles, spoken): 'Eng Subs: Fjord', 'Fjord (English subtitles)' and 'Fjord' are one film; the subtitles have their own place on the site.
    '(NL)' and '(OV)' stay: they name another version, and the pages leave them out themselves."""
    notes, heard = [], []

    def take(m):
        note = m.group(0)
        lead = _HEARD_LEAD.match(note)                       # 'German with English subtitles'
        if lead: heard.append(lead.group(1)); note = note[lead.end():]
        notes.append(note); return ""

    def spoken(m):
        if not re.search(r"(?i)spoken|gesproken|audio", m.group(1)): return m.group(0)
        heard.append(m.group(1)); return ""

    def box(m):
        n, rest = len(notes), _IN_BOX.sub(take, m.group("in"))
        if len(notes) == n: return m.group(0)
        rest = _HEARD_PART.sub(spoken, rest).strip(" ,;|/+&•·–—-")
        return f" {m.group('a')}{rest}{')' if m.group('a') == '(' else ']'}" if rest else ""
    new = _BOX.sub(box, t)
    for rx in (_SUBS_LEAD, _SUBS_TAIL, _SUBS_BARE): new = rx.sub(take, new)
    new = " ".join(new.split())
    if not notes or len(re.findall(r"\w", new)) < 2: return t, [], []
    said = re.sub(r"(?i)(?<=\w)\s+en\s+(?=\w+\W*\s*(?:subs?|subt|ondert))", " ", " ".join(notes))      # 'Engels en Nederlands'
    codes = lambda names, text: [k for k, rx in names.items() if re.search(rf"\b(?:{rx})\b", text, re.I)]
    return new, codes(_LANG, said), codes(_HEARD, " ".join(heard))


def film_titles(events):
    """Language notes leave the titles of films and become the screening's own subtitles and spoken language. Returns how many."""
    n = 0
    for e in events:
        if e.get("c") != "film": continue
        t, subs, heard = film_title(e["t"])
        if not subs: continue                     # nothing leaves a title that has no place on the site
        e["t"] = t; n += 1
        if heard: e["lg"] = heard[:3]
        e["sb"] = e["_sb"] = subs                 # _sb: the cinema said it in the title, that beats what others list
        if "en" in subs + heard: e["ef"] = 1; e.pop("nl", None)
    return n


# ---------------------------------------------------------------- what a text says
_THING = r"(?:(?:dit|deze|dat|this|the|het|de)\s+)(?:[a-z-]{3,14}\s+)?(?:event|evenement|concert|show|voorstelling|optreden|avond|evening|night|performance|party|feest|workshop|class|les|lezing|lecture|talk|activiteit|editie|edition|productie|screening|training|tour|bijeenkomst)"
_IS = r"\s+(?:is|has been|zijn|are|werd|wordt)\s+(?:(?:helaas|inmiddels|al|nu|unfortunately|already|now|completely|volledig|geheel|officially)\s+)*"
_IF = r"(?<!\bif )(?<!\bals )(?<!\bonce )(?<!\bwhen )(?<!\buntil )(?<!\bzodra )(?<!\bunless )(?<!\bwanneer )(?<!\btenzij )"         # 'no tickets at the door if the show is sold out'
SAYS_SOLD = re.compile(rf"{_IF}\b{_THING}{_IS}{_SOLD}\b", re.I)
SAYS_OFF = re.compile(rf"{_IF}\b{_THING}{_IS}(?:geannuleerd|afgelast|cancell?ed|called off)\b|{_IF}\b{_THING}\s+(?:gaat|komt)\s+(?:helaas\s+)?(?:niet door|te vervallen)\b", re.I)
ELSEWHERE = re.compile(r"\bis\s+(?:helaas\s+)?(?:verplaatst|moved|verhuisd)\s+(?:naar|to)\s+(?:een\s+|het\s+|de\s+|the\s+|a\s+)?(?P<to>[^.,;!?]{3,60})", re.I)
SAME_HOUSE = re.compile(r"\bzaal\b|\bhall\b|\broom\b|\bstage\b|\bstudio\b|\d|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\w+dag\b", re.I)


def says(text, venue=""):
    """'so', 'off' or None, from a sentence about this very event."""
    if SAYS_OFF.search(text): return "off"
    m = ELSEWHERE.search(text)
    if m and re.match(r"[A-Z]", m.group("to")) and not SAME_HOUSE.search(m.group("to")) and m.group("to")[:8].lower() not in (venue or "").lower(): return "off"
    return "so" if SAYS_SOLD.search(text) else None


# ---------------------------------------------------------------- the event's own page
ANY = re.compile(r"geannuleerd|afgelast|cancell?ed|verplaatst|verhuisd|moved to|postponed|niet door|te vervallen|uitverkocht|sold ?-?out|volgeboekt|fully[ -]booked", re.I)
OFF_WORD = re.compile(r"\b(?:geannuleerd|afgelast|cancell?ed|postponed|verplaatst|uitgesteld)\b", re.I)
SOLD_WORD = re.compile(rf"(?<![\w-]){_SOLD}(?![\w-])", re.I)
PART = re.compile(r"early|stadspas|\bvip\b|\brang\b|regulier|regular|presale|combi|diner|dinner|table|tafel|student|online|phase|ronde|release", re.I)


OTHER = re.compile(r"\W{0,2}(?:shows?|tours?|concerts?|events?|editions?|editie|zaal|zalen|nights?|run|series|reeks|venues?|dates?)\b", re.I)        # 'after a sold-out tour'


def _own_day(txt, day, hour, today):
    """What stands right behind the event's own day (and hour): 'zo 27 dec uitverkocht', '14.00 uur | UITVERKOCHT'."""
    import _auto
    ds, parts = _auto.dates_in(txt, today), []
    for i, x in enumerate(ds):
        if x[2].isoformat() != day or x[3]: continue
        end = min([y[0] for y in ds[i + 1:] if y[0] > x[1]] + [x[1] + 70])
        parts.append(txt[x[1]:end])
    if hour and any(_auto.TIME.search(p) for p in parts):          # several sessions a day: the one that starts at this hour
        parts = [p for p in parts if hour in [_auto._hm(m) for m in _auto.TIME.finditer(p)][:1]] + [p for p in parts if not _auto.TIME.search(p) and re.match(rf"\W{{0,3}}(?:{_SOLD})", p, re.I)]
    for rx, what in ((OFF_WORD, "off"), (SOLD_WORD, "so")):
        for p in parts:
            m = rx.search(p)
            if m and not OTHER.match(p[m.end():]) and not PART.search(p[:m.start()]) and not re.search(rf"\b{_NEARLY}\s*$", p[:m.start()], re.I): return what
    return None


def page_says(html, e, today):
    """'so', 'off' or '' for this event, from its own page."""
    if not ANY.search(html) and not re.search(r"SoldOut|EventCancell?ed|EventPostponed", html): return ""         # quick: nearly every page
    import _auto
    if urlsplit(e["u"]).netloc.endswith("iamsterdam.com"):           # says it in its data block, for all dates together
        import iamvenues
        data = iamvenues._data(html) or {}
        return "off" if data.get("cancelled") else "so" if data.get("sold") and len(data.get("dates") or []) == 1 else ""
    soup = _auto.soup_of(html)
    day, hour = e["d"], e.get("h")
    lds = [x for x in _auto.ld_events(soup) if (_auto._offset(str(x.get("startDate")).strip(), True)[0] or "") and _auto._offset(str(x["startDate"]).strip(), True)[0].isoformat() == day]
    if len(lds) > 1: lds = [x for x in lds if hour and hour in (_auto._offset(str(x["startDate"]).strip(), True)[1], str(x["startDate"])[11:16])]
    heads = [_auto.text_of(h) for h in soup.find_all("h1")][:2]
    for t in soup(["script", "style", "noscript", "svg", "iframe", "template", "nav", "footer", "aside"]): t.decompose()
    txt = _auto.text_of(soup.body or soup)
    at = txt.lower().find(e["t"].lower()[:20])
    txt = txt[max(0, at - 200):][:3500]
    own = _own_day(txt, day, hour, today) or says(txt, e.get("v"))
    if own != "so" and any(re.search(rf"(?:^|[(\[:|–-])\s*(?:{OFF_WORD.pattern})\s*(?:$|[)\]:|–-])", h, re.I) for h in heads): return "off"
    if own: return own
    if any(SOLD_BOX.search(h) or SOLD_LEAD.search(h) for h in heads): return "so"
    if lds:
        x = lds[0]
        if re.search(r"Cancell?ed|Postponed", str(x.get("eventStatus"))): return "" if SOLD_WORD.search(txt) else "off"      # Meervaart files a full house under cancelled
        if _auto._all_sold(x.get("offers")): return "so"
    return ""


# ---------------------------------------------------------------- pages of the coming days
def _key(e): return f'{e["u"]}|{e["d"]}|{e.get("h") or ""}'


def _load(path):
    try: return json.load(open(path))
    except Exception: return {}


def _age(ent, today):
    try: return (today - datetime.date.fromisoformat(ent[1])).days
    except Exception: return 999


def _wanted(events, today, listings=()):
    """Events with a page of their own. A run without a time ("3 dec - 10 jan") is asked for its days and hours too."""
    iso, titles = today.isoformat(), collections.defaultdict(set)
    evs = [e for e in events if e.get("c") not in ("film", "exhibition") and (e.get("ed") or e["d"]) >= iso and (e.get("u") or "").startswith("http")]
    for e in evs: titles[e["u"]].add(e["t"])
    return [e for e in evs if len(titles[e["u"]]) == 1 and urlsplit(e["u"]).path.strip("/") and e["u"].rstrip("/") not in listings and not (e.get("ed") and e.get("h"))]


def _get(url):
    import _net
    return reading.page(url, lambda: _net.get(url, timeout=20, tries=1)[0])


def _unsure(e):
    """No hour, or one borrowed from another agenda: the event's own page is asked."""
    return not e.get("h") or bool(e.get("_b"))


def _better(e, when):
    """Is the page's hour surer than the borrowed one? A range is. A lone hour only when it is later: an earlier one can be the doors or the ticket sale."""
    return bool(when.get("h")) and when["h"] != e["h"] and (bool(when.get("eh")) or when["h"] > e["h"])


def check(events, today, listings=(), path=CACHE, get=_get):
    """Open the own pages of events in the coming days (daily up to SOON, weekly up to LATER, NO_TIME without a time) within the time for 'side by side'."""
    cache, hosts, day = _load(path), collections.defaultdict(dict), lambda n: (today + datetime.timedelta(days=n)).isoformat()
    for e in sorted(_wanted(events, today, listings), key=lambda e: (e["d"] > day(LATER), e["d"])):
        host, ent = urlsplit(e["u"]).netloc.lower(), cache.get(_key(e))
        if ent and _unsure(e) and len(ent) < 3: ent = None                 # saved before hours were asked
        if e["d"] > day(NO_TIME if _unsure(e) else LATER) or host in NO_VISIT or ent and _age(ent, today) < (1 if day(0) <= e["d"] <= day(SOON) else WEEK): continue
        if e["u"] in hosts[host] or len(hosts[host]) < HOST_MAX: hosts[host][e["u"]] = 1
    return _visit(hosts, get)


def _visit(hosts, get):
    """Open these pages, one site after the other on its own thread; reading.py keeps them for settle(). Returns how many were read."""
    until, read = reading.end("side by side"), [0]

    def site(urls):
        fails = 0
        for u in urls:
            if reading.over(until) or fails >= FAILS: return
            try: get(u); read[0] += 1; fails = 0
            except Exception as ex:
                if type(ex).__name__ == "Refused": return
                fails += 1
    if hosts:
        with cf.ThreadPoolExecutor(THREADS) as ex: list(ex.map(site, list(hosts.values())))
    return read[0]


def tonight(events, now, listings=(), get=_get):
    """Once more the own page of what starts later today: a house sells out on the day itself. Nothing for what is sold out already."""
    day, hour, hosts = now.date().isoformat(), now.strftime("%H:%M"), collections.defaultdict(dict)
    for e in _wanted(events, now.date(), listings):
        host = urlsplit(e["u"]).netloc.lower()
        if e["d"] == day and not e.get("ed") and (e.get("h") or "") > hour and not e.get("so") and host not in NO_VISIT: hosts[host][e["u"]] = 1
    return _visit(hosts, get)


def _round(h): return bool(h) and h[3:] in ("00", "05", "10", "15", "20", "25", "30", "35", "40", "45", "50", "55")      # 11:58 is a clock, not a start


SHOWN = re.compile(r"(?<!in )(?<!door )(?<!bij )(?<!through )\b(?:een|deze|this|an|third|final|new|solo|duo|groeps?|group)[ -]?(?:solo|groeps|group|and final )? ?(?:tentoonstelling|expositie|exhibition)\b|\btijdens de (?:tentoonstelling|expositie)\b|\bte bezoeken van\b|[-–] ?tentoonstelling op\b|\bon view\b|(?<=\u0001)(?:expositie|tentoonstelling|exhibition)\b", re.I)
RESIDENCY = re.compile(r"\b(?:in|tijdens (?:de|deze|haar|zijn|hun)|during (?:the|their|her|his)) (?:residentie|residency|residence)\b", re.I)


def goes_on(text, end):
    """'13:00-15:00: brunch, 15:00-end: the party': at three it only begins."""
    return bool(re.search(rf"\b{end[:2]}[:.]{end[3:]}\s*(?:-|–|—|tot|to|till?|until)\s*(?:the )?(?:end|eind|late\b|laat\b|close|clos|sluit|\?)", text or "", re.I))


def hours(html, e, today):
    """What the event's own page says about when it is: {h, eh}, {days: [[day, hour]]} for the performances in a run,
    {ex: 1} for a run that is an exhibition, {no: 1} for artists at work there, with nothing to visit."""
    import _auto
    day = datetime.date.fromisoformat
    if e["s"] == "iamsterdam":
        import pagetimes
        dates = (pagetimes.read_iamsterdam(html, today) or {}).get("dates") or {}
        if not e.get("ed"): return dates.get(e["d"]) or {}
        days = [[d, x["h"], x.get("eh")] for d, x in sorted(dates.items()) if e["d"] <= d <= e["ed"] and x.get("h")]          # a fair with other hours every day
        return {"days": days[:60]} if days else {}
    if e.get("ed"):
        soup = _auto.soup_of(html)
        for t in soup(["script", "style", "noscript", "nav", "header", "footer"]): t.decompose()
        txt = _auto.text_of(soup.body or soup)[:4000]
        txt = " ".join((e.get("b") or "", e.get("x") or "", re.sub(rf"\b(?=(?:expositie|tentoonstelling|exhibition) {re.escape(e['t'])})", "\u0001", txt, flags=re.I)))     # the label above the title
        if SHOWN.search(txt) and not re.search(r"workshop|cursus|course|rondleiding|tour\b|festival|wandeling|walk|markt|market", e["t"], re.I): return {"ex": 1}
        days = [[d.isoformat(), h] for d, h in _auto.page_days(html, today, day(e["d"]), day(e["ed"])) if _round(h)]
        if {d for d, _ in days} - {e["d"], e["ed"]} or len({d for d, _ in days}) == 2 and (day(e["ed"]) - day(e["d"])).days == 1: return {"days": days[:60]}
        if RESIDENCY.search(txt): return {"no": 1}
        ds = _auto.dates_in(txt, today)
        for x, y in zip(ds, ds[1:]):                   # 'do 11 feb - za 13 feb Rode zaal 20:00': every night at that hour
            if y[3] and (x[2].isoformat(), y[2].isoformat()) == (e["d"], e["ed"]):
                h, eh = _auto.times_in(txt[y[1]:y[1] + 30])
                if h and h[3:] in ("00", "15", "30", "45"): return {"h": h, **({"eh": eh} if eh and eh != h else {})}
    got = _auto.page_facts(html, e["u"], today, day(e["d"]))
    if not _round(got.get("h")): return {}
    if got.get("eh") and goes_on(_auto.text_of(_auto.soup_of(html)), got["eh"]): got.pop("eh")
    return {"h": got["h"], **({"eh": got["eh"]} if _round(got.get("eh")) and got["eh"] != got["h"] else {})}


def exhibitions(events, path=CACHE):
    """What an earlier refresh found to be an exhibition is one from the start, so that it gets a picture and a price as one."""
    cache = _load(path)
    for e in events:
        ent = cache.get(_key(e)) if e.get("ed") and not e.get("h") and e.get("u") else None
        if ent and len(ent) > 2 and ent[2].get("ex"): e["c"] = "exhibition"


def _dated(e, days):
    """A run as one event per performance."""
    return [{**{k: v for k, v in e.items() if k != "ed"}, "d": d, "h": h, **({"eh": eh[0]} if eh and eh[0] else {})} for d, h, *eh in days]


def _make_way(events, today, same):
    """A run without a time makes way for the same show listed with its hours: on those days, or altogether when that is every day left."""
    day, runs, by = datetime.date.fromisoformat, [], collections.defaultdict(list)
    for e in events:
        if e.get("c") in ("film", "exhibition"): continue
        if e.get("ed") and not e.get("h"): runs.append(e)
        elif e.get("h"): by[e["d"]].append(e)
    long = [e for e in events if e.get("ed") and e.get("h")]
    gone, more = set(), []
    for r in runs:                                     # the venue has the same run twice ('3 dec - 10 jan' and '2 jan - 10 jan'): the longer one
        if any(x is not r and id(x) not in gone and x["t"] == r["t"] and x.get("v") == r.get("v") and x["d"] <= r["d"] and r["ed"] <= x["ed"] for x in runs): gone.add(id(r))
    for r in runs:
        if id(r) in gone: continue
        left, a = [], max(day(r["d"]), today)
        while a <= day(r["ed"]):
            d = a.isoformat()
            left.append((d, any(same(x, r) for x in by[d] + [x for x in long if x["d"] <= d <= x["ed"]])))
            a += datetime.timedelta(days=1)
        if not any(taken for _, taken in left): continue
        gone.add(id(r)); part = []
        for d, taken in left + [("", True)]:
            if not taken: part.append(d); continue
            if part: more.append({**{k: v for k, v in r.items() if k != "ed"}, "d": part[0], **({"ed": part[-1]} if len(part) > 1 else {})})
            part = []
    return [e for e in events if id(e) not in gone] + more


def settle(events, today, listings=(), same=None, path=CACHE, off=None):
    """Every page that this refresh opened, by whichever step, says what is sold out or off, and when an event without a time is.
    Returns (events, sold out, taken out). off: a list that gets the events taken out."""
    cache, sold, times, other, none, split = _load(path), 0, 0, 0, set(), {}
    off = [] if off is None else off
    for e in _wanted(events, today, listings):
        k = _key(e)
        if reading.known(e["u"]):
            try:
                html = reading.page(e["u"], lambda: None)
                cache[k] = [page_says(html, e, today) if not e.get("ed") else "", today.isoformat()]
                if _unsure(e): cache[k].append(hours(html, e, today))
            except Exception: continue
        ent = cache.get(k) or [""]
        what, when = ent[0], ent[2] if len(ent) > 2 else {}
        if e.get("h") and e.get("_b") and _better(e, when):
            print(f"    hour: {e['d']} {e['t'][:60]} ({e['s']}): {when['h']} on its own page, {e['h']} in another agenda")
            e.pop("eh", None); e.update(when); other += 1
        elif not e.get("h") and when:
            if when.get("h"): e["h"] = when["h"]; times += 1; e.update({"eh": when["eh"]} if when.get("eh") else {})
            elif when.get("days"): split[id(e)] = _dated(e, [x for x in when["days"] if x[0] >= today.isoformat()]); times += 1
            elif when.get("ex"): e["c"] = "exhibition"
            elif when.get("no"): none.add(id(e))
        if what == "so" and not e.get("so"): e["so"] = 1; sold += 1
        if what == "off": off.append(e)
    if len(off) > max(20, 0.02 * len(events)):       # never believe that a large part of the city is cancelled
        print(f"  !! {len(off)} events look cancelled; that cannot be right, nothing taken out"); off.clear()
    for e in off[:12]: print(f"    off: {e['d']} {e['t'][:60]} ({e['s']})")
    ids = {id(e) for e in off} | none
    first = (today - datetime.timedelta(days=KEEP)).isoformat()
    json.dump({k: v for k, v in sorted(cache.items()) if v[1] >= first and (k.split("|")[-2] >= today.isoformat() or v[1] >= (today - datetime.timedelta(days=WEEK)).isoformat())}, open(path, "w"), ensure_ascii=False, indent=0)
    events = [x for e in events if id(e) not in ids for x in split.get(id(e), [e])]
    if same: events = _make_way(events, today, same)
    print(f"  hours: {times} events without a time got theirs from their own page, {other} borrowed ones put right by it, {len(none)} residencies left out")
    return events, sold, len(off)


# ---------------------------------------------------------------- before the merge
def umbrellas(per, same_venue):
    """A theatre's festival listed by an agenda at the very hours of the shows in it ('Eindejaarsbubbel' at 19:15, 20:00 and 20:30, where
    the theatre itself names each show): the shows stay, the umbrella goes. Only for the agenda's list of one house, a title that comes
    back several times a day, and when nearly all of its hours belong to other titles there."""
    days = collections.defaultdict(list)
    for evs in per.values():
        for e in evs:
            if e.get("h") and not e.get("ed") and e.get("c") not in ("film", "exhibition"): days[e["d"]].append(e)
    mins = lambda e: int(e["h"][:2]) * 60 + int(e["h"][3:5])
    seen, taken, where = collections.Counter(), collections.Counter(), collections.defaultdict(list)
    many = collections.Counter((e["s"], e["t"], e["v"], e["d"]) for evs in days.values() for e in evs if e.get("v"))
    big = {k[:3] for k, n in many.items() if n >= 2 and k[0].startswith("ia_")}
    for d, evs in days.items():
        for e in evs:
            k = (e["s"], e["t"], e.get("v"))
            if k not in big: continue
            seen[k] += 1; where[k].append(e)
            if any(x["t"] != e["t"] and (x["s"], x["t"], x.get("v")) not in big and abs(mins(x) - mins(e)) <= 5 and same_venue(x, e) == 2 for x in evs): taken[k] += 1
    gone = {id(e) for k, n in seen.items() if n >= 4 and taken[k] >= 0.8 * n for e in where[k]}
    names = {(k[1], k[2]) for k, n in seen.items() if n >= 4 and taken[k] >= 0.8 * n}
    gone |= {id(e) for e in per.get("iamsterdam") or [] if (e["t"], e.get("v")) in names}         # the same agenda's general list
    for k in per: per[k] = [e for e in per[k] if id(e) not in gone]
    return len(gone)


def readable(s):
    """A description without raw web addresses: '[https://…]' behind a name goes, a loose one is written short ('chaos.amsterdam')."""
    if not re.search(r"https?://|\[(?:www\.|[^\s\]]+@)|[a-zà-ÿ]{3}:[A-ZÀ-Þ]", s): return s
    s = re.sub(r"[ \t]*\[(?:(?:https?://|www\.)[^\]]*|[^\s\]]+@[^\s\]]+)\]", "", s)
    s = re.sub(r"[ \t]*\(https?://[^\s)]*\)", "", s)
    def short(m):
        u = re.sub(r"^https?://(?:www\.)?", "", m[0]).split("?")[0].split("#")[0]
        end = "." if m[0].endswith(".") else ""
        u = u.rstrip("./")
        return (u if len(u) <= 40 else u.split("/")[0]) + end
    s = re.sub(r"(?<=[.!?:])(?=https?://)", " ", s)
    s = re.sub(r"https?://[^\s,;<>\"')\]]+", short, s)
    s = re.sub(r"(?<=[a-zà-ÿ]{3}):(?=[A-ZÀ-Þ][a-zà-ÿ ])", ": ", s)                                      # 'presents:Solo performance'
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def clean(per, same_venue):
    """Titles and marks of every source, before doubles are looked for."""
    import venues
    fixed = sold = off = 0
    for k, evs in per.items():
        out = []
        for e in evs:
            if e.get("c") == "film": out.append(e); continue
            t, said = title(e["t"], None if e.get("ed") else e["d"], "" if e.get("c") == "protest" or k == "scala" else e.get("v", ""))
            t = venues._calm(t)
            if t != e["t"]: e["t"] = t; fixed += 1
            for f in ("b", "x"):
                if e.get(f): e[f] = readable(e[f])
            text = " ".join(e.get(f) or "" for f in ("b", "x"))
            said = says(text, e.get("v")) if text and said != "so" and not e.get("ed") else said
            if said == "off": off += 1; continue
            if said == "so" and not e.get("so"): e["so"] = 1; sold += 1
            out.append(e)
        per[k] = out
    print(f"  details: {fixed} titles made clean, {sold} marked sold out and {off} cancelled by their title or text, {umbrellas(per, same_venue)} umbrella entries dropped")
