"""The spoken language of an event, for the types where it matters (talks, stage, comedy, workshops, community, kids).

Field "sl": en, nl, both, x (no Dutch needed: dance, circus, a market), another language's code (pl, tr, fr, ...) or
? (not known). "nl": 1 goes with sl = nl and is what the English-friendly filter hides. Music, club nights and protests get no language.
Exhibitions get no "sl" either, but "nl" when the museum's listing or I amsterdam says it is in Dutch. Not said: it stays visible.

A title alone says little: Dutch comedians give their shows English names. So the strongest statement wins:
  1. what the listing or the event's own page says ("Engelstalig", "Language: Dutch", "in English")
  2. I amsterdam's own tags: dutchlanguage, and lnp ("language no problem")
  3. the venue: DeLaMar and De Kleine Komedie play in Dutch, Mezrab and Boom Chicago in English
  4. the language the organiser writes in, unless the site is a translation or a city listing
Event pages are read once (langs.json), with the same manners as blurbs.py.
"""
import collections, concurrent.futures as cf, datetime, html, json, os, re
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "langs.json")
MAX_FETCH = int(os.environ.get("LANGS_MAX", os.environ.get("BLURBS_MAX", "400")))
HOST_MAX, RETRY_DAYS = 60, 14

CATS = {"talk", "theatre", "stage", "comedy", "workshop", "class", "community", "kids", "food", "other"}

# ---- 1. said in so many words
_NL, _EN = r"(?:nederlands(?:talig(?:e)?)?|dutch)", r"(?:engels(?:talig(?:e)?)?|english)"
BOTH = re.compile(rf"\bnl\s*[/&+]\s*eng?\b|\beng?\s*[/&+]\s*nl\b|\b{_NL}\s*(?:/|&|\+|and|en|or|of)\s*{_EN}\b|\b{_EN}\s*(?:/|&|\+|and|en|or|of)\s*{_NL}\b"
                  r"|\bbilingual\b|\btweetalig|\b(?:english|engelse) (?:subtitles|surtitles|ondertiteling|boventitel\w*)|(?:surtitled|subtitled|boventiteld|ondertiteld) in (?:english|het engels)", re.I)
EN_SAID = re.compile(r"\bin english\b(?! (?:and|or|&) )|\bin het engels\b(?!,| en )|\bengelstalige?\b|\benglish[- ](?:spoken|speaking|friendly|only|language)\b|\bspoken in english\b"
                     r"|\blanguage:? ?english\b|\b(?:voer)?taal:? (?:is )?engels\b|\((?:en|eng|english)\)|\bno dutch needed\b|\benglish (?:stand-?up|comedy|storytelling|improv)\b", re.I)
NL_SAID = re.compile(r"\bin dutch\b|\bin het nederlands\b|\bnederlandstalige?\b|\bdutch[- ](?:spoken|only|language)\b|\blanguage:? ?dutch\b"
                     r"|\b(?:voer)?taal:? (?:is )?nederlands\b|\(dutch\)", re.I)       # not "(NL)": behind an act that is its country
FREE_SAID = re.compile(r"\blanguage no problem\b|\bnon-?verba(?:l|al)\b|\bzonder woorden\b|\bwoordeloze?\b|\bwithout words\b", re.I)
NOWORDS = re.compile(r"\b(?:dansvoorstelling|dance performance|circus\w*|\w+circus|mime|acrobat\w*|silent disco|jam session|ballet|"
                     r"(?:flea|vinyl|maker|christmas|kerst|book|plant)[ -]?(?:market|markt)|rommelmarkt|vlooienmarkt|ice skating|schaatsbaan|jumping amsterdam|nieuwjaarsduik)\b", re.I)
# A sentence on the event's page, or a labelled line. Loose words do not count: pages list other shows too.
_THING = r"(?:(?:deze|dit|de|het|this|the|our) (?:\w+ ){0,2}(?:voorstelling|show|avond|event|evening|night|programma|program(?:me)?|quiz|talk|gesprek|lezing|lecture|performance|workshop|tour|rondleiding|bijeenkomst|evenement|session|class|les|cursus)|voertaal|spoken language)"
_LANG = rf"(?P<l>{_NL}|{_EN}|nl|eng?)"
PAGE_SENT = re.compile(rf"\b{_THING}\b[^.!?|]{{0,50}}?\b(?:is|are|wordt|will be|zijn|was)\b[^.!?|]{{0,40}}?\b(?:in (?:het )?)?{_LANG}\b[^.!?|]{{0,40}}", re.I)
PAGE_LABEL = re.compile(rf"\b(?:voertaal|gesproken taal|spoken language|language|taal)\s*(?::|\|)\s*\|?\s*{_LANG}\b(?P<more>[^.!?|]{{0,30}})", re.I)
PAGE_SPOKEN = re.compile(r"\b(?:spoken in|voertaal(?: is)?|gesproken in het) (?P<l>english|engels|dutch|nederlands)\b", re.I)

