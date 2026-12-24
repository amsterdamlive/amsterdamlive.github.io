"""Temporary: what Resident Advisor and the clubs' own event pages say about line-ups. Publishes nothing, prints packed files to the log."""
import base64, collections, concurrent.futures as cf, datetime, gzip, json, os, subprocess, sys, time
from urllib.parse import urlsplit
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), "parsers"]
import blurbs, ra

CLUBS = {"www.garagenoord.com", "radion.amsterdam", "sissisamsterdam.weticket.io", "skatecafe.weticket.io", "www.volkshotel.nl", "parallel.am", "ot301.nl", "www.paradiso.nl", "www.fourvenues.com",
         "clubchurch.nl", "verbroederij.nl", "deceuvel.nl", "www.cinetol.nl", "www.amsterdamalternative.nl"}       # all of them sources of the site already


def post(payload):
    ra._post(payload, "/tmp/o.json"); time.sleep(1)
    try: return json.load(open("/tmp/o.json"))
    except Exception: return {"bad": open("/tmp/o.json", errors="replace").read()[:300]}


def show(name, d):
    b = base64.b64encode(gzip.compress(json.dumps(d, ensure_ascii=False).encode())).decode()
    for i in range(0, len(b), 4000): print("PROBE", name, b[i:i + 4000])


def resident():
    out = {}
    q = "query E($id: ID!) { event(id: $id) { id title lineup content artists { id name contentUrl soundcloud website } genres { name } } }"
    out["one"] = post({"operationName": "E", "query": q, "variables": {"id": "2599803"}})
    lq = ra.QUERY_FULL.replace("artists { name contentUrl", "lineup artists { name contentUrl")
    today = datetime.date.today(); out["pages"] = []
    for p in range(1, 8):
        r = post({"operationName": "GET_EVENT_LISTINGS", "query": lq, "variables": {
            "filters": {"areas": {"eq": 29}, "listingDate": {"gte": today.isoformat() + "T00:00:00.000Z", "lte": (today + datetime.timedelta(days=120)).isoformat() + "T00:00:00.000Z"}},
            "filterOptions": {"genre": True}, "pageSize": 100, "page": p, "sort": {"listingDate": {"order": "ASCENDING"}, "score": {"order": "DESCENDING"}, "titleKeyword": {"order": "ASCENDING"}}}})
        out["pages"].append(r)
        if not (((r.get("data") or {}).get("eventListings") or {}).get("data")): break
    sq = ("query GET_GLOBAL_SEARCH_RESULTS($searchTerm: String!, $indices: [IndexType!]) { search(searchTerm: $searchTerm, limit: 16, indices: $indices, includeNonLive: false) "
          "{ searchType id value areaName countryName contentUrl score } }")
    for n in ("Raymundo", "Thomas Hensbroek", "Identified Patient", "DJ Marcelle", "nthng", "Luna"):
        out["search " + n] = post({"operationName": "GET_GLOBAL_SEARCH_RESULTS", "query": sq, "variables": {"searchTerm": n, "indices": ["ARTIST"]}})
    out["artist"] = post({"operationName": "A", "query": "query A($slug: String!) { artist(slug: $slug) { id name contentUrl soundcloud website country { name } } }", "variables": {"slug": "nthng"}})
    return out


def pages():
    ev = json.loads(subprocess.run(["curl", "-s", "--compressed", "https://amsterdamlive.github.io/events.json"], capture_output=True, text=True).stdout)["events"]
    hosts = collections.defaultdict(dict)
    for e in ev:
        if e.get("c") == "club" and urlsplit(e.get("u", "")).netloc in CLUBS: hosts[urlsplit(e["u"]).netloc][e["u"]] = 1
    def site(h):
        got = {}
        for u in list(hosts[h])[:20]:
            got[u] = blurbs.get(u)
            if len(got) >= 3 and not any(got.values()): break          # it refuses: leave it alone
        return got
    out = {}
    with cf.ThreadPoolExecutor(12) as ex:
        for h, got in zip(hosts, ex.map(site, hosts)):
            print(h, len(got), "asked,", sum(bool(v) for v in got.values()), "read"); out.update(got)
    return {u: v and v[:400000] for u, v in out.items()}


show("ra", resident())
show("pages", pages())
