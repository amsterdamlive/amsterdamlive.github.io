"""Saved sample pages per source: does every reader still find what it found when the sample was made? (no visit to any site)

    python3 tests/samples.py make _data              # cut samples from downloaded source pages, only for sources that have none yet
    python3 tests/samples.py make _data bimhuis ra   # new samples for these sources (after a site changed its pages), or "all"
    python3 tests/samples.py accept bimhuis          # the reader now reads the old sample differently on purpose: remember the new result
    python3 tests/samples.py trim bimhuis            # make a large sample smaller
    python3 tests/samples.py clean                   # take e-mail addresses and mobile numbers out of samples that still have them
    python3 tests/samples.py list                    # sources with and without a sample

No list of sources to keep up here: a sample is made for whatever build.collect() can read from the downloaded pages. From a
branch without the pages: run the workflow "Dump source data" on it with "samples", which makes and commits them.
One file per source, tests/samples/<source>.json.gz, cut down to a few pages with a few events.
"""
import contextlib, datetime, gzip, io, json, os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT, STORE = os.path.dirname(HERE), os.path.join(HERE, "samples")
sys.path.insert(0, ROOT)
os.environ.update(NO_PAGE_TIMES="1", NO_PAGE_PRICES="1")
import build

ENOUGH = 3                       # events a sample needs per source
REMEMBER = 40                    # events per source written down in full; of the others only the number counts
FACTS = ("h", "eh", "ed", "v", "p", "c", "u", "so")
MAX_KB = 150                     # a larger sample is reported, so the project stays small


def collect(files, day):
    """{source: events} that the readers find in these files, with every cache out of reach."""
    tmp = tempfile.mkdtemp()
    keep, data = {}, build.DATA
    try:
        for name, text in files.items():
            p = os.path.join(tmp, "data", name); os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f: f.write(text)
        os.makedirs(os.path.join(tmp, "data"), exist_ok=True)
        build.DATA = os.path.join(tmp, "data")
        with contextlib.redirect_stdout(io.StringIO()) as log:
            per = build.collect(day) if caches(tmp, keep) else {}
        return per, log.getvalue()
    finally:
        build.DATA = data
        for (mod, name), old in keep.items(): setattr(mod, name, old)
        shutil.rmtree(tmp, ignore_errors=True)


def caches(tmp, keep):
    """Point every cache file of the readers at an empty folder, so a test neither uses nor changes what a refresh remembers."""
    import importlib, pkgutil
    for m in pkgutil.iter_modules([os.path.join(ROOT, "parsers")]):
        try: mod = importlib.import_module(m.name)
        except ImportError: continue                       # needs a tool that only the refresh installs
        for name, val in list(vars(mod).items()):
            if isinstance(val, str) and val.endswith(".json") and os.path.isabs(val) and os.path.dirname(val) == ROOT:
                keep[(mod, name)] = val; setattr(mod, name, os.path.join(tmp, os.path.basename(val)))
    return True


def always():
    """Sources that need no page (typed in by hand)."""
    return {k for k, evs in collect({}, datetime.date(2026, 12, 23))[0].items() if evs}


# ------------------------------------------------------------------ the check
def path(name): return os.path.join(STORE, name + ".json.gz")


def load(name):
    with gzip.open(path(name), "rt") as f: return json.load(f)


def saved_names(): return sorted(f[:-8] for f in os.listdir(STORE) if f.endswith(".json.gz")) if os.path.isdir(STORE) else []


def brief(e): return {k: e[k] for k in ("t", "d", *FACTS) if e.get(k)}


