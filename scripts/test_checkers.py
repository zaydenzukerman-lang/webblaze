#!/usr/bin/env python3
"""Planted bugs for slopcheck, wrapflip and extlinks: each must catch its bug, and 'could not check' must never exit 0.
Runs on throwaway pages in a temp folder with its own small web server (needs Playwright + npx; about 1 minute).
Usage: python3 ~/webblaze/scripts/test_checkers.py      run after every edit to one of the three"""
import contextlib, functools, http.server, io, os, shutil, sys, tempfile, threading
S = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, S)
import a11ycheck, extlinks as X, wrapflip as W

bad = 0
def ok(name, got, want, out=""):
    global bad; bad += got != want; print("ok  " if got == want else "FAIL", name, "" if got == want else "exit %s, want %s: %s" % (got, want, out[-300:]), flush=True)
def quiet(f, *a):
    o = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")   # a real stream: wrapflip calls reconfigure() on it
    with contextlib.redirect_stdout(o): rc = f(*a)
    o.flush(); return rc, o.buffer.getvalue().decode()

d = tempfile.mkdtemp(); X.DOCS = a11ycheck.ROOT = d
def page(path, body, css=""):
    os.makedirs(d + "/" + path, exist_ok=True)
    open(d + "/" + path + "/index.html", "w").write('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>x</title><style>%s</style></head><body><main>%s</main></body></html>' % (css, body))

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        c = {"/ok": 200, "/gone": 404, "/410": 410, "/boom": 500, "/wall": 403}.get(self.path)
        if not c: return super().do_GET()
        self.send_response(c); self.end_headers(); self.wfile.write(b"x")
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=d)); threading.Thread(target=srv.serve_forever, daemon=True).start()
B = "http://127.0.0.1:%d" % srv.server_address[1]

# --- extlinks
X.online = lambda: True
for name, body, want in [
    ("working link", '<a href="%s/ok">a</a>', 0), ("404", '<a href="%s/gone">a</a>', 1), ("410, single quotes", "<a class=x href='%s/410'>a</a>", 1), ("500 iframe", '<iframe src="%s/boom"></iframe>', 1),
    ("bot wall is not dead", '<a href="%s/wall">a</a>', 0), ("inside a comment", '<!-- <a href="%s/gone">a</a> -->', 0), ("no quotes", "<a href=%s/gone>a</a>", 1), ("> in a title", '<a title="a > b" href="%s/gone">a</a>', 1),
    ("srcset", '<img alt="" srcset="%s/gone 1x">', 1), ("css background", '<div style="background:url(%s/gone)">a</div>', 1), ("doubled address", '<a href="http://https://www.acme.invalid/a">%s</a>', 1), ("no links", "<p>%s</p>", 0)]:
    page("x", body % B); rc, out = quiet(X.main, ["x"]); ok("extlinks: " + name, rc, want, out)
page("x", "<p>hi</p>"); open(d + "/x/site.css", "w").write("a{background:url('%s/gone')}" % B); ok("extlinks: css file", quiet(X.main, ["x"])[0], 1); os.remove(d + "/x/site.css")
ok("extlinks: no such preview", quiet(X.main, ["x", "nosuch"])[0], 2)
X.online = lambda: False; page("x", '<a href="https://no-such-host.invalid/">a</a>'); ok("extlinks: no internet is not 'dead'", quiet(X.main, ["x"])[0], 2)

# --- wrapflip: rows of slowly growing width, so some fit in one font and not in the other
shutil.copy(os.path.join(S, "../docs/fonts/bricolage-latin.woff2"), d + "/b.woff2")
css = "@font-face{font-family:B;src:url(/b.woff2);font-weight:200 800}body{margin:20px;font:%s}.r{display:flex;flex-wrap:wrap;gap:8px}"
rows = "".join("<div class=r><a>%s</a><a>Bonds FAQ</a><a>Loans</a></div>" % ("m" * n) for n in range(6, 22))
page("flip", rows, css % "16px B,monospace"); page("steady", rows, css % "16px Arial")
rc, out = quiet(W.main, ["flip"]); ok("wrapflip: row that flips", rc, 1, out)
rc, out = quiet(W.main, ["steady"]); ok("wrapflip: same font = no flip", rc, 0, out)
ok("wrapflip: no such preview", quiet(W.main, ["steady", "nosuch"])[0], 2)
real = W.measure
async def boom(*a): raise RuntimeError("planted")
W.measure = boom; ok("wrapflip: page did not load", quiet(W.main, ["steady"])[0], 2); W.measure = real

# --- slopcheck runs on import, so give it our folder and run its text
src = open(S + "/slopcheck.py").read(); root = "ROOT = os.path.expanduser('~/webblaze/docs/')"; assert root in src
def slop(*a):
    sys.argv = ["slopcheck.py", *a, "--base=%s/" % B]
    try: exec(compile(src.replace(root, "ROOT = %r" % (d + "/")), "slopcheck", "exec"), {"__name__": "__main__"})
    except SystemExit as e: return e.code
text = "<h1>Roof repair in Davie</h1>" + "".join("<h2>%s</h2><p>We fix leaks, replace broken tiles and check the flashing after a storm. Call the office and we will come out to look at it.</p>" % t for t in ("Leaks", "Tiles", "Flashing", "Gutters"))
ugly = "body{font-family:Inter}h1 span{background:linear-gradient(90deg,#f0f,#0ff);-webkit-background-clip:text;color:transparent}.c{border-radius:16px;border-left:4px solid #6366f1;box-shadow:0 0 40px rgba(99,102,241,.5);padding:24px}"
cards = "<h1>Elevate your <span>business</span></h1>" + "".join("<div class=c>\U0001F680<h3>%s</h3><p>Supercharge your workflow, effortlessly, with seamless solutions.</p></div>" % t for t in ("Fast", "Smart", "Secure"))
page("plain", text); page("ugly", cards, ugly); page("mixed", text); page("mixed/about", cards, ugly); page("empty", "<h1>x</h1>")
for name, a, want, word in [("plain page", ["plain"], 0, "OK"), ("gradient text, stripes, glow", ["ugly"], 1, "FAIL"), ("bad inner page with --all", ["mixed", "--all"], 1, "FAIL mixed/about"),
                            ("page it cannot judge", ["empty"], 1, "ERR"), ("no such preview", ["nosuch"], 1, "ERR"), ("an unjudged page does not stop the rest", ["empty", "ugly"], 1, "FAIL ugly")]:
    rc, out = quiet(slop, *a); ok("slopcheck: " + name, (rc, word in out), (want, True), out)

srv.shutdown(); shutil.rmtree(d); print("%d failed" % bad); sys.exit(bool(bad))
