"""Agendas that list many venues, and how they live next to the venues' own readers.

Each has its own parser file with fetch(file) and parse(text, today); a new one only needs a line in AGENDAS.
They fill gaps and are the backup: settle() runs before the merge in build.py and takes out what a better source already
lists, so a venue's own listing always wins, and notes the agenda under "a" (also listed by).
"""
import re

AGENDAS = {     # key: (name, page, note for the Sources tab or None)
    "wearepublic": ("We Are Public", "https://www.wearepublic.nl/alles", "events its members get into for free, only Amsterdam"),
    "queerkalender": ("Queer Kalender", "https://queer-kalender.nl/en/", None),
    "qmeet": ("qMeet", "https://www.qmeet.nl/events/amsterdam", None),
    "amsterdamart": ("Amsterdam Art", "https://amsterdamart.com/agenda/", "galleries and art spaces, now and coming up"),
    "subbacultcha": ("Subbacultcha", "https://subbacultcha.nl/events/", "only Amsterdam"),
    "offbeat": ("offbeat amsterdam", "https://offbeat.amsterdam/", None),
    "nachtpas": ("Nachtpas", "https://nachtpas.nl/agenda", "nights its members can get into, at six clubs"),
    "latinworld": ("LatinWorld", "https://www.latinworld.nl/nl/latin-parties/amsterdam", "salsa, bachata and kizomba nights"),
    "ualocal": ("UA Local", "https://www.ualocal.eu/en/events/city/amsterdam", "Ukrainian artists on tour"),
    "museumnl": ("Museum.nl", "https://www.museum.nl/en/see-and-do/events", "backup for the museums' exhibitions"),
    "zuidoost": ("Zuidoost.nl", "https://zuidoost.nl/agenda/", "the district's own agenda, backup for Bijlmer Parktheater"),
    "jamr": ("Jamr", "https://www.jamr.live/city/nl/amsterdam", "backup for music venues, and the only source for some small ones"),
    "upnoord": ("UpNoord", "https://upnoord.nl/", "backup for places in Noord"),
    "culture": ("Culture.Amsterdam", "https://culture.amsterdam/", "backup for about 180 venues; the only source for some small ones"),
}
VENUES = {      # one venue (or the organisers themselves), read with its own parser: ranks as the venue itself
    "weeknights": ("Weeknights", "https://weeknights.com/discover", "small clubs that sell tickets for their own evenings"),
    "concertgebouw": ("Het Concertgebouw", "https://www.concertgebouw.nl/concerten-en-tickets", None),
    "nightskate": ("Friday Night Skate", "https://fridaynightskate.com/agenda", "only in dry weather, decided on the day"),
    "toverknol": ("Kindertheater De Toverknol", "https://www.detoverknol.nl/kindervoorstellingen-amsterdam", "one children's show at a time, on fixed days"),
}
YEAR = {        # festivals by name and date, next to what plays there; yearly.py has its own settle(), after the merge
    "yearly": ("I amsterdam calendar of the year", "https://www.iamsterdam.com/en/whats-on/annual-event-calendar", "festivals and city days, long before their programmes are out"),
}
READERS = {**AGENDAS, **VENUES, **YEAR}
LAST = {"museumnl", "jamr", "upnoord", "culture"}                                # only used where no other source has the show
MANY = 12                                      # a venue whose own reader lists this many events ahead is taken as complete
NEAR = 45                                      # minutes between two start times that can still be the same show
DOORS = 120                                    # the same, for a backup that may give the hour of the doors (a second show of the day starts later)
ANYWHERE = set("new year years eve nye oud nieuw oudjaar nieuwjaar party feest open mic podium stage pub quiz bingo comedy night nights avond jazz jam session sessions sessie "
               "silent disco all long club karaoke improv dj live music muziek workshop borrel dinner diner sunday monday tuesday wednesday thursday friday saturday zondag maandag dinsdag "
               "woensdag donderdag vrijdag zaterdag january februari kerst christmas festival kids kinderen theater theatre voorstelling concert lunchconcert meditation meditatie yoga breathwork dance".split())      # said of evenings all over town

NOISE = set("the a an de het een en of and van von in op at bij met with w x by for to voor tentoonstelling exhibition expositie solo group show "
            "amsterdam concert live presents presenteert feat ft tour".split())


def sources(): return {k: v[:2] for k, v in READERS.items()}
def notes(): return {k: v[2] for k, v in READERS.items() if v[2]}


def _words(t): return {w for w in re.findall(r"[^\W_]{2,}", t.lower()) if w not in NOISE}


def alike(a, b):
    """Titles of one event in the words of two sources: most of the shorter one is in the other."""
    a, b = _words(a), _words(b)
    if not a or not b: return False
    return len(a & b) >= 0.6 * min(len(a), len(b)) and (len(a & b) > 1 or len(next(iter(a & b))) >= 4)


def _mins(h):
    m = int(h[:2]) * 60 + int(h[3:5])
    return m + 1440 if m < 360 else m


def _near(a, b, by=NEAR):
    """None when one of them has no time."""
    if not a.get("h") or not b.get("h"): return None
    return abs(_mins(a["h"]) - _mins(b["h"])) <= by


