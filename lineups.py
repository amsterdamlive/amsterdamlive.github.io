"""Who plays on a club night: the names out of the title, the text and the event's own page.

    fill(events, today)    reads the event pages of club nights (lineups.json remembers them) and leaves the names in e["_lu"]
    names(e)               every name this event gives, from its page, title and text: nights.py adds the links

Only names a source writes down as playing: a list under "Line-up", the performers in a page's own data, "w/ A, B and C",
"DJ Somebody", "Somebody (all night long)". A title that may just as well be the name of the party gives nothing.
"""
import collections, concurrent.futures as cf, datetime, difflib, html, json, os, re, unicodedata
from urllib.parse import urlsplit

import reading

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "lineups.json")        # {page: [[names], day it was read, READER, {name: their own page}]}
READER = 1                                        # raise it when a page is read differently: every page is then read again
MAX_FETCH = int(os.environ.get("LINEUPS_MAX", os.environ.get("BLURBS_MAX", "400")))
AGAIN = [(3, 1), (14, 4), (400, 10)]              # (days until the night, days before its page is read again): line-ups are often filled in late
HOST_MAX_FAILS = 3
SKIP = {"ra.co", "www.melkweg.nl", "github.com"}  # Resident Advisor gives its names in the listing; Melkweg refuses

# ---------- what is a name ----------
B2B = re.compile(r"\s+(?:b2b2b|b2b|b3b|f2f)\s+", re.I)
NOT_A_NAME = re.compile(
    r"^(?:more .*|tba|tbc|t\.b\.a\.?|t\.b\.c\.?|more|and more|en meer|many more|friends|residents?|guests?|guest dj'?s?|(?:very |some )?special .*guests?|on rotation|a-z|loods.*|.*\bhosting|.*\bdj['’]?s|\d+ ?(?:hrs?|hours?|uur|pm|am)|surprise.*|secret(?: (?!cinema\b).*)?|mystery.*|unknown|dj'?s?|dj team|line-?\s?up.*|full line.*|"
    r"live|live acts?|hosts?|host(?:ed)? by.*|support|resident dj'?s?|local dj'?s?|various.*|\W*|\d+|programma|programme|timetable|tickets?|gratis|free|entree|entrance|area|home|contact|agenda|about|over ons|room \d|main|mainstage|main stage|main hall|upstairs.*|basement|restroom|bar|deck (?:\w+|\d)|insta|3voor12|aka|[^\[]*\]|fb|soundcloud|upcoming|capacity.*|dj’s|secret line-?up|de unie|de liefde|het restaurant|"
    r"club|party|night|music|muziek|house|techno|disco|dj night|dj sets?|clubavond|all night(?: long)?|open to close|vinyl only|doors?|see tickets|menu|vorige|volgende|share|deel)$"
    r"|\b(?:tba|tbc|more tba|announced|bekend|line-?up|tickets?|sold out|uitverkocht|ticketshop|presale|doors? open|dress ?code|cookies?|privacy|instagram|facebook|whatsapp|newsletter|nieuwsbrief|festival|edition|editie|anniversary|powered by|poster|design|dinner|waaronder|set times|via our|open to all|"
    r"release|resident dj|exhibition|workshops?|verjaardag|birthday|afterparty|after party|soon|contest|next week|allstars|family & residents|performances? by|the netherlands|adres|route|visuals)\b|\b(?:records|recordings|sets?|sessions?)$|^\d+ uur\b|\b\d{4} ?[A-Z]{2}\b|https?:|www\.|[@#€]|\d{1,2}[:.]\d{2}|\b20\d\d\b|[!?]{2}", re.I)
