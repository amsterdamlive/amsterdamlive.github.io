"""Look at a few sources from GitHub's machine without a full download: python3 look.py <source> [<source> ...]

Some sites answer a workspace and refuse GitHub, or the other way round. Workflow "Dump source data" with only=<sources>
runs this: it downloads just those sources and prints what each said, how many events came out and the first few.
For a page or API of a source that failed it also prints the answer: code, server and the first words. Nothing is published.
"""
import datetime, json, os, re, subprocess, sys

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


def main(keys):
    import venues
    today = datetime.date.today()
    status = json.load(open(os.path.join(ROOT, "_data", "fetch_status.json"))) if os.path.exists(os.path.join(ROOT, "_data", "fetch_status.json")) else {}
    for k in keys:
        said = str(status.get(k, "not in the download"))
        print(f"\n## {k}: {said}")
        f = next((p for p in (os.path.join(ROOT, "_data", "venues", k + ".json"), os.path.join(ROOT, "_data", k + ".json")) if os.path.exists(p)), None)
        if k in venues.VENUES and f:
            evs = venues.parse(k, open(f).read(), today)
            print(f"   {len(evs)} events")
            for e in evs[:8]: print("     ", {a: b for a, b in e.items() if a in ("t", "d", "ed", "h", "eh", "p", "c", "v")})
        url = PAGES.get(k) or (venues.VENUES[k]["url"] if k in venues.VENUES else None)
        if url and (not said.startswith("ok") or "(0 " in said): answer(url)


if __name__ == "__main__": main(sys.argv[1:])
