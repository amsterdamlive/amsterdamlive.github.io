"""Club nights: who plays, what it sounds like, until when.

    apply(events)    fills these fields on club nights, only with what a source says itself (nothing is guessed):
        dj  [[name, link], ...]   the line-up; link = the DJ's own SoundCloud or website, else their page on Resident Advisor, else ""
        g   ["Techno", ...]       at most three sounds
    and for every event: eh, the end time, when the text says "van 23:00 tot 05:00" and starts at the
time we already have; Jamr's fixed sentence (title, place and date again) goes, after its end time and price are read.

The links come from Resident Advisor (parsers/ra.py). They are remembered in djs.json, so that a DJ on a club's own agenda
gets the same link, also when Resident Advisor does not list that night. A name with two different links gets none.
"""
import datetime, json, os, re, unicodedata

import details, lineups

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "djs.json")
KEEP = 20000                       # names remembered; the oldest go first

# ---------- types ----------
# Things an agenda files under "club" or "party" that are not a night out. First match wins.
NOT_CLUB = [(re.compile(rx, re.I), c) for rx, c in [
    (r"\bbook ?club\b|\bboekenclub\b", "talk"),
    (r"\bshibari\b|\brope (?:bondage|art)\b|\bmovement (?:exploration|session)\b", "workshop"),
    (r"\bmunch\b", "community"),
    (r"^cinemanita\b|\bchess club\b|\bschaakclub\b", "community")]]
CONCERT_HALL = re.compile(r"^bimhuis|^muziekgebouw", re.I)
PARTY = re.compile(r"\b(?:club|party|feest\w*|dj'?s?|dance|dans\w*|rave|afterparty|all (?:day|night) long|carnaval|hits|disco|techno|house|vroeg\w*)\b", re.I)


def _mins(h): return int(h[:2]) * 60 + int(h[3:5])


def true_type(e):
    """The type a club-labelled event should have."""
    t, v, text = e.get("t") or "", e.get("v") or "", " ".join(filter(None, (e.get("t"), e.get("b"), e.get("x"))))
    for rx, c in NOT_CLUB:
        if rx.search(t): return c
    if re.search(r"\bcomedy club\b", v, re.I): return "comedy"
    if CONCERT_HALL.search(v): return "live"
    if re.search(r"^theater\b", v, re.I): return "theatre"
    if e.get("h") and "18:00" <= e["h"] < "21:00" and not PARTY.search(text):
        if e["s"] == "ia_melkweg" and not e.get("eh"): return "live"                    # I amsterdam files all of Melkweg under clubbing
        if e.get("eh") and 0 < _mins(e["eh"]) - _mins(e["h"]) <= 180: return "live"       # over by 23:00: a concert
    return "club"


GUESSED = {"jamr", "iamsterdam"}        # they file nearly every night with music under concerts
CONCERT = re.compile(r"\b(?:live|concert\w*|band|orkest|orchestra|sessions?|jam|festival|album|tour|unplugged)\b", re.I)


def late_party(e):
    """'Live music' from an agenda that only guesses, starting at 21:00 or later and going on until 03:00 or later: a club night."""
    return (e.get("c") in ("live", "music") and e["s"] in GUESSED and not e.get("ed") and (e.get("h") or "") >= "21:00"
            and "03:00" <= (e.get("eh") or "") <= "09:00" and not CONCERT.search(e.get("t") or "") and not CONCERT_HALL.search(e.get("v") or ""))


# ---------- which evening ----------
EVENING_DATE = {"volkshotel"}      # these give the date of the evening for a night that starts after midnight, the others the calendar date


def to_evening(events):
    """A club night that starts between 00:00 and 05:00 belongs to the evening before: it gets that date and nd = 1 (starts the next day).
    An agenda that files the same night under another type moves along with it."""
    n = 0
    name = lambda e: (e["d"], e.get("h"), re.sub(r"[^a-z0-9]", "", e["t"].lower()), re.sub(r"[^a-z0-9]", "", (e.get("v") or "").lower()))
    clubs = {name(e) for e in events if e.get("c") == "club" and e["s"] not in EVENING_DATE and not e.get("nd")}
    for e in events:
        if e.get("c") not in ("club", "film") and (e.get("h") or "") > "00:00" and name(e) in clubs: e["c"] = "club"
        if e.get("c") != "club" or e.get("nd") or e.get("ed") or not "00:00" <= (e.get("h") or "") < "05:00": continue
        if e["s"] not in EVENING_DATE: e["d"] = (datetime.date.fromisoformat(e["d"]) - datetime.timedelta(days=1)).isoformat()
        e["nd"] = 1; n += 1
    return n


