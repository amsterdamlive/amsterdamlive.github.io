"""Podiuminfo (www.podiuminfo.nl), with its sister Cabaretinfo: concerts, club nights, comedy and cabaret of about 60 Amsterdam
halls and clubs. One plain list for the city, 100 shows a page, sorted by date. robots.txt leaves the list open; the event
pages are not read.

A backup like Jamr: it ranks almost last in build.py, so any other listing of the same show wins (see agendas.py). It is the
stand-in for houses whose own site refuses us (Comedy Café, De Kleine Komedie, Bellevue, Melkweg) and the source for some
clubs without a readable agenda. No prices or descriptions; long titles are cut short by the site ("...").
"""
import datetime, json, re

from bs4 import BeautifulSoup
try:
    import _net, jamr
    from _dates import MONTHS
except ImportError:
    from parsers import _net, jamr
    from parsers._dates import MONTHS

URL = "https://www.podiuminfo.nl/concertagenda/noord-holland/amsterdam/"
DAYS, MAX_PAGES = 200, 40
# their name for a place -> ours
PLACES = {"Comedy Cafe": "Comedy Café Amsterdam", "Concertgebouw": "Het Concertgebouw", "VU Griffioen theater": "Griffioen", "Podium Mozaiek": "Podium Mozaïek", "Supper": "Supperclub",
          "Thuishaven (festivalterrein)": "Thuishaven", "ITA - Internationaal Theater Amsterdam (Stadsschouwburg Amsterdam)": "Stadsschouwburg Amsterdam", "RAI Theater": "RAI Amsterdam",
          "IJland Amsterdam": "Ijland", "De Waalse Kerk Amsterdam": "De Waalse Kerk", "The Cave": "Rock Club The Cave", "Theater de Richel": "Theater De Richel"}
NO_PLACE = re.compile(r"^(?:amsterdam|diverse locaties)$", re.I)            # a festival somewhere in town


def _t(x): return re.sub(r"\s+", " ", x.get_text(" ")).strip() if x else ""


def rows(html):
    """[date words, time, title, place, link, kind] of every show on a page; cancelled and moved ones are left out."""
    day, out = "", []
    for x in BeautifulSoup(html, "html.parser").select("section.concert_agenda_date, section.concert_rows_info"):
        if "concert_agenda_date" in x["class"]: day = _t(x); continue
        a = x.select_one(".td_2 a[href]")
        if not a or not day or "concert_afgelast" in x["class"]: continue
        icon = a.select_one(".agenda-type-icon")
        kind = (icon.get("title") or "") if icon else ""
        if icon: icon.extract()
        out.append([day, _t(x.select_one(".td_1")), _t(a), _t(x.select_one(".td_3")), a["href"], kind])
    return out


def _day(words, today):
    """'do 24 dec' is this year, "ma 04 jan '27" says its year."""
    m = re.search(r"(\d{1,2}) ([a-z]{3})[a-z]*(?: '(\d\d))?", words.lower())
    if not m or m.group(2) not in MONTHS: return None
    try: return datetime.date(2000 + int(m.group(3)) if m.group(3) else today.year, MONTHS[m.group(2)], int(m.group(1)))
    except ValueError: return None


def fetch(out, today=None):
    today = today or datetime.date.today()
    end, got = today + datetime.timedelta(days=DAYS), []
    for n in range(1, MAX_PAGES + 1):
        try: html, _ = _net.get(URL + (f"?page={n}" if n > 1 else ""))
        except _net.Refused: raise
        except RuntimeError:
            if n < 3: raise
            break
        page = rows(html)
        if n == 1 and len(page) < 40: raise RuntimeError("agenda page changed")
        got += page
        last = _day(page[-1][0], today) if page else None
        if not last or last > end or f"?page={n + 1}" not in html: break
    with open(out, "w") as f: json.dump(got, f, ensure_ascii=False)
    return len(got)


def parse(text, today):
    out, seen, end = [], set(), today + datetime.timedelta(days=DAYS)
    for day, h, t, v, u, kind in json.loads(text):
        d = _day(day, today)
        if not d or not today <= d <= end or NO_PLACE.match(v) or jamr.SKIP_VENUE.search(v) or jamr.SKIP_TITLE.search(t): continue
        t = re.sub(r"\s+(?:@|in|at)\s+" + re.escape(v) + r"$", "", t, flags=re.I)
        t = re.sub(r"\s*(?:&\s*)?\.\.\.$", "…", t)
        v = PLACES.get(v, v)
        k = (d, t.lower(), v, h)
        if k in seen: continue
        seen.add(k)
        c = jamr._cat(t, v)
        if kind == "Cabaret" and c != "kids": c = "comedy"
        elif c in ("live", "theatre") and kind == "Event" and h >= "21:00" or c == "live" and h >= "22:30": c = "club"
        elif c == "theatre": c = "live"                                      # a concert in a theatre
        e = {"t": t, "d": d.isoformat(), "v": v, "u": u, "c": c, "s": "podiuminfo"}
        if re.fullmatch(r"\d\d:\d\d", h) and h != "00:00": e["h"] = h
        out.append(e)
    return jamr.no_house_nights(out)
