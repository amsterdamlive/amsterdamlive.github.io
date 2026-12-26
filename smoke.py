"""Last check before publishing: does the built page open and show events? (no AI involved)

    python3 smoke.py public

Opens public/index.html in Chrome at phone width, looks at the three tabs and clicks through the days, and stops the publish
when a tab or one of the first WEEK days stays empty or the page's own script crashes there. The site that is online then
simply stays as it was. A day further ahead that goes wrong only gives a "!!" line in the log: old listings would be worse.
"""
import functools, http.server, os, sys, threading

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
        browser.close()
    srv.shutdown()
    return problems


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "public"
    problems = check(folder)
    if problems: print("first try:", problems); problems = check(folder)      # once more, so a slow machine does not block a refresh
    if problems: sys.exit("NOT published, the page does not work:\n  " + "\n  ".join(problems))
    print("page works")
