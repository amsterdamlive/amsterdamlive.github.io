"""What a refresh remembers for the next one: page texts, prices, start times, film info, map pins, translations.

    python3 saved.py load     # put the latest copies next to the code (the refresh does this first; do it once on your own machine)
    python3 saved.py save     # after a refresh: keep only the latest copies, on the branch "data"

These files change on every refresh. On main, git would keep every old copy forever; the branch "data" is one single
commit that is replaced each time, so the project does not grow. The commit before it stays on "data-previous", in case a
refresh saves something wrong. main itself is never rewritten.

A new cache file needs no setup: every .json file in the main folder that a refresh makes or changes is saved. To correct
something by hand (a pin, a film), use fixes.json, which lives on main and always wins.
"""
import datetime, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BRANCH, OLDER = "data", "data-previous"
# These were on main before 2027 and are moved to the branch by the first refresh that finds them there.
FILES = ["blurbs.json", "filmmeta.json", "paradiso_cache.json", "prices.json", "times.json", "translations.json", "venues.json",
         "health.json", "net_state.json", "pages.json"]
MIN_SHARE = 0.5        # a file that lost more than half of its entries in one refresh is suspect: what it lost stays, what is new is added


def git(*args, cwd=HERE, env=None, data=None, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **(env or {})}, input=data, capture_output=True)
    if check and r.returncode: raise RuntimeError(f"git {args[0]}: {r.stderr.decode(errors='ignore').strip()[:300]}")
    return r.stdout.decode(errors="ignore").strip() if r.returncode == 0 else ""


def remote(root, branch=BRANCH):
    """The commit on the saved branch at GitHub, or "" when there is no such branch yet."""
    line = git("ls-remote", "origin", f"refs/heads/{branch}", cwd=root)
    if not line: return ""
    git("fetch", "-q", "--depth=1", "origin", line.split()[0], cwd=root)
    return line.split()[0]


def names(root, commit):
    return [n for n in git("ls-tree", "--name-only", commit, cwd=root).splitlines() if n.endswith(".json")] if commit else []


def read(root, commit, name):
    return subprocess.run(["git", "show", f"{commit}:{name}"], cwd=root, capture_output=True, check=True).stdout


def load(root=HERE):
    """Write the saved copies into the main folder. Without a saved branch the copies in the project are used."""
    old = remote(root) or remote(root, OLDER)
    for n in names(root, old):
        open(os.path.join(root, n), "wb").write(read(root, old, n))
    print(f"saved data: {len(names(root, old))} files from the branch {BRANCH}" if old else "saved data: no branch yet, using the copies in the project")


def _size(raw):
    """How many entries a file has, or None when it cannot be read."""
    try: d = json.loads(raw)
    except Exception: return None
    return len(d) if isinstance(d, (dict, list)) else None


def candidates(root):
    """Files to save: the known ones, and any other .json file in the main folder that this refresh made or changed."""
    tracked = set(git("ls-files", cwd=root).splitlines()) - set(git("diff", "--name-only", "HEAD", cwd=root).splitlines())
    here = {n for n in os.listdir(root) if n.endswith(".json") and os.path.isfile(os.path.join(root, n))}
    return sorted(n for n in here if n in FILES or n not in tracked)


def choose(root, old):
    """{name: content} for the new commit. A broken file is replaced by the last good copy. A half empty one is put together with it:
    after a stop of a month most entries are out of date and dropped at once, and refusing the new ones would go on for ever."""
    keep, before = {}, set(names(root, old))
    for n in sorted(set(candidates(root)) | before):
        path = os.path.join(root, n)
        new = open(path, "rb").read() if os.path.exists(path) else b""
        prev = read(root, old, n) if n in before else b""
        a, b = _size(new), _size(prev)
        if prev and (a is None or (b and a < b * MIN_SHARE and b > 20 and not os.environ.get("ALLOW_DROP"))):
            print(f"  !! {n}: {'unreadable' if a is None else f'{a} entries, was {b}'}; keeping the last good copy{'' if a is None else ' and what is new'}")
            both = [json.loads(x) if a is not None else None for x in (prev, new)]
            new = json.dumps({**both[0], **both[1]}, ensure_ascii=False, indent=0, sort_keys=True).encode() if all(isinstance(x, dict) for x in both) else prev
        elif a is None: print(f"  !! {n}: unreadable, not saved"); continue
        keep[n] = new
    return keep


def commit(root, files, message):
    """One commit without a history, made next to the working folder: nothing there changes."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
        for n, raw in files.items():
            blob = git("hash-object", "-w", "--stdin", cwd=root, data=raw)
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{n}", cwd=root, env=env)
        tree = git("write-tree", cwd=root, env=env)
    return git("commit-tree", tree, "-m", message, cwd=root)


def save(root=HERE):
    old = remote(root)
    files = choose(root, old)
    if not files: print("saved data: nothing to save"); return
    new = commit(root, files, "Latest saved data (replaced on every refresh)")
    if old and git("rev-parse", f"{new}^{{tree}}", cwd=root) == git("rev-parse", f"{old}^{{tree}}", cwd=root):
        print("saved data: nothing changed")
    else:
        if old: git("push", "-q", "--force", "origin", f"{old}:refs/heads/{OLDER}", cwd=root)
        git("push", "-q", f"--force-with-lease=refs/heads/{BRANCH}:{old}", "origin", f"{new}:refs/heads/{BRANCH}", cwd=root)
        print(f"saved data: {len(files)} files, {sum(map(len, files.values())) // 1000} kB on the branch {BRANCH}")
    tidy_main(root, files)


def tidy_main(root, files):
    """main keeps HEALTH.md (people read it there) and drops the files that now live on the saved branch."""
    git("fetch", "-q", "origin", "main", cwd=root)
    tmp = tempfile.mkdtemp()
    work = os.path.join(tmp, "main")
    try:
        git("worktree", "add", "-q", "--detach", work, "FETCH_HEAD", cwd=root)
        gone = [n for n in git("ls-files", cwd=work).splitlines() if n in files]
        if gone: git("rm", "-q", *gone, cwd=work)
        report = os.path.join(root, "HEALTH.md")
        if os.path.exists(report):
            shutil.copy(report, work); git("add", "HEALTH.md", cwd=work)
        if not git("status", "--porcelain", cwd=work): return
        git("commit", "-q", "-m", f"Move saved data to the branch {BRANCH} [skip ci]" if gone else "Health report [skip ci]", cwd=work)
        git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=work)
        print("main: " + (f"{len(gone)} files moved to the branch {BRANCH}" if gone else "health report updated"))
    finally:
        git("worktree", "remove", "--force", work, cwd=root, check=False)
        shutil.rmtree(tmp, ignore_errors=True)


def fixes(kind, path=os.path.join(HERE, "fixes.json")):
    """Corrections made by hand: {"venues": {name: pin}, "films": {title: facts}, "names": {long: short}}."""
    try: return json.load(open(path)).get(kind, {})
    except FileNotFoundError: return {}


def forget(cache, used, today, days=30):
    """Drop entries (dicts) that nothing on the agenda has used for this many days. "used" on an entry is the last day it was."""
    now, old = today.isoformat(), (today - datetime.timedelta(days=days)).isoformat()
    for k, v in cache.items():
        if k.startswith("_"): continue
        if k in used: v["used"] = now
        else: v.setdefault("used", now)
    return {k: v for k, v in cache.items() if k.startswith("_") or v["used"] >= old}


if __name__ == "__main__":
    if sys.argv[1:] == ["load"]: load()
    elif sys.argv[1:] == ["save"]: save()
    else: sys.exit(__doc__)
