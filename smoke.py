"""Last check before publishing: does the built page open and show events? (no AI involved)

    python3 smoke.py public

Opens public/index.html in Chrome at phone width, looks at the three tabs and clicks through the days, and stops the publish
when a tab or one of the first WEEK days stays empty or the page's own script crashes there. The site that is online then
simply stays as it was. A day further ahead that goes wrong only gives a "!!" line in the log: old listings would be worse.
"""
import datetime, functools, http.server, os, sys, threading, zoneinfo

# Each tab by its own list: the Agenda's rows stay in the page behind the other tabs
TABS = (("agenda", "#aglist .ev"), ("cin", "#cinlist .zt"), ("exh", "#exlist .xb, #exlist .xl"))
WEEK = 7
# Click every day of a tab (at most LAST days) and return [[day, what is wrong], ...]
LAST = 60
DAYS = """([tab, cells, list, last]) => {
  const wrong = []; let now = "";
  const onError = e => wrong.push([now, "script error: " + e.message]);
  addEventListener("error", onError);
  document.getElementById(tab).click();
  const days = [...document.querySelectorAll(cells + " .e")].map(x => x.dataset.v).filter(Boolean).slice(0, last);
  for (now of days) {
    const n = wrong.length, cell = document.querySelector(`${cells} .e[data-v="${now}"]`);
    if (cell) cell.click(); else { wrong.push([now, "cannot be picked"]); continue; }
    if (wrong.length === n && !document.querySelector(list)) wrong.push([now, "shows nothing"]);
  }
  removeEventListener("error", onError);
  return [days, wrong];
}"""

# What the Agenda opens on: the picked day, and the events in its list that ended already by Amsterdam's clock ([minutes of the day now])
OPENS = """now => {
  const min = h => +h.slice(0, 2) * 60 + +h.slice(3, 5), over = [];
  const day = document.querySelector('#days .e[aria-pressed="true"]')?.dataset.v || "";
  for (const b of document.querySelectorAll("#aglist .ev [data-i]")) {
    const e = window.__evAt(b.dataset.i);
    if (!e || !e.h || e.d !== day || e.nd || e.ed && e.ed !== e.d) continue;
    let end = e.eh ? min(e.eh) : min(e.h) + (e.c === "club" ? 300 : 120);
    if (end <= min(e.h)) end += 1440;
    if (end < now) over.push(e.h + " " + e.t);
  }
  return [day, over];
}"""
AMSTERDAM = zoneinfo.ZoneInfo("Europe/Amsterdam")


def opens_now(browser, base):
    """The site opens on today without what is over, also for a visitor in New Zealand (half a day ahead) and in a page left open overnight."""
    wrong, day = [], datetime.datetime.now(AMSTERDAM).date()
    moment = lambda d, h: datetime.datetime.combine(d, datetime.time(h, 30), AMSTERDAM)
    page = browser.new_context(viewport={"width": 390, "height": 844}, timezone_id="Pacific/Auckland").new_page()
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
    page.add_init_script("localStorage.setItem('wall', 'off')")
    page.clock.install(time=moment(day, 18))

    def look(what, d, hour):
        page.wait_for_selector("#aglist .ev", timeout=20000)
        page.evaluate("async () => { await window.EVJ; }"); page.clock.run_for(1000)
        shown, over = page.evaluate(OPENS, hour * 60 + 30)
        if shown != d.isoformat(): wrong.append(f"{what}: opens on {shown}, not on {d}")
        if over: wrong.append(f"{what}: {len(over)} events that are over, such as {over[0]}")
    page.goto(base, wait_until="domcontentloaded")
    look("first visit at 18:30", day, 18)
    page.clock.set_system_time(moment(day, 21)); page.clock.run_for(61000)
    look("left open until 21:30", day, 21)
    page.clock.set_system_time(moment(day + datetime.timedelta(1), 9))
    with page.expect_navigation(timeout=20000): page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    look("left open overnight", day + datetime.timedelta(1), 9)
    page.context.close()
    return wrong


def serve(folder):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=folder))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def check(folder):
    """List of problems, empty when the page works."""
    from playwright.sync_api import sync_playwright
    srv, problems = serve(folder), []
    base = f"http://127.0.0.1:{srv.server_port}/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROME") or None, channel=None if os.environ.get("CHROME") else "chrome")
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda e: errors.append(f"script error: {str(e)[:200]}"))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())     # only our own files: no visit counted, no outside hiccups
        page.goto(base, wait_until="domcontentloaded")
        for tab, item in TABS:
            try:
                page.evaluate("id => document.getElementById(id).click()", f"tab-{tab}")
                page.wait_for_function("s => document.querySelectorAll(s).length > 0", arg=item, timeout=20000)
                print(f"  {tab}: {page.locator(item).count()} items")
            except Exception as ex: problems.append(f"tab {tab} shows nothing ({str(ex).splitlines()[0][:100]})")
        try: page.evaluate("async () => { await window.EVJ; await new Promise(ok => setTimeout(ok, 800)); }")        # the first days come first, all listings right behind them
        except Exception as ex: problems.append(f"the full listings do not load ({str(ex).splitlines()[0][:100]})")
        problems += errors
        for tab, cells, shown in (("cin", "#cindays", "#cinlist .zt, #cinlist .empty"), ("agenda", "#days", "#aglist .ev, #aglist .empty")):
            if problems: break
            days, wrong = page.evaluate(DAYS, [f"tab-{tab}", cells, shown, LAST])
            print(f"  {tab}: {len(days)} days clicked, {len(wrong)} wrong")
            if not days: problems.append(f"tab {tab} has no days")
            for day, what in wrong:
                if day in days[:WEEK]: problems.append(f"{tab} {day}: {what}")
                else: print(f"  !! {tab} {day}: {what} (published all the same)")
        if not problems:
            try: late = opens_now(browser, base)
            except Exception as ex: late = [f"could not check which day it opens on ({str(ex).splitlines()[0][:100]})"]
            for x in late: print(f"  !! {x}")
            problems += [x for x in late if "opens on" in x and "could not" not in x]     # another day than today stops the publish
            if not late: print("  opens on today, without what is over")
        browser.close()
    srv.shutdown()
    return problems


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "public"
    problems = check(folder)
    if problems: print("first try:", problems); problems = check(folder)      # once more, so a slow machine does not block a refresh
    if problems: sys.exit("NOT published, the page does not work:\n  " + "\n  ".join(problems))
    print("page works")
