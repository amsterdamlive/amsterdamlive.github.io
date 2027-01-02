"""Which refresh this is. The clock presses six times a day (see refresh.yml); what each press does is decided here.

    full      the first press of the day: every source. Also later, when no full refresh got through that day
    short     the other presses: only the agendas that change during the day (QUICK in fetch.py)
      + again     mid-morning: once more the sources that gave no answer this morning. A site that refuses us gets no second visit that day
      + tonight   late afternoon: the own page of every event that starts later today, for sold out and cancelled

So every venue is visited once a day. python3 rhythm.py prints the answer for the steps of refresh.yml.
"""
import datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RECORD = os.path.join(HERE, "kept_since.json")     # {"since": {source: first day it failed}, "again": [sources for the second try], "full": last day}
MORNING, AGAIN, TONIGHT = 8, range(8, 11), range(14, 17)       # hours in UTC, like the clock. 09:17 and 15:17 are 10:17 and 16:17 in Amsterdam, an hour later in summer
REFUSED = re.compile(r"(?<!connection_)refus|block|resting|robots|bypass|(?:HTTP|answered|error) ?(?:202|401|403|406|429|451)\b", re.I)


def record(path=RECORD):
    try: return json.load(open(path))
    except Exception: return {}


def plan(event, mode, hour, today, full="", fast=False):
    """{"quick", "again", "tonight"}: all three False is a full refresh (or, with fast, a new design only)."""
    short = not (fast or event == "push" or mode == "full-now" or full != today or mode != "quick" and hour < MORNING)
    return {"quick": short, "again": short and hour in AGAIN, "tonight": short and hour in TONIGHT}


def refused(status, pages=()):
    """The site said no, which is something else than not answering: by its status, or with a bot check where the agenda should be."""
    sys.path.insert(0, os.path.join(HERE, "parsers"))
    import _net
    return bool(REFUSED.search(status or "")) or any(_net.CHECK.search(p[:6000]) for p in pages)


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    rec, env = record(), os.environ.get
    p = plan(env("EVENT"), env("MODE"), now.hour, datetime.date.today().isoformat(), rec.get("full", ""), env("FAST") == "true")
    p["again"] = p["again"] and bool(rec.get("again"))
    for k, v in p.items(): print(f"{k}={'true' if v else 'false'}")
    print(f"refresh: {p}; no answer this morning: {', '.join(rec.get('again') or []) or 'none'}", file=sys.stderr)


if __name__ == "__main__":
    main()
