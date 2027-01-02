"""The big venues: Ziggo Dome, AFAS Live, Johan Cruijff ArenA and Koninklijk Theater Carré, read from their own sites.

fetch(out_dir) saves the raw files into _data/bigvenues/<key>/ and returns a status per venue.
load_and_parse(out_dir, key, today) turns one venue's files into events.

- Ziggo Dome: the site's own JSON feed (/api/agenda/aankomend). Start time, sold-out state, genre. No prices
  (tickets are sold by Ticketmaster only).
- AFAS Live: the agenda page lists every show; each show page has the start time per date and "Entree vanaf",
  a consumer price including fees and VAT.
- Johan Cruijff ArenA: the /kalender/ page with date, time and type per event. Ajax home matches are left out
  get type "sport", shown without a type word until the site has a Sport type.
- Carré: the JSON the site itself renders its agenda from. Every performance with start and end time, the
  status (last tickets, waiting list) and ticket prices per rank. Prices are consumer prices; the service
  charge is added so "from" is what you pay.
"""
import concurrent.futures as cf, datetime, html, json, os, re, subprocess, time
try: import _net
except ImportError: from parsers import _net

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
KEYS = ["ziggodome", "afaslive", "arena", "carre"]
INCLUDE_SPORT = True     # matches get c="sport": no type word on the site until a Sport type exists
VENUE = {"ziggodome": "Ziggo Dome", "afaslive": "AFAS Live", "arena": "Johan Cruijff ArenA", "carre": "Koninklijk Theater Carré"}


