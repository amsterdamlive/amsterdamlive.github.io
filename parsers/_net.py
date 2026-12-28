"""One polite way to ask a website for a page, shared by the venue readers.

  * says who is asking (AGENT) instead of posing as a browser;
  * one request at a time per site, GAP seconds apart, or slower when the site's robots.txt asks for that;
  * does not open what robots.txt says to leave alone (but see ANYWAY);
  * a site that refuses (403, 429, a security check) is not asked again in the same run. After three refused runs in a
    row it gets a rest that grows from one day to a week, and is then tried once. Nothing is done to get past a refusal.

The memory for this is net_state.json ({site: {...}}), saved by fetch.py and kept in the repository.
"""
import datetime, json, os, re, subprocess, tempfile, threading, time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(HERE, "net_state.json")
AGENT = os.environ.get("AGENDA_AGENT") or "amsterdamlive-agenda (non-commercial hobby site; amsterdamlive.github.io)"
GAP, MAX_GAP = 1.5, 10.0
ROBOTS_DAYS = 14
ANYWAY = {"www.amsterdamsebos.nl"}        # read although robots.txt asks programs to stay away: decided for Amsterdam Live on 28 December 2026. Kept light:
                                          # the agenda, each event page once, SLOW seconds apart. A refusal or a security check ends it, as everywhere.
SLOW = 5
REST = {3: 1, 4: 2, 5: 4}                 # refused runs in a row -> days of rest (7 from the sixth on)
CHECK = re.compile(r"<title>\s*(?:just a moment|one moment, please|attention required|access denied|een ogenblik geduld|checking your browser|verifying|robot challenge|bunny shield|security check)"
                   r"|cf-chl-|/cdn-cgi/challenge-platform/h/|sgcaptcha|_Incapsula_Resource|bunny-shield", re.I)


class Refused(RuntimeError):
    """The site does not want this request (now)."""


_lock, _sites, _state = threading.Lock(), {}, None
CUT = set()         # sources that stopped answering partway through their list


def cut(key):
    """The rest of this source's list did not come: what is missing now is not gone. fetch.py passes it on, build.fallen keeps it."""
    if key: CUT.add(key)


def _words(raw):
    """Text of a page: UTF-8, or for an old page what it says it is written in."""
    try: return raw.decode("utf-8")
    except UnicodeDecodeError: pass
    m = re.search(rb"charset=[\"']?((?:iso-8859|windows-125)[\w-]*)", raw[:3000], re.I)
    return raw.decode("cp1252" if m and m.group(1).lower() == b"iso-8859-1" else m.group(1).decode(), "replace") if m else raw.decode("utf-8", "replace")


def _load():
    global _state
    if _state is None:
        try: _state = json.load(open(STATE))
        except Exception: _state = {}
    return _state


class _Site:
    def __init__(self, host):
        self.host, self.lock, self.last, self.off, self.rules, self.gap = host, threading.Lock(), 0.0, None, None, GAP


def _site(url):
    host = urlsplit(url).netloc.lower()
    with _lock:
        _load()
        return _sites.setdefault(host, _Site(host))


def _curl(url, timeout, extra=()):
    fd, tmp = tempfile.mkstemp()
    os.close(fd)
    try:
        r = subprocess.run(["curl", "-sS", "-L", "--compressed", "--max-redirs", "6", "-m", str(timeout), "--max-filesize", "12000000", "-A", AGENT,
                            *extra, "-o", tmp, "-w", "%{http_code} %{url_effective}", "--", url], capture_output=True, text=True)
        code, _, final = r.stdout.strip().partition(" ")
        with open(tmp, "rb") as f: body = _words(f.read())
        return int(code) if code.isdigit() else 0, body, final or url, r.returncode
    finally:
        os.remove(tmp)