# ---- 3. venues and sources with one language, unless something above says otherwise
DUTCH = {"delamar", "kleinekomedie", "ia_kleinekomedie", "bellevue", "ia_bellevue", "amsterdamcal", "ccamstel", "verzetsmuseum", "debrug", "schooloflife", "bijlmerparktheater", "rightsforum"}
ENGLISH = {"mezrab", "offlineclub", "playpartners"}
DUTCH_V = re.compile(r"delamar|kleine komedie|theater bellevue|theater de richel|poppentheater|krakeling|betty asfalt|theater de landing", re.I)
ENGLISH_V = re.compile(r"mezrab|boom chicago|queen.s head|easylaughs", re.I)
# ---- 4. sites whose text says nothing about the event: translations and city listings
TRANSLATED = {"dehallen", "amsterdammuseum", "jck", "splendor", "framerframed", "tolhuistuin", "volkshotel", "wereldmuseum", "grachten", "orgelpark", "melkweg", "paradiso", "rightsforum"}   # The Rights Forum: we translate it ourselves
CITY = {"iamsterdam", "iamsterdamballet", "ia_muziekgebouw", "ia_bijlmerparktheater", "ia_bellevue", "ia_kleinekomedie", "ia_melkweg"}

W_NL = set("de het een en van voor met wat hoe waarom jouw je jij niet ook naar uit bij als wordt worden zijn onze ons wij we samen zonder tegen door dan maar deze dit "
           "op te er aan om tot over nog wel geen meer hun haar zich kan kun kom hij zij ik mijn waar waarin tijdens tussen al veel alle iedereen "
           "nu ja nee mee avond middag ochtend lezing gesprek voorstelling kinderen jeugd verhaal nieuwe welkom buurt inloop cursus koffie vrouwen mannen eigen gratis".split())
W_EN = set("the and with about what how why your you not from are our together this that will be is to of for at it its they their his her she he my "
           "who where when through between every all more no new evening night free join come learn everyone by or as an but can we".split())
W_MORE = {"fr": "le la les des du une est et vous nous pour avec dans sur qui au aux ce",
          "es": "el los las del una es y con para por que en su al como noche",
          "de": "der die das und ist mit ein eine für auf von zu im den nicht sich",
          "pl": "w z na się nie jest do że po oraz jak czy dla przez od amsterdamie",
          "tr": "bir ve bu için ile çok da de amsterdam'da olan gibi kadar daha",
          "it": "il di che un una per con non sono della del e gli",
          "pt": "o os do da em um uma para com não que se ao",
          "sr": "je u i na se za sa su od smo vam nas ovog"}
W_MORE = {k: set(v.split()) for k, v in W_MORE.items()}
W_BOTH = (W_NL & W_EN) | set("we is of over in at all was me".split())       # they say nothing


def text_lang(txt, least=2):
    """nl or en when a text clearly is one of the two, else None."""
    words = re.findall(r"[a-zà-ÿ]+", (txt or "").lower())
    n = sum(w in W_NL and w not in W_BOTH for w in words)
    e = sum(w in W_EN and w not in W_BOTH for w in words)
    if n >= least and n >= 2 * e: return "nl"
    if e >= least and e >= 2 * n: return "en"
    return None


def other_lang(txt):
    """A third language, for the Polish, Turkish or French comedy nights: only when a text clearly is written in it."""
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", (txt or "").lower())
    score = {k: sum(w in v for w in words) for k, v in W_MORE.items()}
    k = max(score, key=score.get)
    known = sum(w in W_NL or w in W_EN for w in words)
    return k if score[k] >= 4 and score[k] > 1.5 * known and score[k] >= 0.12 * len(words) else None


def title_lang(t):
    """Only when every telling word is from one language."""
    words = [w for w in re.findall(r"[a-zà-ÿ]+", (t or "").lower()) if w not in W_BOTH]
    n, e = sum(w in W_NL for w in words), sum(w in W_EN for w in words)
    return "nl" if n and not e else "en" if e and not n else None


