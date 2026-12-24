"""Temporary check on this branch: does the club listing also give each DJ's own links?"""
import collections, datetime, glob, json, os, sys
sys.path.insert(0, "parsers")
import ra
os.makedirs("_data", exist_ok=True)
base = ra.QUERY_ADDR
for name in ("contentUrl", "soundcloud", "website", "instagram", "bandcamp", "resident"):
    q = base.replace("artists { name }", "artists { name %s }" % name)
    code = ra._post({"operationName": "GET_EVENT_LISTINGS", "query": q, "variables": {"filters": {"areas": {"eq": 29}, "listingDate": {"gte": "2027-01-16T00:00:00.000Z", "lte": "2027-01-17T00:00:00.000Z"}}, "filterOptions": {"genre": True}, "pageSize": 40, "page": 1}}, "_data/x.json")
    d = json.load(open("_data/x.json")); err = d.get("errors")
    if err: print("FIELD", name, code, "no:", err[0].get("message", "")[:160]); continue
    a = [x for it in d["data"]["eventListings"]["data"] for x in it["event"].get("artists") or []]
    print("FIELD", name, code, "filled", sum(bool(x.get(name)) for x in a), "of", len(a), [x.get(name) for x in a if x.get(name)][:5])
