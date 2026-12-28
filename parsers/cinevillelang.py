"""Exact spoken language and subtitles per screening, plus poster, trailer and film page, from Cineville.

Every Amsterdam arthouse cinema is a Cineville member, and Cineville's public events API (the one its own film agenda
calls) gives for each screening the subtitles shown that night, and for each film its spoken languages, a poster, a
trailer and a page on cineville.nl. Each cinema writes language differently on its own site (or not at all), so this
one source is used to make the language line and the English-friendly filter exact.

fetch() saves Cineville's screenings at the cinemas below for the next DAYS days (100 per request, one request a
second). apply() matches each of our screenings at those cinemas to a Cineville screening (same cinema, start within
10 minutes, same film) and overwrites lg (spoken), sb (subtitles), ef / nl, and adds cv (Cineville page), ps (poster)
st (still), tr (trailer) and cs (cast). Films that also play at Pathe or Vue get these by exact title.
build.py then moves the film-level extras into films.json, one entry per film, so events.json stays small.
"""
import datetime, json, re, subprocess, time

API = "https://api.cineville.nl/events/search"
UA = "amsterdamlive-agenda (non-commercial hobby site; amsterdamlive.github.io)"
DAYS = 21
# our venue name -> Cineville venue id (api.cineville.nl/venues)
VENUES = {
    "Eye Filmmuseum": "a1467fa6-102e-45f7-8a5d-a5665d828dd2",
    "LAB111": "3c7714e3-515b-4e1a-9ae5-dfb5bf73d575",
    "Filmhallen": "500f04ec-a10e-4f92-a8e6-d7f98b3b2d51",
    "Rialto De Pijp": "efc791aa-a736-4d41-a2ae-f059b988b81d",
    "Rialto VU Griffioen": "a0eb439d-793b-43b5-929b-4870d817c287",
    "The Movies": "bd681a2e-463d-4f0e-b0b3-a173626e8c9e",
    "Het Ketelhuis": "085e38ae-6d70-47a8-bd04-7f03a8d46c83",
    "De Uitkijk": "8c743de9-7bfe-4d7b-a811-4342c64756ce",
    "Studio/K": "dc7b34a7-5b17-4126-b865-96b04af72b4b",
    "Cinecenter": "ef8693b3-d6cb-4d63-a031-8de614022160",
    "FC Hyena": "05a3a8bf-a5d0-40e6-be86-1f82b6babd6e",
    "Kriterion": "d3a2eac6-6b6f-4f46-8a25-4a78a6774587",
    "Melkweg Cinema": "6bc2622a-1c0e-44ac-bd96-eb9cf4a8be31",
    "De Balie": "b393adf4-8acd-4beb-8e26-6149510f7ae0",
    "Filmhuis Cavia": "604642ca-0929-46b4-841d-53a87ffd49c5",
    "Cinema De Vlugt": "2db00d15-f8c7-4efc-ac3b-4e7fa6cfaeb0",
    "Cinema The Pulse": "e2a2875a-1662-4d54-a834-634e30fe6ca2",
    "De Omval": "b9b8bf97-36d2-41d1-af98-ce65da2b6948",
    "Cinema Amstelveen": "db6969fc-0b17-4d8c-8b1a-6db9c7799485",
    "Het Documentaire Paviljoen": "ae505216-9654-439b-8f0e-50f61288d934",
    "Bijlmerbios": "6b921d7e-4973-45a1-b6a2-20337c7aceb9",
}


def _post(body):
    r = subprocess.run(["curl", "-sS", "-m", "40", "-A", UA, "-X", "POST", "-H", "Content-Type: application/json",
                        "-d", json.dumps(body), API], capture_output=True, text=True)
    return json.loads(r.stdout)


def _lang(x):
    return str(x).lower().split("-")[0]


def fetch(out, today=None):
    """Save {"events": [[venue, start, production id, subtitles]], "films": {id: {...}}}. Returns the screening count."""
    today = today or datetime.date.today()
    end = today + datetime.timedelta(days=DAYS)
    rows, films = [], {}
    for name, vid in VENUES.items():
        after = None
        while True:
            body = {"productionId": {"isNull": False}, "venueId": {"eq": vid}, "isHidden": {"eq": False},
                    "startDate": {"gte": today.isoformat() + "T00:00:00.000Z", "lt": end.isoformat() + "T00:00:00.000Z"},
                    "page": {"limit": 100}, "embed": {"production": True}, "sort": {"startDate": "asc"}}
            if after: body["page"]["after"] = after
            d = _post(body)
            evs = (d.get("_embedded") or {}).get("events") or []
            for e in evs:
                p = (e.get("_embedded") or {}).get("production") or {}
                pid = e.get("productionId") or p.get("id")
                if not pid: continue
                rows.append([name, e.get("startDate", ""), pid, [_lang(x) for x in (e.get("attributes") or {}).get("subtitles") or []]])
                if pid not in films and p:
                    a, la, ass = p.get("attributes") or {}, p.get("localizableAttributes") or {}, p.get("assets") or {}
                    films[pid] = {"t": p.get("title", ""), "slug": p.get("slug", ""),
                                  "sp": sorted({_lang(x) for x in a.get("spokenLanguages") or []}),
                                  "ps": (ass.get("poster") or {}).get("url", ""), "st": (ass.get("cover") or {}).get("url", ""),
                                  "tr": (ass.get("trailer") or {}).get("url", ""),
                                  "cast": (a.get("cast") or [])[:4], "short": (la.get("shortDescription") or "").strip()}
            nxt = (d.get("_links") or {}).get("next")
            if not evs or not nxt: break
            after = nxt["href"].split("page[after]=")[1]
            time.sleep(1.0)
        time.sleep(1.0)
    if not rows: raise RuntimeError("no Cineville screenings")
    json.dump({"fetched": today.isoformat(), "events": rows, "films": films}, open(out, "w"), ensure_ascii=False)
    return len(rows)