COUNTRY = re.compile(r"^(?:usa?|uk|nl|be|de|fr|bra?|netherlands|nederland|germany|belgium|france|italy|spain|chile|brazil|ukraine|romania|poland|amsterdam|united kingdom|england|ireland|scotland|portugal|turkey|sweden|denmark|norway|canada|australia|japan|mexico|argentina|colombia)$", re.I)
MONTH = re.compile(r"\b(?:january|february|march|april|june|july|august|september|october|november|december|januari|februari|maart|mei|juni|juli|augustus|oktober|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\w+dag)\b", re.I)
SOUND = re.compile(r"^(?:deep |early |tech |afro |hard |melodic |acid |minimal |progressive |electro |uk |bubbling |classic |old ?school |dirty )?(?:house|techno|trance|disco|funk|soul|jazz|r ?[&n'’]+ ?b|rnb|hip[- ]?hop|electro|italo(?: ?disco)?|afro(?:beats?|tech| house)?|amapiano|"
                   r"reggae|reggaeton|dancehall|salsa|bachata|merengue|kizomba|latin|dembow|pop|rock|punk|hardcore|gabber|jungle|bass|breaks|breakbeats?|drum ?(?:&|and|n) ?bass|dnb|dubstep|dub|garage|uk garage|ambient|"
                   r"edm|hits|classics|urban|rave|groove|groovy|club|electronic|experimental|industrial|ebm|psy(?:trance)?|minimal|indie|80'?s|90'?s|00'?s|synth-?pop|electronica|global|world)$", re.I)
TAIL = re.compile(r"\s+[\[(][^\[\]()]*(?:[\])]\s*|$)")                  # '(live)', '[DE]', '(Early Hardcore)', also when the bracket was cut off
SAYS_ALL = r"(?:all (?:night|day)(?: long| bar ?40)?|open to close|extended (?:day ?time |dj )?sets?|\[?\d+ ?(?:hrs?|hours?|uur)(?: set)?\]?|closing set|dj set|live|solo)"


def bare(name):
    """The name without what stands behind it: 'Eileen (NL)', 'Randy (live)', 'Kyra - all night long'."""
    n = re.sub(r"\s+", " ", unicodedata.normalize("NFC", name or "")).strip(" \t.,;:*•●○·|/+-–—\"“”")
    n = re.sub(r"^[\[(]([^\[\]()]*)[\])]$", r"\1", n)
    while True:
        m = re.sub(r"\s+(?:pres(?:ents?|\.).*|invites?|curates|spins? .*|draai(?:t|en) .*|a\.?k\.?a\.?\s.*)$", "", TAIL.sub(" ", n + " ").strip(), flags=re.I)
        m = re.sub(rf"\s*[-–—|:,]?\s*\(?\[?\b{SAYS_ALL}\)?\]?$", "", m, flags=re.I).strip(" ,;:|-–—")
        if m == n or not m: return n
        n = m


def key(name):
    s = bare(name)
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower() or s.lower())


def is_name(n):
    return bool(n and 2 <= len(n) <= 42 and len(n.split()) <= 6 and re.search(r"\w", n) and not NOT_A_NAME.search(n) and not SOUND.search(n) and not COUNTRY.search(n) and not MONTH.search(n))


def split(text):
    """'A, B b2b C & D (live)' as separate names. '&' only parts names in a list: 'Mr. Belt & Wezol' is one act."""
    text = re.sub(r"\s+", " ", text or "").strip(" .")
    text = re.sub(r"\([^()]*\bb2b\b[^()]*\)", "", text, flags=re.I)
    held = []                                        # brackets stay whole: '(Live, US)'
    text = re.sub(r"[(\[][^()\[\]]*[)\]]", lambda m: held.append(m.group(0)) or f"\x00{len(held) - 1}\x00", text)
    parts = re.split(r"\s*(?:,|;|\s\|\s|\s/{1,2}\s|●|○|•|・|･|·|\*|\s\+\s|\s[-–—]\s)\s*", text)
    parts = [p for p in parts if p.strip()]
    out = []
    for i, p in enumerate(parts):
        p = re.sub(r"^(?:&|and|en|with|met|w/|feat\.?|ft\.?|by|door|plus|(?:curated|hosted|sets?) by|resident:?|host:?|mc's?:|live:|dj'?s?:)\s+", "", p.strip(), flags=re.I)
        last = i == len(parts) - 1 and len(parts) > 1
        both = re.split(r"\s+(?:&|and|en)\s+(?!(?:the|his|her|de|zijn|haar)\s)", p, flags=re.I) if last or re.search(r"\bDJ\b.*\s(?:&|and|en)\s+DJ\b", p, re.I) else [p]
        for q in both: out += B2B.split(q)
    out = [re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], p) for p in out]
    out = [re.sub(r"(?:\s*(?:&|and|en|\+)\s+(?:(?:many |much )?more|friends|guests?|meer|vrienden|special guests?).*)$", "", p, flags=re.I).strip() for p in out]
    return [n for n in (bare(p) for p in out) if is_name(n)]


