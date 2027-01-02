"""Step 1 of a refresh: download every source into _data/ (no AI involved).

    python3 fetch.py            # everything
    python3 fetch.py mezrab ot301   # only some keys

Venue pages are rendered in headless Chromium (Playwright) and saved as markdown
(_data/<key>.md); Cinetol is also saved as raw HTML. radar.squat.net comes from its
JSON API and I amsterdam from its listing pages. Stichting Aralez and
The School of Life block automated browsers, so they are not fetched at all.
"""
import asyncio, datetime, json, os, re, subprocess, sys, threading, time, concurrent.futures as cf

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "_data")
SECONDS = os.path.join(HERE, "fetch_seconds.json")       # how long each source took last time; kept by saved.py
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
NL_MONTHS = ["januari","februari","maart","april","mei","juni","juli","augustus","september","oktober","november","december"]

def cavia_urls(today):
    urls = {}
    for i in range(3):
        m = (today.month - 1 + i) % 12; y = today.year + (today.month - 1 + i) // 12
        urls[f"cavia_{i}"] = f"https://www.filmhuiscavia.nl/programma/{NL_MONTHS[m]}-{y}"
    return urls

PAGES = {
    "supermercator": "https://www.supermercator.nl/cinemercator",
    "supermercator6040": "https://www.supermercator.nl/6040-playspace/6040-playspace-agenda",
    "mezrab": "https://mezrab.nl/full-program/",
    "vrankrijk": "https://vrankrijk.org/events/",
    "desering": "https://desering.org/events",
    "amsterdamalternative": "https://www.amsterdamalternative.nl/agenda",
    "garagenoord": "https://www.garagenoord.com/club/9-lives-of-garage-noord",
    "deceuvel": "https://deceuvel.nl/en/events/",
    "nieuweanita": "https://denieuweanita.nl/",
    "verzetsmuseum": "https://www.verzetsmuseum.org/nl/agenda",
    "wereldmuseum": "https://amsterdam.wereldmuseum.nl/",
    "ot301": "https://ot301.nl/agenda",
    "cinetol": "https://www.cinetol.nl/programma",
    "ccamstel": "https://ccamstel.nl/programma",
    "volkshotel": "https://www.volkshotel.nl/en/agenda/",
    "lab111": "https://www.lab111.nl/programma/",
    "tolhuistuin": "https://tolhuistuin.nl/en/agenda",
    "verbroederij": "https://deverbroederij.nl/",
    "radion": "https://radion.amsterdam/program",
    "parallel": "https://parallel.am/",
    "opsolder": "https://opsolder.nl/agenda/",
    "grachten": "https://grachten.museum/en/temporary-exhibitions/",
    "dehallen": "https://www.dehallen-amsterdam.nl/en/agenda",
    "waterkant": "https://www.waterkantamsterdam.nl/agenda",
    "brecht": "https://www.cafebrecht.nl/agenda",
    "iisg": "https://iisg.amsterdam/nl/events",
    "frascati": "https://www.frascatitheater.nl/nl/agenda",
    "amsterdammuseum": "https://www.amsterdammuseum.nl/en/see-and-do/agenda",
    "marineterrein": "https://www.marineterrein.nl/agenda",
    "tanker": "https://www.detanker.nl/agenda",
    "prik": "https://www.prikamsterdam.nl",
}
KEEP_HTML = {"cinetol", "tolhuistuin", "nieuweanita"}
LOAD_MORE = {"tolhuistuin", "dehallen"}
# Agendas that load the rest of their list while you scroll: key: (address, where to save it, the spot that has to come into
# view). The plain page only holds the first few.
SCROLL = {"bimhuis_more": ("https://www.bimhuis.nl/agenda", "bimhuis/more.html", ".infinitive-loading")}
MORE_PAGES = 15          # a rendered agenda that is cut in pages is read on, up to this many
EMPTY_HINTS = ["Sorry, no events right now"]

