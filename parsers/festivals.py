"""Festivals read from their own website, day by day. Each event carries "fest", the small clickable label.

One line per festival in FESTIVALS. New editions appear by themselves: the same page, or a {year} in the link, is read
every day, also while nothing is listed yet. Three outcomes per run:
    events          the programme is out
    nothing yet     the page loads and shows no days to come: normal outside the season, never reported as broken
    trouble         the page did not load, or it is full of coming days that our reader cannot place: the events of the
                    last good refresh stay and the health report says so

Left out on purpose (23 Dec 2026):
    Holland Festival, Cello Biennale     their sites refuse automatic readers; their events come in through the venues
    Imagine, Cinedans, Cinekid, What Design Can Do     no agenda of their own to read; they play at venues we read already
These get their label by name, see FESTIVALS in build.py.
"""
import json, re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import unescape
from urllib.parse import urljoin

from bs4 import BeautifulSoup

try:
    import _auto, _net, venues
    from _price import clean as clean_price
except ImportError:
    from parsers import _auto, _net, venues
    from parsers._price import clean as clean_price


def F(name, url, kind, c, **opt):
    return dict(opt, name=name, url=url, kind=kind, c=c)


FESTIVALS = {
    "fest_akf": F("Amsterdams Kleinkunst Festival", "https://akf.nl/speellijst/", "akf", "comedy"),
    "fest_grachten": F("Grachtenfestival", "https://www.grachtenfestival.nl/programma-en-tickets", "grachten", "classical"),
    "fest_jazz": F("Jazzfest Amsterdam", "https://jazzfestamsterdam.nl/agenda/", "auto", "music", skip=r"^jazzfest amsterdam( 20\d\d)?$", v="Jazzfest Amsterdam",
                   open=r"/events/[^/]+/?$", where=r"Locatie(?: & tijd)?:?[\s|]*([^|]{3,60}?)\s*\|"),
    "fest_idfa": F("IDFA", "https://my.idfa.nl/api/graphql/festival", "idfa", "other", page="https://festival.idfa.nl/en/"),
    "fest_pluk": F("Pluk de Nacht", "https://plukdenacht.nl", "pluk", "film", page="https://plukdenacht.nl/programma/"),
    "fest_afrovibes": F("Afrovibes", "https://www.afrovibes.nl", "afrovibes", "theatre", page="https://www.afrovibes.nl/programma/"),
    "fest_flamenco": F("Flamenco Biënnale", "https://flamencobiennale.nl/", "flamenco", "music"),
    "fest_tf": F("Nederlands Theater Festival", "https://tf.nl/wp-json/wp/v2/event?per_page=100&_fields=id,link,title,modified", "tf", "theatre", page="https://tf.nl/programma/"),
    "fest_sonicacts": F("Sonic Acts", "https://{year}.sonicacts.com/biennial/biennial-{year}/timetable/", "sonicacts", "music", page="https://sonicacts.com/"),
    "fest_fiber": F("FIBER Festival", "https://{year}.fiberfestival.nl/performances-club-programme", "fiber", "music", page="https://www.fiber-space.nl/"),
    "fest_taartrovers": F("Taartrovers", "https://taartrovers.nl/wp-json/wp/v2/agenda?per_page=30", "taart", "kids", page="https://taartrovers.nl/agenda/"),
    "fest_sqba": F("Strijkkwartet Biennale", "https://sqba.nl/programma/", "auto", "classical", v="Muziekgebouw aan 't IJ"),
    "fest_julidans": F("Julidans", "https://julidans.nl/en/calendar", "auto", "dance", v="Julidans"),
    "fest_unfair": F("Unfair", "https://unfair.nl/", "unfair", "exhibition"),
}
DAYS = 300                      # how far ahead a festival may announce itself
PAGES = 90                      # event pages of one festival per run
SUSPECT = 6                     # so many coming days on a page we read nothing from: the page changed, not an empty season