def elsewhere(a, b):
    """The same title at the same minute under another place name: a theatre playing in a hired hall, a hall with two names.
    'Klassiek | Voorspeelavond viool' = 'Voorspeelavond viool', 'Feel-good theatre: Flockrangers' = 'Flock Rangers'."""
    if not a.get("h") or a["h"] != b.get("h"): return False
    x, y = sorted((_words(a["t"]) - ANYWHERE, _words(b["t"]) - ANYWHERE), key=len)
    if x and x <= y and (len(x) >= 2 or len(min(x)) >= 7): return True
    return any(len(s) >= 10 and s in o for s, o in (("".join(re.findall(r"[^\W_]+", p["t"].lower())), "".join(re.findall(r"[^\W_]+", q["t"].lower()))) for p, q in ((a, b), (b, a))) if not s.isdigit()) and len(x) >= 1


def _pass_on(keep, copy, fill_gaps):
    fill_gaps(keep, copy)
    for p in copy.get("pa") or []:
        if p not in keep.setdefault("pa", []): keep["pa"].append(p)
    if copy.get("qr"): keep["qr"] = 1


def _whole(own):
    """The last day of a venue's own programme when that is complete, else "". Eight evenings of one play say little about the other nights, and
    neither does an organiser who hires the hall now and then: one source needs MANY different titles, or four times as many evenings."""
    by = {}
    for e in own: by.setdefault(e["s"], []).append(e)
    return max((max(e["d"] for e in es) for es in by.values() if len({e["t"] for e in es}) >= MANY or len(es) >= 4 * MANY), default="")


def settle(per, stale, rank, same_venue, fill_gaps):
    """Take out of the agendas what another source has. per: {source: events}; stale: sources showing kept events this run.
    Three reasons to take an event out: the same show is listed at the venue; the venue's slot at that time is taken by
    another source (two titles for one night); or the venue's own complete programme does not have it."""
    taken = {}
    for key in sorted(AGENDAS, key=lambda k: (k in LAST, list(AGENDAS).index(k))):
        mine = per.get(key) or []
        if not mine: continue
        if key in LAST: others = [e for k, evs in per.items() if k != key and (k not in LAST or k in taken) for e in evs]      # a backup never gives way to a lesser one
        else: others = [e for k, evs in per.items() if k != key and (k in taken or k not in AGENDAS) and rank(k) < 3 for e in evs] + [e for k in ("iamsterdam",) for e in per.get(k) or [] if e.get("c") == "exhibition"]
        by_venue, by_day, match = {}, {}, {}
        for e in others:
            if not e.get("ed"): by_day.setdefault(e["d"], []).append(e)
            if e.get("v"): by_venue.setdefault(e["v"], []).append(e)
        def at(v):
            if v not in match: match[v] = [e for w, evs in by_venue.items() if same_venue({"v": v}, {"v": w}) for e in evs]
            return match[v]
        left, out, ends = [], 0, {}
        for e in mine:
            here = at(e.get("v") or "")
            if e.get("c") == "exhibition" or e.get("ed"):
                hit = next((x for x in here if x.get("ed") and x["d"] <= e.get("ed", e["d"]) and x["ed"] >= e["d"] and alike(x["t"], e["t"])), None)
                if not hit and key == "museumnl" and any(x.get("ed") and x.get("c") == "exhibition" for x in here): out += 1; continue      # the museum's shows are there already, in Dutch perhaps
                if hit: _pass_on(hit, {**e, "ed": None, "h": None}, fill_gaps); out += 1
                else: left.append(e)
                continue
            day = [x for x in here if x["d"] == e["d"] and not x.get("ed")]
            hit = [x for x in day if alike(x["t"], e["t"]) and _near(x, e, DOORS if key in LAST else NEAR) is not False]
            if not hit and key in LAST: hit = [x for x in by_day.get(e["d"], []) if elsewhere(x, e)]
            if not hit and e.get("pa"): hit = [x for x in day if _near(x, e) and x.get("c") != "film"][:1] if len([x for x in day if _near(x, e)]) == 1 else []
            if hit: _pass_on(min(hit, key=lambda x: abs(_mins(x["h"]) - _mins(e["h"])) if x.get("h") and e.get("h") else 0), e, fill_gaps); out += 1; continue
            if e.get("v") not in ends: ends[e.get("v")] = _whole([x for x in here if rank(x["s"]) == 0 and x["s"] not in stale and x.get("c") != "film"])
            if key in LAST and not ends[e.get("v")]: ends[e.get("v")] = _whole([x for x in here if rank(x["s"]) == 0 and x.get("c") != "film"])       # a venue that did not answer today: a backup this rough ('The Ugly Tour', where the hall said Teddy Swims) does not know better than yesterday's list
            full = e["d"] <= ends[e.get("v")]
            slot = key in LAST and any(_near(x, e) is not False for x in day)
            if full or slot: out += 1; continue
            left.append(e)
        taken[key] = (len(mine), out)
        per[key] = left
    for key, (n, out) in taken.items(): print(f"  {key}: {n} events, {out} already listed by a venue or another source, {n - out} added")
    return per
