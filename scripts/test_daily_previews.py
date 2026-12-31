"""Test of daily_previews.py. Usage: python3 scripts/test_daily_previews.py [path to the version to test]
Stubs only: no Slack, no queue, no webdev task. Fake clock, fake bridge, temp manifest folder."""
import importlib.util, json, os, sys, tempfile, types, glob, re
from datetime import datetime
from zoneinfo import ZoneInfo
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "daily_previews.py"); ET = ZoneInfo("America/New_York"); T = lambda h, mi=0, d=4: datetime(2027, 1, d, h, mi, tzinfo=ET).timestamp()
bad = 0
def ok(name, cond, extra=""):
    global bad; bad += not cond; print("  %s %s %s" % ("ok  " if cond else "FAIL", name, extra if not cond else ""))
class World:
    def __init__(s, start, net=lambda t: True, bridge=None, builds=lambda n: 2, finish_after=3600, slack=None):
        spec = importlib.util.spec_from_file_location("dp", SRC); m = s.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        s.t, s.net, s.tasks, s.posts, s.events, s.logs, s.n, s.asks = start, net, [], [], [], [], 0, 0
        s.bridge, s.slackf, s.builds, s.fa = bridge, slack, builds, finish_after
        d = s.d = tempfile.mkdtemp(prefix="dpt-"); 
        for a, b in dict(MDIR="man", PUBLIC="pub", DOCS="docs", QUEUE="q").items(): os.makedirs(d + "/" + b); setattr(m, a, d + "/" + b)
        m.BRIDGE_LOG = d + "/bridge.log"; open(m.BRIDGE_LOG, "w").close()
        m.time = types.SimpleNamespace(time=lambda: s.t, sleep=s.sleep); m.subprocess = types.SimpleNamespace(run=s.run, DEVNULL=None)
        m.net_ok = lambda: s.net(s.t); m.check = lambda *a, **k: []; m.log = lambda x: s.logs.append((s.t, x))
        s.started = []; m.start_alert = s.started.append
    def at(s, dt, f): s.events.append((s.t + dt, f)); s.events.sort(key=lambda e: e[0])
    def sleep(s, x):
        end = s.t + x
        while s.events and s.events[0][0] <= end: t, f = s.events.pop(0); s.t = max(s.t, t); f()
        s.t = end
    def blog(s, x): open(s.m.BRIDGE_LOG, "a").write(x + "\n")
    def run(s, cmd, **k):
        R = lambda c, o="", e="": types.SimpleNamespace(returncode=c, stdout=o, stderr=e)
        if cmd[1] == s.m.SLACK:
            if cmd[2] == "read": return R(0, "\n".join(p[1] for p in s.posts)) if s.net(s.t) else R(1, "", "offline")
            mode = s.slackf(s) if s.slackf else ("ok" if s.net(s.t) else "fail")
            if mode in ("ok", "lost"): s.posts.append((s.t, cmd[4]))
            return R(0, "sent") if mode == "ok" else R(1, "", "URLError")
        s.asks += 1; tid, to, i = "0104-%d" % s.asks, cmd[3], s.asks; q = "%s/%s.json" % (s.m.QUEUE, tid)
        mode = s.bridge(s, i, to) if s.bridge else ("ok" if s.net(s.t) else "fail")
        if mode == "rc": return R(1, "", "boom")
        open(q, "w").close()
        if mode == "down": return R(0, "queued task %s for %s; x" % (tid, to))
        s.at(2, lambda: os.remove(q))
        if mode == "fail": s.at(3, lambda: s.blog("task %s failed: Cannot connect to host slack.com:443" % tid))
        elif mode == "latefail": s.at(1800, lambda: s.blog("task %s failed: Cannot connect" % tid))
        elif mode == "silent": pass
        else: s.at(4, lambda: s.got(tid, to, cmd[4]))
        return R(0, "queued task %s for %s; x" % (tid, to))
    def got(s, tid, to, text):
        s.blog("[%s] ASK: [Task from x (%s)]" % (to, tid)); s.tasks.append((s.t, to, text))
        if to == "webdev":
            s.n += 1; k = s.builds(s.n)
            if k is not None: s.at(s.fa, lambda: s.finish(k))
    def finish(s, k):
        m = s.m; x = m.load(m.today()); x["claims"] = [dict(domain="d%d.com" % i, slug="d%d" % i, at=datetime.fromtimestamp(s.t).isoformat()) for i in range(k)]
        x["finished"], x["finished_ts"] = "y", s.t; m.save(x)
    def man(s, d="2027-01-04"): return s.m.load(d)
    def web(s): return [x for x in s.tasks if x[1] == "webdev"]
    def log_n(s, w): return sum(w in x[1] for x in s.logs)
    def send(s): return s.m.cmd_alert(s.started[-1])