def problems(sample):
    """What a reader no longer finds in its sample. More events or facts than before is fine."""
    per, log = collect(sample["files"], datetime.date.fromisoformat(sample["day"]))
    bad = [line.strip() for line in log.splitlines() if "!!" in line]
    for src, want in sample["events"].items():
        if src not in build.SOURCES: continue              # the source was removed from the site
        got = {}
        for e in per.get(src, []): got.setdefault((e["t"], e["d"]), []).append(e)
        gone, changed = [], []
        for e in want:
            same = got.get((e["t"], e["d"]))
            if not same: gone.append(f"{e['d']} {e['t']}"); continue
            best = min(([f"{k} was {e.get(k)!r}, now {x.get(k)!r}" for k in FACTS if e.get(k) and x.get(k) != e[k]] for x in same), key=len)
            if best: changed.append(f"{e['d']} {e['t']}: " + ", ".join(best))
        n, was = len(per.get(src, [])), sample["count"][src]
        if n < was and not gone: bad.append(f"{src}: {n} events, was {was}")
        if gone: bad.append(f"{src}: {len(gone)} of {len(want)} events not found, such as {gone[0]}")
        if changed: bad.append(f"{src}: {len(changed)} of {len(want)} events read differently, such as {changed[0]}")
    return bad


# ------------------------------------------------------------------ making samples
MAIL = re.compile(r"[\w.+-]+(?:@|%40|&#64;|\\u0040)(?!example\.org)(?:[\w-]+\.)+(?!(?:jpe?g|png|webp|gif|svg|avif|css|js|stop|outside|prevent|self|once)\b)[a-z]{2,}", re.I)
MOBILE = re.compile(r"(?<![\w/=.-])(?:\+31|0031|0)[ -]?(?:\(0\)[ -]?)?6(?:[ -]?\d){8}(?!\d)")
HIDDEN = re.compile(r"""(data-cfemail=\\?["']|email-protection#)[0-9a-f]+""")


def anonymous(text):
    """The page without anybody's e-mail address or mobile number: the samples are public."""
    return HIDDEN.sub(r"\g<1>00", MOBILE.sub("0600000000", MAIL.sub("name@example.org", text)))


def group(name):
    """Files that belong together: bimhuis/..., detail/bimhuis/..., bimhuis.md, bimhuis.html, cavia_0.md and cavia_1.md."""
    parts = name.split("/")
    first = parts[1] if parts[0] == "detail" and len(parts) > 1 else parts[0]
    return re.sub(r"_\d+$", "", first.split(".")[0])


def needs(per):
    """What a sample must keep: a few events per source, and every kind of fact (time, price, ...) the full pages give."""
    return {k: (min(ENOUGH, len(v)), {f for e in v for f in FACTS if e.get(f)}) for k, v in per.items()}


def enough(files, day, need):
    per, log = collect(files, day)
    return "!!" not in log and all(len(per.get(k, [])) >= n and all(any(e.get(f) for e in per[k]) for f in facts) for k, (n, facts) in need.items())