def to_md(html):
    from bs4 import BeautifulSoup
    from markdownify import markdownify as md
    s = BeautifulSoup(html, "html.parser")
    for t in s(["script", "style", "noscript", "svg", "iframe", "header", "footer"]): t.decompose()
    return re.sub(r"\n\s*\n+", "\n\n", md(str(s), strip=["img"], heading_style="ATX"))

async def read_on(page, html, url):
    """The later pages of an agenda that is cut in pages, in the same browser window: [html, ...]."""
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import _pager
    seen, out = {url}, []
    while len(out) < MORE_PAGES:
        u = _pager.next_link(html, page.url)
        if not u or u in seen: break
        seen.add(u)
        await page.wait_for_timeout(1500)
        r = await page.goto(u, timeout=45000, wait_until="domcontentloaded")
        if not r or r.status >= 400: break
        await page.wait_for_timeout(2500)
        new = await page.content()
        if new == html: break
        out.append(new); html = new
    return out

async def scroll_down(page, spot):
    """Bring the end of the list into view until nothing more is added."""
    size, same = 0, 0
    for _ in range(60):
        await page.evaluate("s => { const e = document.querySelector(s); window.scrollTo(0, 0); if (e) e.scrollIntoView({block: 'center'}); else window.scrollTo(0, document.body.scrollHeight) }", spot)
        await page.wait_for_timeout(1500)
        now = await page.evaluate("document.querySelectorAll('a[href]').length")
        same = same + 1 if now == size else 0
        size = now
        if same >= 3: break

async def render_one(browser, key, url, sem, status):
    async with sem:
        ctx = await browser.new_context(user_agent=UA, locale="en-GB", timezone_id="Europe/Amsterdam")   # sites that show times in the visitor's zone
        page = await ctx.new_page()
        try:
            r = await page.goto(url, timeout=45000, wait_until="domcontentloaded")
            code = r.status if r else 0
            await page.wait_for_timeout(4000)
            for _ in range(4):
                await page.mouse.wheel(0, 4000); await page.wait_for_timeout(700)
            # some sites fill their agenda widget late; give them up to 20 more seconds
            for _ in range(10):
                body = await page.inner_text("body")
                if not any(s in body for s in EMPTY_HINTS): break
                await page.wait_for_timeout(2000)
            if key in LOAD_MORE:
                for _ in range(15):
                    btn = page.get_by_text(re.compile(r"(load more|meer laden|show more|toon meer)", re.I))
                    if await btn.count() == 0: break
                    try: await btn.last.click(timeout=4000); await page.wait_for_timeout(1800)
                    except Exception: break
            if key in SCROLL and code < 400: await scroll_down(page, SCROLL[key][2])
            html = await page.content()
            if code >= 400:
                # drop any older copy so build.py never parses stale data
                for ext in (".md", ".html", ".page.html"):
                    f = os.path.join(DATA, key + ext)
                    if os.path.exists(f): os.remove(f)
                status[key] = f"blocked ({code})"; return
            if key in SCROLL:
                out = os.path.join(DATA, SCROLL[key][1])
                os.makedirs(os.path.dirname(out), exist_ok=True)
                open(out, "w").write(html); status[key] = f"ok ({len(html)//1000}k html)"; return
            texts = [html]
            try: texts += await read_on(page, html, url)
            except Exception as e: print(f"  !! {key}: later pages not read ({str(e)[:80]})")
            html = "\n".join(texts)
            if key in KEEP_HTML:
                open(os.path.join(DATA, f"{key}.html"), "w").write(html)
            open(os.path.join(DATA, f"{key}.page.html"), "w").write(re.sub(r"(?is)<(script|style|svg)\b(?![^>]*ld\+json)[^>]*>.*?</\1>", "", html))   # for the spare reader
            open(os.path.join(DATA, f"{key}.md"), "w").write(f"SOURCE: {url}\n\n" + "\n\n".join(map(to_md, texts)))
            status[key] = f"ok ({len(html)//1000}k html{f', {len(texts)} pages' if len(texts) > 1 else ''})"
        except Exception as e:
            status[key] = f"error: {str(e)[:80]}"
        finally:
            await ctx.close()

