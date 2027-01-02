"""A small page per event, exhibition, film and venue, only for sharing: WhatsApp and others never see what comes after the # in an
address, so a link to one event showed the preview of the whole site. Each page holds the name, the day and the place for the preview,
and sends people straight on to the real page.

    e/2027-01-03/some-title-at-some-venue.html     x/some-title-at-some-museum.html     f/some-film.html     v/some-venue.html

The share buttons make the same addresses (sharePath in static/app.js): change both together, tests/test_shares.py compares them.
A name that does not fit in plain letters gets no page, and its button keeps the # address. An event that is gone: 404.html sends on.
The pictures are static/share-<type>.png.
"""
import datetime, html, json, os, re, unicodedata

SITE = "https://amsterdamlive.github.io/"
WORDS = {"live": "Live music", "classical": "Classical", "club": "Club night", "stage": "Stage", "comedy": "Comedy", "talk": "Talk", "class": "Workshop",
         "community": "Community", "protest": "Protest", "food": "Food", "exhibition": "Exhibition", "film": "Cinema", "venue": "Venue"}
SAME = {"theatre": "stage", "workshop": "class"}


def slug(t, n):
    """The same as shareSlug in static/app.js"""
    s = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFD", str(t or ""))).lower()
    s = re.sub(r"[\W_]+", "-", s.replace("&", " and "))
    s = re.sub(r"^-|-$", "", s)
    return s if len(s) <= n else re.sub(r"-[^-]*$", "", s[:n + 1])[:n]


def link(e):
    t = e.get("t") or ""
    if re.search(r"(?:[.\u00b7\u2022]\s*){4}", t): t = re.sub(r"\s+", " ", re.sub(r"(?:\s*[.\u00b7\u2022]){4,}", " ", t)).strip()     # as in template.html
    return slug(t, 60) + "-at-" + (slug(e.get("v"), 40) or "amsterdam")


def plain(s): return bool(re.fullmatch(r"[a-z0-9-]{1,110}", s))


def film_key(t):
    """filmKey and fk in template.html"""
    k = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t.lower())
    return re.sub(r"[\W_]+", " ", k).strip() or t


def rules(template):
    """Which venues are classical or stage: read from template.html, so there is one list."""
    out = {}
    for name in ("CLASSICAL_VENUES", "NOT_CLASSICAL", "STAGE_DANCE"):
        m = re.search(r"^const " + name + r"\s*=\s*/(.+)/i;", template, re.M)
        try: out[name] = re.compile(m.group(1), re.I)
        except (AttributeError, re.error): out[name] = re.compile(r"(?!)")
    return out


def kind(e, rx):
    c, v = e.get("c"), e.get("v") or ""
    if c == "music": return "classical" if rx["CLASSICAL_VENUES"].search(v) and not rx["NOT_CLASSICAL"].search(e.get("t") or "") else "live"
    if c in ("kids", "dance"): return "stage" if rx["STAGE_DANCE"].search(v) else "community" if c == "kids" else "class"
    c = SAME.get(c, c)
    return c if c in WORDS else "community"


def day(iso, today):
    d = datetime.date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b}" + (f" {d.year}" if abs((d - today).days) > 300 else "")


def about(es, today):
    """Sun 3 Jan, 20:00 · Paradiso, Centrum · from €15"""
    e = es[0]
    if (e.get("ed") or e["d"]) > e["d"] and e["d"] <= today.isoformat(): when = "Until " + day(e["ed"], today)
    elif e.get("c") == "exhibition" and e.get("ed"): when = f"{day(e['d'], today)} to {day(e['ed'], today)}"
    else:
        hours = sorted({x["h"] for x in es if x.get("h")})
        when = day(e["d"], today) + (", " + " and ".join(hours) if 0 < len(hours) < 3 else "")
    place = ", ".join(x for x in (e.get("v"), e.get("ar")) if x)
    price = e.get("p") if len({x.get("p") for x in es}) == 1 else None
    return " \u00b7 ".join(x for x in (when, place, price if price and len(price) < 30 else None) if x)


def page(path, title, text, pic, to, dated=""):
    q = lambda s: html.escape(" ".join(str(s).split()), quote=True)
    js = lambda s: json.dumps(s).replace("<", "\\u003c")
    go = js("/" + to)
    if dated:     # started before today: it is in today's list
        go = f'"/#agenda/"+(function(d,t){{return d<t?t:d}})({js(dated)},new Date().toLocaleDateString("sv",{{timeZone:"Europe/Amsterdam"}}))+{js("/" + to)}'
    href = f"/#agenda/{dated}/{to}" if dated else "/" + to
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{q(title)}</title>'
            f'<meta name="robots" content="noindex"><meta property="og:type" content="website"><meta property="og:site_name" content="Amsterdam Live">'
            f'<meta property="og:title" content="{q(title)}"><meta property="og:description" content="{q(text)}"><meta name="description" content="{q(text)}">'
            f'<meta property="og:url" content="{SITE}{path}"><meta property="og:image" content="{SITE}share-{pic}.png"><meta property="og:image:width" content="1200">'
            f'<meta property="og:image:height" content="630"><meta property="og:image:alt" content="{WORDS[pic]}"><meta name="twitter:card" content="summary_large_image">'
            f'<script>location.replace({go})</script><style>body{{background:#CEC9C2}}</style></head><body><noscript><a href="{q(href)}">{q(title)}</a></noscript></body></html>\n')


def pages(events, films, venues, template, today):
    """{path without .html: page}"""
    rx, out, groups, keys, places = rules(template), {}, {}, {}, set()
    for e in events:
        if e.get("v"): places.add(e["v"])
        if e.get("c") == "film" and (not e.get("ed") or (datetime.date.fromisoformat(e["ed"]) - datetime.date.fromisoformat(e["d"])).days < 2):
            keys.setdefault(film_key(e["t"]), e["t"]); continue
        name = link(e)
        if plain(name): groups.setdefault(("x/" if e.get("c") == "exhibition" else f"e/{e['d']}/") + name, []).append(e)
    for path, es in groups.items():
        e, name = es[0], path.rsplit("/", 1)[1]
        exh = path[0] == "x"
        out[path] = page(path, e["t"], about(es, today), kind(e, rx), "#exhibitions/" + name if exh else name, "" if exh else e["d"])
    from urllib.parse import quote
    for key, t in keys.items():
        f, path = films.get(key) or {}, "f/" + slug(key, 100)
        if not plain(path[2:]): continue
        facts = [str(f[k]) for k in ("yr", "dr") if f.get(k)]
        out[path] = page(path, f.get("t") or t, " \u00b7 ".join(facts + ["Film times in Amsterdam"]), "film", "film.html#" + quote(key, safe=""))
    for v in places:
        path, text = "v/" + slug(v, 100), (venues.get(v) or {}).get("text") or "Everything coming up here."
        if plain(path[2:]): out[path] = page(path, v, text if len(text) < 160 else text[:157].rsplit(" ", 1)[0] + "\u2026", "venue", "venue.html#" + quote(v, safe=""))
    return out


def write(events, films, venues, template, today, out):
    made = pages(events, films, venues, template, today)
    for path, text in made.items():
        file = os.path.join(out, path + ".html")
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, "w", encoding="utf-8") as f: f.write(text)
    return len(made)