def still_on(e, now):
    """A club night of the evening before that has not closed yet."""
    if e.get("c") != "club" or not e.get("h") or e.get("ed") or e["d"] != (now.date() - datetime.timedelta(days=1)).isoformat(): return False
    start = _mins(e["h"]) + (1440 if e.get("nd") else 0)
    end = _mins(e["eh"]) + (1440 if e.get("nd") else 0) if e.get("eh") else start + 300
    if end <= start: end += 1440
    return 1440 + now.hour * 60 + now.minute < end


# ---------- end times ----------
RANGE = re.compile(r"\b(\d{1,2}[:.]\d{2})\s*(?:tot|to|until|till|til|-|–|—)\s*(\d{1,2}[:.]\d{2})\b", re.I)
JAMR_LINE = re.compile(r"^.{3,200} live in .+ op \w+dag \d{1,2} \w+ 20\d\d.*$", re.I | re.S)   # its fixed sentence: title, place and date again


FROM = re.compile(r"\bTickets vanaf (€\s?\d{1,3}(?:[.,]\d{2})?)(?!\d)")


def _hm(s): return s.replace(".", ":").zfill(5)


def end_time(e):
    if e.get("eh") or not e.get("h") or e.get("ed"): return None
    for text in (e.get("b"), e.get("x")):
        for a, b in RANGE.findall(text or ""):
            a, b = _hm(a), _hm(b)
            if a == e["h"] and b != a and b < "24:00" and b[3:] < "60" and not details.goes_on(text, b): return b
    return None


# ---------- sounds ----------
SOUNDS = {s.lower(): s for s in ("Acid", "Afro House", "Afro Tech", "Afrobeat", "Afrobeats", "Amapiano", "Ambient", "Bass", "Breakbeat", "Dancehall", "Deep House",
          "Disco", "Drum & Bass", "Dub", "Dubstep", "EBM", "Electro", "Emo", "Experimental", "Funk", "Gabber", "Garage", "Hardcore", "Hard Techno", "Hip-Hop", "House",
          "Industrial", "Italo Disco", "Jazz", "Jungle", "Latin", "Metal", "Minimal", "New Wave", "Pop", "Progressive House", "Psytrance", "Punk", "R&B", "Rave", "Reggae",
          "Reggaeton", "Soul", "Tech House", "Techno", "Trance", "UK Garage", "80's", "90's", "00's", "10's")}
SOUNDS.update({"hip hop": "Hip-Hop", "hiphop": "Hip-Hop", "afrotech": "Afro Tech", "drum and bass": "Drum & Bass", "dnb": "Drum & Bass", "funk / soul": "Funk / Soul"})
SAY_NOTHING = {"club", "electronic", "electronica"}


def tidy_sounds(names):
    out = []
    for n in names:
        n = re.sub(r"\s+", " ", n or "").strip()
        if n and n.lower() not in SAY_NOTHING: out.append(SOUNDS.get(n.lower(), n))
    return list(dict.fromkeys(out))[:3]


def sounds_in(text):
    """The sounds in a tag list at the end of a text: '... Drum & Bass, Jungle, Club night'."""
    tail = re.split(r"[.!?…]\s+", (text or "").strip())[-1]
    parts = [p.strip(" .") for p in re.split(r"\s*,\s*|\s+/\s+", tail)]
    hits = [SOUNDS[p.lower()] for p in parts if p.lower() in SOUNDS]
    return list(dict.fromkeys(hits))[:3] if hits and len(parts) <= 8 else []


