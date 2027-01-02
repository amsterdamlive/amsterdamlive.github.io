"""Where the rest of a list is. Many agendas show their first 10 to 20 events and put the others on page 2, 3, ...

  next_link(html, url)   the address of the next page, when the page links to one
  pattern(html, url)     the address of page {n}, also for lists that fill themselves by script but say how many pages there are

Nothing to set up per site: a new source, or a site that starts cutting its list in pages, is read on by itself.
"""
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

NUMBER = re.compile(r"((?:[?&](?:[\w-]*page[\w-]*|paged|pagina|pag|pno|pg|p|p\d+_page)=|/page/|/pagina/))(\d+)")
WORDS = re.compile(r"(?:ga naar )?(?:de )?(?:volgende|next)(?: pagina| page)?(?: ?[›»→>])?(?: (?:volgende|next)(?: pagina| page)?)*$|[›»→]$", re.I)


def next_link(html, url):
    if not re.search(r"(?i)next|volgende|[›»→]|&raquo;|&rsaquo;|&rarr;", html): return None
    s = BeautifulSoup(html, "html.parser")
    for a in s.select("a[href], link[rel=next][href]"):
        words = [re.sub(r"\s+", " ", w or "").strip() for w in (a.get_text(" "), a.get("aria-label"), a.get("title"))]
        if "next" not in (a.get("rel") or []) and not any(WORDS.match(w) for w in words if w): continue
        u = urljoin(url, a["href"]).split("#")[0]
        m = NUMBER.search(u)
        if m and int(m.group(2)) > 0 and urlsplit(u).netloc.removeprefix("www.") == urlsplit(url).netloc.removeprefix("www."): return u
    return None


def pattern(html, url):
    """'https://site.nl/agenda?page={n}', where {n} is 2 for the second page. None when there is one page, or no telling."""
    more = lambda name: next((int(n) for n in re.findall(name + r'\\?"?\s*[:=]\s*\\?"?(\d+)', html)), 0) > 1
    base = url.split("#")[0]
    glue = "&" if "?" in base else "?"
    if "FWP_JSON" in html and more("total_pages"):                     # FacetWP
        pre = re.search(r'FWP_JSON\s*=\s*\{"prefix":"([^"]*)"', html)
        return f"{base}{glue}{pre.group(1) if pre else '_'}paged={{n}}"
    m = re.search(r'pagination[\w-]*" data-href="([^"]+)" data-total="(\d+)"', html)
    if m and int(m.group(2)) > 1: return urljoin(url, m.group(1)) + "{n}"
    u = next_link(html, url)
    if not u: return None
    m = NUMBER.search(u)
    here = NUMBER.search(base)
    if int(m.group(2)) != (int(here.group(2)) + 1 if here else 2): return None      # counts in another way: from 0, or in events
    return u[:m.start(2)] + "{n}" + u[m.end(2):]
