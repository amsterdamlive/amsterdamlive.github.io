"""Nothing odd gets past this point, whatever a website sends.

    events(evs, key)    the events of one source, with every field of the kind the rest of the build and the pages count on

One event with the hour "9:30", a list where a name belongs or half an emoji used to stop the whole refresh, every day again,
and the pages draw what they get. So: what can be put right is put right ("9:30" is 09:30), an odd field is left out, and an
event without a title or a real day is left out. Links are web addresses only, never a script. Everything passes here twice:
as it comes from a source, and just before it is published.
"""
import datetime, math, re

DAY = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
HOUR = re.compile(r"\s*(\d{1,2})[:.](\d{2})(?::\d{2})?\s*")
JUNK = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")       # control marks, text that runs backwards, half an emoji
LINK = re.compile(r"https?://[^\s/?#]+\.[^\s<>]+", re.I)
TEXTS = "t v c s b x p ar oc fest sl dr sy to lb addr".split()
NUMBERS = "la lo rt yr du".split()
LISTS = "a lg gn sb g pa fx".split()                                                                    # of words
LINKS = "u spu tk ps st tr".split()
LONGEST = {"t": 300, "v": 200, "c": 20, "s": 40, "p": 200}
FAR = 3 * 366                                                                                           # days ahead: a date after that was read wrong


def text(s, most=5000):
    return JUNK.sub("", s).replace("\u2028", " ").replace("\u2029", " ")[:most]


def link(u):
    """The address when a browser can safely open it, else None."""
    if not isinstance(u, str): return None
    u = JUNK.sub("", u).strip().replace(" ", "%20").replace("'", "%27").replace('"', "%22")
    return u if LINK.fullmatch(u) and len(u) <= 2000 else None


def day(d):
    if isinstance(d, datetime.date): return d.strftime("%Y-%m-%d")
    m = DAY.match(d.strip()) if isinstance(d, str) else None
    try: return datetime.date(*map(int, m.groups())).isoformat() if m else None
    except ValueError: return None


def hour(h, end=False):
    m = HOUR.fullmatch(h) if isinstance(h, str) else None
    if not m or int(m.group(2)) > 59: return None
    if end and m.group(1) == "24": return "00:" + m.group(2)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if int(m.group(1)) < 24 else None


def _any(x):
    """Fields without a rule of their own: only their texts are cleaned."""
    if isinstance(x, str): return text(x)
    if isinstance(x, (list, tuple)): return type(x)(_any(y) for y in x)
    if isinstance(x, dict): return {_any(k): _any(v) for k, v in x.items()}
    return x


def _number(x): return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _field(f, v):
    """The value to keep, None to leave the field out."""
    if f in ("h", "eh"): return hour(v, f == "eh")
    if f in ("d", "ed"): return day(v)
    if f in LINKS: return link(v)
    if f in ("t", "p") and _number(v): v = str(v)
    if f in TEXTS: return text(v, LONGEST.get(f, 5000)) if isinstance(v, str) else None
    if f in NUMBERS: return v if _number(v) else None
    if f in LISTS: return [text(x, 200) for x in v if isinstance(x, str)] if isinstance(v, (list, tuple)) else None
    if f == "pd": return {str(k): text(x, 200) for k, x in v.items() if isinstance(x, str)} if isinstance(v, dict) else None
    if f == "pin": return v if isinstance(v, (list, tuple)) and len(v) == 2 and all(map(_number, v)) else None
    if f == "im": return [link(v[0]), *v[1:]] if isinstance(v, (list, tuple)) and len(v) > 1 and link(v[0]) and all(map(_number, v[1:])) else None
    if f == "dj": return [[text(x[0], 200), link(x[1]) or ""] for x in v if isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[0], str)] if isinstance(v, (list, tuple)) else None
    return _any(v)


def one(e, key=None, today=None):
    """(the event, or None when it is no event at all; [what was odd])"""
    out, odd = {}, []
    for f, v in e.items():
        if v is None or v == "": out[f] = v; continue                      # empty: build.clean leaves those out
        new = _field(f, v)
        if new != v and not (isinstance(v, tuple) and list(v) == new): odd.append(f"{f} {str(v)[:40]!r}")
        if new is not None: out[f] = new
    if key and not out.get("s"): out["s"] = key
    if not out.get("d") or not out.get("t") or not out.get("s"): return None, odd or ["no day or title"]
    last = ((today or datetime.date.today()) + datetime.timedelta(days=FAR)).isoformat()
    if out["d"] > last: return None, [f"d {out['d']}"]
    if out.get("ed") and out["ed"] < out["d"]: odd.append(f"ends {out.pop('ed')}, before it starts")
    return out, odd


def events(evs, key=None, today=None):
    out, odd, gone = [], [], 0
    for e in evs:
        x, why = one(e, key, today) if isinstance(e, dict) else (None, ["no event"])
        if x is None: gone += 1
        else: out.append(x)
        odd += why
    if odd: print(f"  odd: {key or 'to publish'}: {len(odd)} fields put right or left out, {gone} events left out ({'; '.join(dict.fromkeys(odd[:200]))[:200]})".encode("ascii", "backslashreplace").decode())
    return out


def films(films):
    """films.json: {key: facts}."""
    out = {}
    for k, f in films.items():
        if not isinstance(f, dict): continue
        x = {a: _field("sy" if a in ("im", "sf", "cs", "cv", "ol") else a, v) for a, v in f.items()}        # here "im" is the film's number at IMDb
        x = {a: v for a, v in x.items() if v is not None}
        if x.get("t"): out[text(k)] = x
    return out
