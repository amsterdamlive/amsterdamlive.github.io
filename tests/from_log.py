"""Get events.json and films.json of a test build back out of the job log ("Dump source data" with test_build).

    gh api repos/<owner>/<repo>/actions/jobs/<job id>/logs > job.log
    python3 tests/from_log.py job.log /tmp/site
"""
import base64, collections, gzip, os, re, sys

log, folder = sys.argv[1:3]
parts = collections.defaultdict(list)
for line in open(log, errors="ignore"):
    m = re.search(r"\bBUILT (\w+) ([A-Za-z0-9+/=]+)$", line.rstrip())
    if m: parts[m.group(1)].append(m.group(2))
for name, chunks in parts.items():
    raw = gzip.decompress(base64.b64decode("".join(chunks)))
    open(os.path.join(folder, name + ".json"), "wb").write(raw)
    print(name, len(raw))