print("1 online: normal pass"); w = World(T(10)); rc = w.m.cmd_run(); m = w.man()
ok("PASS attempt 1", rc == 0 and m["result"] == "PASS (attempt 1)", m); ok("1 task, 1 post, no alert", len(w.web()) == 1 and len(w.posts) == 1 and not w.started)
ok("task text names scripts/nextq.py", "~/webblaze/scripts/nextq.py" in w.web()[0][2] and "_w/nextq" not in w.web()[0][2])
print("2 offline until 12:30, then online"); w = World(T(10), net=lambda t: t >= T(12, 30)); rc = w.m.cmd_run(); m = w.man()
ok("PASS attempt 1", rc == 0 and m["result"] == "PASS (attempt 1)", m); ok("started_ts after the wait", m["started_ts"] >= T(12, 30)); ok("nothing queued while offline", w.asks == 1)
ok("one line at start + one when back", w.log_n("waiting, checking") == 1 and w.log_n("internet is back") == 1 and len([l for l in w.logs if l[0] < T(12, 30)]) == 1, w.logs)
print("3 offline all day"); w = World(T(10), net=lambda t: t >= T(20)); rc = w.m.cmd_run(); m = w.man()
ok("SKIPPED: no internet at 18:00 ET", m["result"] == "SKIPPED: no internet" and T(18) <= w.t <= T(18, 2), (m, w.t)); ok("never queued, never started", w.asks == 0 and not m.get("started_ts")); ok("alert started", len(w.started) == 1)
w.send(); ok("alert reached both once after 20:00", len(w.posts) == 1 and len(w.tasks) == 1 and w.posts[0][0] >= T(20)); ok("alert says when it happened", "Happened at 2027-01-04 18:0" in w.posts[0][1], w.posts)
print("4 bridge fails the first task (Slack drops for a moment)"); w = World(T(10), bridge=lambda s, i, to: "fail" if i == 1 else "ok"); rc = w.m.cmd_run(); m = w.man()
ok("still attempt 1", rc == 0 and m["result"] == "PASS (attempt 1)" and [a["n"] for a in m["attempts"]] == [1], m); ok("queued again in ~5 min, no deadline burned", w.asks == 2 and w.web()[0][0] - T(10) < 400, w.web()[0][0] - T(10))
print("5 team.py itself fails once"); w = World(T(10), bridge=lambda s, i, to: "rc" if i == 1 else "ok"); rc = w.m.cmd_run(); m = w.man(); ok("still attempt 1", m["result"] == "PASS (attempt 1)" and w.asks == 2, m)
print("6 task dropped 30 min later, before webdev saw it"); w = World(T(10), bridge=lambda s, i, to: "latefail" if i == 1 else "ok"); w.m.cmd_run(); m = w.man(); ok("not counted, queued again", m["result"] == "PASS (attempt 1)" and [a["n"] for a in m["attempts"]] == [1] and w.asks == 2, m)
print("7 attempt 1 builds nothing, retry works"); w = World(T(10), builds=lambda n: 0 if n == 1 else 2); w.m.cmd_run(); m = w.man(); ok("PASS attempt 2", m["result"] == "PASS (attempt 2)" and len(w.web()) == 2 and "RETRY" in w.web()[1][2], m)
print("8 both attempts build nothing (checks not looser)"); w = World(T(10), builds=lambda n: None); rc = w.m.cmd_run(); m = w.man(); ok("FAIL + alert after 2 real tasks", rc == 1 and m["result"] == "FAIL" and len(w.web()) == 2 and len(w.started) == 1, m); ok("both reasons kept", len(m["problems"]) == 2)
ok("took the full 150 + 120 min", 270 * 60 <= w.t - T(10) < 290 * 60, w.t - T(10))
print("9 only 1 of 2 built, no BLOCKED"); w = World(T(10), builds=lambda n: 1); w.m.cmd_run(); ok("FAIL", w.man()["result"] == "FAIL")
print("10 internet dies during attempt 1 and stays dead"); w = World(T(10), net=lambda t: t < T(11), builds=lambda n: None); w.m.cmd_run(); m = w.man(); ok("FAIL at 18:00, 1 real attempt", m["result"] == "FAIL" and len(m["attempts"]) == 1 and w.asks == 1 and T(18) <= w.t < T(18, 2), m)
print("11 alert: both fail twice, then work"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); w.tasks.clear(); base = w.asks; c = [0]
def sl(s): c[0] += 1; return "fail" if c[0] <= 2 else "ok"
w.slackf = sl; w.bridge = lambda s, i, to: "fail" if i - base <= 2 else "ok"; t0 = w.t; w.send()
ok("head got it once, #web-dev once", len(w.tasks) == 1 and len(w.posts) == 1, (w.tasks, w.posts)); ok("tries 5 min apart", 590 <= w.posts[0][0] - t0 <= 640, w.posts[0][0] - t0)
print("12 alert: Slack works at once, head fails twice"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); w.tasks.clear(); base = w.asks; w.bridge = lambda s, i, to: "fail" if i - base <= 2 else "ok"; w.send(); ok("post not repeated while head retries", len(w.posts) == 1 and len(w.tasks) == 1, (len(w.posts), len(w.tasks)))
print("13 alert: post landed but the reply got lost"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); c2 = [0]
def lost(s): c2[0] += 1; return "lost" if c2[0] == 1 else "ok"
w.slackf = lost; w.send(); ok("not posted twice", len(w.posts) == 1, len(w.posts))
print("14 alert: head busy for hours"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); base = w.asks; w.bridge = lambda s, i, to: "silent"; w.at(4 * 3600, lambda: w.blog("[head] ASK: [Task from x (0104-%d)]" % (base + 1))); w.send(); ok("queued for head only once", w.asks == base + 1, w.asks - base)
print("15 alert never gets through"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); t0 = w.t; w.net = lambda t: False; rc = w.send(); ok("stops after 24 h", rc == 1 and 86400 <= w.t - t0 < 86400 + 400)
print("16 guard while the first run waits for internet"); w = World(T(10), net=lambda t: t >= T(11)); w2 = World(T(10, 5)); w2.m.MDIR = w.m.MDIR; r = []
w.at(300, lambda: r.append(w2.m.cmd_run())); w.m.cmd_run(); ok("second run stops, queues nothing", r == [0] and w2.asks == 0 and w2.log_n("already in progress") == 1); ok("first run still passes", w.man()["result"] == "PASS (attempt 1)")
print("17 old guard still works without the lock"); w = World(T(11)); w.m.save({"day": "2027-01-04", "claims": [], "attempts": [], "finished": None, "blocked": None, "result": None, "started_ts": T(10), "started": "x"}); w.m.cmd_run(); ok("stops", w.asks == 0)
print("18 Mac wakes at 19:00 ET, online"); w = World(T(19)); w.m.cmd_run(); ok("SKIPPED with the true reason", "past 18:00 ET" in w.man()["result"] and w.asks == 0, w.man())
print("19 bridge is down all day"); w = World(T(10), bridge=lambda s, i, to: "down"); w.m.cmd_run(); ok("own task taken back, FAIL + alert", w.man()["result"] == "FAIL" and not glob.glob(w.m.QUEUE + "/*.json") and w.asks == 1 and len(w.started) == 1, w.man())
print("20 built by hand during the wait"); w = World(T(10), net=lambda t: t >= T(12), builds=lambda n: None)
def hand(): x = w.m.load("2027-01-04"); x["claims"].append(dict(domain="h.com", slug="h", at=datetime.fromtimestamp(w.t).isoformat())); w.m.save(x)
w.at(3600, hand); w.m.cmd_run(); ok("claim kept", [c["slug"] for c in w.man()["claims"]] == ["h"], w.man())
print("21 undelivered alert after a reboot"); w = World(T(10), builds=lambda n: None); w.m.cmd_run(); w.started.clear(); w.m.resume_alerts(); ok("sender restarted", len(w.started) == 1); w.send(); w.started.clear(); w.m.resume_alerts(); ok("not restarted once delivered", not w.started)
print("22 finish is refused while something is missing (12-31)")
def fin(skip=(), extra=(), claims=("a", "b"), live=True, args=("finish",)):
    """Real check() on temp folders; returns (exit code, output, manifest closed?)."""
    import io, contextlib
    w = World(T(10)); m = w.m; real = importlib.util.module_from_spec(importlib.util.spec_from_file_location("dp2", SRC)); real.__spec__.loader.exec_module(real)
    real.MDIR, real.PUBLIC, real.DOCS = m.MDIR, m.PUBLIC, m.DOCS; real.PREVIEWS = w.d + "/previews.json"; real.today = lambda: "2027-01-04"; real.http_ok = lambda u: live
    json.dump({s + ".com": s for s in claims if "json:" + s not in skip}, open(real.PREVIEWS, "w"))
    for s in tuple(claims) + tuple(extra):
        for f in ("pub/%s/index.html", "docs/%s/index.html", "pub/%s/email-preview.jpg"):
            if f % s not in skip: os.makedirs(os.path.dirname(w.d + "/" + f % s), exist_ok=True); open(w.d + "/" + f % s, "w").close()
    real.save({"day": "2027-01-04", "claims": [dict(domain=s + ".com", slug=s, at="x") for s in claims], "attempts": [], "finished": None, "blocked": None, "result": None, "started_ts": 1, "started": "x"})
    o = io.StringIO()
    with contextlib.redirect_stdout(o): rc = real.main(list(args))
    x = real.load("2027-01-04"); return rc, o.getvalue(), bool(x.get("finished") and x.get("finished_ts")), x
