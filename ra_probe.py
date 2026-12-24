"""Temporary: print the club listing pages so the reader can be tested."""
import base64, datetime, glob, gzip, json, sys
sys.path.insert(0, "parsers")
import ra
print("listings", ra.fetch("_data/ra", datetime.date.today()))
z = base64.b64encode(gzip.compress(json.dumps([json.load(open(p)) for p in sorted(glob.glob("_data/ra/p*.json"))]).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("RAZ", z[i:i+4000])