def _norm(t):
    t = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", " ", (t or "").lower())
    return re.sub(r"[^\w]+", " ", t).strip()


def _same(a, b):
    a, b = _norm(a), _norm(b)
    return bool(a and b) and (a == b or a in b or b in a)


def _film(e, f):
    """Film-level extras. build.py moves these out of events.json into films.json (one entry per film)."""
    if f.get("slug"): e["cv"] = f["slug"]
    if f.get("ps"): e["ps"] = f["ps"]
    if f.get("st"): e["st"] = f["st"]
    if f.get("tr"): e["tr"] = f["tr"]
    if f.get("cast"): e["cs"] = ", ".join(f["cast"][:4])


def apply(events, data):
    """Fill exact language data on our screenings at Cineville cinemas. Returns how many screenings matched."""
    from zoneinfo import ZoneInfo
    ams = ZoneInfo("Europe/Amsterdam")
    films = data.get("films") or {}
    idx = {}
    for venue, start, pid, subs in data.get("events") or []:
        try: dt = datetime.datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(ams)
        except ValueError: continue
        idx.setdefault((venue, dt.date().isoformat()), []).append((dt.hour * 60 + dt.minute, pid, subs))
    n = 0
    for e in events:
        if e.get("c") != "film" or e.get("v") not in VENUES or not e.get("h"): continue
        try: m = int(e["h"][:2]) * 60 + int(e["h"][3:5])
        except ValueError: continue
        best = None
        for mm, pid, subs in idx.get((e["v"], e["d"]), []):
            f = films.get(pid) or {}
            if abs(mm - m) <= 10 and _same(f.get("t"), e["t"]) and (best is None or abs(mm - m) < abs(best[0] - m)):
                best = (mm, pid, subs)
        if not best: continue
        f = films[best[1]]
        # Some cinemas never fill in subtitles at Cineville (Cinecenter, Rialto De Pijp, Studio/K, FC Hyena, De Balie...),
        # so an empty list means "not listed", not "no subtitles": then keep what the cinema's own site said, if anything.
        sp, subs = f.get("sp") or [], e.get("_sb") or best[2] or list(e.get("sb") or [])
        if sp: e["lg"] = sp[:3]
        if subs: e["sb"] = sorted(set(subs))[:3]
        e.pop("ef", None); e.pop("nl", None)
        if "en" in sp or "en" in subs: e["ef"] = 1          # English spoken or English subtitles
        elif sp: e["nl"] = 1                                 # language known, not English, and no English subtitles listed
        _film(e, f)
        n += 1
    # Same film elsewhere (Pathe, Vue, a screening Cineville does not list): poster, page, trailer and cast by exact title.
    # Subtitles are not copied: they differ per screening.
    by_title = {}
    for f in films.values():
        by_title.setdefault(_norm(f.get("t")), f)
    for e in events:
        if e.get("c") != "film" or e.get("cv"): continue
        f = by_title.get(_norm(e["t"]))
        if not f: continue
        _film(e, f)
        if f.get("sp") and not e.get("lg"): e["lg"] = f["sp"][:3]
    return n


DUBBED = re.compile(r"\((?:NL|nederlands(?: gesproken)?)\)", re.I)
ORIGINAL = re.compile(r"\((?:OV|originele versie)\)", re.I)
ENSUBS = re.compile(r"english sub|eng\.? subs?", re.I)


def chains(events):
    """Pathe and Vue (via Filmladder): Dutch cinemas show foreign films in the original language with Dutch subtitles;
    a dubbed version is marked (NL), the original of a dubbed family film (OV). Returns how many screenings got data."""
    n = 0
    for e in events:
        if e.get("c") != "film" or e.get("s") != "filmladder": continue
        t, lg = e["t"], e.get("lg") or []
        e.pop("ef", None); e.pop("nl", None)
        if DUBBED.search(t):
            e["lg"], e["dub"] = ["nl"], 1; e.pop("sb", None); e["nl"] = 1
        elif ENSUBS.search(t) or "en" in (e.get("sb") or []):       # said in the title, which details.film_titles cleaned
            e["sb"] = ["en"]; e["ef"] = 1
        elif lg:
            if "nl" not in lg: e["sb"] = ["nl"]
            if "en" in lg: e["ef"] = 1
            else: e["nl"] = 1
        else:
            continue
        n += 1
    return n