SAID = [(re.compile(rf"(?<![\w'&:-])(?:{rx})(?![\w'&])", re.I), s) for rx, s in [                 # words that mean the sound wherever they stand; longer ones first
    (r"afro[ -]?house", "Afro House"), (r"afro[ -]?tech", "Afro Tech"), (r"deep[ -]?house", "Deep House"), (r"tech[ -]?house", "Tech House"),
    (r"progressive house", "Progressive House"), (r"hard ?techno", "Hard Techno"), (r"hard ?house", "Hard House"), (r"uk garage|ukg", "UK Garage"), (r"italo(?:[ -]disco)?", "Italo Disco"),
    (r"psy-?trance", "Psytrance"), (r"drum ?(?:&|n|'n'|and) ?bass|dnb|d&b", "Drum & Bass"), (r"techno", "Techno"), (r"(?<!silent )(?<!roller )disco", "Disco"),
    (r"trance", "Trance"), (r"amapiano", "Amapiano"), (r"afro ?beats?", "Afrobeats"), (r"reggaeton|perreo", "Reggaeton"), (r"(?<!perfect )dancehall", "Dancehall"), (r"reggae", "Reggae"),
    (r"r ?(?:&|n'?|'n'?) ?b", "R&B"), (r"hip[ -]?hop", "Hip-Hop"), (r"funk", "Funk"), (r"dubstep", "Dubstep"), (r"gabber", "Gabber"), (r"hardcore", "Hardcore"), (r"hardstyle", "Hardstyle"),
    (r"salsa", "Salsa"), (r"bachata", "Bachata"), (r"kizomba", "Kizomba"), (r"(?:19)?80['’]?s", "80's"), (r"(?:19)?90['’]?s", "90's"),
    (r"(?<!orchid )(?<!open )(?<!full )(?<!the )house(?= (?:music|&|and|en|x|techno|classics|night)\b|\s*[,/+])", "House")]]


def sounds_said(text):
    """The sounds a title or a text names: 'Amsterdam Nights: Hard Techno Rave'. At most three, in the order they are named."""
    hits, text = [], text or ""
    for rx, s in SAID:
        m = rx.search(text)
        if m: hits.append((m.start(), s)); text = rx.sub(lambda m: "_" * len(m[0]), text)
    return [s for _, s in sorted(hits)][:3]


# ---------- line-ups ----------
LINEUP_SOURCES = {"shelter", "sissis", "volkshotel", "skatecafe", "clubraum", "gashouder", "garagenoord", "parallel", "ijland", "ot301"}   # their short text is the line-up
NO_NAME = re.compile(r"^(?:tba|tbc|t\.b\.a\.?|more|and more|residents?|guests?|line-?up.*|surprise.*|secret.*|special guests?)$|\bmore tba\b|https?:", re.I)


def norm(name):
    s = re.sub(r"\s*\((?:[A-Z]{2,3}|\d+)\)\s*$", "", name)                                # 'Eileen (NL)' and 'Luna (1)' are written without it elsewhere
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower() or s.lower())


def names_in(e):
    """The names in a club's own short text, when that text is nothing but a list of names."""
    text = (e.get("b") or "").strip()
    if e["s"] == "melkweg":                                                              # 'Weekly Junglistics. Jessee / Tamza. Jungle, Club night'
        for part in re.split(r"[.!?]\s+(?=[^a-z])", text):
            if re.search(r", more tba\b", part, re.I):                                       # 'Alignment, Yasmin Gardezi, More TBA'
                names = [p.strip() for p in part.split(",")]
                if all(len(p) <= 40 for p in names): return [p for p in names if not NO_NAME.search(p)]
            if " / " not in part: continue
            names = [re.sub(r"^(?:a-z|host|hosted by|with|w/):?\s+", "", p.strip(" ."), flags=re.I) for p in re.split(r"\s+(?://?|b2b)\s+", part, flags=re.I)]
            if len(names) > 1 and all(0 < len(p) <= 40 and p.lower() not in SOUNDS for p in names): return [p for p in names if not NO_NAME.search(p)]
        return []
    if e["s"] not in LINEUP_SOURCES or not text or "…" in text: return []
    parts = [p.strip(" .") for p in re.split(r"\s*[,|]\s*", text)]
    if any(len(p) > 34 or len(p.split()) > 5 for p in parts): return []
    if len(parts) == 1 and norm(parts[0]) not in norm(e["t"]): return []                    # one word can be anything: the title has to say it too
    return [p for p in parts if p and not NO_NAME.search(p) and p.lower() not in SOUNDS]


def load(path=CACHE):
    try: return json.load(open(path))
    except Exception: return {}


def learn(events, known):
    """Remember every DJ's own link. Two DJs with one name: no link, better none than the wrong one."""
    now = {}
    for e in events:
        for name, link in e.get("dj") or []:
            if link: now.setdefault(norm(name), set()).add(link)
    for k, links in now.items():
        if not k: continue
        known.pop(k, None)                                                               # back in at the end: still playing
        known[k] = links.pop() if len(links) == 1 else ""
    for k in list(known)[:max(0, len(known) - KEEP)]: del known[k]
    return known