def _curl(url, out):
    r = subprocess.run(["curl", "-sS", "-L", "-m", "40", "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()


def _txt(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _fresh(d):
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        p = os.path.join(d, f)
        if os.path.isfile(p): os.remove(p)


# ---------- fetching ----------
def fetch_ziggodome(d):
    _fresh(d); n, off = 0, 0
    while off < 1000:
        out = os.path.join(d, f"p{off // 50:02d}.json")
        if _curl(f"https://www.ziggodome.nl/api/agenda/aankomend/?limit=50&offset={off}", out) != "200": _net.cut("ziggodome"); break
        j = json.load(open(out)); n += len(j.get("data") or [])
        if not (j.get("pagination") or {}).get("hasMore"): break
        off += 50; time.sleep(0.5)
    if not n: raise RuntimeError("Ziggo Dome feed empty")
    return f"{n} shows"


def fetch_afaslive(d):
    _fresh(d); os.makedirs(os.path.join(d, "detail"), exist_ok=True)
    lp = os.path.join(d, "list.html")
    if _curl("https://www.afaslive.nl/agenda", lp) != "200": raise RuntimeError("AFAS Live agenda not readable")
    slugs = sorted(set(re.findall(r'href="https://www\.afaslive\.nl/agenda/([a-z0-9-]+)" class="rowMain"', open(lp, errors="ignore").read())))
    if not slugs: raise RuntimeError("AFAS Live agenda had no shows")

    def get(s):
        out = os.path.join(d, "detail", s + ".html")
        code = _curl("https://www.afaslive.nl/agenda/" + s, out); time.sleep(0.3)
        if code != "200" and os.path.exists(out): os.remove(out)
        return code == "200"
    with cf.ThreadPoolExecutor(4) as ex: ok = sum(ex.map(get, slugs))
    return f"{len(slugs)} shows, {ok} show pages"


def fetch_arena(d):
    _fresh(d)
    if _curl("https://www.johancruijffarena.nl/kalender/", os.path.join(d, "list.html")) != "200": raise RuntimeError("ArenA calendar not readable")
    return "calendar page"


def fetch_carre(d):
    _fresh(d)
    out = os.path.join(d, "list.json")
    if _curl("https://carre.nl/api/render/production-page-list-nl", out) != "200": raise RuntimeError("Carré feed not readable")
    j = json.load(open(out))
    if not j.get("productions"): raise RuntimeError("Carré feed had no productions")
    return f"{len(j['productions'])} productions"


FETCH = {"ziggodome": fetch_ziggodome, "afaslive": fetch_afaslive, "arena": fetch_arena, "carre": fetch_carre}


def fetch(out_dir, want=None):
    """Fetch every venue (or those in want). A venue that fails gets its folder removed, so build.py keeps its previous events."""
    import shutil
    status = {}
    for k in KEYS:
        if want and k not in want: continue
        d = os.path.join(out_dir, k)
        try: status[k] = "ok (" + FETCH[k](d) + ")"
        except Exception as ex:
            status[k] = f"error {str(ex)[:60]}"; shutil.rmtree(d, ignore_errors=True)
    return status


# ---------- parsing ----------
ZIGGO_CAT = {"klassiek": "classical", "comedy": "comedy", "cabaret": "comedy", "family": "kids", "familie": "kids"}


def parse_ziggodome(d, today):
    out, seen = [], set()
    for f in sorted(os.listdir(d)):
        if not f.endswith(".json"): continue
        for x in json.load(open(os.path.join(d, f))).get("data") or []:
            if x.get("id") in seen or not x.get("visible", 1) or x.get("privateEvent"): continue
            seen.add(x.get("id"))
            dt = (x.get("showDate") or "")[:16]
            if len(dt) < 10 or dt[:10] < today.isoformat(): continue
            name = (x.get("performerName") or "").strip()
            tour = ((x.get("event") or {}).get("title") or "").strip()
            if not name: continue
            ev = {"t": name, "d": dt[:10], "v": VENUE["ziggodome"], "u": "https://www.ziggodome.nl/events/" + x["id"], "s": "ziggodome", "c": "music"}
            if tour and tour.lower() != name.lower(): ev["b"] = tour[:120]
            if dt[11:16] and dt[11:16] != "00:00" and not x.get("showTimeUnknown"): ev["h"] = dt[11:16]
            try: genres = [g.get("name_en") or g.get("name") for g in json.loads(x.get("genres") or "[]")]
            except Exception: genres = []
            for g in genres:
                c = ZIGGO_CAT.get((g or "").lower())
                if c: ev["c"] = c; break
            st = (x.get("showState") or "").lower()
            if "soldout" in st or "sold_out" in st: ev["so"] = 1
            if "cancel" in st: continue
            out.append(ev)
    return out


NL_MONTH = {m: i for i, m in enumerate("januari februari maart april mei juni juli augustus september oktober november december".split(), 1)}


def _nl_date(s):
    m = re.search(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", s.lower())
    if not m or m.group(2) not in NL_MONTH: return None
    return f"{m.group(3)}-{NL_MONTH[m.group(2)]:02d}-{int(m.group(1)):02d}"


def _afas_tier_min(raw):
    """{iso date: cheapest ticket tier} from the per-date blocks on an AFAS Live show page.
    Each date block lists its tiers as <li>Name<span>€ 49,50</span></li>. Wheelchair and companion tiers are skipped
    (they can be cheaper than anyone else pays)."""
    out = {}
    for blk in re.findall(r"<details.*?</details>", raw or "", re.S):
        dm = re.search(r"<date>([^<]+)</date>", blk)
        dd = _nl_date(dm.group(1)) if dm else None
        if not dd: continue
        prices = []
        for name, eur in re.findall(r"<li>([^<]*)<span>€\s*(\d+(?:[.,]\d\d)?)</span>", blk):
            if re.search(r"rolstoel|minderval|wheelchair|begeleid|companion|invalide", name, re.I): continue
            prices.append(float(eur.replace(",", ".")))
        if prices: out[dd] = min(prices)
    return out


def _eur(x):
    return str(int(x)) if x == int(x) else ("%.2f" % x).replace(".", ",")


def parse_afaslive(d, today):
    lp = os.path.join(d, "list.html")
    if not os.path.exists(lp): return []
    page = open(lp, errors="ignore").read()
    out = []
    for art in re.findall(r'<article id="_agenda_\d+".*?</article>', page, re.S):
        m = re.search(r'href="https://www\.afaslive\.nl/agenda/([a-z0-9-]+)" class="rowMain">\s*<h4>(.*?)</h4>', art, re.S)
        if not m: continue
        slug, title = m.group(1), _txt(m.group(2))
        tt = re.search(r"\s+(\d{1,2}:\d{2})$", title)          # "Russo 20:30": one listing per show time
        if tt: title = title[:tt.start()].strip()
        if re.search(r'statusLabel[^"]*(cancel|geannuleerd)', art, re.I): continue
        moved = re.search(r'statusLabel moved', art)
        sold = re.search(r'statusLabel[^"]*sold|Uitverkocht', art, re.I)
        dates = [x for x in (_nl_date(s) for s in re.findall(r'class="d">([^<]+)', art)) if x]
        det_p = os.path.join(d, "detail", slug + ".html")
        raw = open(det_p, errors="ignore").read() if os.path.exists(det_p) else ""
        det = _txt(re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S)) if raw else ""
        tiers = _afas_tier_min(raw)
        sub = re.search(r"Support act\s+(.{2,60}?)\s+Bestel tickets", det)
        about = det.split(" Delen ", 1)[-1][:3000]
        cat = ("kids" if re.search(r"kinderen voor kinderen|freek vonk|\b(?:kids|kinderen|familievoorstelling|family show)\b", title, re.I)
               else "comedy" if re.search(r"\b(?:comedian|stand-?up|cabaret\w*)\b", about, re.I) else "music")
        for dd in dates:
            if dd < today.isoformat() or moved: continue
            ev = {"t": title, "d": dd, "v": VENUE["afaslive"], "u": "https://www.afaslive.nl/agenda/" + slug, "s": "afaslive", "c": cat}
            y, mo, da = dd.split("-")
            mon = list(NL_MONTH)[int(mo) - 1]
            dpat = r"\b%d %s %s" % (int(da), mon, y)
            tm = re.search(dpat + r" - (\d{1,2}:\d{2})", det)
            if tt: ev["h"] = tt.group(1).zfill(5)
            elif tm: ev["h"] = tm.group(1).zfill(5)
            pr = re.search(dpat + r"(?: - \d{1,2}:\d{2})? (?:Uitverkocht )?Entree vanaf € ?(\d+(?:,\d\d)?)", det)
            if pr: ev["p"] = "from €" + pr.group(1)
            elif dd in tiers: ev["p"] = "from €" + _eur(tiers[dd])   # no "Entree vanaf" line: cheapest tier of that date
            if re.search(dpat + r"(?: - \d{1,2}:\d{2})? Uitverkocht", det): ev["so"] = 1
            if sold and not ev.get("so") and len(dates) == 1: ev["so"] = 1
            if sub: ev["b"] = "Support: " + sub.group(1)
            out.append(ev)
    return out


def parse_arena(d, today):
    lp = os.path.join(d, "list.html")
    if not os.path.exists(lp): return []
    page = open(lp, errors="ignore").read()
    out = []
    for m in re.finditer(r'<a href="(https://www\.johancruijffarena\.nl/kalender/\d+[^"]*)" class="card[^"]*"(.*?)</a>', page, re.S):
        url, b = m.group(1), m.group(2)
        dt = re.search(r'datetime="(\d{4}-\d\d-\d\d)T(\d\d:\d\d)', b)
        title = re.search(r"<h3>(.*?)</h3>", b, re.S)
        kind = re.search(r'card__meta">\s*<span>([^<]+)', b)
        if not dt or not title or dt.group(1) < today.isoformat(): continue
        kind = _txt(kind.group(1)) if kind else ""
        sport = bool(re.search(r"eredivisie|beker|league|cup|uefa|knvb|voetbal|football|interland", kind, re.I)) or bool(re.match(r"Ajax\b", _txt(title.group(1))))
        if sport and not INCLUDE_SPORT: continue
        ev = {"t": _txt(title.group(1)), "d": dt.group(1), "v": VENUE["arena"], "u": url, "s": "arena", "c": "sport" if sport else "music"}
        if dt.group(2) != "00:00": ev["h"] = dt.group(2)
        if kind and kind.lower() != "concert": ev["b"] = kind
        out.append(ev)
    return out


CARRE_CAT = [("concert", "music"), ("cabaret", "comedy"), ("comedy", "comedy"), ("menshow", "comedy"), ("dans", "dance"),
             ("ballet", "dance"), ("opera", "classical"), ("klassiek", "classical"), ("jeugd", "kids"), ("familie", "kids")]


def parse_carre(d, today):
    f = os.path.join(d, "list.json")
    if not os.path.exists(f): return []
    j = json.load(open(f))
    pages = {n.get("production_id"): n for n in (j.get("nodes") or {}).values() if n.get("kind") == "production-page"}
    out = []
    for pid, prod in (j.get("productions") or {}).items():
        pg = pages.get(pid)
        if not pg: continue
        pdata = pg.get("data") or {}
        title = _txt(pdata.get("title") or pdata.get("heading"))
        if not title or not pdata.get("isAllowedInCalendar", True): continue
        url = "https://carre.nl" + (pdata.get("url") or "/agenda")
        genres = (pg.get("filters") or {}).get("genres") or []
        cat = next((c for g in genres for k, c in CARRE_CAT if k in g), "theatre")
        sub = _txt(pdata.get("subheading"))
        for e in prod.get("events") or []:
            ed = e.get("data") or {}
            if (ed.get("eventtype") or "Voorstelling") != "Voorstelling": continue
            st = e.get("start_date") or ""
            if len(st) < 16 or st[:10] < today.isoformat(): continue
            ev = {"t": title, "d": st[:10], "h": st[11:16], "v": VENUE["carre"], "u": url, "s": "carre", "c": cat}
            if any(g in ("cabaret", "toneel", "one(wo)_menshow", "concert_nationaal") for g in genres): ev["nl"] = 1
            elif any(g.startswith("comedy_internationa") for g in genres): ev["en"] = 1
            en = e.get("end_date") or ""
            if ed.get("eindtijdbekend") and len(en) >= 16 and en[:10] == st[:10] and en[11:16] > st[11:16]: ev["eh"] = en[11:16]
            if ed.get("subtitle") and ed["subtitle"].lower() not in title.lower(): ev["b"] = _txt(ed["subtitle"])[:120]
            elif sub and sub.lower() not in title.lower(): ev["b"] = sub[:120]
            prices = [x["price"] + (x.get("serviceCharge") or 0) for x in ed.get("prices") or []
                      if x.get("priceTypeName") == "Normaal" and not (x.get("data") or {}).get("hiddenprice")
                      and (x.get("data") or {}).get("tonenopsite", True) and x.get("price")]
            if prices: ev["p"] = "from €" + (f"{min(prices):.2f}".replace(".", ",").replace(",00", ""))
            sid = (ed.get("statusID") or e.get("sales_status") or "").lower()
            if sid in ("waiting_list", "sold_out", "uitverkocht"): ev["so"] = 1
            if "cancel" in sid or "geannuleerd" in sid: continue
            out.append(ev)
    return out


PARSE = {"ziggodome": parse_ziggodome, "afaslive": parse_afaslive, "arena": parse_arena, "carre": parse_carre}


def load_and_parse(out_dir, key, today):
    d = os.path.join(out_dir, key)
    return PARSE[key](d, today) if os.path.isdir(d) else []