# ---------- out of a sentence ----------
CAP = r"[A-Z0-9À-ÞŒØ][\w'’&$-]*(?:\.[\w'’&$-]+)*(?:(?<=\b\w)\.|(?<=\b\w\w)\.)?"        # a full stop only in 'J.D.A.' and 'Dr.'
A_DJ = re.compile(rf"\b(?:DJ|Dj|dj)(?:'?s|’s)?\s+(?!(?:Sets?|Nights?|Collective|Kicks|Team|Duo|Battle|Contest|Workshop|School|TBA|NIGHTS?|SETS?|TEAM|DJ'?s?|Dj)\b)({CAP}(?:\s+(?:van|de|der|den|von|of|the|in|el|la|di)(?=\s+[A-Z])|\s+(?!(?:Tickets?|DJ|Dj|Live|Themed|At|In|En|And|The|Is|Gratis|New|Christmas|Party|Year)\b){CAP}){{0,3}})")
PLAYED = re.compile(rf"\b(?:line-?\s?up:?|sets? (?:from|by|van)|featuring|with|met|w/|feat\.?|ft\.?|music by|muziek van)\s+((?:{CAP}(?:\s+[\w'’.&$-]+){{0,4}}?)(?:,\s+(?:{CAP}(?:\s+[\w'’.&$-]+){{0,4}}?|[a-z][\w ]{{1,20}}?)){{1,20}},?\s+(?:and|en|&)\s+{CAP}(?:\s+{CAP}){{0,3}}|(?:{CAP}(?:\s+[\w'’.&$-]+){{0,4}}?)(?:,\s+[^,.]{{2,34}}){{1,20}}(?=\.|$| and \d))")
STAMP = re.compile(r"·\s*([^·€]+?)\s*·\s*(?:gratis|free|€)", re.I)


def in_text(text):
    text = re.sub(r"\s+", " ", text or "")
    out = []
    m = re.search(r"\bline-?\s?up:\s+(.+?)(?:\s+and \d+ more|\.\s|\.$|…|$| Tickets\b)", text, re.I)
    if m and "…" not in text[m.start():m.end() + 1]:
        got = split(m.group(1))
        if len(got) == len([p for p in re.split(r",| & ", m.group(1)) if p.strip()]): out += got
    m = PLAYED.search(text)
    if m: out += [n for n in split(re.sub(r",?\s+(?:and|en)\s+(?=[^,]*$)", ", ", m.group(1)))]
    for m in A_DJ.finditer(text):
        n = re.sub(r"['’]s$", "", m.group(1)).rstrip(".")
        if is_name("DJ " + n): out.append("DJ " + n)
    return out


# ---------- out of a title ----------
ALL_NIGHT = re.compile(rf"^(?P<a>.+?)\s*(?:[-–—|:,]\s*|[(\[]\s*|\s)(?P<b>{SAYS_ALL})\s*[)\]]?$", re.I)
WITH = re.compile(r"(?:\bw(?:/|\b)|\bWITH\b|\bwith\b|\bWith\b|\bmet\b|\binvites?:?|\bft\.|\bfeat\.?|\bdj sets?:|\bnodigt uit:?)\s*(?P<l>.+)$", re.I)
SURE = re.compile(r"\bw(?:/|\b)|\bdj sets?:", re.I)
LISTS = {"garagenoord", "sissis", "shelter", "skatecafe", "volkshotel"}      # clubs that use the line-up itself as the title