def cut(files, day, need):
    """Fewer files, then lighter pages, as long as every source still gives enough events."""
    names, size = sorted(files), max(1, len(files) // 2)
    while size:
        i = 0
        while i < len(names):
            less = names[:i] + names[i + size:]
            if less and enough({n: files[n] for n in less}, day, need): names = less
            else: i += size
        size //= 2
    out = {n: files[n] for n in names}
    before = collect(out, day)[0]
    for n in names:
        for rx in (r"(?is)<style\b.*?</style>", r"(?is)<svg\b.*?</svg>", r"(?is)<script\b(?![^>]*json)[^>]*>.*?</script>", r"(?s)<!--.*?-->",
                   r"data:image/[^\"')\s]+", r'\s(?:srcset|sizes|style)="[^"]*"'):
            lighter = {**out, n: re.sub(rx, "", out[n])}
            if lighter[n] != out[n] and collect(lighter, day)[0] == before: out = lighter
        for tag in re.findall(r"(?is)<script\b.*?</script>", out[n]):          # one by one: some pages keep their events in one of many
            lighter = {**out, n: out[n].replace(tag, "", 1)}
            if len(tag) > 500 and collect(lighter, day)[0] == before: out = lighter
    return out


def store(name, day, files, per, facts=None):
    """facts: the counts and events as they were, when only the pages changed."""
    os.makedirs(STORE, exist_ok=True)
    files = {n: anonymous(t) for n, t in files.items()}
    facts = facts or {"count": {k: len(v) for k, v in sorted(per.items())}, "events": {k: [brief(e) for e in v[::(len(v) - 1) // REMEMBER + 1]] for k, v in sorted(per.items())}}
    raw = json.dumps({"day": day.isoformat(), "count": facts["count"], "events": facts["events"], "files": files}, ensure_ascii=False).encode()
    with open(path(name), "wb") as f: f.write(gzip.compress(raw, 9, mtime=0))
    kb = os.path.getsize(path(name)) // 1000
    print(f"  {name:24} {kb:4} kB, {len(files)} pages, " + ", ".join(f"{k} {n}" for k, n in facts["count"].items()) + ("   <-- large" if kb > MAX_KB else ""), flush=True)


def one(job):
    name, files, day, hand = job
    per = {k: v for k, v in collect(files, day)[0].items() if v and k not in hand}
    if not per: return name, None, None
    small = cut(files, day, needs(per))
    return name, small, {k: v for k, v in collect(small, day)[0].items() if v and k not in hand}


def make(data, only):
    import concurrent.futures as cf
    status = json.load(open(os.path.join(data, "fetch_status.json")))
    day, groups = datetime.date.fromisoformat(status["fetched"]), {}
    for base, _, fs in os.walk(data):
        for f in fs:
            n = os.path.relpath(os.path.join(base, f), data)
            if group(n) in ("probe", "fetch_status", "build_status"): continue
            with open(os.path.join(base, f), errors="ignore") as x: groups.setdefault(group(n), {})[n] = x.read()
    todo = {g: f for g, f in groups.items() if (only == {"all"} or g in only if only else g not in saved_names())}
    hand = always()
    with cf.ProcessPoolExecutor() as ex:
        for name, files, per in ex.map(one, [(g, f, day, hand) for g, f in sorted(todo.items())]):
            if per: store(name, day, files, per)
            elif only: print(f"  {name}: the readers find nothing in these pages, no sample made")


def accept(only):
    for name in only:
        s = load(name); day = datetime.date.fromisoformat(s["day"])
        store(name, day, s["files"], {k: v for k, v in collect(s["files"], day)[0].items() if k in s["events"] and v})


def trim(only):
    """Cut existing samples again, for when they turned out large."""
    for name in only:
        s = load(name); day = datetime.date.fromisoformat(s["day"])
        files = cut(s["files"], day, needs(s["events"]))
        store(name, day, files, {k: v for k, v in collect(files, day)[0].items() if k in s["events"] and v})


def cleaned(name):
    s = load(name); files = {n: anonymous(t) for n, t in s["files"].items()}
    if files == s["files"]: return name, ""
    bad = problems({**s, "files": files})
    if not bad: store(name, datetime.date.fromisoformat(s["day"]), files, {}, s)
    return name, "; ".join(bad) or "cleaned"


def clean(only):
    import concurrent.futures as cf
    with cf.ProcessPoolExecutor() as ex:
        for name, said in ex.map(cleaned, sorted(only) or saved_names()):
            if said not in ("", "cleaned"): print(f"  {name}: not cleaned, the reader needs what was taken out: {said}")


def overview():
    have = {k for n in saved_names() for k in load(n)["events"]}
    hand = always()
    print(f"with a sample: {len(have)}\nwithout: " + ", ".join(sorted(k for k in build.SOURCES if k not in have and k not in hand)))


if __name__ == "__main__":
    cmd, rest = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if cmd == "make" and rest: make(rest[0], set(rest[1:]))
    elif cmd == "accept" and rest: accept(rest)
    elif cmd == "trim" and rest: trim(rest)
    elif cmd == "clean": clean(rest)
    elif cmd == "list": overview()
    else: sys.exit(__doc__)
