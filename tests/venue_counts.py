"""Prints what a test build has per venue and source, packed into one line, so it can be read back from the job's log."""
import base64, collections, gzip, json, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(path):
    try: return json.load(open(os.path.join(HERE, path)))
    except (OSError, ValueError): return {}


def pack(built):
    count = collections.Counter((e.get("v", ""), e["s"], "film" if e.get("c") == "film" else "exhibition" if e.get("c") == "exhibition" else "")
                                for e in built["events"] if e.get("c") != "protest")
    return {"updated": built["updated"], "sources": built["sources"], "count": [[*k, n] for k, n in count.items()], "backups": _load("backups.json"),
            "build": _load("_data/build_status.json"), "fetch": _load("_data/fetch_status.json")}


if __name__ == "__main__":
    print(base64.b64encode(gzip.compress(json.dumps(pack(json.load(open(sys.argv[1]))), ensure_ascii=False).encode(), 9)).decode())
