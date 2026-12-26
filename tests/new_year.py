"""Reads the same pages again as if it were some days later: does any date without a year jump to another one?

In December "5 jan" is next year's, in January a page that still lists "30 dec" means the year that just ended. A reader that gets this
wrong announces last week's party for eleven months later. The unit tests do this with the saved samples of every source, all year
round. For the complete pages of a refresh, for instance in December:

    python3 tests/new_year.py _data              # today, against 1, 2, 5 and 20 January
"""
import datetime, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import samples


def jumps(before, after):
    """[(source, title, date then, date now)]: the same title on the same day of the year, in another year."""
    out = []
    for src, evs in after.items():
        was = {}
        for e in before.get(src, []): was.setdefault(e["t"], set()).add(e["d"])
        for e in evs:
            days = was.get(e["t"], ())
            old = next((d for d in days if d[5:] == e["d"][5:] and d[:4] != e["d"][:4]), None)
            if old and e["d"] not in days: out.append((src, e["t"], old, e["d"]))
    return out


def lost(before, after, day):
    """What is still to come but is no longer found."""
    out = []
    for src, evs in before.items():
        now = {(e["t"], e["d"]) for e in after.get(src, [])}
        out += [(src, e["t"], e["d"]) for e in evs if e["d"] > day and (e["t"], e["d"]) not in now]
    return out


if __name__ == "__main__":
    folder, files = sys.argv[1], {}
    for root, _, names in os.walk(folder):
        for n in names:
            p = os.path.join(root, n)
            files[os.path.relpath(p, folder)] = open(p, errors="ignore").read()
    today = datetime.date.today()
    before, _ = samples.collect(files, today)
    print(f"{sum(map(len, before.values()))} events read as on {today}")
    for d in (1, 2, 5, 20):
        day = datetime.date(today.year + 1, 1, d)
        after, log = samples.collect(files, day)
        far = (day + datetime.timedelta(days=300)).isoformat()
        known = {(k, e["t"], e["d"]) for k, evs in before.items() for e in evs}
        new = [(k, e["t"], e["d"]) for k, evs in after.items() for e in evs if e["d"] > far and (k, e["t"], e["d"]) not in known]
        bad, gone = jumps(before, after), lost(before, after, day.isoformat())
        print(f"as on {day}: {sum(map(len, after.values()))} events, {len(bad)} in another year, {len(new)} new ones far ahead, {len(gone)} still to come but not found")
        for name, x in (("YEAR", bad), ("FAR", new), ("GONE", gone)):
            for src in sorted({y[0] for y in x}):
                mine = [y[1:] for y in x if y[0] == src]
                print(f"  {name} {src}: {len(mine)}, such as {mine[:3]}")
        for line in log.splitlines():
            if "!!" in line: print("  " + line.strip()[:200])
