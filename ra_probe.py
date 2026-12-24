"""Development check (own branch only): how much of what Resident Advisor already sends us do we not show? Prints counts."""
import collections, datetime, glob, json, sys, os
sys.path.insert(0, "parsers")
import ra
print("listings", ra.fetch("_data/ra", datetime.date.today()))
evs, seen = [], set()
for p in sorted(glob.glob("_data/ra/p*.json")):
    for it in json.load(open(p))["data"]["eventListings"]["data"]:
        v = it.get("event") or {}
        if v.get("id") and v["id"] not in seen: seen.add(v["id"]); evs.append(v)
g = collections.Counter(x["name"] for v in evs for x in v.get("genres") or [])
n = [len(v.get("artists") or []) for v in evs]
print("events", len(evs), "with genre", sum(bool(v.get("genres")) for v in evs), "with artists", sum(x > 0 for x in n), "over four artists", sum(x > 4 for x in n))
print("genres", g.most_common(60))
print("genres per event", collections.Counter(len(v.get("genres") or []) for v in evs))
for v in evs[:400:20]: print(v["title"][:60], "|", (v.get("venue") or {}).get("name"), "|", [x["name"] for x in v.get("genres") or []], "|", [a["name"] for a in v.get("artists") or []][:8])