def in_title(e, known=lambda n: False):
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", e.get("t") or "")).strip()
    t = re.sub(r"\s+\+\s+bar ?40 .*$", "", t, flags=re.I)                      # Garage Noord's second room: a host, not a name
    t = re.sub(r"\s*[@]\s*[^,|]+$", "", t)
    if e.get("v"): t = re.sub(rf"\s+[-–—|]\s+{re.escape(e['v'])}$", "", t, flags=re.I) or t
    m = WITH.search(t)
    if m:
        got = split(re.sub(r"\s\|\s", ", ", re.split(r"\s[-–—]\s", m.group("l"))[0]))
        djs = [n for n in got if re.match(r"(?:dj|mc)\b", n, re.I) or known(n)]
        if got and (SURE.search(m.group(0)) or djs or B2B.search(m.group("l"))): return got
    m = ALL_NIGHT.match(t)
    if m and not re.search(r"\?{2}", t):
        who = re.split(r"\s*(?:\s[-–—|]\s|:\s|\bpresents:?\s|\binvites:?\s)\s*", m.group("a"), flags=re.I)[-1]
        both = re.split(r"\s+(?:&|and|en)\s+", who) if known(who.split(" & ")[0]) else [who]
        got = [n for w in both for n in split(re.split(r"\s+(?:x|by)\s+", w)[-1]) if " x " not in w and " by " not in w or known(n)]
        if got: return got
    tail = re.split(r":\s+", t)[-1]
    if B2B.search(tail): return split(tail)
    parts = split(tail) if e.get("s") in LISTS or len(tail) < len(t) else []
    count = len([p for p in re.split(r",| & | \| ", tail) if p.strip()])
    if count > 1:
        got = parts if len(parts) >= count - 1 else []
        if len(got) == 1 and " & " in tail: got = [bare(p) for p in tail.split(" & ")]
        if len(got) > 1 and all(map(is_name, got)) and (count > 2 or any(known(n) or re.match(r"dj\b", n, re.I) for n in got)): return got
    djs = in_text(re.sub(r"\s[-–—|]\s", " . ", t))
    if djs: return djs
    if tail != t and is_name(bare(tail)) and known(bare(tail)): return [bare(tail)]          # 'Selector Sundays: Alexandre Quinto'
    whole = bare(t)
    return [whole] if is_name(whole) and len(whole.split()) > 1 and known(whole) else []


HOST = re.compile(r"(?:^|\s[-–—|]\s|:\s)((?:(?!\s[-–—|]\s|:\s).)+?)\s+(?:(invites\b(?!:?\s+\w)|curates\b|(?:&|and|en)\s+friends\b)|presents?\b)", re.I)
GUEST = re.compile(r"\binvites:?\s+([^:|]+)$", re.I)


def in_host(e, known=lambda n: False):
    """Nobody else says who plays, but the title names a host: 'Nino Henning Curates', 'CADA VEZ - SILVEN INVITES', 'Invites: Zudi'."""
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", e.get("t") or "")).strip()
    m = GUEST.search(t)
    if m: return split(m.group(1))
    m = HOST.search(t)
    n = bare(m.group(1)) if m else ""
    house = key(e.get("v") or "")
    return [n] if is_name(n) and (m.group(2) or known(n)) and not (house and (key(n) in house or house in key(n))) else []


# ---------- out of the event's own page ----------
INLINE = r"a|b|i|em|strong|span|u|font|small|mark|sup|sub"
LABEL = re.compile(r"^\W*(?:(?:full |volledige )?line-?\s?up|artists?|artiesten|dj'?s?|dj’s|with|met)\s*(?::\s*(.*)|\W*)$", re.I)
ROOM = re.compile(r"^[^,]{2,40}?:\s*(?:hosted by [^:]*?\bwith\s+)?(.*)$|^hosted by [^:]*?\bwith\s+(.*)$", re.I)
OVER = re.compile(r"^(?:tickets? .*|tickets?|see tickets|date|datum:?|data|time|tijd:?|location|locatie:?|vorige|volgende|view agenda|agenda|more info|info|menu|share|adres:?|dress ?code|door ?policy|prices?|prijs|entree.*|entrance.*|"
                  r"timetable|important.*|18\+|21\+|lees verder|house ?rules|about|faq|performance|tags?|genres?)\W*$", re.I)


