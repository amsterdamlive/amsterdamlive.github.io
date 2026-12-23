"""Nachtpas (nachtpas.nl): one monthly pass for six clubs. Only the nights in its own agenda count, so each event here carries
"pa": ["nachtpas"], which also goes to the club's own listing of the same night (agendas.settle). The agenda page is built by
script, so it is opened in a browser as a visitor would and the list on it is read; no log-in, no pictures."""
import datetime, json, re

try: from _dates import MONTHS
except ImportError: from parsers._dates import MONTHS

URL = "https://nachtpas.nl/agenda"
VENUES = {"Annie": "Club Annie", "Skatecafé": "Skatecafe", "Sissi's": "SISSI'S Amsterdam", "Sissi’s": "SISSI'S Amsterdam"}     # their name -> ours
DATE = re.compile(r"^\w+dag (\d{1,2}) ([a-z]+)$", re.I)
TIME = re.compile(r"^(\d\d:\d\d)(?:\s*[–-]\s*(\d\d:\d\d))?$")


def fetch(out, today=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_context(locale="nl-NL", timezone_id="Europe/Amsterdam").new_page()
            page.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "media", "font") else r.continue_())
            page.goto(URL, timeout=45000, wait_until="domcontentloaded")
            page.wait_for_selector("main article", timeout=30000)
            rows = page.eval_on_selector_all("main article", "a => a.map(x => x.innerText)")
        finally: browser.close()
    if len(rows) < 5: raise RuntimeError(f"only {len(rows)} nights on the page")
    with open(out, "w") as f: json.dump(rows, f, ensure_ascii=False)
    return len(rows)


def parse(text, today):
    out = []
    for row in json.loads(text):
        lines = [l.strip() for l in row.split("\n") if l.strip()]
        i = next((n for n, l in enumerate(lines) if DATE.match(l)), 0)
        if not i or i + 2 >= len(lines): continue
        m, t = DATE.match(lines[i]), TIME.match(lines[i + 1])
        if m.group(2).lower() not in MONTHS or not t: continue
        month, day = MONTHS[m.group(2).lower()], int(m.group(1))
        try: d = datetime.date(today.year, month, day)
        except ValueError: continue
        if d < today - datetime.timedelta(days=60): d = d.replace(year=today.year + 1)       # the page leaves the year out
        if d < today: continue
        e = {"t": lines[i - 1], "d": d.isoformat(), "h": t.group(1), "v": VENUES.get(lines[i + 2], lines[i + 2]), "u": URL, "c": "club", "s": "nachtpas", "pa": ["nachtpas"]}
        if t.group(2): e["eh"] = t.group(2)
        out.append(e)
    return out