BOILER = re.compile(r"\b(?:gepresenteerd door|presented by|i\.?s\.?m\.?)\b[^.|]*", re.I)
TWO_TEXTS = re.compile(r"\benglish (?:version |text |see )?below\b|\bnederlands(?:e versie)? hieronder\b|\bfor english\b|\bscroll (?:down )?for english\b", re.I)
COUNCIL = re.compile(r"\b(?:gemeenteraad|stadsdeel\w*|raadscommissie|bestuurscommissie)\b", re.I)


def said(txt):
    """What a short text says in so many words."""
    if BOTH.search(txt): return "both"
    en, nl = bool(EN_SAID.search(txt)), bool(NL_SAID.search(txt))
    if en and nl: return "both"
    if en: return "en"
    if nl: return "nl"
    if FREE_SAID.search(txt): return "x"
    return ""


def _code(word):
    return "nl" if re.match(r"n|dutch", word, re.I) else "en"


def page_says(page):
    """The language an event page states: en, nl, both, x or "" (nothing, or statements that contradict each other)."""
    p = re.sub(r"<(script|style|nav|header|footer|aside|select)\b.*?</\1>", " ", page, flags=re.S | re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " | ", p))
    t = re.sub(r"[\s\xa0]+", " ", t)
    t = re.sub(r"(?:\| )+", "| ", t)
    found = set()
    for m in PAGE_LABEL.finditer(t):
        found.add("both" if BOTH.search(m.group(0)) else _code(m.group("l")))
    flat = t.replace(" | ", " ") if not found else ""       # a sentence can run through a link or bold word
    for rx in (PAGE_SENT, PAGE_SPOKEN) if not found else ():
        for m in rx.finditer(flat):
            s = m.group(0)
            if re.search(r"\b(?:niet|not|vertaald|translated|book|boek|website|page|pagina)\b", s, re.I): continue
            if m.group("l").lower() in ("nl", "en", "eng"): continue
            found.add("both" if BOTH.search(s) else _code(m.group("l")))
    if len(found) == 1: return found.pop()
    return ""


def collect(per):
    """I amsterdam's language tags per event, taken before the merge drops its copies: [(t, v, u, d, ed, language)]."""
    out = []
    for k in per:
        if k not in CITY: continue
        for e in per[k]:
            tags = e.get("tags") or []
            l = "nl" if "dutchlanguage" in tags else "x" if "lnp" in tags else ""
            if l: out.append((e["t"], e.get("v"), e.get("u"), e["d"], e.get("ed") or e["d"], l))
    return out


def _tag_index(items):
    from uitpas import _norm, _same_place, _venue
    urls, titles = {}, collections.defaultdict(list)
    for t, v, u, d, ed, l in items:
        urls[u] = l
        titles[_norm(t)].append((_venue(v), d, ed, l))
    def find(e):
        if e.get("u") in urls: return urls[e["u"]]
        end, v = e.get("ed") or e["d"], _venue(e.get("v"))
        return next((l for iv, d, ed, l in titles.get(_norm(e["t"]), []) if d <= end and ed >= e["d"] and _same_place(v, iv)), "")
    return find