def lines(page):
    t = re.sub(r"<(script|style|noscript|svg|nav|footer|header|form|template)\b.*?</\1\s*>|<!--.*?-->", " ", page, flags=re.S | re.I)
    t = re.sub(rf"</?(?:{INLINE})\b[^>]*>", "", re.sub(r"\s+", " ", t), flags=re.I)
    out = (re.sub(r"\s+", " ", x).strip(" \u200b") for x in html.unescape(re.sub(r"<[^>]+>", "\n", t)).split("\n"))
    return [x for x in out if x]


def performers(page):
    """What the page itself says in its data for search engines."""
    out = []
    def walk(x):
        if isinstance(x, list):
            for y in x: walk(y)
        elif isinstance(x, dict):
            if "Event" in str(x.get("@type")):
                p = x.get("performer") or x.get("performers") or []
                for y in p if isinstance(p, list) else [p]:
                    if isinstance(y, dict) and y.get("@type") != "Organization" and isinstance(y.get("name"), str): out.append(html.unescape(y["name"]))
            for y in x.values():
                if isinstance(y, (list, dict)): walk(y)
    for raw in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try: walk(json.loads(raw, strict=False))
        except Exception: continue
    return [n for p in out for n in split(p)]


def in_page(page):
    got = performers(page)
    if got: return unique(got)
    L, rows = lines(page), []
    tagged = [m.group(1) for x in L if (m := re.match(r"^(?:\d{1,2}[:.]\d{2}\s*[-–]\s*\d{1,2}[:.]\d{2}\s+)?(.{2,60}?)\s*[(\[](?:live|dj|dj ?set|b2b)[)\]]$", x, re.I))]
    for i, x in enumerate(L):
        m = LABEL.match(x)
        if m:
            first, empty = (m.group(1) or "").strip(), 0
            sure = bool(re.search(r"line-?\s?up|artist|artiest", x, re.I))
            if not sure and not first and not (i + 1 < len(L) and split(L[i + 1])): continue
            for y in ([first] if first else []) + ([] if first and split(first) else L[i + 1:i + 60]):
                if OVER.match(y) or LABEL.match(y) and y != first: break
                if re.fullmatch(r"[\d:. ]+[-–—][\d:. ]*(?:END|LATE|CLOSE)?", y, re.I) or re.fullmatch(r"[^,]{2,60}:", y): continue      # a time, or the name of a room
                r = ROOM.match(y)
                if r and (r.group(1) or r.group(2)): y = r.group(1) or r.group(2)
                y = re.sub(r"^hosted by\s+", "", re.sub(r"\([^()]*,[^()]*\)", "", y), flags=re.I)
                if re.match(r"\W*dj", x, re.I): y = re.sub(r"\s+(?:&|and|en)\s+", ", ", y)
                n = split(y)
                if n and (len(y) <= 45 or len(re.split(r",|·|●|•|\*|\s\|\s|\bb2b\b|&", y, flags=re.I)) > len(y) / 40): rows += n; empty = 0
                else:
                    empty += 1
                    if empty > 1 or len(y) > 60: break
                if not sure: break
        else:
            parts = re.split(r"\s*[●○•·*]\s*", x)
            if len(parts) > 2 and all(1 < len(p) <= 44 for p in parts if p) and sum(map(lambda p: is_name(bare(p)), parts)) >= .8 * len(parts): rows += split(x)
    if len(tagged) > 1: rows += [n for t in tagged for n in split(re.sub(r"\s+(?:en|and|&)\s+", ", ", t))]
    if not rows:
        for x in L[:80]:
            if re.search(r"\b(?:sets? (?:from|by|van))\b", x): rows += in_text(x)
    return unique(rows)[:60]


THEIRS = re.compile(r"https?://(?:www\.|on\.|m\.)?(?:soundcloud\.com|mixcloud\.com|instagram\.com|ra\.co/dj|linktr\.ee)/[\w.\-]+/?|https?://[\w-]+\.bandcamp\.com/?", re.I | re.A)
ORDER = ("soundcloud", "mixcloud", "bandcamp", "linktr", "ra.co", "instagram")


