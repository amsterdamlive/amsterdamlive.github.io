"""Fill in missing prices by reading each event's own page, once.

Many agenda pages list no price, but the event page does, in a fixed spot ("Koop tickets vanaf €15",
"Entrance: Donation based", "Prijs: Gratis"). For the sources in READERS this opens the event page in headless
Chromium, runs that source's reader and saves the result in prices.json. Later runs reuse the saved answer, so
only new events cost a page visit.

Accuracy rules (see tests/test_pageprices.py):
  * a reader looks only at the one place where its source states the price, never at stray euro signs;
  * "Free" is only recorded when the page says the event itself is free, not "free with a museum ticket";
  * when a reader finds nothing it returns None and the event simply shows no price;
  * prices are what a visitor pays, so they include VAT.

Politeness: browser user agent as in fetch.py, 1 second between requests to the same site, at most MAX_FETCH
pages per run (the quickest-coming events first), images and fonts not downloaded.
"""
import asyncio, concurrent.futures as cf, datetime, html, json, os, re, subprocess, sys, threading, time
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "parsers"))
from _price import clean  # noqa: E402
import reading  # noqa: E402

CACHE = os.path.join(HERE, "prices.json")
MAX_FETCH = int(os.environ.get("PAGE_PRICES_MAX", "500"))
RECHECK_FOUND_DAYS = 21      # a price we found: look again after three weeks (prices change)
RECHECK_MISSING_DAYS = 7     # nothing found: try again after a week
RECHECK_LATE_DAYS = 30       # the same, for the agendas in LATE, which hardly ever give one
HOST_GAP = 1.0               # seconds between requests to the same site
CONCURRENCY = 4
PAGE_TIMEOUT_MS = 25000
BUDGET_SECONDS = reading.LIMITS["prices"]   # the first round never runs longer than this
HOST_MAX_FAILS = 3           # a site that fails this many times in a row is skipped for the rest of the run
HTTP_WORKERS = 16
RENDER = {"radar", "desering"}           # sources whose pages need a real browser to show the price (all others: plain HTTP, much faster)
LOOKAHEAD_DAYS = 120
LOOKAHEAD = {"westergas": 400, "ziggodome": 500, "orgelpark": 400, "krakeling": 250, "gashouder": 400, "arti": 250}     # few pages, sold far ahead
RAW = re.compile(r"/Show/Details/|//stadsherstel\.nl/|//(?:www\.)?gashouder\.nl/|ziggodome\.nl/api/")   # readers that need the page itself: JSON, a table row, a button


def _m(pattern, text, flags=re.M | re.I):
    return re.search(pattern, text, flags)


def _donation(text):
    return bool(re.search(r"donation|donatie|vrijwillige bijdrage|pay what you|whatever you think", text, re.I))


# ---------------------------------------------------------------- readers (one per source)

