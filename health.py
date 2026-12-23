"""Site health: which sources work, which broke, and whether the site as a whole still looks normal (no AI involved).

    python3 health.py            # after build.py: add today's full refresh to health.json, write HEALTH.md
    python3 health.py --report   # only write HEALTH.md again from health.json

build.py leaves _data/build_status.json (events per source), fetch.py _data/fetch_status.json (what each site answered)
and the workflow _data/build.log (warnings). health.json keeps the last KEEP days, one line per source. Only full
refreshes count, and a day counts as good when any full refresh that day was good. Nothing is sent to anyone.

A source is not called broken after one bad day: GitHub's machines change every run and some sites refuse some of them,
while the site keeps showing the last good events. That is why the rules below look at several days.
"""
import datetime, json, os, re, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "_data")
STATE = os.path.join(HERE, "health.json")
REPORT = os.path.join(HERE, "HEALTH.md")

KEEP = 75          # days of history
FAIL_DAYS = 4      # this many days in a row without a good read = needs a fix
STALE_DAYS = 30    # reads fine, but no new event for this long = look at it
SMALL = 3          # sources that never list more than this are often just empty

# One number per day and source: events read, or one of these
FAILED, QUIET, ABSENT = -1, -2, None      # could not read it (old events kept) / the venue itself says it lists nothing / not a source yet

# Known and accepted (see the handover): listed at the bottom, never as a problem
KNOWN = {
    "aralez": "blocks automatic readers", "schooloflife": "blocks automatic readers",
    "muziekgebouw": "blocks us, covered through I amsterdam", "bijlmerparktheater": "blocks us, covered through I amsterdam",
    "bellevue": "blocks us, covered through I amsterdam", "kleinekomedie": "blocks us, covered through I amsterdam",
    "ade": "only lists events around October",
}
NOT_READ = {"weekly"}                     # typed in by hand
# Sources that share one download report under one name in fetch_status.json
FETCH_NAME = {"bellevue": "eventcard", "kleinekomedie": "eventcard", "comedycafe": "tribe", "maloemelo": "tribe", "plantagedok": "tribe", "hetgroeneveld": "tribe",
              "cavia": "cavia_0"}


# ---------- adding a day ----------

def day_value(row):
    """build_status row -> the number kept for that day."""
    if row.get("empty"): return QUIET
    if row.get("kept"): return FAILED
    return row["n"]


def better(a, b):
    """Two refreshes on one day: the better read counts."""
    rank = lambda v: (-1 if v is None else 0 if v == FAILED else 1 if v == 0 else 2 if v == QUIET else 3, v or 0)
    return max(a, b, key=rank)


def add_day(state, day, rows, why=None, site=None, warnings=(), machine=""):
    """Add one full refresh. rows: {source: {n, kept, empty, final, last}}; why: {source: what the site answered}."""
    days, src = state.setdefault("days", []), state.setdefault("sources", {})
    again = bool(days) and days[-1] == day
    if not again:
        days.append(day)
        for s in src.values(): s["h"].append(ABSENT)
    for k, row in rows.items():
        if k in NOT_READ: continue
        s = src.setdefault(k, {"h": [ABSENT] * len(days)})
        good = [v for v in s["h"][:-1] if v is not None and v > 0]
        v = s["h"][-1] = better(s["h"][-1], day_value(row))
        s["site"] = row.get("final", 0)
        if v > 0:
            s["ok"] = day
            # new events: more than at the last good read, or a later last date (events only ever drop off by passing)
            if not good or v > good[-1] or row.get("last", "") > s.get("last", ""): s["new"] = day
            s["last"] = max(row.get("last", ""), "")
            s.pop("why", None)
        elif why and why.get(k): s["why"] = why[k]
    for k in [k for k in src if k not in rows and not again]:       # removed from the site
        if all(v is None for v in src[k]["h"][-7:]): del src[k]
    runs = state.setdefault("site", {})
    runs[day] = {**(site or {}), **({"machine": machine} if machine else {})}
    seen = state.setdefault("warnings", {})
    for w in warnings: seen[w] = {"since": seen.get(w, {}).get("since", day), "last": day}
    for w in [w for w, x in seen.items() if x["last"] != day]: del seen[w]
    while len(days) > KEEP:
        runs.pop(days.pop(0), None)
        for s in src.values(): s["h"].pop(0)
    return state


# ---------- judging ----------

def _days_between(a, b): return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def judge(k, s, days):
    """(level, text) for one source; level: fix, look, small, known, ok."""
    h = [v for v in s["h"] if v is not None]
    today = days[-1]
    if k in KNOWN and not (h and h[-1] > 0): return "known", KNOWN[k]
    if not h: return "ok", ""
    if h[-1] == QUIET: return "small", "the venue says it lists nothing right now"
    good = [v for v in h if v > 0]
    if not good:
        return ("small", f"has not listed anything since we added it ({len(h)} days)") if h[-1] == 0 else ("fix", "has never been read" + _why(s))
    bad = 0
    for v in reversed(h):
        if v > 0: break
        bad += 1
    left = s.get("site", 0)
    keeps = f"{left} older event{'s' if left != 1 else ''} still showing" if left else "nothing of it on the site"
    if bad:
        since = nice(s["ok"]) if s.get("ok") else "long ago"
        if h[-1] == 0:
            if max(good) <= SMALL: return "small", f"lists nothing since {since}, but it never had more than {max(good)}"
            if bad >= FAIL_DAYS: return "fix", f"the page loads but no events are found; last good read {since}, {keeps}"
            return "look", f"no events found since {since}, {keeps}"
        if bad >= FAIL_DAYS: return "fix", f"cannot be read; last good read {since}, {keeps}{_why(s)}"
    before = good[-15:-1] if h[-1] > 0 else []
    if len(before) >= 7 and min(before) >= 10 and h[-1] < 0.5 * min(before):      # cinemas halve every Wednesday: compare with the lowest day
        return "look", f"only {h[-1]} events, never under {min(before)} in the weeks before"
    if s.get("new") and max(good) > SMALL and _days_between(s["new"], today) >= STALE_DAYS:
        return "look", f"reads fine ({good[-1]} events) but nothing new since {nice(s['new'])}"
    recent = h[-14:]
    misses = sum(v == FAILED for v in recent)
    if misses >= 3: return "ok", str(misses)
    return "ok", ""


