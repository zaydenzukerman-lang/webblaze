"""Offline test of scripts/daily_previews.py: fake agent, no Slack/team.py, temp manifest dir."""
import sys, os, json, tempfile, threading, time, importlib.util
spec = importlib.util.spec_from_file_location("dp", os.path.expanduser("~/webblaze/scripts/daily_previews.py"))
dp = importlib.util.module_from_spec(spec); spec.loader.exec_module(dp)
dp.MDIR = tempfile.mkdtemp(); dp.DEADLINE = dp.RETRY_DEADLINE = 4; dp.POLL = 0.2; dp.LIVE_WAIT = 0
sent = []
dp.post = lambda t: sent.append(("post", t)); dp.alert = lambda t: sent.append(("ALERT", t))
def agent(behaviour):
    calls = {"n": 0}
    def q(text):
        calls["n"] += 1; n = calls["n"]
        def work():
            time.sleep(0.3)
            acts = behaviour.get(n, [])
            for a in acts: dp.main(a)
        threading.Thread(target=work, daemon=True).start(); return True
    return q, calls
def scenario(name, behaviour, expect_rc, expect_kind):
    sent.clear(); dp.queue_webdev, calls = agent(behaviour)
    for f in os.listdir(dp.MDIR): os.remove(os.path.join(dp.MDIR, f))
    rc = dp.cmd_run(); m = dp.load(dp.today())
    kinds = [k for k, _ in sent]
    ok = rc == expect_rc and expect_kind in kinds
    print("%s %-28s rc=%d queued=%d result=%s msgs=%s" % ("OK  " if ok else "FAIL", name, rc, calls["n"], m["result"], kinds))
    if not ok: print(sent)
    return ok
good = [["claim", "lobainadental.com", "lobainadental"], ["claim", "neatwithknight.com", "neatwithknight"], ["finish"]]
r = [
 scenario("clean pass", {1: good}, 0, "post"),
 scenario("session dies, retry fixes", {1: [], 2: good}, 0, "post"),
 scenario("ghost build both attempts", {1: [["claim", "x.com", "ghosttest"], ["finish"]], 2: [["claim", "x.com", "ghosttest"], ["finish"]]}, 1, "ALERT"),
 scenario("1 of 2, no blocked reason", {1: good[:1] + [["finish"]], 2: good[:1] + [["finish"]]}, 1, "ALERT"),
 scenario("1 of 2 + blocked reason", {1: good[:1] + [["finish", "--blocked", "only 1 weak site in pool"]]}, 0, "post"),
 scenario("never finishes at all", {}, 1, "ALERT"),
]
print("ALL OK" if all(r) else "SOME FAILED")
alert = [t for k, t in sent if k == "ALERT"]; print(alert[0][:600] if alert else "")