r = fin(); ok("all there: closed, OK", r[0] == 0 and r[2] and r[1].rstrip().endswith("OK"), r)
r = fin(skip=("pub/a/email-preview.jpg",)); ok("no email picture: refused, still open, says why", r[0] == 1 and not r[2] and "NOT FINISHED" in r[1] and "email-preview.jpg missing" in r[1], r)
r = fin(skip=("docs/a/index.html",)); ok("not deployed: refused", r[0] == 1 and not r[2], r)
r = fin(skip=("json:b",)); ok("not in previews.json: refused", r[0] == 1 and not r[2] and "previews.json" in r[1], r)
r = fin(claims=("a",)); ok("1 of 2, no reason: refused", r[0] == 1 and not r[2] and "only 1 of 2" in r[1], r)
r = fin(extra=("c",)); ok("unclaimed new folder: refused", r[0] == 1 and not r[2] and "public/c/" in r[1], r)
r = fin(claims=("a",), args=("finish", "--blocked", "only 1 weak site")); ok("1 of 2 with a reason: closed", r[0] == 0 and r[2] and r[3]["blocked"] == "only 1 weak site", r)
r = fin(live=False); ok("only not live yet: closed (the runner waits for it)", r[0] == 0 and r[2] and "is not 200" in r[1], r)
print("RESULT: %s" % ("ALL OK" if not bad else "%d FAILED" % bad)); sys.exit(bool(bad))
