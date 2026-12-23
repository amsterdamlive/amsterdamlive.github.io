"""Fill in year, length and director for films that don't carry them yet, once per film title.

Order of lookups for each new title (results, including "not found", are saved in filmmeta.json so
later runs only look up new titles):
  1. Cineville's public film database (no key needed).
  2. The Movie Database (TMDB), only when a TMDB_API_KEY is set in the GitHub repository secrets.
Only an exact title match is accepted, so a wrong film is never attached.
Politeness: one request at a time, a pause between requests, at most MAX_LOOKUPS titles per run.
"""
import datetime, json, os, re, subprocess, time, urllib.parse
import saved

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "filmmeta.json")
MAX_LOOKUPS = int(os.environ.get("FILMMETA_MAX", "500"))
REGEN_MAX = 40   # second looks for old titles still without a genre, per run (keeps the refresh short)
RETRY_AFTER_DAYS = 14
CINEVILLE = "https://api.cineville.nl/productions/search"
UA = "amsterdamlive-agenda (non-commercial hobby site; github.com/amsterdamlive/amsterdamlive)"


def norm(t):
    t = re.sub(r"&#\d+;|&\w+;", " ", t.lower())
    return re.sub(r"[^\w]+", " ", t).strip()


def variants(t):
    """The title as shown, then progressively cleaner guesses at the real film title."""
    t = t.replace("&#8217;", "’").replace("&#8211;", "-").replace("&amp;", "&")
    v = [t]
    t2 = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", t).strip()
    v.append(t2)
    t3 = re.split(r"\s+[|–—]\s+|\s+-\s+", t2)[0].strip()
    v.append(t3)
    t4 = re.sub(r"(?i)^(eng(lish)? subs?|ov)\s*:\s*", "", t3)
    v.append(t4)
    # programme and festival prefixes, chain spellings and screening extras that hide the film's own title
    t5 = re.sub(r"^[A-Z]{2,6} 20\d\d\]\s*", "", t)                                   # 'AFF 2026] Xala'
    t5 = re.sub(r"\s*\[[^\]]*$", "", t5)                                                # unclosed '[35MM'
    t5 = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", t5)
    t5 = re.sub(r"(?i)^(?:disney|pixar)['’]s\s+", "", t5)
    t5 = re.sub(r"(?i)^(?:[A-Z]{2,6}|preview|sneak preview|cinema \w+|film & food|cinemini|nt live|royal ballet (?:&|and) opera|expat meetup|"
                r"filmclub [^:]+|fiction & science|kinotalk|soirée ciné|filmvertoning|cavia in concert|boom chicago special|schmutz cinema)\s*[:|]\s*", "", t5)
    t5 = re.split(r"\s+[|•–—]\s+|\s+-\s+|\s+x\s+|\s+X\s+|\s+\+\s+", t5)[0].strip()
    t5 = re.sub(r"(?i)\s+(?:incl\.|\(incl).*$", "", t5)
    v.append(t5)
    v.append(re.sub(r"(?i)\s+incl\..*$", "", re.sub(r"(?i)^.*?\bpresents\s+", "", t4)))
    if ": " in t4 and re.match(r"(?i)(imagine film festival|cine of the times|aade|ade|cinemini|cinebaby|ff)\b", t4):
        v.append(t4.split(": ", 1)[1])
    # community film nights (Radar and squats): 'Movie night: The Thing (John Carpenter, 1982)', 'IS movie night - "Everything
    # Must Fall"', 'CRIMSON GOLD (2003) Directed by Jafar Panahi', '🎬 Three by Atom Egoyan: Speaking Parts'. Tried first when it applies.
    t6 = re.sub(r"^[^\w\"“]+", "", t)
    q = re.search(r"[\"“]([^\"”]{2,80})[\"”]", t6)
    if q: t6 = q.group(1)
    t6 = re.sub(r"(?i)^(?:[\w' /]*?\b(?:movie|film)\s*night|documentary screening|three by [^:]+)\s*[:｜|–-]\s*", "", t6)
    t6 = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", t6)
    t6 = re.sub(r"(?i)\s+directed by\s+.*$", "", t6).strip()
    if t6 and t6 != t2 and (q or re.search(r"(?i)(movie|film)\s*night|documentary screening|directed by|^[^\w\"“]|three by ", t)):
        v.insert(1, t6)
    return list(dict.fromkeys(x.strip() for x in v if x and x.strip()))


