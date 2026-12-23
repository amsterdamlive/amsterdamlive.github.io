"""Last check before publishing: does the built page open and show events? (no AI involved)

    python3 smoke.py public

Opens public/index.html in Chrome at phone width, looks at the three tabs, and stops the publish when a tab stays empty
or the page's own script crashes. The site that is online then simply stays as it was.
"""
import functools, http.server, os, sys, threading

TABS = (("agenda", ".ev"), ("cin", "a[href*='film.html']"), ("exh", ".ev"))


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
        page.on("pageerror", lambda e: problems.append(f"script error: {str(e)[:200]}"))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())     # only our own files: no visit counted, no outside hiccups
        page.goto(base, wait_until="domcontentloaded")
        for tab, item in TABS:
            try:
                page.evaluate("id => document.getElementById(id).click()", f"tab-{tab}")
                page.wait_for_function("s => document.querySelectorAll(s).length > 0", arg=item, timeout=20000)
                print(f"  {tab}: {page.locator(item).count()} items")
            except Exception as ex: problems.append(f"tab {tab} shows nothing ({str(ex).splitlines()[0][:100]})")
        browser.close()
    srv.shutdown()
    return problems


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "public"
    problems = check(folder)
    if problems: print("first try:", problems); problems = check(folder)      # once more, so a slow machine does not block a refresh
    if problems: sys.exit("NOT published, the page does not work:\n  " + "\n  ".join(problems))
    print("page works")