def own_pages(page, names):
    """{name: link} for the DJs whose own page the club links to: the link has their name as its text, or their name is in its address."""
    texts = [(html.unescape(u), key(re.sub(r"<[^>]+>", "", t))) for u, t in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I)]
    out = {}
    for n in names:
        k = key(n)
        if len(k) < 2: continue
        hits = [THEIRS.match(u).group(0) for u, t in texts if t == k and THEIRS.match(u)]
        if len(k) > 3:
            for m in THEIRS.finditer(page):                      # 'instagram.com/djadij', but not 'Static' in 'ecstaticfestival'
                at = re.sub(r"[^a-z0-9]", "", re.sub(r"https?://|(?:www\.|on\.|m\.)?(?:soundcloud|mixcloud|instagram|bandcamp)\.com|linktr\.ee|ra\.co/dj", "", m.group(0).lower()))
                if k in at and len(k) >= len(at) * .4: hits.append(m.group(0))
        hits = [u.rstrip("/") for u in hits if not re.search(r"/(?:p|reel|explore|discover|search)/?$", u)]
        if hits: out[n] = min(hits, key=lambda u: next(i for i, w in enumerate(ORDER) if w in u.lower()))
    return out


def _same(a, b):
    long = max(a, b, key=len)
    a, b = sorted((key(a), key(b)), key=len)
    if len(a) > 3 and b[:-1] == a and re.search(r"\s\w\W*$", long): return True                     # 'Djaygo' and 'Djaygo T'
    return a == b or b in ("dj" + a, a + "dj") or (len(a) > 6 and difflib.SequenceMatcher(None, a, b).ratio() > .9)


def in_list(text):
    """A written line-up, one or more names on a line, with the names of rooms and other remarks between them (Resident Advisor)."""
    out = []
    if re.search(r"\bplease\b|\blocation\b|\b\d{4} ?[A-Z]{2}\b", text or "", re.I): return []     # an advert, not a list
    for x in re.split(r"[\n\r]+", re.sub(r"\n?\s*b2b\s*\n?", " b2b ", unicodedata.normalize("NFKC", text or ""), flags=re.I)):
        if re.match(r"\W*(?:room|deck|stage|area|zaal)\b[^,]*$", x, re.I): continue
        x = re.sub(r"^.*\sw/\s*", "", x)
        x = re.sub(r"^\W*(?:resident )?dj'?s?[^:]{0,20}:|^[^:,]{2,30}:\s", "", x.strip(), flags=re.I).strip()
        if not x or len(x) > 60 and len(x) / len(re.split(r",|·|●|•|\*|\||\bb2b\b| - ", x)) > 32: continue
        out += split(x)
    return unique(out)


def unique(ns):
    """Each name once; 'Sophie Mcallister' and 'Sophie McAlister' are one. 'A & B' goes when A and B are there too."""
    out = []
    for n in ns:
        if key(n) and not any(_same(n, o) for o in out): out.append(n)
    parts = lambda n: re.split(r"\s+(?:&|x|and|en)\s+", n)
    return [n for n in out if len(parts(n)) < 2 or not all(any(_same(p, o) for o in out if o is not n) for p in parts(n))]


# ---------- reading the pages ----------
def _due(e, hit, today):
    if not hit or hit[2:3] != [READER]: return True
    left = (datetime.date.fromisoformat(e["d"]) - today).days
    return (today - datetime.date.fromisoformat(hit[1])).days >= next(again for days, again in AGAIN if left <= days or days == 400)