def _why(s): return f" ({s['why']})" if s.get("why") else ""


SITE_CHECKS = {"events": "events on the site", "placed": "events on the map", "priced": "events with a price", "timed": "events with a start time",
               "films": "films", "posters": "films with a poster"}


def site_problems(state):
    """Whole-site numbers that are far under their usual level."""
    days, runs, out = state["days"], state.get("site", {}), []
    now = runs.get(days[-1], {})
    for f, label in SITE_CHECKS.items():
        past = [runs[d][f] for d in days[-15:-1] if runs.get(d, {}).get(f)]
        if f in now and len(past) >= 5 and now[f] < 0.65 * statistics.median(past):
            out.append(f"{now[f]} {label}, usually about {round(statistics.median(past))}")
    for w, x in sorted(state.get("warnings", {}).items()):
        out.append(f"{w} (every full refresh since {nice(x['since'])})" if x["since"] != days[-1] else f"{w} (today)")
    gaps = [(a, b) for a, b in zip(days, days[1:]) if _days_between(a, b) > 1 and _days_between(b, days[-1]) < 14]
    for a, b in gaps: out.append(f"no good full refresh between {nice(a)} and {nice(b)}")
    return out


# ---------- the report ----------

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
def nice(iso): return f"{int(iso[8:10])} {MONTHS[int(iso[5:7]) - 1]}"


def report(state, names=None):
    names, days = names or {}, state["days"]
    groups = {"fix": [], "look": [], "small": [], "known": [], "ok": []}
    for k, s in sorted(state["sources"].items(), key=lambda x: names.get(x[0], x[0]).lower()):
        level, text = judge(k, s, days)
        groups[level].append((k, names.get(k, k), text))
    site = site_problems(state)
    out = ["# Site health", "",
           f"Last full refresh: {nice(days[-1])} {days[-1][:4]}. Written by the refresh itself (`health.py`).", "",
           f"**{len(groups['fix'])} sources need a fix, {len(groups['look'])} to look at, {len(groups['ok'])} fine. "
           + (f"{len(site)} thing{'s' if len(site) != 1 else ''} about the site itself.**" if site else "The site itself looks normal.**"), ""]
    line = lambda g: [f"- **{n}** (`{k}`): {t}" for k, n, t in g]
    if site: out += ["## The site itself", *[f"- {p}" for p in site], ""]
    if groups["fix"]: out += ["## Needs a fix", *line(groups["fix"]), ""]
    if groups["look"]: out += ["## Look at", *line(groups["look"]), ""]
    if groups["small"]: out += ["## Probably just quiet", *line(groups["small"]), ""]
    shaky = [g for g in groups["ok"] if g[2]]
    if shaky: out += ["## Fine, but not every day", "Failed on 3 or more of the last 14 days, the last good events filled the gaps: "
                      + ", ".join(f"{n} ({t})" for _, n, t in shaky) + ".", ""]
    if groups["known"]: out += ["## Known, nothing to do", *line(groups["known"]), ""]
    return "\n".join(out)


# ---------- files ----------

def _json(path, default):
    try: return json.load(open(path))
    except Exception: return default


def load(): return _json(STATE, {"days": [], "sources": {}, "site": {}, "warnings": {}})


def save(state):
    """One line per source, so a day's change is small and readable in git."""
    enc = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    block = lambda d: "{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}:{enc(d[k])}" for k in sorted(d)) + "\n}"
    open(STATE, "w").write("{\n\"days\":" + enc(state["days"]) + ",\n" + ",\n".join(f'"{p}":{block(state.get(p, {}))}' for p in ("site", "warnings", "sources")) + "\n}\n")


def warnings_from(log):
    """The '!!' lines of build.log, without details that change per run."""
    return list(dict.fromkeys(re.sub(r"\s*\(.*$|;.*$", "", m).strip()[:80] for m in re.findall(r"^\s*!! (.+)$", log, re.M)))


def main():
    built = _json(os.path.join(DATA, "build_status.json"), {})
    state, names = load(), built.get("names") or {}
    if "--report" not in sys.argv:
        if not built: print("health: no build_status.json, nothing to add"); return
        if built.get("quick"): print("health: quick refresh, not counted"); return
        fetched = _json(os.path.join(DATA, "fetch_status.json"), {}).get("status", {})
        why = {}
        for k in built["sources"]:
            answer = str(fetched.get(k) or fetched.get(FETCH_NAME.get(k, ""), ""))
            if answer and not answer.startswith("ok"): why[k] = re.sub(r"\s+", " ", answer.replace("Page.goto: ", "").split(" at http")[0])[:80]
        try: log = open(os.path.join(DATA, "build.log"), errors="ignore").read()
        except Exception: log = ""
        add_day(state, built["day"], built["sources"], why, built.get("site"), warnings_from(log), os.environ.get("MACHINE_REGION", ""))
        save(state)
    if not state["days"]: print("health: no history yet"); return
    names = names or _names()
    text = report(state, names)
    open(REPORT, "w").write(text)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(text + "\n")


def _names():
    import build
    return {k: v[0] for k, v in build.SOURCES.items()}


if __name__ == "__main__":
    main()
