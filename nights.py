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

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "djs.json")
KEEP = 20000                       # names remembered; the oldest go first

# ---------- types ----------
# Things an agenda files under "club" or "party" that are not a night out. First match wins.
NOT_CLUB = [(re.compile(rx, re.I), c) for rx, c in [
    (r"\bbook ?club\b|\bboekenclub\b", "talk"),
    (r"\bshibari\b|\brope (?:bondage|art)\b|\bmovement (?:exploration|session)\b", "workshop"),
    (r"\bmunch\b", "community"),
    (r"^cinemanita\b", "community")]]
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


GUESSED = {"jamr", "podiuminfo", "iamsterdam"}        # they file nearly every night with music under concerts
CONCERT = re.compile(r"\b(?:live|concert\w*|band|orkest|orchestra|sessions?|jam|festival|album|tour|unplugged)\b", re.I)


def late_party(e):
    """'Live music' from an agenda that only guesses, starting at 21:00 or later and going on until 03:00 or later: a club night."""
    return (e.get("c") in ("live", "music") and e["s"] in GUESSED and not e.get("ed") and (e.get("h") or "") >= "21:00"
            and "03:00" <= (e.get("eh") or "") <= "09:00" and not CONCERT.search(e.get("t") or "") and not CONCERT_HALL.search(e.get("v") or ""))


# ---------- which evening ----------
EVENING_DATE = {"volkshotel"}      # these give the date of the evening for a night that starts after midnight, the others the calendar date


def to_evening(events):
    """A club night that starts between 00:00 and 05:00 belongs to the evening before: it gets that date and nd = 1 (starts the next day)."""
    n = 0
    for e in events:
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
            if a == e["h"] and b != a and b < "24:00" and b[3:] < "60": return b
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


def apply(events, path=CACHE):
    known = learn(events, load(path))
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
            e.pop("dj", None); e.pop("g", None); continue
        st["club"] += 1
        if not e.get("dj"):
            names = names_in(e)
            if names: e["dj"] = [[n, known.get(norm(n), "")] for n in names]
        g = e.get("g") or sounds_in(e.get("b"))
        if g: e["g"] = g; st["sound"] += 1
        if e.get("dj"): st["line-up"] += 1; st["names"] += len(e["dj"]); st["linked"] += sum(bool(l) for _, l in e["dj"])
    with open(path, "w") as f: json.dump(known, f, ensure_ascii=False, indent=0)
    return st