def fill(events, today, path=CACHE, fetcher=None):
    import blurbs
    fetcher = fetcher or blurbs.get
    try: cache = json.load(open(path))
    except Exception: cache = {}
    want = [e for e in events if e.get("c") == "club" and (e.get("u") or "").startswith("http") and e["d"] >= today.isoformat() and not e.get("ed")]
    shared = collections.Counter(u for u, _ in {(e["u"], e["d"]) for e in want})          # a page for many nights says nothing about one of them
    page_of = {id(e): e["u"] if urlsplit(e["u"]).netloc not in SKIP else e.get("_j") for e in want}
    queue = collections.defaultdict(list)
    for e in sorted(want, key=lambda e: e["d"]):
        u = page_of[id(e)]
        if not u or shared[u] > 1 or not _due(e, cache.get(u), today): continue
        host = urlsplit(u).netloc
        if u not in queue[host] and (reading.known(u) or sum(map(len, queue.values())) < MAX_FETCH): queue[host].append(u)
    until = reading.end("side by side")

    def site(urls):
        got, fails = {}, 0
        for u in urls:
            if reading.over(until) or fails >= HOST_MAX_FAILS: break
            page = fetcher(u)
            fails = fails + 1 if page is None else 0
            if page: ns = in_page(page); got[u] = [ns, today.isoformat(), READER, own_pages(page, ns)]
        return got

    read = 0
    with cf.ThreadPoolExecutor(24) as ex:                        # one thread per site, so a long list (Jamr) does not keep the others waiting
        for got in ex.map(site, queue.values()):
            lost = [u for u, v in got.items() if not v[0] and cache.get(u, [[]])[0]]
            for u in lost: got[u][0], got[u][3] = cache[u][0], (cache[u][3:] or [{}])[0]                                  # a line-up rarely goes away: more likely the page changed or did not load well
            if len(lost) > 2: print(f"  !! line-ups: pages of {urlsplit(lost[0]).netloc} give no names any more ({len(lost)} pages, earlier names kept)")
            cache.update(got); read += len(got)
    n = 0
    for e in want:
        hit = cache.get(page_of[id(e)] or "")
        if hit and hit[0] and shared[page_of[id(e)]] < 2: e["_lu"] = hit[0]; e["_ll"] = (hit[3:] or [{}])[0]; n += 1
    live = {u for u in page_of.values() if u}
    json.dump({u: v for u, v in sorted(cache.items()) if u in live}, open(path, "w"), ensure_ascii=False, indent=0)
    return {"wanted": len(want), "read": read, "with names": n}


CALLED = {"dj": "DJ", "mc": "MC", "b2b": "b2b"}


def pretty(name):
    """One way of writing for all: no country or 'live' behind it, and no names in capitals or without any between the others."""
    n = re.sub(r"\s+", " ", bare(name) or name).strip()
    letters = re.sub(r"[\W\d_]", "", n)
    words = n.split(" ")
    if len(letters) > 4 and letters == letters.upper():       # 'UNAUNA', 'DJ HEARTSTRING'; short ones and codes stay: 'RMM', 'SPFDJ', '3NRGY'
        words = [w[0] + w[1:].lower() if len(w) > 3 and w.isalpha() and re.search(r"[AEIOUYÀ-ÖØ-Þ]", w) else w for w in words]
        if len(words) > 1: words = [w.capitalize() if len(w) > 1 and w.isalpha() and w.upper() not in ("DJ", "MC", "UK", "II", "III", "IV") and re.search(r"[AEIOUY]", w) else w for w in words]
    elif letters and letters == letters.lower():
        words = [w[0].upper() + w[1:] if w.isalpha() else w for w in words]
    words[0] = CALLED.get(words[0].lower(), words[0])
    return " ".join(words)


def names(e, known=lambda n: False):
    page, title = (e.get("_ln") or []) + (e.get("_lu") or []), in_title(e, known)
    # some agendas file the party itself under the line-up: 'CADA VEZ - SILVEN INVITES', 'The Black Out ft. KM'
    start = re.split(r"\s*(?:\s[-–—|]\s|:\s|\bft\.|\bfeat\.|\binvites\b|\bwith\b|\bw/)\s*", e.get("t") or "", flags=re.I)
    if len(start) > 1: page = [n for n in page if key(n) != key(start[0]) or known(n) or any(_same(n, o) for o in title)]
    if len(page) == 1 and key(page[0]) == re.sub(r"[^\w]+", "", (e.get("t") or "").lower()) and not known(page[0]) and not re.match(r"dj\b", page[0], re.I): page = []      # the name of the party
    house = key(e.get("v") or "")
    got = page + title or in_text(e.get("b")) or in_text(e.get("x")) or in_host(e, known)
    return unique([n for n in got if key(n) != house])