def language(e, tag="", page=""):
    """(language, how sure): 3 said, 2 a tag, 1.5 the venue, 1 worked out from the text, 0 unknown."""
    own = " ".join(filter(None, (e.get("t"), e.get("b"), e.get("lb"))))
    s = said(own + " | " + (e.get("x") or "")) or page
    if s: return s, 3
    if e.get("c") == "sport" and not re.search(r"training|lesson|\bles\b|workshop|cursus|course", own, re.I): return "x", 2      # a run or a match needs no Dutch
    dutch = e["s"] in DUTCH or DUTCH_V.search(e.get("v") or "")
    if tag == "nl": return "nl", 2
    wordless = NOWORDS.search(own + " " + (e.get("x") or "")) or (e["s"] == "bijlmerparktheater" and re.search(r"[.,] Dans\b(?!.*\bTheater\b)", e.get("b") or ""))
    if tag == "x":                                              # no problem without Dutch; sometimes set on plainly Dutch comedy
        if e.get("c") in ("comedy", "talk") and (dutch or title_lang(e["t"]) == "nl"): return "nl", 2
        return "x", 2
    if wordless: return "x", 1
    text = (e.get("b") or "") if e["s"] in CITY else ((e.get("b") or "") + " " + (e.get("x") or ""))
    text = BOILER.sub(" ", text)
    if e.get("c") in ("comedy", "theatre", "stage", "talk", "community") and other_lang(text): return other_lang(text), 1
    tl = None if TWO_TEXTS.search(text) else text_lang(text)    # a page in both languages says nothing
    if e.get("q") or COUNCIL.search(e["t"]): return "nl", 2
    title = title_lang(e["t"])
    if dutch:
        if tl == "en" and e["s"] not in CITY | TRANSLATED: return "en", 1
        return ("?", 0) if title == "en" and tl != "nl" and not (e.get("x") and text_lang(e["x"]) == "nl") and e["s"] != "delamar" else ("nl", 1.5)
    if e["s"] in ENGLISH or ENGLISH_V.search(e.get("v") or ""): return ("nl", 1) if tl == "nl" else ("en", 1.5)
    if tl == "nl": return "nl", 1
    if tl == "en" and e["s"] not in TRANSLATED: return "en", 1
    if title == "nl": return "nl", 1
    if e.get("c") == "comedy" and e["s"] in CITY: return "nl", 1  # the city tags what non-Dutch speakers can follow; untagged comedy is Dutch
    if e.get("nl"): return "nl", 1                               # the reader's own guess
    if e.get("en"): return "en", 1
    if title == "en" and e["s"] not in TRANSLATED | CITY and e.get("c") in ("workshop", "community", "talk", "other", "food"): return "en", 1
    return "?", 0


def note(url, page, cache, today):
    cache[url] = [page_says(page), today.isoformat()]


def load(path=CACHE):
    try: return json.load(open(path))
    except Exception: return {}


def fill(events, items, today, cache=None, path=CACHE, fetcher=None):
    """Set "sl" and "nl" on every event. Pages are read for the events where nothing was said yet, the least sure first."""
    import blurbs, reading
    fetcher = fetcher or blurbs.get
    cache = load(path) if cache is None else cache
    find = _tag_index(items)
    todo = [e for e in events if e.get("c") in CATS and e.get("c") != "film"]
    titles = collections.defaultdict(set)                        # a page that lists several events is not an event page
    for e in todo: titles[e.get("u")].add(e["t"].lower())
    single = lambda e: (e.get("u") or "").startswith("http") and len(titles[e["u"]]) <= 2
    stale = (today - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    want = {}
    for e in todo:
        if not single(e): continue
        hit = cache.get(e["u"])
        if hit and (hit[0] is not None or hit[1] > stale): continue
        sure = language(e, find(e))[1]
        if sure < 2: want[e["u"]] = min(want.get(e["u"], (9, "9")), (sure, max(e["d"], today.isoformat())))
    queue = collections.defaultdict(list)
    order = sorted(want, key=want.get)
    if MAX_FETCH:
        for u in order:
            if reading.known(u): queue[urlsplit(u).netloc].append(u)       # read by an earlier step of this run: costs no visit
    new = collections.Counter()
    for u in [u for u in order if not reading.known(u)][:MAX_FETCH]:
        host = urlsplit(u).netloc
        if new[host] < HOST_MAX: queue[host].append(u); new[host] += 1
    until = reading.end("language")

    def site(urls):
        got, fails = {}, 0
        for u in urls:
            if reading.over(until): break
            page = fetcher(u)
            got[u] = [None if page is None else page_says(page), today.isoformat()]
            fails = fails + 1 if page is None else 0
            if fails >= blurbs.HOST_MAX_FAILS: break
        return got

    read = 0
    if queue:
        with cf.ThreadPoolExecutor(12) as ex:
            for got in ex.map(site, queue.values()): cache.update(got); read += len(got)
    count = collections.Counter()
    for e in todo:
        page = (cache.get(e.get("u")) or [""])[0] if single(e) else ""
        l, _ = language(e, find(e), page or "")
        e["sl"] = l; count[l] += 1
        if l == "nl": e["nl"] = 1
        else: e.pop("nl", None)
    for e in events:                                             # an exhibition only goes by what is said, never by a guess
        if e.get("c") == "exhibition" and find(e) == "nl": e["nl"] = 1
    live = {e.get("u") for e in todo}
    json.dump({u: v for u, v in sorted(cache.items()) if u in live}, open(path, "w"), ensure_ascii=False, indent=0)
    return {"read": read, "said": sum(1 for v in cache.values() if v[0]), "count": dict(count)}