async def render_all(pages, status):
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        sem = asyncio.Semaphore(6)
        await asyncio.gather(*[render_one(browser, k, u, sem, status) for k, u in pages.items()])
        await browser.close()

def curl(url, out, timeout=60):
    r = subprocess.run(["curl", "-sS", "-g", "-m", str(timeout), "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()

def fetch_ruigoord(status):
    """Ruigoord's calendar feed (iCal). One request per refresh; their robots.txt asks for a crawl delay."""
    out = os.path.join(DATA, "ruigoord.ics")
    code = curl("https://ruigoord.nl/programma/lijst/?ical=1", out)
    try:
        ok = "BEGIN:VCALENDAR" in open(out, errors="ignore").read()[:200]
    except Exception:
        ok = False
    status["ruigoord"] = "ok" if ok else f"error {code} (not a calendar)"
    if not ok and os.path.exists(out): os.remove(out)   # build.py then keeps the previous Ruigoord events

def fetch_radar(status):
    base = ("https://radar.squat.net/api/1.2/search/events.json?facets[city][]=Amsterdam"
            "&fields=title,date_time,offline,url,category&limit={n}")
    out = os.path.join(DATA, "radar.json")
    for n, wait in ((500, 150), (500, 150), (250, 90)):   # the API is slow from GitHub's machines (60 s was too short): longer wait, then a smaller list
        code = curl(base.format(n=n), out, wait)
        try:
            json.load(open(out)); status["radar"] = "ok"; return
        except Exception:
            status["radar"] = f"error {code} (not valid data)"; time.sleep(5)
    if os.path.exists(out): os.remove(out)        # build.py then keeps the previous radar events

def fetch_ade(status, today, max_pages=80):
    """ADE's public programme listing (JSON, 40 per page). Politely: one page per second, stops at the first empty page."""
    d = os.path.join(DATA, "ade"); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    to = today + datetime.timedelta(days=60)
    n = 0
    for p in range(max_pages):
        url = ("https://www.amsterdam-dance-event.nl/api/program/filter/?section=events&type=8262%2C8263"
               f"&from={today.isoformat()}&to={to.isoformat()}&page={p}")
        out = os.path.join(d, f"p{p:03d}.json")
        if curl(url, out) != "200": status["ade"] = f"error on page {p}"; return
        try: items = json.load(open(out)).get("data", [])
        except Exception: status["ade"] = f"unreadable page {p}"; return
        if not items: os.remove(out); break
        n += len(items); time.sleep(1.0)
    status["ade"] = f"ok ({n} listings)"

def cinema_jobs(status, today):
    """Cinemas whose programme comes from an API or per-day request, as (key, function) pairs. Each writes one file
    in _data/ for its parser. The Cineville venues share one API, so they run one after another in a single job."""
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import eye, rialto, uitkijk, studiok, ketelhuis, cineville_common, bijlmerbios
    single = {
        "eye": lambda p: eye.fetch_json(today, p),
        "rialto": lambda p: rialto.fetch_text(today, p),
        "uitkijk": lambda p: uitkijk.fetch(p),
        "studiok": lambda p: studiok.fetch(p, today),
        "ketelhuis": lambda p: ketelhuis.fetch(p, today),
        "themovies": lambda p: curl("https://themovies.nl/fk-feed/agenda", p),
        "filmhallen": lambda p: curl("https://filmhallen.nl/fk-feed/agenda", p),
        "hyena": lambda p: curl("https://tickets.fchyena.nl/fchyena/nl/flow_configs/1/z_events_list", p),
        "cinecenter": lambda p: curl("https://www.cinecenter.nl/programma", p),
        "melkwegcinema": lambda p: curl("https://www.melkweg.nl/nl/agenda/", p),
        "filmladder": lambda p: curl("https://www.filmladder.nl/amsterdam/bioscopen", p),
    }
    def one(k, job):
        out = os.path.join(DATA, f"{k}.cin")
        try:
            job(out)
            rx = getattr(sys.modules.get(k), "EMPTY", None)     # the source may say itself that it lists nothing
            if rx and os.path.exists(out) and re.search(rx, open(out).read()): status[k] = "ok (lists nothing now)"
            else: status[k] = "ok" if os.path.exists(out) and os.path.getsize(out) > 20 else "empty"
        except Exception as ex:
            status[k] = f"error {str(ex)[:60]}"
    jobs = [(k, (lambda kk, jj: lambda: one(kk, jj))(k, j)) for k, j in single.items()]
    def cineville():
        for k in ("amstelveen", "devlugt", "thepulse", "omval", "docpaviljoen", "kriterion", "bijlmerbios"):
            one(k, lambda p, kk=k: cineville_common.fetch_venue(kk, today, p))
            time.sleep(1.0)
    jobs.append(("cineville", cineville))
    return jobs

def fetch_iamsterdam(status, max_pages=300):
    d = os.path.join(DATA, "iamsterdam"); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    def get(p):
        out = os.path.join(d, f"p{p:03d}.html")
        return p, curl(f"https://www.iamsterdam.com/uit/agenda?page={p}", out), out
    # probe the first page for the result count so we only fetch what exists
    _, code, first = get(1)
    total = 4200
    try:
        m = re.search(r"([\d.]+) resultaten", open(first, errors="ignore").read())
        if m: total = int(m.group(1).replace(".", ""))
    except Exception: pass
    pages = min(max_pages, total // 16 + 2)
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(get, range(2, pages + 1)))
    bad = []
    for p in [p for p, c, _ in res if c != "200"]:        # once more, one at a time
        time.sleep(1.0)
        if len(bad) >= 5 or get(p)[1] != "200": bad.append(p)
    if bad:
        import _net
        _net.cut("iamsterdam")
    status["iamsterdam"] = f"ok ({pages} pages{', %d failed' % len(bad) if bad else ''})"
    fetch_iamsterdam_ballet(status, d)

def fetch_iamsterdam_ballet(status, listing_dir):
    """Ballet nights: the listing only gives a run, each event page has the full night list."""
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import iamsterdamballet
    d = os.path.join(DATA, "iamsterdam_ballet"); os.makedirs(d, exist_ok=True)
    pages = [open(os.path.join(listing_dir, f), errors="ignore").read() for f in sorted(os.listdir(listing_dir))]
    links = iamsterdamballet.find_links(pages)
    got = 0
    for href in links:
        code = curl("https://www.iamsterdam.com" + href, os.path.join(d, href.rsplit("/", 1)[1] + ".html.tmp"))
        tmp = os.path.join(d, href.rsplit("/", 1)[1] + ".html.tmp")
        if code == "200":
            os.replace(tmp, tmp[:-4]); got += 1
        elif os.path.exists(tmp): os.remove(tmp)
        time.sleep(1.0)
    status["iamsterdamballet"] = f"ok ({got} productions)" if got else "error: no ballet pages found"

def _dir_job(status, key, mod_name=None, label="events", cleanup=True):
    """A source whose fetch(dirpath) returns a count; on failure its folder is removed so build.py keeps the previous events."""
    import shutil
    def run():
        mod = __import__(mod_name or key)
        try: status[key] = f"ok ({mod.fetch(os.path.join(DATA, key))} {label})"
        except Exception as ex:
            status[key] = f"error {str(ex)[:60]}"
            if cleanup: shutil.rmtree(os.path.join(DATA, key), ignore_errors=True)
    return run

def _file_job(status, key, fn, label="items"):
    """A source whose fetch(out_file) returns a count; on failure the file is removed so build.py keeps the previous events."""
    def run():
        out = os.path.join(DATA, fn)
        try: status[key] = f"ok ({__import__(key).fetch(out)} {label})"
        except Exception as ex:
            status[key] = f"error {str(ex)[:60]}"
            if os.path.exists(out): os.remove(out)
    return run

def fetch_dehallen(status):
    """De Hallen's agenda (Webflow) pages with ?<id>_page=N; read every page and add it to the browser render."""
    try:
        first = subprocess.run(["curl", "-sS", "-L", "-m", "40", "-A", UA, "https://www.dehallen-amsterdam.nl/en/agenda"], capture_output=True, text=True).stdout
        pm = re.search(r'href="\?([a-z0-9]+)_page=2"', first)
        parts, seen = [to_md(first)], set(re.findall(r'href="(/en/agenda/[a-z0-9-]+)"', first))
        for n in range(2, 12) if pm else []:
            body = subprocess.run(["curl", "-sS", "-L", "-m", "40", "-A", UA, f"https://www.dehallen-amsterdam.nl/en/agenda?{pm.group(1)}_page={n}"], capture_output=True, text=True).stdout
            got = set(re.findall(r'href="(/en/agenda/[a-z0-9-]+)"', body))
            if not got - seen: break
            seen |= got; parts.append(to_md(body)); time.sleep(1.5)
        if len(parts) > 1:
            f = os.path.join(DATA, "dehallen.md")
            old = open(f).read() if os.path.exists(f) else "SOURCE: https://www.dehallen-amsterdam.nl/en/agenda\n\n"
            open(f, "w").write(old + "\n\n" + "\n\n".join(parts))
            status["dehallen"] = f"ok ({len(seen)} agenda pages linked, {len(parts)} list pages)"
    except Exception as ex:
        status["dehallen"] = f"paged fetch error {str(ex)[:50]}"

def extra_jobs(status, today, want):
    """Sources read from an API or a plain page, no browser needed, as (key, function) pairs. Each runs on its own
    thread next to the others: every source is a different site, so each site still gets one request at a time.
    Each failure keeps the previous data (see build.py)."""
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import shutil, tribe, eventcard
    jobs = []
    def add(key, fn, keys=None):
        KEYS[key] = keys or {key}
        if not want or (keys or {key}) & want: jobs.append((key, fn))

    def ra_job():
        import ra
        try: status["ra"] = f"ok ({ra.fetch(os.path.join(DATA, 'ra'), today)} listings)"
        except Exception as ex:
            status["ra"] = f"error {str(ex)[:60]}"
            shutil.rmtree(os.path.join(DATA, "ra"), ignore_errors=True)   # build.py then keeps the previous RA events
    add("ra", ra_job)
    add("delamar", _dir_job(status, "delamar", label="show pages"))
    def big_job():
        import bigvenues          # Ziggo Dome, AFAS Live, Johan Cruijff ArenA, Carré (a failed venue keeps its previous events)
        bw = None if not want or "bigvenues" in want else want
        status.update(bigvenues.fetch(os.path.join(DATA, "bigvenues"), bw))
    add("bigvenues", big_job, {"bigvenues", "ziggodome", "afaslive", "arena", "carre"})
    def offline_job():
        import offlineclub
        out = os.path.join(DATA, "offlineclub.html")
        code = offlineclub.fetch(out)
        if code != "200":
            status["offlineclub"] = f"error {code}"
            if os.path.exists(out): os.remove(out)
        else: status["offlineclub"] = "ok"
    add("offlineclub", offline_job)
    add("debalie", _file_job(status, "debalie", "debalie.json"))
    for key in ("bimhuis", "nieuweliefde", "pllek", "paradiso", "felixmeritis"):
        add(key, _dir_job(status, key))
    for key in ("zaal100", "perdu", "framerframed", "muziekgebouw", "splendor", "orgelpark"):
        add(key, _dir_job(status, key, cleanup=False))
    def melkweg_job():
        import melkweg
        try:
            status["melkweg"] = f"ok ({melkweg.fetch(os.path.join(DATA, 'melkweg'))} events)"
            # Melkweg Cinema reads the same agenda data; when its own plain request was refused, use this copy
            cin, lst = os.path.join(DATA, "melkwegcinema.cin"), os.path.join(DATA, "melkweg", "list.html")
            if os.path.exists(lst) and (not os.path.exists(cin) or "initialEvents" not in open(cin, errors="ignore").read()):
                shutil.copy(lst, cin); status["melkwegcinema"] = "ok (from the Melkweg agenda page)"
        except Exception as ex:
            status["melkweg"] = f"error {str(ex)[:80]}"
            shutil.rmtree(os.path.join(DATA, "melkweg"), ignore_errors=True)
    add("melkweg", melkweg_job)
    def iamvenues_job():                 # venues whose own site blocks us, from their I amsterdam page (see parsers/iamvenues.py)
        import iamvenues
        try: status.update(iamvenues.fetch(os.path.join(DATA, "iamvenues"), today, want & set(iamvenues.VENUES) if want - {"iamvenues"} else None))
        except Exception as ex: status["iamvenues"] = f"error {str(ex)[:60]}"
    import iamvenues
    add("iamvenues", iamvenues_job, set(iamvenues.VENUES) | {"iamvenues"})
    def tribe_job():
        try:
            for k, n in tribe.fetch(os.path.join(DATA, "tribe"), [k for k in tribe.SITES if not want or k in want]).items():
                status[k] = f"ok ({n} events)" if isinstance(n, int) else n
        except Exception as ex: status["tribe"] = f"error {str(ex)[:60]}"
    add("tribe", tribe_job, set(tribe.SITES))
    add("stadsherstel", _dir_job(status, "stadsherstel"))
    add("stadspas", _dir_job(status, "stadspas", label="deals", cleanup=False))
    def eventcard_job():
        try: status["eventcard"] = f"ok ({eventcard.fetch(os.path.join(DATA, 'eventcard'), [k for k in eventcard.SITES if not want or k in want])} shows)"
        except Exception as ex: status["eventcard"] = f"error {str(ex)[:60]}"
    add("eventcard", eventcard_job, set(eventcard.SITES))
    for key in ("jck", "allardpierson", "mediamatic"):      # directory sources: list page plus detail pages
        add(key, _dir_job(status, key, label="items"))
    for key, fn in (("bijlmerparktheater", "bijlmerparktheater.json"), ("westergas", "westergas.json"), ("pinknieuwwest", "pinknieuwwest.ics")):
        add(key, _file_job(status, key, fn))
    add("aktieagenda", _file_job(status, "aktieagenda", "aktieagenda.html", "Amsterdam entries"))
    add("activismeagenda", _file_job(status, "activismeagenda", "activismeagenda.json", "entries"))
    add("waag", _file_job(status, "waag", "waag.html", "page"))
    add("amsterdamcal", _file_job(status, "amsterdamcal", "amsterdamcal.json", "pages"))
    add("luma", _file_job(status, "luma", "luma.json", "entries"))
    add("jazzin", _file_job(status, "jazzin", "jazzin.html", "gigs"))
    add("playpartners", _file_job(status, "playpartners", "playpartners.json", "events"))
    add("plukdeliefde", _dir_job(status, "plukdeliefde", label="Amsterdam entries"))
    add("knit", _dir_job(status, "knit", label="nights"))
    add("museumprices", _file_job(status, "museumprices", "museumprices.json", "museums"))
    add("cinevillelang", _file_job(status, "cinevillelang", "cinevillelang.json", "screenings"))
    # Protest and activism agendas: national lists, the parsers keep Amsterdam only. A failure keeps the previous events (see build.py).
    def protest_job(key):
        def run():
            m = __import__(key)
            try: status[key] = f"ok ({m.fetch(os.path.join(DATA, key), today)} listings)" if key != "rightsforum" else f"ok ({m.fetch(os.path.join(DATA, key))} pages)"
            except Exception as ex:
                status[key] = f"error {str(ex)[:60]}"
                shutil.rmtree(os.path.join(DATA, key), ignore_errors=True)
        return run
    for key in ("watkanikdoen", "rightsforum", "xr"):
        add(key, protest_job(key))
    import venues
    import festivals
    def venue_job(key, reader=venues):   # the table of venues read by the shared reader (see parsers/venues.py); festivals.py works the same way
        def run():
            out = os.path.join(DATA, f"venue_{key}.json")
            if os.path.exists(out): os.remove(out)        # no file: build.py keeps the previous events
            try: status[key] = f"ok ({reader.fetch(out, key, today)} events)"
            except venues._net.Refused as ex: status[key] = f"blocked ({ex})"
            except Exception as ex: status[key] = f"error {str(ex)[:60]}"
        return run
    for key in venues.VENUES:
        add(key, venue_job(key))
    import agendas
    def agenda_job(key):                 # agendas that list many venues (see parsers/agendas.py)
        def run():
            out = os.path.join(DATA, f"agenda_{key}.json")
            if os.path.exists(out): os.remove(out)        # no file: build.py keeps the previous events
            try: status[key] = f"ok ({__import__(key).fetch(out, today)} events)"
            except venues._net.Refused as ex: status[key] = f"blocked ({ex})"
            except Exception as ex: status[key] = f"error {str(ex)[:60]}"
        return run
    for key in agendas.READERS:
        add(key, agenda_job(key))
    for key in festivals.FESTIVALS:
        add(key, venue_job(key, festivals))
    def socialisme_job():
        import socialisme
        out = os.path.join(DATA, "socialisme.html")
        code = socialisme.fetch(out)
        if code != "200":
            status["socialisme"] = f"error {code}"
            if os.path.exists(out): os.remove(out)
        else: status["socialisme"] = "ok"
    add("socialisme", socialisme_job)
    return jobs

def fetch_detail(status, today, key):
    """Event pages for one source whose list leaves out times or prices (see parsers/_detail.py)."""
    import _detail, importlib, shutil
    md = os.path.join(DATA, f"{key}.md")
    if not os.path.exists(md): return
    try: evs = importlib.import_module(key).parse(open(md, errors="ignore").read(), today)
    except Exception as ex: status[key + "_detail"] = f"error {str(ex)[:60]}"; return
    ddir = os.path.join(DATA, "detail", key)
    shutil.rmtree(ddir, ignore_errors=True); os.makedirs(ddir, exist_ok=True)
    todo = [e for e in evs if e.get("u") and (not e.get("eh") or not e.get("p") or not e.get("h"))
            and e.get("d", "") <= (today + datetime.timedelta(days=45)).isoformat()]
    urls = list(dict.fromkeys(e["u"] for e in todo))[:_detail.MAX]
    got = 0
    for u in urls:
        r = subprocess.run(["curl", "-sS", "-L", "-m", "30", "-A", UA, "-o", os.path.join(ddir, _detail.fname(u)), "-w", "%{http_code}", u], capture_output=True, text=True)
        if r.stdout.strip() == "200": got += 1
        time.sleep(_detail.PAUSE.get(key, 1))
    status[key + "_detail"] = f"ok ({got} pages)"


# Agendas that change during the day and are cheap to read: the short refreshes read only these. Club nights (new, moved, sold out),
# demonstrations, which are often called at a day's notice, the city's own meetings, and sign-ups that fill up. Measured 27 Dec - 2 Jan:
# venues hardly ever add a show for the same day; what does change there is "sold out", and for that the 15:17 refresh opens the page
# of each event of tonight (details.tonight) instead of whole agendas.
# (python3 fetch.py --quick); every other source keeps the events of the last full refresh (see build.py).
QUICK = {"ra", "radar", "watkanikdoen", "xr", "activismeagenda", "amsterdamcal", "luma"}


# Which sources a job reads, when that is not just the one it is named after
KEYS = {"cineville": {"amstelveen", "devlugt", "thepulse", "omval", "docpaviljoen", "kriterion", "bijlmerbios"},
        "iamsterdam": {"iamsterdam", "iamsterdamballet"}, "browser": set()}        # browser: a page it did not get to has no file

def tracked(jobs, path=None):
    """The same jobs, with _data/unfinished.json listing the sources still being read. When the download is stopped (refresh.yml
    gives it 30 minutes, normally it takes 6), the build knows from it which sources it has only half of, and leaves those as they were."""
    path = path or os.path.join(DATA, "unfinished.json")
    left, lock = {name for name, _ in jobs}, threading.Lock()
    def write():
        with open(path + ".new", "w") as f: json.dump(sorted(set().union(*(KEYS.get(n, {n}) for n in left))), f)
        os.replace(path + ".new", path)
    def one(name, fn):
        def go():
            try: fn()
            finally:
                with lock: left.discard(name); write()
        return name, go
    write()
    return [one(n, fn) for n, fn in jobs]


def run_jobs(jobs, workers, times, status):
    """Run (name, function) pairs on a thread pool; print each one as it finishes, with how long it took."""
    def timed(name, fn):
        t0 = time.time()
        try: fn()
        except Exception as ex: status.setdefault(name, f"error {str(ex)[:60]}")
        times[name] = time.time() - t0
        print(f"  done {name:22} {times[name]:5.0f}s", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex:
        for f in [ex.submit(timed, n, fn) for n, fn in jobs]: f.result()


def longest_first(jobs, before):
    """The slow sources start first, so the download does not wait at the end for one that started late. before: seconds of last time."""
    return sorted(jobs, key=lambda j: -before.get(j[0], 60))


def main():
    os.makedirs(DATA, exist_ok=True)
    today = datetime.date.today()
    args = sys.argv[1:]
    want = set(QUICK) if "--quick" in args else {a for a in args if not a.startswith("--")}
    if "--again" in args:                                 # the second try of the day, see rhythm.py
        import rhythm
        want |= set(rhythm.record().get("again") or [])
    pages = dict(PAGES); pages.update(cavia_urls(today)); pages.update({k: v[0] for k, v in SCROLL.items()})
    if want: pages = {k: v for k, v in pages.items() if k in want or k.removesuffix("_more") in want or (k.startswith("cavia") and "cavia" in want)}
    status, times = {}, {}
    t0 = time.time()

    def browser_job():
        """Venue pages rendered in Chromium, then the steps that build on those renders, side by side."""
        if pages: asyncio.run(render_all(pages, status))
        after = []
        if not want or "dehallen" in want: after.append(("dehallen_pages", lambda: fetch_dehallen(status)))
        import _detail
        for key in _detail.SOURCES:
            if not want or key in want: after.append((key + "_detail", (lambda k: lambda: fetch_detail(status, today, k))(key)))
        run_jobs(after, 6, times, status)

    jobs = []
    if pages or not want or "dehallen" in want: jobs.append(("browser", browser_job))
    if not want or "iamsterdam" in want: jobs.append(("iamsterdam", lambda: fetch_iamsterdam(status)))
    for name, fn in cinema_jobs(status, today):
        if not want or "cinemas" in want or KEYS.get(name, {name}) & want: jobs.append((name, fn))
    if not want or "ruigoord" in want: jobs.append(("ruigoord", lambda: fetch_ruigoord(status)))
    if not want or "radar" in want: jobs.append(("radar", lambda: fetch_radar(status)))
    if not want or "ade" in want: jobs.append(("ade", lambda: fetch_ade(status, today)))
    jobs += extra_jobs(status, today, want)
    try: before = json.load(open(SECONDS))
    except Exception: before = {"iamvenues": 375, "paradiso": 329, "jamr": 283}
    run_jobs(tracked(longest_first(jobs, before)), int(os.environ.get("FETCH_WORKERS", "16")), times, status)
    json.dump({**before, **{k: round(v) for k, v in times.items()}}, open(SECONDS, "w"), indent=0, sort_keys=True)
    import _net
    with open(os.path.join(DATA, "cut.json"), "w") as f: json.dump(sorted(_net.CUT), f)       # half a list: see build.fallen
    _net.save()                                           # which sites refused us, and until when they get a rest
    json.dump({"fetched": today.isoformat(), "status": status, "seconds": {k: round(v) for k, v in times.items()}},
              open(os.path.join(DATA, "fetch_status.json"), "w"), indent=1)
    for k in sorted(status): print(f"{k:22} {status[k]}")
    slow = sorted(times.items(), key=lambda kv: -kv[1])[:8]
    print(f"\nfetch took {time.time() - t0:.0f}s; slowest: " + ", ".join(f"{k} {v:.0f}s" for k, v in slow))

if __name__ == "__main__":
    main()
