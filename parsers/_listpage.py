"""Shared helpers for venues read from one server-rendered agenda page (fetch once, parse without detail pages)."""
import os, re, subprocess
from html import unescape
from _dates import near

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
NL_MON = {"jan": 1, "feb": 2, "mrt": 3, "maa": 3, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
          "okt": 10, "oct": 10, "nov": 11, "dec": 12}


def txt(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def fetch_to(dirpath, url, name="list.html"):
    os.makedirs(dirpath, exist_ok=True)
    path = os.path.join(dirpath, name)
    r = subprocess.run(["curl", "-sS", "-L", "-m", "45", "-A", UA, "-o", path, "-w", "%{http_code}", url], capture_output=True, text=True)
    if r.stdout.strip() != "200": raise RuntimeError(f"{url} answered {r.stdout.strip()}")
    return open(path, errors="ignore").read()


def load(dirpath, name="list.html"):
    p = os.path.join(dirpath, name)
    return (open(p, errors="ignore").read() if os.path.exists(p) else ""), {}


def year_for(today, month, day):
    return near(day, month, today)
