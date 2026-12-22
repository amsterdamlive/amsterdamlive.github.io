"""Eye Filmmuseum parser. Input: JSON text saved by fetch_json() below, i.e. {"data":{"items":[show,...]}}.
Source: the GraphQL endpoint the eyefilm.nl calendar page itself uses (query `shows`, site eyeEnglish),
https://service.eyefilm.nl/graphql, no login. Show titles are placeholders ("show for: ..."), the film title
is production[0].title. Times are Europe/Amsterdam local (ISO with offset), so the first 16 chars are used as is."""
import datetime, json, subprocess, time

# Per screening: the kind of film print and what comes with it, by the codes eyefilm.nl uses (first 8 characters of the
# carrier id; label numbers as in the site's own texts, "with introduction", "with Q&A"...). DCP and video get no mention.
PRINTS = {"342d5a1e": "70mm", "89eae84d": "35mm", "b9bf2863": "16mm", "017650b3": "16mm"}
LABELS = {"1": "Intro", "2": "Q&A", "4": "Panel", "8": "Live music"}
ENDPOINT = "https://service.eyefilm.nl/graphql"
QUERY = ("query shows($site:String!,$startDateTime:String,$offset:Int,$limit:Int,$sort:ShowSortEnum)"
         "{items:show(site:$site,startDateTime:$startDateTime,offset:$offset,limit:$limit,sort:$sort)"
         "{id url title startDateTime endDateTime cinemaRoom ticketUrl%s production{id url title}}}")
EXTRA = " label carrier{carrier}"


def fetch_json(today, out_path, ua="Mozilla/5.0"):
    """curl step: pages of 100 shows from today on (about 320 shows = 4 requests, 1 per second)."""
    items, off, extra = [], 0, EXTRA
    while off <= 3000:
        body = {"query": QUERY % extra, "variables": {"site": "eyeEnglish", "startDateTime": f"> {today} 00:00",
                                              "offset": off, "limit": 100, "sort": "DATE"}}
        r = subprocess.run(["curl", "-sS", "-m", "60", "-A", ua, "-H", "content-type: application/json",
                            "--data", json.dumps(body), ENDPOINT], capture_output=True, text=True).stdout
        d = json.loads(r)
        page = (d.get("data") or {}).get("items") or []
        if d.get("errors") and not page and extra:   # the extras are a bonus: without them the programme still loads
            print(f"  !! eye: no film prints or Q&A labels ({str(d['errors'])[:120]})")
            extra = ""
            continue
        if d.get("errors") and not page:
            raise RuntimeError(str(d["errors"])[:200])
        items += page
        if len(page) < 100:
            break
        off += 100
        time.sleep(1)
    json.dump({"data": {"items": items}}, open(out_path, "w"))
    return len(items)


def parse(text, today):
    try:
        items = json.loads(text)["data"]["items"] or []
    except (ValueError, KeyError, TypeError):
        return []
    end = today + datetime.timedelta(days=120)
    out, seen = [], set()
    for s in items:
        prod = s.get("production")
        prod = prod[0] if isinstance(prod, list) and prod else (prod if isinstance(prod, dict) else {})
        title = (prod.get("title") or "").strip()
        st = s.get("startDateTime") or ""
        try:
            d = datetime.date.fromisoformat(st[:10])
        except ValueError:
            continue
        if not title or not (today <= d <= end):
            continue
        h = st[11:16] if len(st) >= 16 else ""
        key = (title, d.isoformat(), h, s.get("cinemaRoom"))
        if key in seen:
            continue
        seen.add(key)
        e = {"t": title, "d": d.isoformat(), "v": "Eye Filmmuseum", "c": "film", "s": "eye",
             "u": prod.get("url") or s.get("url") or "https://www.eyefilm.nl/en/whats-on"}
        if h:
            e["h"] = h
        prints = [PRINTS.get(str((c or {}).get("carrier"))[:8]) for c in s.get("carrier") or []]
        fx = list(dict.fromkeys(x for x in prints + [LABELS.get(str(s.get("label")))] if x))
        if fx:
            e["fx"] = fx
        out.append(e)
    return out
