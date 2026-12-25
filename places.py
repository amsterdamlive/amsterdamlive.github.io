"""One place, one name: "NieuwLand" and "Nieuwland", "Loods6" and "Loods 6", "Museum (Het) Rembrandthuis".

    unify(events, fixed, previous)    gives every event at one place the same venue name

Agendas spell a venue their own way, which split it over two lines in the venue filter, two pins and two venue pages.
Same letters and digits (accents, capitals, spaces and "Amsterdam" at the end aside): one place. The same but for a small
word (De, Het, Café, Theater): one place only when both pins are within CLOSE metres. Names chosen by hand (fixes.json,
build.PLACE_NAMES) win, then the cinemas' names, then one without "Amsterdam" at the end, then the name
used most, last refresh included, so that it stays the same.
"""
import collections, math, re, unicodedata

CLOSE = 150
SMALL = {"de", "het", "the", "t", "cafe", "theater", "theatre"}


def _plain(v): return unicodedata.normalize("NFKD", v.lower()).encode("ascii", "ignore").decode()


def tight(v):
    k = re.sub(r"[^a-z0-9]", "", _plain(v))
    short = re.sub(r"amsterdam$", "", k)
    return short if len(short) >= 4 else k


def loose(v):
    return "".join(w for w in re.findall(r"[a-z0-9]+", _plain(v)) if w not in SMALL and w != "amsterdam")


def _apart(a, b): return math.hypot((a["la"] - b["la"]) * 111200, (a["lo"] - b["lo"]) * 68000)


def _split(v):
    base, dot, room = v.partition(" · ")
    return base.strip(), dot + room


def unify(events, fixed=(), previous=()):
    """Returns {old name: the name used now}. Cinemas keep their names: prices and passes are looked up by them."""
    fixed = {_split(v)[0] for v in fixed}
    used, cinemas, pin = collections.Counter(), set(), {}
    for e in events:
        base = _split(e.get("v") or "")[0]
        if not base: continue
        used[base] += 1
        if e.get("c") == "film": cinemas.add(base)
        if e.get("la") and e.get("lo"): pin.setdefault(base, e)
    known = set(used)
    for e in previous:
        base = _split(e.get("v") or "")[0]
        if base in known: used[base] += 1
    best = lambda names: max(names, key=lambda n: (n in fixed, n in cinemas, not _plain(n).endswith("amsterdam"), used[n], not n.isupper(), n.count(" "), n))
    to = {}

    def join(names):
        name = best(names)
        for n in names:
            if n != name and n not in cinemas and n not in fixed: to[n] = name
    groups = collections.defaultdict(list)
    for n in used: groups[tight(n) or n].append(n)
    for names in groups.values():
        if len(names) > 1: join(names)
    groups = collections.defaultdict(list)
    for n in used:
        if n not in to and len(loose(n)) >= 3: groups[loose(n)].append(n)
    for names in groups.values():
        name = best(names)
        join([name] + [n for n in names if n != name and n in pin and name in pin and _apart(pin[n], pin[name]) <= CLOSE])
    for n, name in to.items(): to[n] = to.get(name, name)
    for e in events:
        base, room = _split(e.get("v") or "")
        if base not in to or e.get("c") == "film": continue
        e["v"] = to[base] + room
        for f in ("la", "lo", "ar"):                 # one place, one pin
            if pin.get(to[base], {}).get(f): e[f] = pin[to[base]][f]
    return to