SEARCHED = os.path.join(HERE, "djpages.json")        # {name: [link or "", day we asked]}: DJs looked up by name on Resident Advisor
ASK_MAX, ASK_AGAIN = int(os.environ.get("DJ_LOOKUPS_MAX", "400")), 45


def look_up(events, known, path=SEARCHED, find=None, today=None):
    """Links for the names that have none yet, the soonest nights first."""
    if find is None: from ra import find
    today = today or datetime.date.today()
    cache, before = load(path), (today - datetime.timedelta(days=ASK_AGAIN)).isoformat()
    bare = [(e, i, norm(d[0])) for e in sorted(events, key=lambda e: e["d"]) for i, d in enumerate(e.get("dj") or []) if not d[1]]
    ask = {}
    for e, i, k in bare:
        if k and k not in known and (k not in cache or not cache[k][0] and cache[k][1] < before): ask.setdefault(k, e["dj"][i][0])      # in known without a link: two DJs with one name
    ask = dict(list(ask.items())[:ASK_MAX])
    got = find(list(ask.values())) if ask else {}
    for k, n in ask.items():
        if n in got: cache[k] = [got[n], today.isoformat()]
    n = 0
    for e, i, k in bare:
        if k not in known and cache.get(k, [""])[0]: e["dj"][i][1] = cache[k][0]; n += 1
    with open(path, "w") as f: json.dump(dict(list(cache.items())[-KEEP:]), f, ensure_ascii=False, indent=0)
    return len(got), n


def line_up(e, known, theirs):
    """One line-up out of everything: what Resident Advisor lists, the club's own page, the title and the text. Every name written the same way."""
    knows = lambda n: bool(known.get(norm(n)))
    found = [[n, ""] for n in names_in(e)]
    try: found += [[n, ""] for n in lineups.names(e, knows)]
    except Exception as ex: print(f"  !! line-up of {e.get('t')!r}: {ex}")
    for f in ("_lu", "_ln", "_ll"): e.pop(f, None)
    links = {}
    for n, u in (e.get("dj") or []): links.setdefault(lineups.pretty(n), u)
    all_names = lineups.unique([lineups.pretty(n) for n, _ in (e.get("dj") or []) + found])
    if all_names: e["dj"] = [[n, links.get(n) or known.get(norm(n)) or theirs.get(norm(n), "")] for n in all_names][:60]
    else: e.pop("dj", None)


def apply(events, path=CACHE, searched=SEARCHED, find=None):
    known = learn(events, load(path))
    theirs = {}                                                                          # the DJs' own pages, as the clubs link them
    for e in events:
        for n, u in (e.get("_ll") or {}).items(): theirs.setdefault(norm(n), u)
    st = {"club": 0, "late party": 0, "other type": 0, "end times": 0, "prices": 0, "line-up": 0, "names": 0, "linked": 0, "sound": 0}
    for e in events:
        eh = end_time(e)
        if eh: e["eh"] = eh; st["end times"] += 1
        if e["s"] == "jamr" and JAMR_LINE.match(e.get("x") or ""):
            m = FROM.search(e["x"])
            if m and not e.get("p"): e["p"] = "from " + m.group(1).replace(" ", "").replace(".", ","); st["prices"] += 1
            del e["x"]
        if late_party(e): e["c"] = "club"; st["late party"] += 1
        if e.get("c") == "club":
            c = true_type(e)
            if c != "club": e["c"] = c; st["other type"] += 1
        if e.get("c") != "club":
            e.pop("dj", None); e.pop("g", None); e.pop("_lu", None); e.pop("_ln", None); e.pop("_ll", None); continue
        st["club"] += 1
        line_up(e, known, theirs)
        g = e.get("g") or sounds_in(e.get("b")) or sounds_said(e.get("t")) or sounds_said(e.get("b")) or sounds_said(e.get("x"))
        if g: e["g"] = g; st["sound"] += 1
    clubs = [e for e in events if e.get("c") == "club" and e.get("dj")]
    try: st["looked up"], st["found by name"] = look_up(clubs, known, searched, find)
    except Exception as ex: print(f"  !! looking up DJs skipped ({ex})")
    for e in clubs: st["line-up"] += 1; st["names"] += len(e["dj"]); st["linked"] += sum(bool(l) for _, l in e["dj"])
    with open(path, "w") as f: json.dump(known, f, ensure_ascii=False, indent=0)
    return st
