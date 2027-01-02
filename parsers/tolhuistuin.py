"""Tolhuistuin: markdown of /en/agenda after clicking 'load more'. Day headers like
'donderdag 24 september' followed by '* [### Title\n\n blurb](url)' items."""
import re, datetime
from _dates import near
M={'januari':1,'februari':2,'maart':3,'april':4,'mei':5,'juni':6,'juli':7,'augustus':8,'september':9,'oktober':10,'november':11,'december':12}
def cat(s):
    s=s.lower()
    for k,c in [('clubnacht','club'),('club','club'),('workshop','workshop'),('talk','talk'),('lezing','talk'),('theater','theatre'),('film','film'),('markt','community'),('koor','music'),('kinder','kids'),('expo','exhibition')]:
        if k in s: return c
    return 'music'
def parse(text, today):
    parts=re.split(r'\n(?:#+ )?(?:maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag) (\d{1,2}) (\w+)\n(?:-+\n)?',text)
    out=[]; end=today+datetime.timedelta(days=240)
    for i in range(1,len(parts),3):
        m=M.get(parts[i+1].lower())
        if not m: continue
        d=near(int(parts[i]),m,today)
        if not d or d<today or d>end: continue
        for mm in re.finditer(r'\[### (.+?)\n\n\s*(.*?)\]\((https://tolhuistuin[^)]+)\)(.*?)(?=\n\* \[###|\Z)',parts[i+2],re.S):
            title,blurb,url,rest=mm.groups()
            e={'t':title.strip(),'d':d.isoformat(),'v':'Tolhuistuin','s':'tolhuistuin','u':url,'c':cat(title+' '+blurb)}
            b=blurb.strip()[:120]
            if b and b!='wordt nog aangeleverd': e['b']=b
            if 'Free' in rest[:40]: e['p']='Free'
            out.append(e)
    return out


# --- the agenda page also embeds every event as JSON (:all-items='[...]'), with start and end time, price, hall and
# sold-out flag. When the saved HTML is there, build.py uses this instead of the markdown.
TYPES = {"Muziek": "music", "Clubnacht": "club", "Workshop": "workshop", "Talk": "talk", "Theater": "theatre",
         "Kinderactiviteit": "kids", "Markt": "community", "Natuur": "community", "Kunst": "exhibition", "Festival": "music",
         "Doorlopend": "exhibition", "Overig": "other"}


def parse_json(page, today):
    import html as _h, json as _j
    m = re.search(r':all-items="([^"]*)"', page) or re.search(r":all-items='([^']*)'", page)
    if not m: return []
    try: items = _j.loads(_h.unescape(m.group(1)))
    except ValueError: return []
    out, seen = [], set()
    for x in items:
        st, en = x.get("eventStartDate") or "", x.get("eventEndDate") or ""
        mm = re.match(r"(\d{4})/(\d{2})/(\d{2}) (\d{2}):(\d{2})", st)
        if not mm or not x.get("title") or not x.get("url"): continue
        d = datetime.date(int(mm.group(1)), int(mm.group(2)), int(mm.group(3)))
        lab = (x.get("eventType") or {}).get("label") or ""
        e = {"t": re.sub(r"\s+", " ", x["title"]).strip(), "d": d.isoformat(), "v": "Tolhuistuin", "u": x["url"],
             "c": TYPES.get(lab, "music"), "s": "tolhuistuin"}
        me = re.match(r"(\d{4})/(\d{2})/(\d{2}) (\d{2}):(\d{2})", en)
        endd = datetime.date(int(me.group(1)), int(me.group(2)), int(me.group(3))) if me else None
        if endd and (endd - d).days > 1:          # a real run of days: Exhibitions tab with its end date
            if endd < today: continue
            e["ed"] = endd.isoformat(); e["c"] = "exhibition" if lab in ("Doorlopend", "Kunst") else e["c"]
        else:
            if lab == "Doorlopend": e["c"] = cat(x["title"])   # recurring single nights (a choir, a weekly class)
            if d < today: continue
            if mm.group(4) + mm.group(5) != "0000": e["h"] = f"{mm.group(4)}:{mm.group(5)}"
            if me and e.get("h") and f"{me.group(4)}:{me.group(5)}" != e["h"]: e["eh"] = f"{me.group(4)}:{me.group(5)}"
        p = x.get("ticketPrice")
        if x.get("freeEvent") or p == "Free" or p == 0: e["p"] = "Free"
        elif isinstance(p, (int, float)) and p > 0: e["p"] = ("€%.2f" % p).replace(".", ",").replace(",00", "")
        if x.get("soldOut"): e["so"] = 1
        if x.get("location"): e["v"] = "Tolhuistuin · " + x["location"]
        if x.get("description"): e["b"] = re.sub(r"\s+", " ", x["description"]).strip()[:220]
        k = (e["t"], e["d"], e.get("h"))
        if k in seen: continue
        seen.add(k); out.append(e)
    return out
