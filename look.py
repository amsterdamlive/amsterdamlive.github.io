"""Look at a few sources from GitHub's machine without a full download: python3 look.py <source> [<source> ...]

Some sites answer a workspace and refuse GitHub, or the other way round. Workflow "Dump source data" with only=<sources>
runs this: it downloads just those sources and prints what each said, how many events came out and the first few.
For a page or API of a source that failed it also prints the answer: code, server and the first words. Nothing is published.

An address works too, for a site that is already a source and refuses the workspace: "https://site.nl/agenda~page=~api/" prints the
answer, the links to more pages, and the text around those words in the page and in its own scripts. To find where later pages come from.
"""
import contextlib, datetime, io, json, os, re, subprocess, sys
from urllib.parse import urljoin, urlsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [ROOT, os.path.join(ROOT, "parsers")]
import _net

PAGES = {      # where a source with its own reader gets its data; venues.py knows its own
    "iisg": "https://iisg.amsterdam/nl/events", "plukdeliefde": "https://www.plukdeliefde.nl/agenda/", "watkanikdoen": "https://watkanikdoen.nl/api/v1/acties",
    "maloemelo": "https://www.maloemelo.com/wp-json/tribe/events/v1/events", "plantagedok": "https://plantagedok.nl/wp-json/tribe/events/v1/events",
}


def answer(url):
    r = subprocess.run(["curl", "-sS", "-L", "--compressed", "-m", "40", "-A", _net.AGENT, "-D", "-", "-w", "\n@@%{http_code} %{url_effective} ssl=%{ssl_verify_result}", "--", url], capture_output=True)
    out = r.stdout.decode("utf-8", "replace")
    print("   answer:", out.rsplit("@@", 1)[-1], r.stderr.decode("utf-8", "replace").strip()[:200])
    for h in re.findall(r"(?im)^(?:server|location|retry-after|content-type|cf-mitigated|x-cache)\s*:.*$", out)[:8]: print("     ", h.strip()[:160])
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", out.rsplit("@@", 1)[0].split("\r\n\r\n")[-1])
    print("     ", re.sub(r"\s+", " ", body)[:500])


def known(url):
    """Is this a site we already read? Only those can be looked at: a new site is added to the approved list first."""
    host = re.sub(r"^www\.", "", urlsplit(url).netloc)
    files = [os.path.join(ROOT, "fetch.py"), os.path.join(ROOT, "build.py")] + [os.path.join(ROOT, "parsers", f) for f in os.listdir(os.path.join(ROOT, "parsers")) if f.endswith(".py")]
    return bool(host) and any(re.search(r"(?<![\w-])" + re.escape(host), open(f, encoding="utf-8").read()) for f in files)


def around(where, text, words, width=160, most=6):
    for w in words:
        for m in list(re.finditer(re.escape(w), text))[:most]:
            print(f"   [{w}] {where}: ", re.sub(r"\s+", " ", text[max(0, m.start() - width):m.end() + width]))


def page(arg, scripts=25):
    url, *words = arg.split("~")
    print(f"\n## {url}")
    if not known(url): print("   not one of our sources: left alone"); return
    try: html = _net.get(url)[0]
    except Exception as ex: print("   refused or no answer:", str(ex)[:200]); answer(url); return
    print(f"   {len(html)} characters")
    more = [urljoin(url, u) for u in re.findall(r"""href=["']([^"']*(?:page|paged|offset|/p)[=/_]?\d+[^"']*)""", html)]
    print("   links to more pages:", sorted(set(more))[:12])
    around("page", html, words)
    if not words: return
    for src in list(dict.fromkeys(urljoin(url, u) for u in re.findall(r"""<script[^>]+src=["']([^"']+)""", html)))[:scripts]:
        if urlsplit(src).netloc != urlsplit(url).netloc: continue
        try: around(src.rsplit("/", 1)[-1], _net.get(src)[0], words)
        except Exception as ex: print("   script not read:", src, str(ex)[:80])


def main(keys):
    for k in [k for k in keys if "://" in k]: page(k)
    keys = [k for k in keys if "://" not in k]
    import venues
    today = datetime.date.today()
    p = os.path.join(ROOT, "_data", "fetch_status.json")
    status = json.load(open(p)).get("status", {}) if os.path.exists(p) else {}
    own = {}
    if any(k not in venues.VENUES for k in keys):          # sources with a reader of their own go through the build's list of readers
        import build
        with contextlib.redirect_stdout(io.StringIO()):
            own = build.collect(today)
    for k in keys:
        said = str(status.get(k, "not in the download"))
        print(f"\n## {k}: {said}", *(f"| {a}: {b}" for a, b in status.items() if a.startswith(k + "_")))
        f = os.path.join(ROOT, "_data", f"venue_{k}.json")
        if k in venues.VENUES and os.path.exists(f):
            evs = venues.parse(k, open(f).read(), today)
        elif k in own: evs = own[k]
        else: evs = []
        if evs:
            print(f"   {len(evs)} events, {min(e['d'] for e in evs)} to {max(e['d'] for e in evs)}")
            for e in evs[:5] + evs[5:][-3:]: print("     ", {a: b for a, b in e.items() if a in ("t", "d", "ed", "h", "eh", "p", "c", "v")})
        url = PAGES.get(k) or (venues.VENUES[k]["url"] if k in venues.VENUES else None)
        if url and (not said.startswith("ok") or "(0 " in said): answer(url)


if __name__ == "__main__": main(sys.argv[1:])