def _post(url, body):
    r = subprocess.run(["curl", "-sS", "-m", "20", "-A", UA, "-X", "POST", "-H", "Content-Type: application/json",
                        "-d", json.dumps(body), url], capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except Exception: return {}


def _get(url, headers=()):
    cmd = ["curl", "-sS", "-m", "20", "-A", UA]
    for h in headers: cmd += ["-H", h]
    r = subprocess.run(cmd + [url], capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except Exception: return {}


def from_cineville(title):
    for v in variants(title):
        d = _post(CINEVILLE, {"title": {"eq": v}, "page": {"limit": 5}})
        for p in (d.get("_embedded") or {}).get("productions", []):
            a = p.get("attributes") or {}
            if a.get("duration") and a.get("releaseYear"):
                return {"yr": a["releaseYear"], "du": a["duration"], "dr": ", ".join((a.get("directors") or [])[:2]),
                        "lg": sorted({str(x).lower().split("-")[0] for x in (a.get("spokenLanguages") or [])})[:3]}
        time.sleep(0.25)
    return None


QUEER_KW = {"lgbt", "lgbt interest", "gay theme", "gay interest", "gay", "lesbian", "lesbian relationship", "lesbian theme", "queer",
            "transgender", "trans woman", "trans man", "drag queen", "drag", "bisexual", "coming out", "homosexuality", "non-binary", "gay relationship"}


def _queer(d):
    kws = (d.get("keywords") or {}).get("keywords") or []
    return any(k.get("name", "").lower() in QUEER_KW for k in kws)


VIDEO_LANGS = "en,null,nl,fr,de,es,it,pt,ja,ko,zh,tr,hi,da,sv,no,fi,pl,ru,ar,fa,he"


def _trailer(vids, lang=None):
    """YouTube key of the best trailer: a trailer before a teaser, official first, English, then the film's own language."""
    rs = [v for v in (vids or {}).get("results", []) if v.get("site") == "YouTube" and v.get("key") and v.get("type") in ("Trailer", "Teaser")]
    if not rs: return None
    rank = lambda v: (v["type"] != "Trailer", not v.get("official"), {"en": 0, lang: 1}.get(v.get("iso_639_1"), 2))
    return sorted(rs, key=rank)[0]["key"]


def tmdb_trailer(tmid, key, lang=None):
    """Only the trailer, for films matched before trailers were looked up (tm8)."""
    hdr = [f"Authorization: Bearer {key}"] if len(key) > 40 else []
    q = "" if hdr else f"&api_key={key}"
    return _trailer(_get(f"https://api.themoviedb.org/3/movie/{tmid}/videos?include_video_language={VIDEO_LANGS}{q}", hdr), lang)


def _nn(t):
    """Title key that ignores a leading article: 'The Lord of the Rings' and 'Lord of the Rings' match."""
    return re.sub(r"^(the|a|an|de|het)\s+", "", norm(t))


def _yr(m):
    y = (m.get("release_date") or "")[:4]
    return int(y) if y.isdigit() else None


PROGRAMME = re.compile(r"(?i)\b(sneak|surprise|shorts?|short films?|korte film|night|nacht|double bill|programm[ae]|festival|nt live|ballet|opera|concert|"
                       r"lecture|lezing|party|workshop|flipboek|filmstrook|q&a|nagesprek|in gesprek|best of|cinemanita|movie night|film night|on tour)\b")

NIGHT = re.compile(r"(?i)(movie|film)\s*night|documentary screening|directed by")   # a squat's film night: the title carries the film


def from_tmdb(title, key, year=None, dutch_only=False, loose=False, today=None):
    """TMDB facts for an exact title match. With a known year, only a film from that year (give or take one) is taken,
    so a remake or a namesake never lends its poster or synopsis.
    loose (tm9, for titles still unmatched): the year in brackets in the title counts as the year; a subtitle may be
    missing on one side ('Dune: Part One' is TMDB's 'Dune'), but only for the top result in the right year; TMDB's
    alternative titles are checked for the best three results; with no year, a release from the last two years wins."""
    hdr = [f"Authorization: Bearer {key}"] if len(key) > 40 else []
    q = "" if hdr else f"&api_key={key}"
    base = "https://api.themoviedb.org/3"
    this_year = (today or datetime.date.today()).year
    if loose and PROGRAMME.search(title): return None   # a programme or an evening, not one film
    if not year and (loose or NIGHT.search(title)):   # '(1982)' or '(John Carpenter, 1982)' in the title
        m = re.search(r"\((?:[^()]*,\s*)?(19\d\d|20\d\d)\)", title)
        if m: year = int(m.group(1))
    in_year = lambda m: (_yr(m) is not None and abs(_yr(m) - int(year)) <= 1) or (loose and _yr(m) is None and int(year) >= this_year - 1)
    vs = variants(title)
    # English titles first, then Dutch ones (a Dutch release is listed under its Dutch title: Juf Braaksel, Bumba, ...)
    tries = ([] if dutch_only else [(v, "") for v in vs]) + [(v, "&language=nl-NL") for v in vs]
    pool, hit = {}, None
    for v, lang in tries:
        s = _get(f"{base}/search/movie?query={urllib.parse.quote(v)}{lang}{q}", hdr)
        res = (s.get("results") or [])[:20 if loose else 6]
        for m in res[:3]: pool.setdefault(m.get("id"), m)
        want = (_nn if loose else norm)(v)
        f = _nn if loose else norm
        hits = [m for m in (res if (year or not loose) else res[:5]) if want in (f(m.get("title", "")), f(m.get("original_title", "")))]
        if year: hits = [m for m in hits if in_year(m)]
        elif loose and len(hits) > 1:      # a generic title: the namesake released lately is the one in cinemas
            hits.sort(key=lambda m: not (_yr(m) and _yr(m) >= this_year - 2))
        if not hits and loose and year and res and ":" in v:
            top = res[0]                       # 'Dune: Part One' -> 'Dune' (2021), only the top result, only in the right year
            base_t = _nn(v.split(":")[0])
            if len(base_t) >= 3 and base_t in (_nn(top.get("title", "").split(":")[0]), _nn(top.get("original_title", "").split(":")[0])) and in_year(top):
                hits = [top]
        hit = hits[0] if hits else None
        if hit: break
        time.sleep(0.25)
    if not hit and loose:                      # alternative titles of the best three results
        wants = {_nn(v) for v in vs}
        for m in list(pool.values())[:3]:
            if year and not in_year(m): continue
            alt = _get(f"{base}/movie/{m.get('id')}/alternative_titles?x=1{q}", hdr)
            if any(_nn(a.get("title", "")) in wants for a in alt.get("titles") or []):
                hit = m; break
            time.sleep(0.25)
    if not hit: return None
    d = _get(f"{base}/movie/{hit['id']}?append_to_response=credits,keywords,videos&include_video_language={VIDEO_LANGS}{q}", hdr)
    yr = (d.get("release_date") or "")[:4]
    dirs = [c["name"] for c in (d.get("credits") or {}).get("crew", []) if c.get("job") == "Director"][:2]
    if not d.get("id") or (not loose and not (d.get("runtime") and yr)): return None   # loose: a new release has no runtime yet
    cast = [c["name"] for c in (d.get("credits") or {}).get("cast", []) if c.get("name")][:4]
    return {**({"yr": int(yr)} if yr.isdigit() else {}), **({"du": d["runtime"]} if d.get("runtime") else {}), "dr": ", ".join(dirs),
            "lg": [l["iso_639_1"] for l in (d.get("spoken_languages") or []) if l.get("iso_639_1")][:3],
            "gn": [g["name"] for g in (d.get("genres") or [])][:3],
            **({"qr": 1} if _queer(d) else {}),
            **({"rt": round(d["vote_average"], 1)} if d.get("vote_count", 0) >= 20 and d.get("vote_average") else {}),
            **({"sy": _short(d["overview"])} if d.get("overview") else {}),
            # film page extras (kept in filmmeta.json and films.json, not copied onto every screening)
            **({"pp": d["poster_path"]} if d.get("poster_path") else {}),
            **({"bd": d["backdrop_path"]} if d.get("backdrop_path") else {}),
            **({"im": d["imdb_id"]} if d.get("imdb_id") else {}),
            **({"sf": _short(d["overview"], 900)} if d.get("overview") else {}),
            **({"ca": ", ".join(cast)} if cast else {}),
            **({"ol": d["original_language"]} if d.get("original_language") else {}),
            **({"yt": t} if (t := _trailer(d.get("videos"), d.get("original_language"))) else {}),
            "tmid": d.get("id")}


def _short(t, n=210):
    t = " ".join(t.split())
    if len(t) <= n: return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


FIELDS = ("yr", "du", "dr", "lg", "gn", "rt", "sy", "qr")
EXTRAS = ("pp", "bd", "im", "sf", "ca", "ol", "tmid", "yt")   # film page only: poster, still, IMDb id, full synopsis, cast, original language, YouTube trailer
EXTRA_MAX = int(os.environ.get("FILMMETA_EXTRA_MAX", "120"))   # older titles get the extras a batch per full refresh (tm7)
TM8_MAX = int(os.environ.get("FILMMETA_TM8_MAX", "150"))       # older titles: trailer, or a second search under the Dutch title (tm8)
TM9_MAX = int(os.environ.get("FILMMETA_TM9_MAX", "150"))       # titles TMDB never matched: one more, looser search (tm9)


def enrich(events, today):
    """Cache entry per normalized title: {yr, du, dr, lg, gn, tried, tmdb, v}. v=4 means fully looked up (tm5: TMDB checked, incl. rating and synopsis)."""
    try: cache = json.load(open(CACHE))
    except Exception: cache = {}
    cache.update(saved.fixes("films"))     # a namesake had been matched: corrected by hand in fixes.json
    key = os.environ.get("TMDB_API_KEY", "").strip()
    now = today.isoformat()
    todo, seen, nregen, nextra, n8, n9 = [], set(), 0, 0, 0, 0
    run = lambda e: e.get("ed") and e["ed"] != e["d"]   # a festival or long run, not one film: no film info (it matched the wrong film)
    for e in events:
        if e.get("c") != "film" or run(e): continue
        k = norm(e["t"])
        if k in seen: continue
        c = cache.get(k)
        if c and c.get("fix"): continue   # corrected by hand (a namesake had been matched): no more lookups
        regen = (key and not c.get("gn") and not c.get("tm6") and nregen < REGEN_MAX) if c else False   # cleaner title guesses (tm6): look again for films still without a genre, a few per run
        nregen += 1 if regen else 0
        extra = bool(key and c and c.get("tmdb") and not c.get("tm7") and nextra < EXTRA_MAX)   # poster, IMDb id, full synopsis
        nextra += 1 if extra else 0
        tm8 = bool(key and c and c.get("tmdb") and c.get("tm7") and not c.get("tm8") and n8 < TM8_MAX)   # trailer, or the Dutch title
        n8 += 1 if tm8 else 0
        tm9 = bool(key and c and c.get("tm8") and not c.get("tmid") and not c.get("tm9") and n9 < TM9_MAX)
        n9 += 1 if tm9 else 0
        if c and not regen and not extra and not tm8 and not tm9 and c.get("v") == 4 and (c.get("tm5") or not key or c.get("tmdb")):
            if c.get("yr") or (today - datetime.date.fromisoformat(c.get("tried", now))).days < RETRY_AFTER_DAYS: continue
        seen.add(k); todo.append((k, e["t"]))
    done = 0
    for k, title in todo[:MAX_LOOKUPS]:
        c = dict(cache.get(k) or {})
        if not c.get("yr"):
            c.update(from_cineville(title) or {})
            time.sleep(0.25)
        if key and (not c.get("tm5") or not c.get("tm7") or (not c.get("gn") and not c.get("tm6"))):
            m = from_tmdb(title, key, c.get("yr"))
            if m:
                for f in FIELDS:
                    if m.get(f) and not c.get(f): c[f] = m[f]
                for f in EXTRAS:
                    if m.get(f): c[f] = m[f]
        elif key and not c.get("tm8"):
            if c.get("tmid"):
                t = tmdb_trailer(c["tmid"], key, c.get("ol"))
                if t: c["yt"] = t
            else:
                m = from_tmdb(title, key, c.get("yr"), dutch_only=True)
                if m:
                    for f in FIELDS:
                        if m.get(f) and not c.get(f): c[f] = m[f]
                    for f in EXTRAS:
                        if m.get(f): c[f] = m[f]
            time.sleep(0.25)
        if key and not c.get("tmid") and not c.get("tm9"):   # strict search found nothing: one looser try
            m = from_tmdb(title, key, c.get("yr"), loose=True, today=today)
            if m and c.get("sy") and m.get("sy") and norm(c["sy"])[:40] != norm(m["sy"])[:40]:
                print(f"  tm9: {title!r} matched a film with another synopsis, not used")   # a namesake (Hope, Buddy)
                m = None
            if m:
                for f in FIELDS:
                    if m.get(f) and not c.get(f): c[f] = m[f]
                for f in EXTRAS:
                    if m.get(f): c[f] = m[f]
            c["tm9"] = True
        c.update({"tried": now, "tmdb": bool(key), "v": 4})
        if key: c["tm5"] = c["tm6"] = c["tm7"] = c["tm8"] = True
        if key and c.get("tmid"): c["tm9"] = True
        cache[k] = c
        done += 1
    for e in events:
        if e.get("c") != "film" or run(e): continue
        c = cache.get(norm(e["t"]))
        if not c or k.startswith("_"): continue
        for f in FIELDS:
            if c.get(f) and not e.get(f): e[f] = c[f]
    shown = {norm(e["t"]) for e in events if e.get("c") == "film"}
    cache = saved.forget(cache, shown, today)
    json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=0, sort_keys=True)
    films = [e for e in events if e.get("c") == "film"]
    print(f"film info: {sum(1 for e in films if e.get('yr'))} of {len(films)} screenings have year and length, "
          f"{sum(1 for e in films if e.get('gn'))} have genres, {sum(1 for e in films if e.get('rt'))} ratings, {sum(1 for e in films if e.get('sy'))} synopses ({done} titles looked up, {max(0, len(todo) - done)} left for next run, TMDB {'on' if key else 'off'})")