# ---------- small helpers ----------
def _soup(html): return BeautifulSoup(html or "", "html.parser")
def _t(x): return re.sub(r"\s+", " ", unescape(x if isinstance(x, str) else x.get_text(" ") if x else "")).strip()
def _strip(html): return _t(_soup(html))
def _norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())
def _hm(s): return f"{int(s[0]):02d}:{s[1]}"
def _times(s): return [_hm(m) for m in re.findall(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", s)]


def _hours(e, txt):
    h = _times(txt)
    if h: e["h"] = h[0]
    if len(h) > 1 and h[1] != h[0]: e["eh"] = h[1]
    return e


MONTHS = {m: i + 1 for i, ms in enumerate(("jan", "feb", "mrt maa mar", "apr", "mei may", "jun", "jul", "aug", "sep", "okt oct", "nov", "dec")) for m in ms.split()}
WEEKDAY = {w: i for i, ws in enumerate(("ma mon", "di tue", "wo wed", "do thu", "vr fri", "za sat", "zo sun")) for w in ws.split()}
MON = r"(jan|feb|mrt|maa|mar|apr|mei|may|jun|jul|aug|sep|okt|oct|nov|dec)[a-z]*\.?"


def _near(day, mon, year, since):
    """The date of "28 dec" (no year): the first one from a month before `since`."""
    for y in ([int(year)] if year else [since.year - 1, since.year, since.year + 1]):
        try: d = date(y, MONTHS[mon.lower()[:3]], int(day))
        except ValueError: return None
        if year or d >= since - timedelta(days=31): return d
    return None


def _span(txt, since):
    """(first, last) day of "19 december 2026 t/m 3 januari 2027", "26 + 27 november", "11 – 18 okt", "28 dec 2026"."""
    txt = txt.split("|")[0]
    m = re.search(rf"\b(\d{{1,2}})(?:\s+{MON})?(?:\s+(20\d\d))?\s*(?:t/m|tot en met|until|to|\+|&|en|and|[–-])\s*(\d{{1,2}})\s+{MON}(?:\s+(20\d\d))?", txt, re.I)
    if m:
        b = _near(m[4], m[5], m[6], since)
        if not b: return None
        a = _near(m[1], m[2] or m[5], m[3] or str(b.year), since)
        if a and a > b: a = a.replace(year=a.year - 1)
        return (a, b) if a else None
    m = re.search(rf"\b(\d{{1,2}})\s+{MON}(?:\s+(20\d\d))?", txt, re.I) or None
    d = _near(m[1], m[2], m[3], since) if m else None
    wd = re.search(r"\b(ma|di|wo|do|vr|za|zo|mon|tue|wed|thu|fri|sat|sun)(?:[a-z]*day|[a-z]*dag|\.)?\s*$", txt[:m.start()], re.I) if d else None
    if wd and WEEKDAY[wd[1].lower()] != d.weekday(): return None      # last year's programme, read a year later
    return (d, d) if d else None


OURS = re.compile(r"amsterdam|frascati|bellevue|brakke grond|\bITA\b|carr[eé]\b|kleine komedie|de ?la ?mar|meervaart|bijlmer|krakeling|mozaïek|mozaiek|tolhuistuin|"
                  r"westergas|splendor|bimhuis|muziekgebouw aan|orgelpark|paradiso|melkweg|de duif|pathé|tuschinski|eye film|scheepvaartmuseum|flevopark|zonnehuis|mascini|cc amstel", re.I)


def _ours(place):
    """Is this hall in Amsterdam? For festivals that also tour."""
    if re.search(r"rotterdam|utrecht|den haag|haarlem|tilburg|eindhoven|groningen|arnhem|nijmegen|amstelveen", place, re.I) and "amsterdam" not in place.lower(): return False
    return bool(OURS.search(place)) or any(len(_norm(c["name"])) > 5 and _norm(c["name"]) in _norm(place) for c in venues.VENUES.values())


HOUSES = [(r"brakke grond", "Vlaams Cultuurhuis de Brakke Grond"), (r"muziekgebouw(?: aan| amsterdam|$)", "Muziekgebouw aan 't IJ"), (r"bimhuis", "Bimhuis"), (r"\bITA\b|stadsschouwburg amsterdam|internationaal theater amsterdam", "Stadsschouwburg Amsterdam"),
          (r"carr[eé]\b", "Koninklijk Theater Carré"), (r"\bICK\b", "ICK Dans Amsterdam"), (r"tuschinski", "Pathé Tuschinski"), (r"path[eé] city", "Pathé City"), (r"path[eé] de munt", "Pathé de Munt"),
          (r"path[eé].*noord", "Pathé Amsterdam Noord"), (r"^eye\b", "Eye Filmmuseum"), (r"rialto.*(vu|griffioen)", "Rialto VU Griffioen"), (r"^rialto", "Rialto De Pijp"), (r"^kleine komedie", "De Kleine Komedie")]


def _place(v):
    """The house as the rest of the site calls it (so that doubles are recognised), without the city behind it."""
    v = _t(v)
    return next((n for rx, n in HOUSES if re.search(rx, v, re.I)), None) or re.sub(r"\s*[,(]\s*amsterdam\)?$|(?<=meervaart)\s+amsterdam$", "", v, flags=re.I) or v


# ---------- asking the sites ----------
def _pages(cfg, today):
    """The page itself; with {year} in the link this year's and next year's, where a site that is not there yet is no trouble."""
    if "{year}" not in cfg["url"]: return {cfg["url"]: _net.get(cfg["url"])[0]}
    got, why = {}, None
    for y in (today.year, today.year + 1):
        u = cfg["url"].format(year=y)
        try: got[u] = _net.get(u)[0]
        except _net.Refused: raise
        except RuntimeError as ex: why = ex
    if not got and not re.search(r"HTTP 40[4-9]|HTTP 410|curl 6\b", str(why)): raise why      # no such page or name yet is no trouble
    return got


def _get_auto(cfg, today):
    got = _pages(cfg, today)
    if cfg.get("open"):                    # the agenda leaves out the hall: read it on the event's own page
        for u, html in list(got.items()):
            got.update(_linked(cfg, today, [urljoin(u, a["href"]) for a in _soup(html).select("a[href]") if re.search(cfg["open"], a["href"])]))
    return got


def _tribe(cfg, today):
    end, evs = (today + timedelta(days=DAYS)).isoformat(), []
    for page in range(1, 6):
        d = json.loads(_net.get(f"{cfg['url']}/wp-json/tribe/events/v1/events?per_page=50&page={page}&start_date={today.isoformat()}&end_date={end}")[0])
        evs += d.get("events") or []
        if page >= int(d.get("total_pages") or 1): break
    return evs


def _linked(cfg, today, links):
    got = {}
    for u in list(dict.fromkeys(links))[:PAGES]:
        try: got[u] = _net.get(u)[0]
        except _net.Refused:
            if not got: raise
            break
        except RuntimeError: pass
    if links and not got: raise RuntimeError("no event page loads")
    return got


def _get_flamenco(cfg, today):
    s = _soup(_net.get(cfg["url"])[0])
    return _linked(cfg, today, [urljoin(cfg["url"], a["href"]) for a in s.select('a[href*="/program/"]') if re.search(r"/program/[^/]+/?$", a["href"])])


def _get_tf(cfg, today):
    since = (today - timedelta(days=400)).isoformat()
    return _linked(cfg, today, [e["link"] for e in json.loads(_net.get(cfg["url"])[0]) if e.get("modified", "9") >= since])


IDFA_Q = """query($f:[ScheduleFilterInput!]!){searchSchedule(filters:$f){filters{filter amounts{key amount}}
hits{fullTitle startOn endOn location noSale isOngoingProgram isVideoOnDemand ticketAvailabilityStatus film{id intro{translation}} composition{id} audience{key}}}}"""


def _get_idfa(cfg, today):
    def ask(**f):
        q = {"query": IDFA_Q, "variables": {"f": [{"key": k, "value": [v]} for k, v in f.items()]}}
        d = json.loads(_net.get(cfg["url"], data=json.dumps(q), headers=["Content-Type: application/json", "X-Default-Language: en"])[0])
        if d.get("errors"): raise RuntimeError("IDFA's list changed: " + str(d["errors"][0].get("message"))[:40])
        return d["data"]["searchSchedule"]
    days = [a["key"] for f in ask(AUDIENCE_TYPE="Public")["filters"] if f["filter"] == "DAY" for a in f["amounts"]]
    return {d: ask(DAY=d, AUDIENCE_TYPE="Public")["hits"] for d in sorted(days) if d >= today.isoformat()}


GET = {"auto": _get_auto, "idfa": _get_idfa, "pluk": _tribe, "afrovibes": _tribe, "flamenco": _get_flamenco, "tf": _get_tf,
       "taart": lambda cfg, today: json.loads(_net.get(cfg["url"])[0])}


def fetch(path, key, today=None):
    """Saves what the festival's site gives and returns the number of events in it."""
    today, cfg = today or date.today(), FESTIVALS[key]
    data = GET.get(cfg["kind"], _pages)(cfg, today)
    json.dump({"data": data}, open(path, "w"), ensure_ascii=False)
    return len(parse(key, json.dumps({"data": data}), today))


# ---------- reading ----------
def _read_auto(cfg, pages, today):
    for u, html in pages.items():
        if cfg.get("open") and re.search(cfg["open"], u): continue
        for x in _auto.read(html, u, today, **{k: v for k, v in cfg.items() if k in ("link", "item", "title", "date", "skip", "guess")}):
            e = venues._shape(cfg, x, today)
            e.pop("_txt", None)
            at = re.search(cfg["where"], _soup(pages.get(e["u"])).get_text(" | ", strip=True), re.I) if cfg.get("where") else None
            if at: e["v"] = _place(at[1])
            yield {"v": cfg.get("v") or cfg["name"], **e}


def _read_akf(cfg, pages, today):
    for u, html in pages.items():
        for x in _soup(html).select(".wp_theatre_event"):
            get = lambda k: _t(x.select_one(".wp_theatre_event_" + k))
            head = x.find_previous(class_="wpt_listing_group")
            days = _span(_t(head), today) if head else None
            if not days or get("city").lower() != "amsterdam": continue
            what, _, who = get("remark").partition("|")
            who = re.sub(r",?\s*(?:&|en)\s+", " & ", who.strip())
            a = x.select_one("a[href]")
            t = " · ".join(p for p in ("AKF " + (what.strip() or "Amsterdams Kleinkunst Festival"), who) if p)
            yield _hours({"t": t, "d": days[0].isoformat(), "v": get("venue"), "u": a["href"] if a and re.search(r"[a-z]{2,}/.+", a["href"]) else u, "nl": 1}, get("time"))


def _read_grachten(cfg, pages, today):
    for u, html in pages.items():
        for x in _soup(html).select(".zoekresultaat"):
            a, head = x.select_one("a[hx-get]"), x.find_previous("h2")
            days = _span(_t(head), today) if head else None
            spans = [_t(s) for s in x.select("a span") if _t(s)]
            if not (a and days and x.h5): continue
            place = next((s for s in spans if not re.match(r"\d{1,2}[:.]\d\d", s)), cfg["name"])
            e = {"t": _t(x.h5), "d": days[0].isoformat(), "v": _place(place), "u": urljoin(u, a["hx-get"].split("?")[0])}
            if x.h6: e["b"] = _t(x.h6)[:220]
            if re.search(r"uitverkocht|sold out", _t(x), re.I): e["so"] = 1
            if re.search(r"\bjazz\b|\bpop\b", e["t"] + " " + e.get("b", ""), re.I): e["c"] = "music"
            yield _hours(e, next((s for s in spans if re.match(r"\d{1,2}[:.]\d\d", s)), ""))


def _read_pluk(cfg, evs, today):
    """One post per evening. The film starts when it is dark; the terrain opens at six."""
    for e in evs:
        if not any("amsterdam" in c.get("name", "").lower() for c in e.get("categories") or []): continue
        day, price, main = e["start_date"][:10], clean_price(_t(e.get("cost")).replace("€", "")), []
        rows, short, dark = _soup(e.get("description")).select('[class*="catcher-collection-item"]'), "", ""
        for x in rows:
            get = lambda c: _t(x.select_one("." + c))
            kind, t, when = get("type").lower(), get("itemTitle"), _times(get("CollecTime"))
            if not t or re.search(r"party|^art|activit", kind): continue
            if kind.startswith("short"): short, dark = t, (when or [""])[0]; continue
            facts = [p.strip() for p in get("itemSubTitle").split("|")]
            n = {"t": t, "d": day, "v": "Stenen Hoofd", "u": e["url"], "b": " · ".join(p for p in facts[:4] if p)[:220]}
            if kind.startswith("feature"):
                if short: n["b"] = (f"Open air, after the short film {short}. " + n["b"])[:220]
                n["h"] = (when or [dark or "21:30"])[0]
            elif when: _hours(n, get("CollecTime"))
            if re.search(r"mini|kinder", t, re.I): n["c"], n["p"] = "kids", "Free"
            elif price: n["p"] = price
            if re.search(r"engels gesproken|engelse? ondertitel", get("itemSubTitle"), re.I): n["ef"] = 1
            main.append(n)
        yield from main


AFRO = [(r"tentoonstelling|exhibition", "exhibition"), (r"familie|jeugd", "kids"), (r"lecture|talk|panel", "talk"), (r"walking|tour", "community"), (r"film", "film"),
        (r"live set|muziek\b|concert", "music"), (r"dans|dance", "dance"), (r"workshop|masterclass", "workshop")]


def _read_afrovibes(cfg, evs, today):
    """Shows are posts of their own; posts in "Programma" name what plays in a house that day, with more nights of the same shows."""
    shows, days, out = {}, [], set()
    for e in evs:
        cats = [c.get("name", "") for c in e.get("categories") or []]
        v = e.get("venue") if isinstance(e.get("venue"), dict) else {}
        place = _place(v.get("venue") or cfg["name"])
        n = {"t": _strip(e["title"]), "d": e["start_date"][:10], "v": place, "u": e["url"]}
        if "Programma" in cats:
            if v.get("city") == "Amsterdam": days.append((n, _strip(e.get("excerpt"))))
            continue
        n["c"] = next((c for rx, c in AFRO if re.search(rx, " ".join(cats), re.I)), cfg["c"])
        txt, st, en = _strip(e.get("description")), e["start_date"], e.get("end_date") or ""
        if txt: n["b"] = txt[:220]
        if st[11:16] > "09:00":                          # 08:00 is what their system fills in when nobody typed a time
            n["h"] = st[11:16]
            if en[:10] == st[:10] and en[11:16] not in ("23:30", "17:00", "", st[11:16]): n["eh"] = en[11:16]
        shows[_norm(n["t"])[:10]] = n
        if v.get("city") == "Amsterdam": out.add((n["t"], n["d"])); yield n
    for day, txt in days:
        for part in re.split(r"\||;", re.sub(r"^\s*voorstell?ing(en)?:\s*", "", txt, flags=re.I)):
            show = shows.get(_norm(re.split(r"[(–]", part)[0])[:10])
            if not show or (show["t"], day["d"]) in out: continue
            out.add((show["t"], day["d"]))
            yield _hours({**{k: v for k, v in show.items() if k not in ("h", "eh")}, "d": day["d"], "v": day["v"]}, part)


def _read_flamenco(cfg, pages, today):
    for u, html in pages.items():
        s = _soup(html)
        name = _t(s.select_one("h1.programme-name") or s.h1)
        genre = " ".join(_t(x) for x in s.select(".sidebar-program-info .caption"))
        about = s.select_one('meta[property="og:description"]')
        seen = set()
        for x in s.select(".sidebar-program-info .city"):
            place = _t(x.select_one(".name"))
            if not place or not _ours(place): continue
            for lab in x.select("label"):
                days = _span(re.sub(r"\s-\s.*", "", _t(lab)), today)
                if not days or (days[0], _t(lab)) in seen: continue
                seen.add((days[0], _t(lab)))
                e = {"t": name, "d": days[0].isoformat(), "v": _place(place), "u": u}
                if about and about.get("content"): e["b"] = about["content"][:220]
                if re.search(r"masterclass|workshop", name + genre, re.I): e["c"] = "workshop"
                elif re.search(r"\bfilm\b", genre, re.I): e["c"] = "film"
                elif re.search(r"\bdans\b|dance", genre, re.I): e["c"] = "dance"
                yield _hours(e, _t(lab).split(" - ")[-1])


def _read_tf(cfg, pages, today):
    for u, html in pages.items():
        s = _soup(html)
        rows = s.select(".row[data-date]")
        if not rows: continue
        name, txt = _t(s.h1), _t(s)
        about = s.select_one("meta[name=description]")
        for x in rows:
            f = [_t(y) for y in x.select(".field")]
            d = x["data-date"]
            place = next((v for v in f if v and not re.match(r"(?:[a-z]{2}\s)?\d", v, re.I) and not re.fullmatch(r"tickets?|uitverkocht|info.*", v, re.I)), "")
            if not re.fullmatch(r"20\d{6}", d) or not place or not _ours(place): continue
            e = {"t": name, "d": f"{d[:4]}-{d[4:6]}-{d[6:]}", "v": _place(place), "u": u}
            if about and about.get("content"): e["b"] = about["content"][:220]
            if not re.search(r"language no problem|engels(?:talig| gesproken)|surtitle|english spoken", txt, re.I): e["nl"] = 1
            if re.search(r"uitverkocht|sold out", _t(x), re.I): e["so"] = 1
            yield _hours(e, " ".join(v for v in f if re.match(r"\d{1,2}[:.]\d\d", v)))


CINEMA = re.compile(r"tuschinski|path[eé]|eye\b|kriterion|rialto|ketelhuis|filmhallen|uitkijk|lab111|cinema|de munt|filmzaal|paviljoen", re.I)


def _local(iso):
    """Their times are in UTC."""
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    last = lambda m: max(d for d in (date(t.year, m, x) for x in range(25, 32)) if d.weekday() == 6)
    return t + timedelta(hours=2 if last(3) <= t.date() < last(10) else 1)


def _read_idfa(cfg, days, today):
    slots = {}
    for hits in days.values():
        for h in hits:
            kind = "film" if h.get("film") else "composition"
            if h.get("isVideoOnDemand") or not h.get("location") or not h.get(kind) or not h.get("startOn"): continue
            a, b = _local(h["startOn"]), _local(h["endOn"]) if h.get("endOn") else None
            at = h["location"].split(":")[0].strip()
            place = _place(at.lstrip("@"))
            place = place[:1].upper() + place[1:]
            day = (a - timedelta(hours=5)).date()             # a film after midnight belongs to the evening before
            t = _t(h["fullTitle"])
            e = {"t": t, "d": (day if a.hour < 5 else a.date()).isoformat(), "h": a.strftime("%H:%M"), "v": place,
                 "u": f"https://festival.idfa.nl/en/{kind}/{h[kind]['id']}/{re.sub(r'[^a-z0-9:]+', '-', t.lower()).strip('-')}/"}
            if b: e["eh"] = b.strftime("%H:%M")
            if kind == "film" and CINEMA.search(h["location"]): e["c"] = "film"
            elif re.search(r"\btalk\b|conversation|masterclass|in gesprek", t, re.I): e["c"] = "talk"
            else: e["c"] = "exhibition" if h.get("isOngoingProgram") else "community"
            if h.get("ticketAvailabilityStatus") == "SOLD_OUT": e["so"] = 1
            txt = _strip(((h.get("film") or {}).get("intro") or {}).get("translation") or "")
            if txt: e["b"] = txt[:220]
            slots.setdefault((t, e["d"], place), []).append(e)
    yield from _runs(_one_line(slots.values()), cfg["name"])


def _one_line(slots):
    for same in slots:                                        # a stand with a seat every half hour is one line, not eleven
        same.sort(key=lambda e: e["h"])
        if len(same) < 4 or same[0]["c"] == "film": yield from same; continue
        e = same[0]
        e["eh"] = same[-1].get("eh") or same[-1]["h"]
        if not all(x.get("so") for x in same): e.pop("so", None)
        yield e


def _read_sonicacts(cfg, pages, today):
    out = []
    for u, html in pages.items():
        year = int(re.search(r"20\d\d", u)[0])
        for day in _soup(html).select(".day.timetable-wrapper"):
            days = _span(f"{_t(day.select_one('.date'))} {year}", today)
            if not days: continue
            names = [_t(x) for x in day.select(".loc-text")]
            for i, row in enumerate(day.select(".timetable-row")):
                for a in row.select("a.programme[href]"):
                    if i >= len(names): continue
                    e = {"t": _t(a.select_one(".title")), "d": days[0].isoformat(), "v": _place(names[i]), "u": urljoin(u, a["href"])}
                    who = [_t(x) for x in a.select(".artists > *")] or [_t(a.select_one(".artists"))]
                    if any(who): e["b"] = ", ".join(w for w in who if w)[:220]
                    if re.search(r"exhibition|expo", e["u"] + e["t"], re.I) or e["t"] == names[i]: e["c"] = "exhibition"
                    elif re.search(r"symposium|talk|lecture|launch|conversation|reading", e["u"] + e["t"], re.I): e["c"] = "talk"
                    elif re.search(r"workshop", e["u"] + e["t"], re.I): e["c"] = "workshop"
                    elif re.search(r"screening|film", e["u"] + e["t"], re.I): e["c"] = "film"
                    elif re.search(r"club|night", e["u"] + e["t"], re.I): e["c"] = "club"
                    if e["t"]: out.append(_hours(e, _t(a.select_one(".time"))))
    yield from _runs(out, cfg["name"])


def _runs(evs, fest):
    """The same exhibition on every open day is one run."""
    evs = list(evs)
    n = Counter((e["t"], e["v"]) for e in evs)
    done = set()
    for e in evs:
        k = (e["t"], e["v"])
        if n[k] < 5 and e.get("c") != "exhibition": yield e; continue
        if k in done: continue
        done.add(k)
        ds = sorted(x["d"] for x in evs if (x["t"], x["v"]) == k)
        r = {x: y for x, y in e.items() if x not in ("h", "eh")}
        r.update({"t": f"{fest} at {e['v']}" if _norm(e["t"]) == _norm(e["v"]) else e["t"], "d": ds[0], "c": "exhibition"})
        if ds[-1] != ds[0]: r["ed"] = ds[-1]
        yield r


def _read_fiber(cfg, pages, today):
    """Squarespace blocks: a linked heading, a line that starts with the day, then "20:00 - 22:30 | Hall"."""
    for u, html in pages.items():
        year = int(re.search(r"20\d\d", u)[0])
        for x in _soup(html).select(".sqs-html-content"):
            a = x.select_one("h1 a[href], h2 a[href], h3 a[href]")
            rows = [_t(p) for p in x.select("p") if _t(p)]
            days = _span(re.sub(rf"\b{MON}\s+(\d{{1,2}})\b", rf"\2 \1 {year}", rows[0], count=1, flags=re.I), today) if rows and a else None
            line = next((r for r in rows if _times(r) and "|" in r), "")
            if not days or not line or not re.match(r"(mon|tue|wed|thu|fri|sat|sun|ma|di|wo|do|vr|za|zo)", rows[0], re.I): continue
            head = _t(a.find_parent(re.compile("h[123]")))
            e = {"t": re.sub(r"\s+([:,])", r"\1", re.sub(r"^(?:concert|performance)\s*\d+\s*:\s*", "", head, flags=re.I)).strip(" ,"), "d": days[0].isoformat(),
                 "v": _place(line.split("|")[-1]), "u": urljoin(u, a["href"])}
            who = re.sub(r"^\s*\w{3}\s+\w{3}\s+\d+\s*(\|)?\s*", "", rows[0])
            if who: e["b"] = who[:220]
            if re.search(r"club|afterparty", head, re.I): e["c"] = "club"
            if re.search(r"free entry", " ".join(rows), re.I): e["p"] = "Free"
            _hours(e, line)
            if re.search(r"doors", line, re.I): e.pop("eh", None)       # "Doors 22:00 | First concert 23:00"
            yield e


def _read_taart(cfg, posts, today):
    for p in posts:
        s = _soup((p.get("content") or {}).get("rendered"))
        t = re.sub(r"\s*\|\s*", " | ", s.get_text("|", strip=True))
        get = lambda k: (re.search(rf"\| {k} \| (.+?) \| (?:Wat|Wanneer|Waar|Meer|Info|info|Programma|Koop|Tickets|meer)", t) or [0, ""])[1]
        place, when = get("Waar"), get("Wanneer")
        if not place or not _ours(place): continue
        if re.search(r"\beye\b", place, re.I): continue             # Eye's own agenda has these, per showing
        days = _span(when, date.fromisoformat(p["date"][:10]))
        if not days: continue
        e = {"t": _strip(p["title"]["rendered"]) or _t(get("Wat")), "d": days[0].isoformat(), "v": _place(place), "u": p["link"], "nl": 1}
        if days[1] != days[0]: e["ed"] = days[1].isoformat()
        sub = re.match(r"[^|]+\| ([^|]{15,220}) \| Wat", t)
        if sub: e["b"] = sub[1]
        yield _hours(e, when.partition("|")[2])


def _read_unfair(cfg, pages, today):
    for u, html in pages.items():
        m = re.search(rf"UNFAIR\s?(\d\d)\b[^.]{{0,60}}?from\s+(\d{{1,2}}(?:\s+\w+)?)\s*(?:to|until|till|[–-])\s*(\d{{1,2}})\s+(?i:{MON})[^.]{{0,20}}?\bat\s+(?:the\s+)?([A-Z][\w' ]{{2,40}}?)(?:\s+in Amsterdam|[.,])", _t(_soup(html)))
        days = _span(f"{m[2]} - {m[3]} {m[4]} 20{m[1]}", today) if m else None
        if days: yield {"t": f"Unfair {m[1]}", "d": days[0].isoformat(), "ed": days[1].isoformat(), "v": m[5].strip(), "u": u, "b": "Art fair where artists show their own work."}


READ = {"auto": _read_auto, "akf": _read_akf, "grachten": _read_grachten, "pluk": _read_pluk, "afrovibes": _read_afrovibes, "flamenco": _read_flamenco, "tf": _read_tf,
        "idfa": _read_idfa, "sonicacts": _read_sonicacts, "fiber": _read_fiber, "taart": _read_taart, "unfair": _read_unfair}


def _days_named(data, today):
    """Coming days written out on the pages of a festival that keeps its programme on one page."""
    if not isinstance(data, dict): return 0
    found = set()
    for html in data.values():
        if not isinstance(html, str): return 0
        for m in re.finditer(rf"\b(\d{{1,2}})\s+{MON}\s+(20\d\d)", _t(_soup(html)), re.I):
            d = _near(m[1], m[2], m[3], today)
            if d and d > today: found.add(d)
    return len(found)


def _all(key, text, today):
    return list(READ[FESTIVALS[key]["kind"]](FESTIVALS[key], json.loads(text)["data"], today))


def parse(key, text, today):
    cfg, out, seen = FESTIVALS[key], [], set()
    for e in _all(key, text, today):
        if not e.get("t") or not e.get("v"): continue
        if (e.get("ed") or e["d"]) < today.isoformat() or e["d"] > (today + timedelta(days=DAYS)).isoformat(): continue
        e.setdefault("c", cfg["c"])
        e["s"] = key
        if cfg["c"] != "exhibition" and _norm(e["t"]) != _norm(cfg["name"]): e["fest"] = cfg["name"]
        k = (_norm(e["t"]), e["d"], e.get("h"), _norm(e["v"]))
        if k in seen: continue
        seen.add(k); out.append(e)
    return out


def nothing_yet(key, text, today, had):
    """Is it normal that parse() found nothing? Yes when the page shows no days to come. had: the site shows events of this festival
    now; a site per year that is missing can also be a site that is down, and is then no reason to drop them."""
    data = json.loads(text)["data"]
    if had and "{year}" in FESTIVALS[key]["url"]: return False
    return bool(_all(key, text, today)) or _days_named(data, today) < SUSPECT


def sources():
    """For the Sources list: {key: (name, page)}."""
    return {k: (c["name"], c.get("page") or c["url"]) for k, c in FESTIVALS.items()}
