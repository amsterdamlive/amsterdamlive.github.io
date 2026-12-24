"""Temporary: what Resident Advisor's search says about DJs we have no link for."""
import json, sys, time
sys.path[:0] = [".", "parsers"]
import ra
names = json.load(open("probe_names.json"))
Q = "search(searchTerm: %s, limit: 16, indices: [ARTIST], includeNonLive: %s) { id value countryName contentUrl }"
for i in range(0, len(names), 10):
    some = names[i:i + 10]
    got = ra._ask({f"n{k}{w[0]}": Q % (json.dumps(n, ensure_ascii=False), w) for k, n in enumerate(some) for w in ("false", "true")})
    time.sleep(1)
    for k, n in enumerate(some):
        print("HIT", json.dumps([n] + [None if got is None else [[h["value"], h["countryName"], h["contentUrl"]] for h in got.get(f"n{k}{w}") or []][:6] for w in "ft"], ensure_ascii=False))