def _parse_robots(txt):
    """The rules for everyone ('*'), or for us by name: [(allow, path)], crawl delay."""
    groups, names, fresh = {}, [], True
    for line in txt.splitlines():
        k, sep, v = line.split("#")[0].partition(":")
        k, v = k.strip().lower(), v.strip()
        if not sep: continue
        if k == "user-agent":
            if not fresh: names, fresh = [], True
            names.append(v.lower()); groups.setdefault(v.lower(), {"r": [], "d": 0})
        elif k in ("allow", "disallow", "crawl-delay"):
            fresh = False
            for n in names:
                if k == "crawl-delay":
                    try: groups[n]["d"] = float(v)
                    except ValueError: pass
                elif v: groups[n]["r"].append([k == "allow", v])
    g = next((g for n, g in groups.items() if n != "*" and n and n in AGENT.lower()), None) or groups.get("*") or {"r": [], "d": 0}
    return g["r"][:200], g["d"]


def allowed(rules, path):
    best, ok = -1, True
    for allow, pat in rules:
        rx = re.escape(pat).replace(r"\*", ".*")
        if rx.endswith(r"\$"): rx = rx[:-2] + "$"
        if re.match(rx, path) and (len(pat) > best or (len(pat) == best and allow)): best, ok = len(pat), allow
    return ok


def _robots(s, url):
    st = _state.setdefault(s.host, {})
    today = datetime.date.today()
    old = st.get("chk")
    if not old or (today - datetime.date.fromisoformat(old)).days >= ROBOTS_DAYS:
        p = urlsplit(url)
        code, body, _, _ = _curl(f"{p.scheme}://{p.netloc}/robots.txt", 20)
        s.last = time.time()
        if code == 200 and "<html" not in body[:500].lower(): st["rules"], st["delay"] = _parse_robots(body)
        elif code: st["rules"], st["delay"] = [], 0
        if code: st["chk"] = today.isoformat()
    s.rules = st.get("rules") or []
    s.gap = min(MAX_GAP, max(SLOW if s.host in ANYWAY else GAP, float(st.get("delay") or 0)))


def get(url, timeout=45, tries=2, http1=False, data=None, headers=()):
    """(text, final url). data: a body to send along, for sites whose agenda answers a question instead of being a page.
    Raises Refused, or RuntimeError when the site cannot be reached or answers with an error."""
    s = _site(url)
    with s.lock:
        if s.off: raise Refused(s.off)
        st = _state.get(s.host) or {}
        if st.get("until", "") > datetime.date.today().isoformat(): raise Refused(f"resting until {st['until']}")
        if s.rules is None: _robots(s, url)
        p = urlsplit(url)
        if s.host not in ANYWAY and not allowed(s.rules, (p.path or "/") + ("?" + p.query if p.query else "")): raise Refused("robots.txt says no")
        send = [x for h in headers for x in ("-H", h)] + (["--data-binary", data] if data is not None else [])
        extra = ["--http1.1"] if http1 else []
        for n in range(tries):
            time.sleep(max(0, s.last + s.gap - time.time()))
            code, body, final, err = _curl(url, timeout, [*extra, *send])
            s.last = time.time()
            # 202 = "accepted", without the page: a bot check in front of it
            if code in (202, 401, 403, 406, 429, 451) or CHECK.search(body[:6000]):
                s.off = f"refused ({code})"
                raise Refused(s.off)
            if code == 200: return body, final
            if err == 92: extra = ["--http1.1"]                # some servers are bad at HTTP/2
            if code in (404, 410): break
            if n + 1 < tries: time.sleep(4)
        raise RuntimeError(f"HTTP {code}" if code else f"no answer (curl {err})")


def save():
    """Called once at the end of a fetch: who refused today, who is fine again."""
    if not _sites: return
    today = datetime.date.today()
    for host, s in _sites.items():
        st = _state.setdefault(host, {})
        if s.off:
            if st.get("day") != today.isoformat(): st["no"] = st.get("no", 0) + 1
            st["day"] = today.isoformat()
            if st["no"] >= 3: st["until"] = (today + datetime.timedelta(days=REST.get(st["no"], 7))).isoformat()
        elif s.last:
            for k in ("no", "day", "until"): st.pop(k, None)
    json.dump(dict(sorted(_state.items())), open(STATE, "w"), ensure_ascii=False, indent=0)
