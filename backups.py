"""Which venues have a backup? One line per venue in backups.json, brought up to date by every full build:
    main           the venue's own site that we read
    second_reader  the shared reader can also read that site's page: helps when the page changes, not when the site is down
    agendas        other agendas that list the venue too, with the day we last saw that: these also help when the site is down
Run `python3 backups.py` for the totals and the venues that have no other agenda."""
import datetime, json, os, re, sys, unicodedata
from collections import Counter

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups.json")
HOUSE = 0.15       # a source is a venue's own site when at least this share of its events is there
REMEMBER = 90      # days an agenda counts as a backup after it last listed the venue
AGENDAS = {"ra", "ade"}                                  # agendas next to build.py's AGG list
NO_VENUE = re.compile(r"(?i)\W*(?:(?:various|multiple|several|diverse|verschillende)\b.*|online|locati(?:on|e)(?: after\b.*)?|t\.?b\.?[ac]\.?|amsterdam|\W)*\W*")


def _names(v):
    """'Scala | foodbar en theater' -> 'scala'; the house comes first, the room after it."""
    house = re.split(r" · | \| | [–-] ", v)[0]
    plain = unicodedata.normalize("NFKD", house.lower()).encode("ascii", "ignore").decode()
    short = re.sub(r"\([^)]*\)|\b(?:amsterdam|the|de|het|theater|theatre|theatercafe|cafe|club|koninklijk|museum|galerie|gallery|poppentheater)\b|'s\b", " ", plain)
    return " ".join(re.findall(r"[a-z0-9]+", short)) or " ".join(re.findall(r"[a-z0-9]+", plain))


def _same(a, b):
    """The same house: equal names, one name that is most of the other, or one that the other starts with
    ('contra' and 'contra rest jazz bar'; not 'comedy' and 'comedytrain')."""
    x, y = sorted((a.replace(" ", ""), b.replace(" ", "")), key=len)
    if x == y: return True
    if len(x) < 6: return False
    return x in y and len(x) >= 0.55 * len(y) or f"{a} ".startswith(f"{b} ") or f"{b} ".startswith(f"{a} ")


def update(per, agendas, readable=(), today=None, path=FILE, names=None):
    """per: {source: events} before the merge. agendas: sources that list many venues. readable: own sources the shared reader can read too.
    names: {an agenda's name for a place, lower case: ours}."""
    day = (today or datetime.date.today()).isoformat()
    agendas = set(agendas) | AGENDAS
    try: known = json.load(open(path))
    except (OSError, ValueError): known = {}
    keys = {name: _names(name) for name in known}
    def line(v):
        k = _names(v)
        if not k: return None
        hit = next((n for n, x in keys.items() if x == k), None) or next((n for n, x in keys.items() if _same(x, k)), None)
        if hit is None: hit = v.split(" · ")[0]; keys[hit] = k; known[hit] = {}
        return known[hit]
    seen = {}
    for own in (True, False):                             # venues with their own site first: their names lead
        for s, evs in per.items():
            if s.startswith("fest_"): continue           # a festival is in a hall for a few days: no backup for that hall
            agenda = s in agendas or s.startswith("ia_")
            if agenda == own: continue
            share = Counter((e.get("v") or "").split(" · ")[0].strip() for e in evs)
            for e in evs:
                v = (e.get("v") or "").strip()
                v = (names or {}).get(v.lower(), v)
                if not v or NO_VENUE.fullmatch(v) or e.get("c") in ("film", "protest"): continue
                if own and share[v.split(" · ")[0]] < max(2, HOUSE * len(evs)) and len(evs) > 4: continue      # a night elsewhere: that is not the venue's own site
                x = line(v)
                if x is None: continue
                if own:
                    if s not in x.get("main", []): x.setdefault("main", []).append(s)
                else: x.setdefault("agendas", {})["iamsterdam" if s.startswith("ia_") else s] = day
    old = (datetime.date.fromisoformat(day) - datetime.timedelta(days=REMEMBER)).isoformat()
    for name, x in list(known.items()):
        x["agendas"] = {s: d for s, d in sorted(x.get("agendas", {}).items()) if d >= old}
        if x.get("main"): x["second_reader"] = any(s in readable for s in x["main"]) or bool(x.get("second_reader"))
        elif not x["agendas"]: del known[name]
    json.dump(known, open(path, "w"), ensure_ascii=False, indent=0, sort_keys=True)
    return known


def report(known):
    own = {n: x for n, x in known.items() if x.get("main")}
    none = sorted(n for n, x in own.items() if not x["agendas"])
    print(f"{len(own)} venues read from their own site: {sum(len(x['agendas']) >= 2 for x in own.values())} with 2 or more other agendas, "
          f"{sum(len(x['agendas']) == 1 for x in own.values())} with 1, {len(none)} with none")
    print(f"{len(known) - len(own)} venues known only through agendas: {sum(len(x['agendas']) >= 2 for n, x in known.items() if n not in own)} listed by 2 or more")
    for title, rows in (("No other agenda, but a second reader of the same page", [n for n in none if own[n]["second_reader"]]),
                        ("No backup at all", [n for n in none if not own[n]["second_reader"]])):
        print(f"\n{title} ({len(rows)}):\n  " + ", ".join(rows))


if __name__ == "__main__":
    report(json.load(open(sys.argv[1] if len(sys.argv) > 1 else FILE)))
