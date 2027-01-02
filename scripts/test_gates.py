#!/usr/bin/env python3
"""Tests for gates.py: 'not checked' must never read as a pass, and a saved pass dies when a file changes. No browser, no network."""
import os, sys, tempfile, contextlib, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gates as G

bad = 0
def ok(name, cond, got=""):
    global bad; bad += not cond; print("ok  " if cond else "FAIL", name, "" if cond else got)

TB = "Traceback (most recent call last):\n  File x\nValueError: boom\n"
for name, rc, out, want in [
    ("clean", 0, "OK   a: 0 fails", "PASS"), ("finding", 1, "  FAIL x\nFAIL a", "FAIL"), ("finding without the word FAIL", 1, "a: 1 of 6 pages old", "FAIL"),
    ("crash", 1, TB, "NOT CHECKED"), ("time cap", None, "OK", "NOT CHECKED"), ("usage error", 2, "usage", "NOT CHECKED"), ("killed", -9, "OK", "NOT CHECKED"),
    ("said nothing", 0, "", "NOT CHECKED"), ("thread noise + pass", 0, TB + "OK   a", "PASS"), ("thread noise + finding", 1, TB + "  FAIL x\nFAIL a", "FAIL"),
    ("page could not be scored", 1, "OK   a\nERR  b TimeoutExpired", "NOT CHECKED"), ("scored bad + one error", 1, "FAIL a Mild 13\nERR  b x", "FAIL")]:
    got = G.judge(rc, out)[0]; ok("judge: " + name, got == want, got)

d = tempfile.mkdtemp(); G.DOCS, G.OUT, G.SCRIPTS = d + "/docs", d + "/out", d
os.makedirs(G.DOCS + "/s"); page = G.DOCS + "/s/index.html"; w = lambda t: open(page, "w").write(t); w("one")
def tool(name, code): open("%s/%s.py" % (d, name), "w").write(code)
def go(gates, cap=20, **k):
    G.GATES = gates; G.NAMES = [g[0] for g in gates]
    with contextlib.redirect_stdout(io.StringIO()) as f: rc = G.check("s", cap=cap, **k)
    return rc, f.getvalue()
def main(*a):
    with contextlib.redirect_stdout(io.StringIO()): return G.main(list(a))
tool("good", "print('OK')"); tool("fail", "print('FAIL x');raise SystemExit(1)"); tool("hang", "import time;time.sleep(60)"); tool("touch", "open(%r,'a').write('!');print('OK')" % page)
good, fail = ("good", 1, ["good.py"]), ("fail", 1, ["fail.py"])

G.GATES = [good]; ok("never run = not ok", not G.status("s")[0]); ok("no folder = not ok", not G.status("nope")[0])
ok("all good", go([good])[0] == 0 and G.status("s")[0])
w("two"); ok("changed file voids the pass", not G.status("s")[0] and "changed" in G.status("s")[1], G.status("s"))
ok("a fail blocks", go([good, fail])[0] == 1 and not G.status("s")[0])
ok("accept needs a reason", main("s", "--accept", "fail", "ok") == 2 and not G.status("s")[0])
ok("accept a gate that passed = refused", main("s", "--accept", "good", "long enough reason") == 2)
ok("accept with a reason", main("s", "--accept", "fail", "their own logo font") == 0 and G.status("s")[0])
w("three"); go([good, fail]); ok("new files void the accept too", not G.status("s")[0])
ok("warn gate never blocks", go([good, ("fail", 0, ["fail.py"])])[0] == 0)
w("four"); ok("hang = not checked, exit 2", go([good, ("hang", 1, ["hang.py"])], cap=1)[0] == 2 and not G.status("s")[0])
ok("missing tool = not checked", go([("gone", 1, ["gone.py"])])[0] == 2)
ok("--only leaves the rest not checked", go([good, fail], only=["good"])[0] in (1, 2) and not G.status("s")[0])
w("five"); ok("file changed during the run", go([("touch", 1, ["touch.py"])])[0] == 2 and not G.status("s")[0])
w("six"); go([good]); ok("second run skips what passed", "already passed" in go([good])[1]); ok("--fresh runs it again", "already" not in go([good], fresh=True)[1])
tool("good", "print('OK v2')"); ok("edited checker runs again", "already" not in go([good])[1])
go([fail]); ok("a fail is never skipped", "already" not in go([fail])[1])
print("%d failed" % bad); sys.exit(bool(bad))
