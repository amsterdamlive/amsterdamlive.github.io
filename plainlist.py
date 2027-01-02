"""Today and the two days after it as plain text inside index.html, for everything that reads the page without running its scripts: assistants such as
Gemini, simple search robots, browsers with scripts off. In a <noscript>, so a visitor's browser never draws it, and it says what the page says."""
import datetime, html

MARK = "<!--PLAINLIST-->"


def _line(e):
    q = lambda s: html.escape(" ".join(str(s).split()), quote=True)
    place = ", ".join(x for x in (e.get("v"), e.get("ar")) if x)
    rest = " · ".join(q(x) for x in (place, e.get("p"), "sold out" if e.get("so") else None) if x)
    name = f'<a href="{q(e["u"])}">{q(e["t"])}</a>' if str(e.get("u") or "").startswith("http") else q(e["t"])
    return f"<li>{q(e['h']) + ' ' if e.get('h') else ''}{name}{' · ' + rest if rest else ''}</li>"


def block(events, today):
    """Agenda only, like the page opens: no film screenings, no exhibitions."""
    out = []
    for n in range(3):
        d = today + datetime.timedelta(n)
        es = sorted((e for e in events if e["d"] == d.isoformat() and e.get("c") not in ("film", "exhibition")), key=lambda e: (e.get("h") or "99", e["t"]))
        if es: out.append(f"<h2>{('Today', 'Tomorrow', 'The day after')[n]} in Amsterdam, {d:%A} {d.day} {d:%B} {d.year}</h2>\n<ul>\n" + "\n".join(map(_line, es)) + "\n</ul>\n")
    return "<noscript>\n" + "".join(out) + "<p>All other days, films and exhibitions need JavaScript.</p>\n</noscript>" if out else ""


def put(page, events, today):
    return page.replace(MARK, block(events, today), 1)
