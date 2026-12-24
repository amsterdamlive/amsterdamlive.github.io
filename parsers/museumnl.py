"""Museum.nl, the site of the Dutch museums' own association: what the Amsterdam museums show now and next. One page per museum
lists its exhibitions with the last day (and the first, when still to come). A pure backup: agendas.py shows an exhibition from
here only when nothing else lists an exhibition at that museum, because titles differ by language."""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net
    from _dates import MONTHS
except ImportError:
    from parsers import _net
    from parsers._dates import MONTHS

SITE = "https://www.museum.nl"
MUSEUMS = {     # page: our name for the museum
    "museum-van-loon": "Museum Van Loon", "verzetsmuseum-amsterdam": "Verzetsmuseum Amsterdam", "embassy-of-the-free-mind": "Embassy of the Free Mind",
    "van-eesteren-museum": "Van Eesteren Museum", "museum-het-schip": "Museum Het Schip", "amsterdam-museum": "Amsterdam Museum",
    "huis-willet-holthuysen": "Amsterdam Museum · The Willet-Holthuysen House", "joods-museum": "Joods Museum", "nationaal-holocaustmuseum": "Nationaal Holocaustmuseum",
    "allard-pierson": "Allard Pierson", "hart-museum": "H'ART Museum", "museum-rembrandthuis": "Museum Het Rembrandthuis", "luther-museum-amsterdam": "Luther Museum",
    "museum-ons-lieve-heer-op-solder": "Museum Ons' Lieve Heer op Solder", "van-gogh-museum": "Van Gogh Museum", "wereldmuseum-amsterdam": "Wereldmuseum Amsterdam",
    "stedelijk-museum-amsterdam": "Stedelijk Museum", "het-scheepvaartmuseum": "Het Scheepvaartmuseum", "museum-tot-zover": "Museum Tot Zover", "eye-filmmuseum": "Eye Filmmuseum",
    "de-nieuwe-kerk": "De Nieuwe Kerk", "oude-kerk": "Oude Kerk Amsterdam", "artis-groote-museum": "ARTIS-Groote Museum", "multatuli-museum": "Multatuli Huis",
    "stadsarchief-amsterdam": "Stadsarchief Amsterdam",
}
FOREVER = 550                 # days ahead: longer than this is a permanent display
DATE = r"(\d{1,2}) ([A-Z][a-z]+) (20\d\d)"


def fetch(out, today=None):
    data, bad = {}, 0
    for slug in MUSEUMS:
        try: data[slug] = _net.get(f"{SITE}/en/{slug}")[0]
        except _net.Refused: raise
        except RuntimeError: bad += 1
    if len(data) < len(MUSEUMS) / 2: raise RuntimeError(f"{bad} museum pages failed")
    keep = {slug: [str(a) for a in BeautifulSoup(h, "html.parser").select("a.tmpl-tile")] for slug, h in data.items()}
    n = sum(map(len, keep.values()))
    if n < 8: raise RuntimeError(f"only {n} items")
    with open(out, "w") as f: json.dump(keep, f, ensure_ascii=False)
    return n


def _date(m): return datetime.date(int(m[2]), MONTHS[m[1][:3].lower()], int(m[0]))


def parse(text, today):
    out = []
    for slug, tiles in json.loads(text).items():
        for tile in tiles:
            a = BeautifulSoup(tile, "html.parser").a
            label, h3 = a.select_one(".tile_label"), a.h3
            if not label or label.get_text().strip() != "Exhibition" or not h3: continue        # "Permanent collections" is another label
            when = " ".join(p.get_text(" ") for p in a.select(".tile_attribute"))
            days = sorted(_date(m) for m in re.findall(DATE, when) if m[1][:3].lower() in MONTHS)
            if not days or days[-1] < today or (days[-1] - today).days > FOREVER: continue
            first = max(days[0], today) if len(days) > 1 else today
            out.append({"t": re.sub(r"\s+", " ", h3.get_text(" ")).strip(), "d": first.isoformat(), "ed": days[-1].isoformat(), "v": MUSEUMS.get(slug, slug),
                        "u": SITE + a["href"], "c": "exhibition", "s": "museumnl"})
    return out