def read_iamsterdam(t):
    """'Koop tickets vanaf €15' is a fixed component of every ticketed event page; the first one is the event's own."""
    m = _m(r"Koop tickets vanaf\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    return clean(m.group(1) + "+") if m else None


MEZRAB_ROW = re.compile(r"^\|\s*([^|\n]*ticket[^|\n]*?)\s*\|\s*€\s*(\d+(?:[.,]\d{1,2})?)\s*\|", re.M | re.I)


def discounts_mezrab(t):
    """Student price from Mezrab's ticket table: {"student": "€7,50"}."""
    for name, price in MEZRAB_ROW.findall(t):
        if PASSES["student"].search(name):
            p = clean("€" + price)
            return {"student": p} if p else {}
    return {}


def read_mezrab(t):
    """The ticket table ('| Standard Ticket | € 14,50 |', service costs included) or the 'Entrance:' line. The standard
    or regular ticket counts; a student or early bird ticket does not."""
    rows = [(n, p) for n, p in MEZRAB_ROW.findall(t) if not DISCOUNT.search(n) and not re.search(r"early", n, re.I)]
    main = [p for n, p in rows if re.search(r"standard|regular|normal", n, re.I)] or [p for n, p in rows]
    if main:
        lo = _lowest([_num(p) for p in main])
        if lo:
            return lo
    m = _m(r"^Price\s*\*\*\s*€\s*([\d.,]+)\s*\*\*", t)
    if m:
        return clean("€" + m.group(1))
    m = _m(r"^Entrance:?\s*(.{1,80})$", t)
    if m:
        v = m.group(1)
        if re.match(r"free|gratis", v, re.I):
            return "Free"
        if _donation(v):
            return "Donation"
        return clean(v) if "€" in v else None
    if _m(r"^Entrance is whatever you think", t) or _m(r"^Entrance donation based", t):
        return "Donation"
    return "Free" if _m(r"^Free admission\b", t) else None


def read_dehallen(t):
    """De Hallen gives a price only when it is free: '· Access: Free', 'Toegang: Gratis', 'deelname is helemaal gratis',
    'Admission to both exhibitions is free'. The cards under 'Also interesting' are about other events."""
    own = re.split(r"^#+\s*(?:Also interesting|Ook interessant)", t, maxsplit=1, flags=re.M | re.I)[0]
    if _m(r"^\W*(?:access|admission|entrance|entry|toegang|entree)\s*:\s*\**\s*(?:free|gratis)\b", own) \
            or _m(r"\b(?:deelname|toegang|entree) is (?:helemaal )?gratis\b", own) \
            or _m(r"\b(?:admission|entrance|entry|participation)(?: to [\w ]{1,30})? is (?:completely )?free\b", own):
        return "Free"
    return None


def open_ziggodome(url):
    """The show page loads its details from the site's own feed; 'Tickets vanaf' on the page is minTicketPrice there."""
    return "https://www.ziggodome.nl/api/agenda/events/" + url.rstrip("/").rsplit("/", 1)[-1] + "/"


def read_ziggodome(t):
    """'vanaf €50,40', service costs included (the page says so). A sold-out show gets no price."""
    d = json.loads(t).get("data")
    d = (d[0] if d else {}) if isinstance(d, list) else (d or {})
    if re.search(r"sold_?out", d.get("showState") or "", re.I):
        return None
    lo = float(d.get("minTicketPrice") or 0)
    return clean(f"€{lo:.2f}+") if lo > 0 else None


def _ticketunie_rows(t):
    return [(n, _num(p)) for n, p in re.findall(r"^\|\s*([^|\n]+?)\s*\|[^|\n]*\|\s*x\s*\|\s*€\s*(\d+(?:[.,]\d{1,2})?)\s*\|", t, re.M)]


def read_ticketunie(t):
    """Orgelpark's shop (secure.ticketunie.com): '| Normaal | ... | x | € 20,00 |', then the discounts. 'Gastvriend' is the
    venue's own membership. The booking costs are a separate row; when they are not zero they are added."""
    regular = [p for n, p in _ticketunie_rows(t) if not DISCOUNT.search(n)]
    if not regular:
        return None
    if max(regular) == 0:
        return "Free"
    m = re.search(r"Bespreekkosten:\s*\d+\s*x\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    fee = _num(m.group(1)) if m else 0
    return _lowest([p + fee for p in regular if p > 0])


def discounts_ticketunie(t):
    out = {}
    for n, p in _ticketunie_rows(t):
        for k, rx in PASSES.items():
            if rx.search(n) and k not in out:
                out[k] = "Free" if p == 0 else clean(f"€{p:.2f}")
    return {k: v for k, v in out.items() if v}


def link_orgelpark(t, url):
    m = re.search(r"https://secure\.ticketunie\.com/widgets/[^\s)\]\"'<>]+", t, re.I)
    return m.group(0) if m else None


def read_tolhuistuin(t):
    m = _m(r"\bEntrance\s+(.{1,40}?)\s+Location\b", t, re.I)
    return clean(m.group(1)) if m else None


def read_cinetol(t):
    m = _m(r"TICKET:\s*€\s*([\d.,]+)", t, re.I | re.S)
    return clean("€" + m.group(1)) if m else None


def read_radar(t):
    """radar.squat.net event pages have a 'Price:' section; its first line is the price as the organiser wrote it."""
    m = _m(r"^#{1,4}\s*Price:?\s*\n+\s*(?:[*-]\s*)?(.+)$", t)
    if not m:
        return None
    v = m.group(1).strip()
    if len(v) > 60:
        return None
    if re.match(r"(free|gratis)\b", v, re.I) and not re.search(r"\d|€", v):
        return "Free"
    if _donation(v) and "€" not in v:
        return "Donation"
    return clean(v) if re.search(r"€|\beuro\b|\d", v) else None


def read_amsterdammuseum(t):
    m = _m(r"^\*\*Price\*\*:?\s*(.+)$", t)
    if not m:
        return None
    v = m.group(1).strip()
    return clean(v) if re.match(r"€\s*\d", v) else None   # "Free with a valid entry ticket" is not free


def read_verzetsmuseum(t):
    m = _m(r"^\*\*Prijs:?\*\*:?\s*(.+)$", t)
    if not m:
        return None
    v = m.group(1)
    reg = _m(r"€\s*([\d.,]+)\s+regulier", v)
    if reg:
        return clean("€" + reg.group(1))
    first = _m(r"^€\s*([\d.,]+)", v)
    return clean("€" + first.group(1)) if first else None


def read_verbroederij(t):
    m = _m(r"^\*\*Toegang\?\*\*\s*(.+)$", t)
    if not m:
        return None
    v = m.group(1).strip()
    if re.match(r"gratis\b", v, re.I):
        return "Free"
    return clean(v) if re.match(r"€\s*\d", v) else None


def read_xr(t):
    m = _m(r"^Prijs:\s*(.+)$", t)
    if not m:
        return None
    v = m.group(1).strip()
    if re.match(r"gratis\b", v, re.I):
        return "Free"
    if _donation(v):
        return "Donation"
    return clean(v) if re.match(r"€\s*\d", v) else None


def read_iisg(t):
    m = _m(r"^(?:\*\*)?Entree:?(?:\*\*)?:?\s*(.+)$", t)
    v = m.group(1).strip() if m else None
    if v is None:
        m = _m(r"^(Vrije toegang)\b", t)
        v = m.group(1) if m else None
    if not v:
        return None
    if re.match(r"(vrije toegang|gratis)\b", v, re.I):
        return "Free"
    return clean(v) if re.match(r"€\s*\d", v) else None


def read_marineterrein(t):
    return "Free" if _m(r"^Gratis entree\b", t) else None


def read_offbeat(t):
    m = _m(r"minimum suggested donation is\s*€\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        return "Donation, min " + clean("€" + m.group(1))
    return "Donation" if _m(r"suggested donation", t) else None


def read_odessa(t):
    """Odessa sells through hipsy.nl. The ticket tiers sit between 'Bekijk op kaart' and 'Boek nu'; the lowest is the price."""
    seg = _m(r"Bekijk op kaart(.*?)Boek nu", t, re.S)
    if not seg:
        return None
    prices = [float(x.replace(".", "").replace(",", ".")) for x in re.findall(r"^€\s*(\d+(?:[.,]\d{1,2})?)\s*$", seg.group(1), re.M)]
    prices = [p for p in prices if p > 0]
    return clean(f"{min(prices):.2f}" + "+") if prices else None


def read_dezwijger(t):
    """tickets.dezwijger.nl: under 'Kies tickets en prijzen' the line 'Ticket' is followed by its price."""
    m = _m(r"Kies tickets en prijzen.*?^Ticket\s*\n+\s*€\s*(\d+(?:[.,]\d{1,2})?)", t, re.M | re.S)
    if m:
        return clean("€" + m.group(1))
    block = _m(r"Kies tickets en prijzen(.*?)Totaal", t, re.S)
    if block and "€" not in block.group(1) and re.search(r"^Vrijkaart\s*$", block.group(1), re.M):
        return "Free"   # the only ticket type on offer is a free one
    return None



# ---------------------------------------------------------------- ticket shops (second hop)
# Some venues show no price on their own page, only a link to the ticket shop. For those sources the event page is
# read first (finders below pick out the ticket link), then the shop page is read by the reader for that platform.
# Prices are what the visitor pays: the service fee is included.

def _lowest(prices):
    """prices: list of floats (>0). One price -> '€x'; several different ones -> 'from €lowest'."""
    prices = sorted(set(round(p, 2) for p in prices if p > 0))
    if not prices:
        return None
    return clean(f"{prices[0]:.2f}" + ("+" if len(prices) > 1 else ""))


def _num(x):
    return float(x.replace(",", "."))


def read_paylogic(t):
    """tickets.paradiso.nl (Paylogic): each ticket type shows 'Regular / € 28.70 / incl. € 3.70 service fee'."""
    found = re.findall(r"^€\s*(\d+(?:[.,]\d{1,2})?)\s*\n+\s*incl\.", t, re.M)
    return _lowest([_num(x) for x in found])


def read_weticket_shop(t):
    """*.weticket.io/<event>/shop: the 'Tickets' block lists '€15.00' or '€15.00 + €0.50' (price plus service fee).
    The 'Products' block (locker coins, donations) is ignored. 'Sold out' types show no price."""
    block = _m(r"^#{3,5}\s*Tickets\s*$(.*?)(?=^#{3,5}\s|\Z)", t, re.M | re.S)
    if not block:
        return None
    totals = []
    for price, fee in re.findall(r"^€\s*(\d+(?:[.,]\d{1,2})?)(?:\s*\+\s*€\s*(\d+(?:[.,]\d{1,2})?))?\s*$", block.group(1), re.M):
        totals.append(_num(price) + (_num(fee) if fee else 0))
    if totals and all(x == 0 for x in totals):
        return "Free"
    return _lowest(totals)


def link_paradiso(t, url):
    m = re.search(r"\]\((https://tickets\.paradiso\.nl/[0-9a-f]{20,}/?)[^)]*\)", t)
    return m.group(1) if m else None


def link_weticket(t, url):
    """The event page links to <venue>.weticket.io/<event>...; the prices are on <event>/shop.
    Skatecafe: the event URL is itself a weticket page. Garage Noord: its event pages list many events, each as
    '[Tickets](shop link)' directly followed by the title link to that event, so only the link that belongs to
    this event is used. Other venues: the first weticket link on their single-event page."""
    if "weticket.io" in url:
        src = url
    else:
        own = url.rstrip("/")
        pairs = re.findall(r"\[Tickets\]\((https://[\w.-]+\.weticket\.io/[^)\s]+)\)\s*\[[^\]]*\]\(([^)\s]+)\)", t)
        if pairs:
            mine = [a for a, b in pairs if b.rstrip("/") == own]
            src = mine[0] if mine else None
        else:
            m = re.search(r"https://[\w.-]+\.weticket\.io/[^\s)\]\"'<>?#]+", t)
            src = m.group(0) if m else None
    if not src:
        return None
    src = src.split("?")[0].split("#")[0].rstrip("/")
    return src if src.endswith("/shop") else src + "/shop"


def _stager_tiers(block):
    """Stager shop text: ticket name line, then a price line like '16.00', then optionally 'Sold out'.
    Returns [(name, price, sold_out)]."""
    lines = [l.strip() for l in block.splitlines() if l.strip()]
    out = []
    for i, l in enumerate(lines):
        if re.fullmatch(r"\d+\.\d{2}", l) and i > 0:
            sold = i + 1 < len(lines) and lines[i + 1].lower().startswith("sold out")
            out.append((lines[i - 1], float(l), sold))
    return out


def _stager_price(tiers):
    """What a visitor can buy right now: the lowest price among tiers that are not sold out and not group deals.
    All sold out -> None (the site shows no price rather than a price nobody can buy)."""
    ok = [p for name, p, sold in tiers if not sold and not re.search(r"group|groep|\bx\d|\d+x\b", name, re.I)]
    if ok and all(x == 0 for x in ok):
        return "Free"     # e.g. 'RSVP [gratis] 0.00'. A free concession next to paid tickets (Stadspas) does not count.
    return _lowest(ok)


def read_stager_event(t):
    """cinetol.stager.co/shop/<shop>/events/<id>: a single event, 'Ticket / 16.00'."""
    return _stager_price(_stager_tiers(t))


def _norm_title(x):
    x = x.lower().replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    return re.sub(r"[^a-z0-9]+", " ", x).strip()


def read_stager_listing(t, title, date):
    """radionamsterdam.stager.co/shop/default lists every event as 'DD/MM<Day><HH:MM>', the title, then ticket tiers.
    Only the block whose date AND title match this event is used."""
    blocks = re.split(r"^(\d{2}/\d{2})[A-Z][a-z]{2}\d{1,2}:\d{2}\s*$", t, flags=re.M)
    want_dm = "%s/%s" % (date[8:10], date[5:7])
    want_title = _norm_title(title)
    for i in range(1, len(blocks) - 1, 2):
        if blocks[i] != want_dm:
            continue
        body = blocks[i + 1].strip().splitlines()
        head = next((l for l in body if l.strip()), "")
        if _norm_title(head) == want_title:
            return _stager_price(_stager_tiers("\n".join(body)))
    return None


def link_stager(t, url):
    m = re.search(r"https://[\w.-]+\.stager\.co/shop/[\w-]+/events/\d+", t)
    if m:
        return m.group(0)
    m = re.search(r"https://[\w.-]+\.stager\.co/shop/default", t)
    return m.group(0) if m else None


DISCOUNT = re.compile(r"cjp|stadspas|student|65\+|korting|kind|jong|jeugd|reduc|vriend|friend|member|lid\b|groep|group|rolstoel|begeleider|u-pas|pas\b", re.I)


PASSES = {"cjp": re.compile(r"\bcjp\b", re.I), "stadspas": re.compile(r"stadspas", re.I), "student": re.compile(r"student", re.I)}


def discounts_activetickets(t):
    """Discount tiers on an Active Tickets shop, e.g. {"cjp": "€16,50", "stadspas": "€16,50", "student": "€16,50"}.
    Only tiers the shop names explicitly; a combined "CJP / Stadspas / Student / 65+" tier counts for each pass."""
    out = {}
    for n, p in re.findall(r'"IsProduct":false,"Name":"([^"]*)","Price":(\d+(?:\.\d+)?)', t):
        for k, rx in PASSES.items():
            if rx.search(n):
                v = float(p)
                if k not in out or v < out[k][0]: out[k] = (v, "Free" if v == 0 else clean(f"{v:.2f}".replace(".", ",")))
    return {k: v[1] for k, v in out.items() if v[1]}


def read_activetickets(t):
    """Active Tickets shops (tickets.debalie.nl, tickets.ccamstel.nl, ...): the show page embeds its ticket types as
    JSON, "Items":[{"Name":"Regulier Zaal","Price":18.5000, ...}]. The regular price is the lowest ticket that is not a
    discount (CJP, Stadspas, student, 65+); several regular prices give "from". Prices on the shop include VAT."""
    items = re.findall(r'"IsProduct":false,"Name":"([^"]*)","Price":(\d+(?:\.\d+)?)', t)
    if not items:
        return None
    regular = [float(p) for n, p in items if not DISCOUNT.search(n)] or [float(p) for _, p in items]
    lo, hi = min(regular), max(regular)
    if hi == 0:
        return "Free"
    lo = lo if lo > 0 else min(x for x in regular if x > 0)
    p = clean(f"{lo:.2f}".replace(".", ","))
    return ("from " + p) if p and hi > lo else p


def link_activetickets(t, url):
    """The event page links straight to the shop (CC Amstel), or to a /tickets/ page that holds the shop link (De Balie)."""
    m = re.search(r"https://tickets\.[\w-]+\.nl/[a-z]{2}-[A-Z]{2}/Show/Details/\d+", t)
    if m:
        return m.group(0)
    m = re.search(r"\]\((https://debalie\.nl/programma/[^)\s]+/tickets/)\)", t)
    if m:
        from fetch import UA
        r = subprocess.run(["curl", "-sS", "-L", "-m", "20", "-A", UA, m.group(1)], capture_output=True, text=True)
        time.sleep(HOST_GAP)
        m2 = re.search(r"https://tickets\.debalie\.nl/[a-z]{2}-[A-Z]{2}/Show/Details/\d+", r.stdout or "")
        return m2.group(0) if m2 else None
    return None


PLATFORMS = [(re.compile(r"(^|\.)tickets\.paradiso\.nl$"), read_paylogic), (re.compile(r"\.weticket\.io$"), read_weticket_shop),
             (re.compile(r"\.stager\.co$"), read_stager_event),
             (re.compile(r"^(tickets\.(debalie|ccamstel)\.nl|activetickets\.[\w-]+\.nl)$"), read_activetickets),
             (re.compile(r"^secure\.ticketunie\.com$"), read_ticketunie)]
FOLLOW = {"tolhuistuin": link_paradiso, "garagenoord": link_weticket, "desering": link_weticket,
          "skatecafe": link_weticket, "volkshotel": link_weticket, "cinetol": link_stager, "radion": link_stager,
          "debalie": link_activetickets, "ccamstel": link_activetickets, "splendor": link_stager,
          "orgelpark": link_orgelpark, "weticket": link_weticket}
RENDER_HOSTS = {"splendor.stager.co", "garagenoord.weticket.io", "skatecafe.weticket.io", "tickets.paradiso.nl", "cinetol.stager.co", "radionamsterdam.stager.co", "contra.weticket.io",
                "zojazz-stage.weticket.io", "secure.ticketunie.com"}    # ticket shop hosts that need a real browser (all others: plain HTTP)


def read_ticket_page(ticket_url, text, title=None, date=None):
    host = urlparse(ticket_url).netloc
    if ticket_url.rstrip("/").endswith("/shop/default") and host.endswith(".stager.co"):
        try:
            return read_stager_listing(text, title or "", date or "")
        except Exception:
            return None
    for rx, fn in PLATFORMS:
        if rx.search(host):
            try:
                return fn(text)
            except Exception:
                return None
    return None


def read_vrankrijk(t):
    """Vrankrijk writes entry in the text: 'free entry', 'entrance: donation', 'entry €5'. Food on donation does not count."""
    m = _m(r"\b(?:entry|entrance|entree|toegang)\s*:?\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    if m:
        return clean("€" + m.group(1))
    if _m(r"\bfree (?:entry|entrance)\b|\bentrance (?:is )?free\b|\bgratis (?:entree|toegang)\b", t):
        return "Free"
    if _m(r"\b(?:entry|entrance|entree)\s*(?::|is|by|on)?\s*(?:a )?donation", t):
        return "Donation"
    return None


_AMOUNT = r"(\d+(?:[.,]\d{1,2})?)"
_SH_LESS = re.compile(r"student|stadspas|cjp|vriend|(?<!niet-)leden\b|jongeren|jeugd|kind|t/m|\btot \d+ jaar|\b\d+ tot \d+|\bjaar\b|65 ?(?:\+|plus)|korting|early|steun|hogere|vinyl", re.I)
_SH_REGULAR = re.compile(r"regul|standaard|normaal|volwassen|niet-leden", re.I)


def _stadsherstel_lines(t):
    """The lines of the 'Toegangsprijs' row on a stadsherstel.nl event page, without the remark about service costs."""
    m = re.search(r"Toegangsprijs</span>\s*<span[^>]*>(.*?)</span>", t, re.S)
    if not m:
        return []
    v = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br ?/?>", "\n", m.group(1))))
    v = re.sub(r"\(?\*?\s*(?:(?:alle|de) prijzen zijn\s*)?excl\.?\s*€\s*\d+(?:,-|,\d\d)?\s*servicekosten\)?", " ", v, flags=re.I)
    v = re.sub(r"(\d+(?:[.,]\d{1,2})?)\s*(?:euro\b|€(?!\s*\d))", r"€\1", v)       # "6 euro" and "17€" as €6 and €17
    return [x.strip() for x in re.split(r"\n| / ", v) if x.strip()]


def _amounts(line):
    return [float(x.replace(",", ".")) for x in re.findall(r"€\s*" + _AMOUNT, line)]


def read_stadsherstel(t):
    """The row 'Toegangsprijs' in the organiser's own words, one tier per line. The regular adult price counts; tiers for
    children, students, passes and friends don't. Seat zones and rows give the range. In doubt: no price."""
    lines = _stadsherstel_lines(t)
    text = "\n".join(lines)
    if not lines:
        return None
    if "€" not in text:
        return "Free" if re.search(r"\bgratis\b", text, re.I) else "Donation" if _donation(text) or re.search(r"\bbijdrage\b", text, re.I) else None
    euro = [x for x in lines if _amounts(x)]
    if re.search(r"early", text, re.I) and not any(_SH_REGULAR.search(x) for x in euro):
        return None                                      # the price changes on a date: no single answer
    seats = [x for x in euro if re.search(r"\b(zone|rang|rij)\b", x, re.I)]
    if len(seats) > 1:
        nums = [n for x in seats for n in _amounts(x)]
        return clean(f"€{min(nums)}-{max(nums)}")
    regular = [x for x in euro if _SH_REGULAR.search(x) and not re.search(r"\bkind|student|stadspas|cjp|vriend", x, re.I)]
    chosen = regular or [x for x in euro if not _SH_LESS.search(x)]
    if not chosen and len(euro) == 1 and re.search(r"stadspas gratis", euro[0], re.I):
        chosen = euro
    nums = [n for x in chosen for n in _amounts(x) if n > 0]
    if not nums:
        return None
    if len(chosen) == 1 and len(set(nums)) == 2 and re.search(r"€[\s\d.,-]+(?:-|–|en|tot)\s*€", chosen[0]):
        return clean(f"€{min(nums)}-{max(nums)}")        # "€15 - €22,50", "Tussen de €27 en €55,50"
    p = clean(f"€{min(nums)}")
    return "from " + p if p and (max(nums) > min(nums) or re.search(r"\bvanaf\b", chosen[0], re.I)) else p


def discounts_stadsherstel(t):
    """Pass prices from the same row: {"stadspas": "€4", "student": "€12,50"}. A tier only for children is not a pass price."""
    out = {}
    for x in _stadsherstel_lines(t):
        if re.search(r"\bkind", x, re.I) or len(set(_amounts(x))) > 1 and not re.search(r"stadspas gratis", x, re.I):
            continue
        for k, rx in PASSES.items():
            if not rx.search(x):
                continue
            free = re.search(rx.pattern + r"[^€]{0,12}\bgratis\b", x, re.I)
            v = "Free" if free else clean(f"€{_amounts(x)[0]}") if _amounts(x) else None
            if v: out.setdefault(k, v)
    return out


def read_gashouder(t):
    """gashouder.nl: the ticket button says 'Vanaf €39,95' or '€15 - €60'; without a button price, the page's own event
    data (schema.org Offer) has it."""
    m = re.search(r"<span>Tickets</span>(?:<!--.*?-->)*<span[^>]*>\s*([^<]*€[^<]*)<", t)
    if m:
        v = m.group(1).strip()
        p = clean(v)
        return "from " + p if p and p.startswith("€") and "-" not in p and re.match(r"vanaf", v, re.I) else p
    m = re.search(r'"@type":"Offer"[^{}]*?"priceCurrency":"EUR","price":"?(\d+(?:\.\d+)?)', t)
    return clean("€" + m.group(1)) if m else None


def read_westergas(t):
    """Westergas links to each hall's own page. Theater De Krakeling: 'Prijzen tussen **€ 1,00** en **€ 5,00**' or
    'Prijs **€ 12,50**'. Gashouder: see read_gashouder. Comedytrain shows no price."""
    if "gashouder.nl" in t and "<html" in t[:3000].lower():
        return read_gashouder(t)
    m = _m(r"Prijzen tussen\s*\**\s*€\s*(\d+(?:[.,]\d{1,2})?)\s*\**\s*en\s*\**\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    if m:
        lo, hi = _num(m.group(1)), _num(m.group(2))
        return clean(f"€{lo if lo >= 2 else 0:.2f}-{hi:.2f}")       # €1 is a pass or a child: "up to"
    m = _m(r"\bPrijs:?\s*\**\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    return clean("€" + m.group(1)) if m else None


def read_arti(t):
    """arti.nl, under the dates: 'Gratis toegang' or 'Toegang €5 | gratis voor leden en studenten'."""
    m = _m(r"^\W*Toegang\s*€\s*(\d+(?:[.,]\d{1,2})?)", t)
    if m:
        return clean("€" + m.group(1))
    return "Free" if _m(r"^\W*Gratis toegang\W*$", t) else None


def _nothing(t):
    return None


READERS = {
    "iamsterdam": read_iamsterdam, "mezrab": read_mezrab, "tolhuistuin": read_tolhuistuin, "cinetol": read_cinetol,
    "radar": read_radar, "amsterdammuseum": read_amsterdammuseum, "verzetsmuseum": read_verzetsmuseum,
    "verbroederij": read_verbroederij, "xr": read_xr, "iisg": read_iisg, "marineterrein": read_marineterrein,
    "offbeat": read_offbeat, "odessa": read_odessa, "dezwijger": read_dezwijger,
    "radion": _nothing, "garagenoord": _nothing, "debalie": _nothing, "ccamstel": _nothing, "vrankrijk": read_vrankrijk, "splendor": _nothing, "westergas": read_westergas, "desering": _nothing, "skatecafe": _nothing, "volkshotel": _nothing,
    "stadsherstel": read_stadsherstel, "dehallen": read_dehallen, "ziggodome": read_ziggodome, "orgelpark": _nothing,
    "weticket": _nothing, "krakeling": read_westergas, "gashouder": read_gashouder, "arti": read_arti,
}
OPEN = {"ziggodome": open_ziggodome}      # sources whose price is read from another address than the event page itself
DISCOUNTS = {"stadsherstel": discounts_stadsherstel, "mezrab": discounts_mezrab}     # pass prices on the event page
FRAME_HOSTS = {"secure.ticketunie.com"}   # shops that show their ticket table inside a frame


def source_of(e):
    """The reader for an event. An agenda (Jazz in Amsterdam) that links straight to a venue's WeTicket shop has no price
    itself, the shop has."""
    s = e.get("s")
    return "weticket" if s not in READERS and urlparse(e.get("u") or "").netloc.endswith(".weticket.io") else s


def read(source, text):
    fn = READERS.get(source)
    if not fn or not text:
        return None
    try:
        return fn(text)
    except Exception:
        return None


# ---------------------------------------------------------------- fetching and cache

def _fetch_http(urls, deadline):
    """Plain HTTP download of each page (like pagetimes.py), converted to the same markdown the readers expect.
    Returns {url: text or None}. Pages not reached before the deadline are missing from the result."""
    from fetch import to_md, UA
    out, fails, last = {}, {}, {}
    mu = threading.Lock()
    host_locks = {}

    def work(url):
        host = urlparse(url).netloc
        if reading.known(url):
            body = reading.page(url, None)
            text = body if RAW.search(url) else to_md(body)
            with mu: out[url] = text
            return
        with mu:
            hl = host_locks.setdefault(host, threading.Lock())
        with hl:   # one request at a time per site, with a pause
            if time.monotonic() > deadline or fails.get(host, 0) >= HOST_MAX_FAILS:
                return
            wait = HOST_GAP - (time.monotonic() - last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            last[host] = time.monotonic()
        try:
            r = subprocess.run(["curl", "-sS", "-L", "--compressed", "-m", "25", "-A", UA, "-w", "\n%{http_code}", url],
                               capture_output=True, text=True)
            body, _, code = r.stdout.rpartition("\n")
            ok = code.strip() == "200" and body
            if ok: reading.keep(url, body)
            text = (body if RAW.search(url) else to_md(body)) if ok else None
        except Exception:
            text = None
        with mu:
            out[url] = text
            fails[host] = 0 if text else fails.get(host, 0) + 1
            if len(out) % 50 == 0:
                print(f"    ...{len(out)}/{len(urls)} pages by HTTP", flush=True)

    with cf.ThreadPoolExecutor(HTTP_WORKERS) as ex:
        list(ex.map(work, urls))
    return out


async def _fetch_all(urls, budget=None):
    """Return {url: markdown text or None}. None means the page could not be read (not 'no price').
    Stops after BUDGET_SECONDS; pages not reached are simply missing from the result and tried again next run."""
    from playwright.async_api import async_playwright
    from fetch import to_md, UA
    out = {}
    locks, last, fails = {}, {}, {}
    started = time.monotonic()
    sem = asyncio.Semaphore(CONCURRENCY)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()

        async def one(url):
            host = urlparse(url).netloc
            lock = locks.setdefault(host, asyncio.Lock())
            async with sem:
                if fails.get(host, 0) >= HOST_MAX_FAILS:
                    return   # this site keeps failing: leave its pages for the next run
                async with lock:   # one request at a time per site, with a pause
                    wait = HOST_GAP - (time.monotonic() - last.get(host, 0))
                    if wait > 0:
                        await asyncio.sleep(wait)
                    last[host] = time.monotonic()
                ctx = await browser.new_context(user_agent=UA, locale="en-GB")
                page = await ctx.new_page()
                try:
                    await page.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "font", "media") else r.continue_())
                    resp = await page.goto(url, timeout=PAGE_TIMEOUT_MS, wait_until="domcontentloaded")
                    try:   # ticket shops (Paradiso) redirect a few times before the price shows
                        await page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:
                        pass
                    await page.wait_for_timeout(2500)
                    ok = bool(resp and resp.status < 400)
                    body = await page.content() if ok else ""
                    if ok and host in FRAME_HOSTS:
                        for fr in page.frames[1:]:
                            try:
                                body += await fr.content()
                            except Exception:
                                pass
                    out[url] = to_md(body) if ok else None
                    fails[host] = 0 if ok else fails.get(host, 0) + 1
                except Exception:
                    out[url] = None
                    fails[host] = fails.get(host, 0) + 1
                finally:
                    await ctx.close()
                if len(out) % 25 == 0:
                    print(f"    ...{len(out)}/{len(urls)} pages after {int(time.monotonic() - started)}s", flush=True)

        tasks = [asyncio.ensure_future(one(u)) for u in urls]
        budget = BUDGET_SECONDS if budget is None else budget
        _, pending = await asyncio.wait(tasks, timeout=budget)
        if pending:
            print(f"    time budget of {int(budget)}s reached: {len(pending)} browser pages left for the next run", flush=True)
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        await browser.close()
    return out


def _get_pages(urls, is_browser, http_until, end):
    """Download pages: plain HTTP until http_until (monotonic time), the rest in the browser until end.
    Pages not reached are missing from the result."""
    by_http = [u for u in urls if not is_browser(u)]
    by_browser = [u for u in urls if is_browser(u)]
    pages = _fetch_http(by_http, http_until if by_browser else end) if by_http else {}
    if by_browser:
        try:
            pages.update(asyncio.run(_fetch_all(by_browser, max(60, end - time.monotonic()))))
        except Exception as ex:                           # no browser: keep what came in and the saved prices
            print(f"  !! browser pages for prices skipped: {str(ex).splitlines()[0][:200]}")
    return pages


def _load():
    try:
        return json.load(open(CACHE))
    except Exception:
        return {}


def _fresh(entry, today, missing=RECHECK_MISSING_DAYS):
    try:
        age = (today - datetime.date.fromisoformat(entry["t"])).days
    except Exception:
        return False
    return age < (RECHECK_FOUND_DAYS if entry.get("p") else missing)


SHOP_TIMES = {"garagenoord", "skatecafe", "desering", "volkshotel"}   # WeTicket shops print "Saturday, Nov 28, 2026, 23:30 - 07:00"


def shop_times(text):
    """Start and end time from a WeTicket shop page, or {} when it shows none."""
    m = re.search(r"\b20\d\d,?\s+([01]?\d|2[0-3]):([0-5]\d)\s*[-\u2013]\s*([01]?\d|2[0-3]):([0-5]\d)\b", text or "")
    if not m:
        return {}
    h, eh = f"{int(m.group(1)):02d}:{m.group(2)}", f"{int(m.group(3)):02d}:{m.group(4)}"
    return {"h": h, **({"eh": eh} if eh != h else {})}


def fill(events, today, max_fetch=None):
    """Add 'p' to events that have none, from the cache and from up to max_fetch new page reads. Returns stats."""
    max_fetch = MAX_FETCH if max_fetch is None else max_fetch
    cache = _load()
    horizon = (today + datetime.timedelta(days=LOOKAHEAD_DAYS)).isoformat()
    wanted = {}   # url -> (earliest date, source)
    titles = {}
    need_times = set()
    for e in events:
        src = source_of(e)
        if e.get("c") == "film" or src not in READERS or not (e.get("u") or "").startswith("http"):
            continue
        want_t = e.get("s") in SHOP_TIMES and not e.get("eh") and "tm" not in cache.get(e["u"], {})
        if e.get("p") and not want_t:
            continue
        if e["d"] > horizon and e["d"] > (today + datetime.timedelta(days=LOOKAHEAD.get(src, 0))).isoformat():
            continue
        if want_t: need_times.add(e["u"])
        cur = wanted.get(e["u"])
        if not cur or e["d"] < cur[0]:
            wanted[e["u"]] = (e["d"], src)
            titles[e["u"]] = e.get("t") or ""
    todo = sorted((u for u in wanted if u in need_times or not (wanted[u][1] in LATE or u in cache and _fresh(cache[u], today))), key=lambda u: wanted[u][0])[:max_fetch]
    stats = {"wanted": len(wanted), "fetched": 0, "unreadable": 0, "found": 0, "by_source": {}}
    if todo and max_fetch > 0:
        t0 = time.monotonic()
        end = t0 + BUDGET_SECONDS
        # first hop: the event pages. Venues that only link to a ticket shop get a second hop afterwards.
        opened = {OPEN[wanted[u][1]](u) if wanted[u][1] in OPEN else u: u for u in todo}
        got = _get_pages(list(opened), lambda a: wanted[opened[a]][1] in RENDER, t0 + 0.7 * BUDGET_SECONDS, end)
        pages = {opened[a]: text for a, text in got.items()}
        stats["not_reached"] = 0
        follow = {}   # event url -> ticket shop url
        for u in todo:
            if u not in pages:
                stats["not_reached"] += 1   # ran out of time or the site was skipped: next run
                continue
            text = pages.get(u)
            src = wanted[u][1]
            st = stats["by_source"].setdefault(src, {"read": 0, "price": 0, "unreadable": 0, "shop": 0})
            if text is None:
                stats["unreadable"] += 1; st["unreadable"] += 1
                continue
            p = read(src, text)
            tk = None
            if not p and src in FOLLOW:
                try:
                    tk = FOLLOW[src](text, u)
                except Exception:
                    tk = None
            if tk:
                follow[u] = tk
                continue
            cache[u] = {"p": p, "t": today.isoformat()}
            pd = DISCOUNTS[src](text) if p and src in DISCOUNTS else None
            if pd: cache[u]["pd"] = pd
            stats["fetched"] += 1; st["read"] += 1
            if p:
                stats["found"] += 1; st["price"] += 1
        if follow:
            shops = _get_pages(sorted(set(follow.values())), lambda u: urlparse(u).netloc in RENDER_HOSTS, end, end)
            for u, tk in follow.items():
                src = wanted[u][1]
                st = stats["by_source"][src]
                if tk not in shops:
                    stats["not_reached"] += 1
                    continue
                text = shops[tk]
                if text is None:
                    stats["unreadable"] += 1; st["unreadable"] += 1
                    continue
                p = read_ticket_page(tk, text, titles.get(u), wanted[u][0])
                cache[u] = {"p": p, "t": today.isoformat(), "tk": tk}
                if src in SHOP_TIMES: cache[u]["tm"] = shop_times(text)
                if p and ("/Show/Details/" in tk or "ticketunie.com" in tk):
                    pd = discounts_activetickets(text) if "/Show/Details/" in tk else discounts_ticketunie(text)
                    if pd: cache[u]["pd"] = pd
                stats["fetched"] += 1; st["read"] += 1; st["shop"] += 1
                if p:
                    stats["found"] += 1; st["price"] += 1
    n = 0
    for e in events:            # start and end times seen on ticket shops fill gaps, whatever the price
        c = cache.get(e.get("u")) if e.get("s") in SHOP_TIMES else None
        tm = (c or {}).get("tm") or {}
        if tm.get("h") and not e.get("h"): e["h"] = tm["h"]
        if tm.get("eh") and not e.get("eh") and e.get("h") == tm.get("h"): e["eh"] = tm["eh"]
    for e in events:
        if e.get("p") or e.get("c") == "film" or source_of(e) not in READERS:
            continue
        c = cache.get(e.get("u"))
        if c and c.get("p"):
            e["p"] = c["p"]; n += 1
            if c.get("pd"): e["pd"] = c["pd"]
    stats["applied"] = n
    keep = {u: c for u, c in cache.items() if u in wanted or (c.get("t") or "") >= (today - datetime.timedelta(days=30)).isoformat()}
    json.dump(keep, open(CACHE, "w"), indent=0, sort_keys=True, ensure_ascii=False)
    return stats


# ---------------------------------------------------------------- after the merge: the venue's own page, then Jamr
# Runs on the final list, so a page is opened only for an event that still has no price. Where the prices come from:
#   * venues of the shared reader (parsers/venues.py): their own round opens an event page only for the coming weeks;
#     this looks at every date, with the same strict reader (_auto.page_facts);
#   * Jamr, whose event page has one line "Prijs: EUR 32,50 - EUR 75,00" with the ticket shop's price. Compared on 24 Dec 2026
#     with 27 prices from the venues themselves: the same lowest price in nearly all, now and then without a small booking fee. One amount
#     there is the cheapest ticket, so it is shown as "from".
#   * the agendas in LATE, with their reader from the first round.
# Asked through _net.py: robots.txt, 1.5 seconds between requests to one site, stop when a site refuses.
OWN_THREADS, OWN_PER_SITE = 16, 200
LATE = {"offbeat"}      # agendas with a price on 1 page in 100: opened only for the events that are still there after the merge
JAMR = "https://www.jamr.live/"


def read_jamr(t):
    m = re.search(r"^\W*Prijs:\s*(.+)$", t, re.M)
    if not m:
        return None
    v = m.group(1).strip()
    if re.fullmatch(r"(?:gratis|free)\W*", v, re.I):
        return "Free"
    nums = [_num(x) for x in re.findall(r"\u20ac\s*(\d+(?:[.,]\d{1,2})?)", v)]
    if not nums or min(nums) < 2:
        return None
    lo, hi = min(nums), max(nums)
    return clean(f"\u20ac{lo:.2f}-{hi:.2f}") if lo < hi <= 5 * lo else clean(f"\u20ac{lo:.2f}+")


def _own_wanted(events, today):
    """[(page, what to read it with, event)]: Jamr's page and the venue's own page of every event without a price."""
    import venues
    titles = {}
    for e in events:
        titles.setdefault(e.get("u"), set()).add(e.get("t"))
    out = []
    for e in events:
        if e.get("p") or e.get("so") or e.get("c") in ("film", "exhibition"):
            continue
        cfg, u = venues.VENUES.get(e.get("s")), e.get("u") or ""
        if cfg and cfg.get("facts", True) and e["s"] not in READERS and u.startswith("http") and len(titles[u]) == 1 and u.rstrip("/") != cfg["url"].rstrip("/"):
            out.append((u, "venue", e))
        j = u if u.startswith(JAMR) else e.get("_j")
        if j:
            out.append((j, "jamr", e))
        if e["s"] in LATE and u.startswith("http"):
            out.append((u, e["s"], e))
    return out


def _own_price(kind, html, url, day, today):
    if kind == "jamr":
        from fetch import to_md
        return read_jamr(to_md(html))
    if kind in LATE:
        from fetch import to_md
        return read(kind, to_md(html))
    import _auto, venues
    return venues.fact_price(_auto.page_facts(html, url, today, datetime.date.fromisoformat(day)).get("p"))


def fill_own(events, today, max_fetch=None, get=None):
    """Second round, on the merged list. Removes the helper field "_j" (the Jamr page of a dropped double). Returns stats."""
    import _net
    get = get or (lambda u: reading.page(u, lambda: _net.get(u, timeout=25, tries=1)[0]))
    max_fetch = MAX_FETCH if max_fetch is None else max_fetch
    cache, wanted, hosts = _load(), _own_wanted(events, today), {}
    stats = {"wanted": len({u for u, *_ in wanted}), "read": 0, "found": 0, "venue": 0, "jamr": 0, **dict.fromkeys(LATE, 0), "sites": {}}
    todo = {}
    for u, kind, e in sorted(wanted, key=lambda x: x[2]["d"]):
        if u not in todo and not (u in cache and _fresh(cache[u], today, RECHECK_LATE_DAYS if kind in LATE else RECHECK_MISSING_DAYS)):
            todo[u] = (kind, e["d"])
    for u in todo if max_fetch > 0 else ():               # the limit is per site: one agenda with hundreds of pages must not push the venues out
        pages = hosts.setdefault(urlparse(u).netloc, [])
        if len(pages) < min(max_fetch, OWN_PER_SITE): pages.append(u)
    until, mu = reading.end("side by side"), threading.Lock()

    def site(urls):                                       # one site after another page, sites next to each other
        fails = 0
        for u in urls:
            if reading.over(until) or fails >= HOST_MAX_FAILS:
                return
            try:
                p = _own_price(todo[u][0], get(u), u, todo[u][1], today)
                fails = 0
            except _net.Refused:
                return
            except Exception:
                fails += 1
                continue
            with mu:
                cache[u] = {"p": p, "t": today.isoformat()}
                stats["read"] += 1
                stats["found"] += bool(p)
                n = stats["sites"].setdefault(urlparse(u).netloc, [0, 0]); n[0] += 1; n[1] += bool(p)

    if hosts:
        with cf.ThreadPoolExecutor(OWN_THREADS) as ex:
            list(ex.map(site, hosts.values()))
        json.dump(cache, open(CACHE, "w"), indent=0, sort_keys=True, ensure_ascii=False)
    for u, kind, e in wanted:                             # the venue's own page comes first in the list and wins
        p = (cache.get(u) or {}).get("p")
        if p and not e.get("p"):
            e["p"] = p
            stats[kind] += 1
    for e in events:
        e.pop("_j", None)
    return stats


if __name__ == "__main__":
    # python3 pageprices.py SOURCE FILE.md : run one reader on a saved page (for testing)
    print(read(sys.argv[1], open(sys.argv[2], errors="ignore").read()))
