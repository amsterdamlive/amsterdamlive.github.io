"""The listings, cut into the files the pages load. events.json (everything) stays: the next refresh reads it.

    soon.json     yesterday up to the day after tomorrow, Agenda only. Small, so the front page can draw today at once.
    agenda.json   everything except film screenings
    cinema.json   the film screenings, all the film page needs
    exhibitions.json   only the exhibitions, once more

The front page loads one small part first (soon.json; cinema.json or exhibitions.json when the address opens that tab),
then agenda.json and cinema.json behind it, and draws again from the full listings. What the first part does not hold
simply waits for the rest, so a first part may miss things but may not hold wrong ones.
"""
import datetime, json, os

DAYS = 2                 # days after today in soon.json
FILM_ONLY = ("sy",)      # facts of the film, not of the screening: films.json has them once per film


def _days(e):
    return (datetime.date.fromisoformat(e["ed"]) - datetime.date.fromisoformat(e["d"])).days if e.get("ed") else 0


def screening(e):
    """The same rule as isScreening in template.html: a single showing, not a festival or a run."""
    return e.get("c") == "film" and _days(e) < 2


def split(events, sources, updated, today):
    """{file name: contents}"""
    agenda = [e for e in events if not screening(e)]
    cinema = [{k: v for k, v in e.items() if k not in FILM_ONLY} for e in events if screening(e)]
    first, last = (today - datetime.timedelta(1)).isoformat(), (today + datetime.timedelta(DAYS)).isoformat()     # yesterday: clubs that are still open

    def soon(e):
        if e.get("c") in ("exhibition", "film") and _days(e) >= 2 or e.get("ade"): return False       # not in the day list; film festivals need the cinema listings
        return e["d"] <= last and (e.get("ed") or e["d"]) >= first
    head = {"updated": updated, **({"ade": 1} if any(e.get("ade") for e in agenda) else {})}
    return {
        "soon.json": {**head, "sources": sources, "from": first, "to": last, "last": max((e["d"] for e in agenda), default=last),       # last: how far the day strip goes
                      "events": [e for e in agenda if soon(e)]},
        "agenda.json": {**head, "sources": sources, "events": agenda},
        "cinema.json": {**head, "tab": "cin", "events": cinema},
        "exhibitions.json": {**head, "tab": "exh", "events": [e for e in agenda if e.get("c") == "exhibition" and _days(e) >= 2]},
    }


def write(events, sources, updated, today, out):
    for name, data in split(events, sources, updated, today).items():
        with open(os.path.join(out, name), "w") as f: json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
