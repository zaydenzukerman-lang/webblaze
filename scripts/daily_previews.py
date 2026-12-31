#!/usr/bin/env python3
"""Daily preview run (launchd com.zayden.daily-previews, 10:00 Mon-Fri). It FAILS LOUD instead of silently.

Why (2026-12-08): the old job only queued a task for Sindri and exited. Sindri's session started preview-builder
agents in the BACKGROUND, the session ended, the agents died, and the run said "building" while nothing landed
(lobainadental + neatwithknight). Nobody checked.

Now:
  run      (launchd) queue the build task for webdev, then STAY ALIVE and watch the day's manifest.
           Sindri records each finished build with `claim`, then calls `finish`. The runner checks every claim itself:
           public/<slug>/index.html + docs/<slug>/index.html exist, https://webblaze.io/<slug>/ and its
           email-preview.jpg return 200, and the domain is in prospecting/sequence/previews.json.
           Missing build, no finish by the deadline, or fewer than WANT builds with no BLOCKED reason
           -> log it and queue ONE retry for webdev in the same run, then check again.
           Still failing -> alert head (team.py) + post in #web-dev. Passing -> one OK line in #web-dev.
           No internet (head 1231-155224-4e44): wait for it before anything starts, give up at 18:00 ET ("SKIPPED").
           Only a task the bridge really delivered counts as an attempt. Alerts retry in their own process
           (`_alert`), because launchd skips the next 10:00 run while this one is still alive.
  claim <domain> <slug>          Sindri: record a build AFTER it is deployed (the runner re-checks it anyway)
  finish [--blocked "reason"]    Sindri: done for today (or why fewer than WANT). Without a reason it refuses (exit 1)
                                 while a file, a claim or a previews.json entry is missing
  verify [YYYY-MM-DD]            print the check for a day's claims (exit 1 if any fail); Sindri runs it before DONE
  status [YYYY-MM-DD]            print the manifest

Manifest: prospecting/sequence/daily-previews/<date>.json. Log: /tmp/daily-previews.log (launchd stdout).
"""
import fcntl, glob, json, os, re, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.expanduser("~/webblaze")
PUBLIC, DOCS = os.path.join(ROOT, "public"), os.path.join(ROOT, "docs")
PREVIEWS = os.path.join(ROOT, "prospecting", "sequence", "previews.json")
MDIR = os.path.join(ROOT, "prospecting", "sequence", "daily-previews")
TEAM = os.path.expanduser("~/claude-telegram-bot/team.py")
SLACK = os.path.expanduser("~/claude-telegram-bot/slack_cli.py")
PY = sys.executable or "/opt/homebrew/bin/python3"
SELF = os.path.abspath(__file__)
WANT = 2                      # previews per run
DEADLINE = 150 * 60           # first attempt: builds take ~15 min each, agent queue can be busy
RETRY_DEADLINE = 120 * 60
POLL = 60
ET = ZoneInfo("America/New_York")   # the Mac's own clock may be on another timezone
START_CUTOFF = 18             # ET hour: no first start and no more waiting for internet after this
CONFIRM = 90                  # the bridge logs "task <id> failed" within seconds when Slack is unreachable
QUEUE_AGAIN = 5 * 60
ALERT_EVERY, ALERT_FOR = 5 * 60, 24 * 3600
QUEUE = os.path.expanduser("~/agents/queue")
BRIDGE_LOG = os.path.expanduser("~/claude-telegram-bot/cc_bridge.log")
LIVE_WAIT = 10 * 60           # GitHub Pages can take a few minutes after a push

TASK = """DAILY PREVIEWS (automatic, Zayden 2026-12-08): build %(want)d new website previews today for sequence-pool leads. Pick targets with python3 ~/webblaze/scripts/nextq.py, BELOW the top 4, weak live sites only. Follow CLIENT-WORK LAW fully, run the law-8 self-check, then add each domain->slug to prospecting/sequence/previews.json yourself so it goes out. Do NOT ask Zayden.

HOW THIS RUN IS CHECKED (runner %(self)s, run %(day)s):
1. Run every preview-builder agent in the FOREGROUND (run_in_background=false; put both Agent calls in ONE message so they run in parallel). Background agents die when your turn ends: that is how 12-08's builds were lost.
2. After each preview is deployed and live, record it: python3 %(self)s claim <domain> <slug>
3. When you are done (or can't reach %(want)d), run: python3 %(self)s finish   (or: finish --blocked "exact reason"). If it prints NOT FINISHED, fix what it lists and run it again before you end your turn.
4. Before you report, run: python3 %(self)s verify   and paste its output. Report a preview as built ONLY if verify says PASS for it.
The runner re-checks every claim on disk + live and alerts head if anything is missing."""

RETRY = """DAILY PREVIEWS RETRY (runner %(self)s, run %(day)s). The first attempt did not verify:
%(problems)s

Fix it now, in this turn: rebuild/deploy whatever is missing (preview-builder agents in the FOREGROUND only, run_in_background=false), or build the missing previews from nextq if none were claimed. Same CLIENT-WORK LAW + law-8 check, add domain->slug to previews.json. Then: python3 %(self)s claim <domain> <slug> for each, python3 %(self)s finish (or finish --blocked "reason"), python3 %(self)s verify, and paste the verify output. This is the only retry: if it still fails, head gets an alert."""


def log(msg):
    print("%s %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def mpath(day):
    return os.path.join(MDIR, "%s.json" % day)


def load(day):
    try:
        return json.load(open(mpath(day)))
    except FileNotFoundError:
        return {"day": day, "claims": [], "attempts": [], "finished": None, "blocked": None, "result": None}


def save(m):
    os.makedirs(MDIR, exist_ok=True)
    tmp = mpath(m["day"]) + ".tmp"
    json.dump(m, open(tmp, "w"), indent=1)
    os.replace(tmp, mpath(m["day"]))


def today():
    return et_now().strftime("%Y-%m-%d")   # ET, so a claim after midnight in Europe still lands in the run's manifest


def et_now():
    return datetime.fromtimestamp(time.time(), ET)


def nap(secs):
    """Sleep by the wall clock: a plain sleep stands still while the Mac is asleep."""
    end = time.time() + secs
    while time.time() < end:
        time.sleep(max(0.05, min(POLL, end - time.time())))


def net_ok():
    """Slack is what the bridge needs, so Slack is what we test (public endpoint, no token)."""
    try:
        return bool(json.load(urllib.request.urlopen("https://slack.com/api/api.test", timeout=15)).get("ok"))
    except (OSError, ValueError):
        return False


def wait_net(day):
    """True once Slack answers. False when it is still down at 18:00 ET of `day`. Always tests at least once."""
    told = False
    while not net_ok():
        if past_cutoff(day):
            log("still no internet at the %d:00 ET cutoff, giving up" % START_CUTOFF); return False
        if not told:
            log("no internet (slack.com unreachable): waiting, checking every %d s until %d:00 ET" % (POLL, START_CUTOFF)); told = True
        nap(POLL)
    if told:
        log("internet is back")
    return True


def past_cutoff(day):
    t = et_now()
    return t.strftime("%Y-%m-%d") != day or t.hour >= START_CUTOFF


def lock(name):
    """Exclusive lock for as long as the returned file stays open (freed by itself if the process dies), else None."""
    os.makedirs(MDIR, exist_ok=True)
    f = open(os.path.join(MDIR, name), "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB); return f
    except BlockingIOError:
        f.close(); return None


def http_ok(url):
    try:
        req = urllib.request.Request(url + ("&" if "?" in url else "?") + "v=%d" % time.time(), method="HEAD",
                                     headers={"User-Agent": "Mozilla/5.0 (daily-previews check)"})
        return urllib.request.urlopen(req, timeout=20).status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def check(domain, slug, wait_live=0, live=True):
    """List of problems for one claimed preview ([] = PASS). live=False skips the two webblaze.io requests."""
    probs = []
    if not slug or "/" in slug or slug.startswith("."):
        return ["bad slug %r" % slug]
    if not os.path.isfile(os.path.join(PUBLIC, slug, "index.html")):
        probs.append("public/%s/index.html missing" % slug)
    if not os.path.isfile(os.path.join(DOCS, slug, "index.html")):
        probs.append("docs/%s/index.html missing (not deployed)" % slug)
    if not os.path.isfile(os.path.join(PUBLIC, slug, "email-preview.jpg")):
        probs.append("public/%s/email-preview.jpg missing (the email would go out WITHOUT the preview)" % slug)
    url = "https://webblaze.io/%s/" % slug
    end = time.time() + wait_live
    page = img = not live
    while live:
        page, img = http_ok(url), http_ok(url + "email-preview.jpg")
        if (page and img) or time.time() >= end:
            break
        time.sleep(30)
    if not page:
        probs.append("%s is not 200" % url)
    if not img:
        probs.append("%semail-preview.jpg is not 200" % url)
    try:
        pv = json.load(open(PREVIEWS))
    except Exception as e:
        pv = {}; probs.append("previews.json unreadable: %s" % e)
    if pv.get(domain) != slug:
        probs.append("%s -> %s not in previews.json" % (domain, slug))
    return probs


def verify(m, wait_live=0, live=True):
    """(ok, lines, problems) for a manifest."""
    lines, problems, passed = [], [], 0
    for c in m["claims"]:
        p = check(c["domain"], c["slug"], wait_live, live)
        if p:
            problems.append("- %s (%s): %s" % (c["domain"], c["slug"], "; ".join(p)))
            lines.append("FAIL %s https://webblaze.io/%s/ : %s" % (c["domain"], c["slug"], "; ".join(p)))
        else:
            passed += 1
            lines.append("PASS %s https://webblaze.io/%s/" % (c["domain"], c["slug"]))
    if not m.get("finished"):
        problems.append("- the run never called `finish` (session died or still running at the deadline)")
    if passed < WANT and not m.get("blocked"):
        problems.append("- only %d of %d previews verified and no BLOCKED reason was given" % (passed, WANT))
    # folders started today that nobody claimed = half-finished builds
    start = m.get("started_ts") or 0
    claimed = {c["slug"] for c in m["claims"]}
    for d in sorted(os.listdir(PUBLIC)) if start else []:
        p = os.path.join(PUBLIC, d)
        if os.path.isdir(p) and d not in claimed and os.stat(p).st_birthtime >= start:
            problems.append("- public/%s/ was created during this run but never claimed (unfinished build?)" % d)
            lines.append("UNCLAIMED public/%s/" % d)
    if m.get("blocked"):
        lines.append("BLOCKED: %s" % m["blocked"])
    return (not problems), lines, problems


def ask(agent, text, env):
    """team.py ask -> {"id", "pos"} or None. This only drops a file in the queue: see fate() for what became of it."""
    pos = os.path.getsize(BRIDGE_LOG) if os.path.exists(BRIDGE_LOG) else 0
    r = subprocess.run([PY, TEAM, "ask", agent, text], capture_output=True, text=True, env=env)
    out = r.stdout.strip() or r.stderr.strip()
    log("queue %s: %s" % (agent, out[:300]))
    tid = re.search(r"queued task (\S+) for %s\b" % re.escape(agent), out)
    return {"id": tid.group(1), "pos": pos, "ts": time.time()} if r.returncode == 0 and tid else None


def fate(t):
    """asked = the agent got it | failed = the bridge dropped it before the agent saw it | queued = bridge has not taken it | taken"""
    try:
        with open(BRIDGE_LOG, errors="replace") as f:
            f.seek(t["pos"] if os.path.getsize(BRIDGE_LOG) >= t["pos"] else 0); txt = f.read()
    except OSError:
        txt = ""
    tid = re.escape(t["id"])
    if re.search(r"ASK: .*\(%s\)" % tid, txt):
        return "asked"
    if re.search(r"task %s failed|dropped (task )?%s\b" % (tid, tid), txt):
        return "failed"
    return "queued" if os.path.exists(os.path.join(QUEUE, t["id"] + ".json")) else "taken"


def queue_webdev(text, day):
    """Queue + wait for the bridge to really take it. None = it never reached webdev."""
    env = {k: v for k, v in os.environ.items() if k != "AGENT_KEY"}   # script -> arrives from "head" (automated)
    env["TEAM_JOB"] = "daily-previews"   # head-approved standing job: team.py uses the pre-approved header, not the "get head's word" one
    t = ask("webdev", text, env)
    taken = None
    while t:
        st = fate(t)
        if st == "asked":
            return t
        if st == "failed":
            log("task %s never reached webdev (the bridge could not post it)" % t["id"]); return None
        if st == "taken":
            taken = taken or time.time()
            if time.time() - taken >= CONFIRM:
                return t
        elif past_cutoff(day) and time.time() - t["ts"] >= CONFIRM:   # bridge down: take our own file back, so it can't run tomorrow
            try:
                os.rename(os.path.join(QUEUE, t["id"] + ".json"), os.path.join(QUEUE, t["id"] + ".withdrawn"))
                log("the bridge never picked up task %s, withdrawn" % t["id"]); return None
            except FileNotFoundError:
                pass
        nap(5)
    return None


def alert(text):
    """Loud: head gets a task + #web-dev gets a post. A separate process keeps trying until each got through once."""
    stamp = "Happened at %s ET (%s on the Mac)." % (et_now().strftime("%Y-%m-%d %H:%M"), datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    text = "%s\n%s" % (text, stamp)
    log("ALERT: " + text.replace("\n", " | "))
    d = os.path.join(MDIR, "alerts"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "%d.json" % (time.time() * 1000))
    asave(p, {"text": text, "stamp": stamp, "ts": time.time(), "head": None, "slack": None, "task": None, "slack_tried": False})
    start_alert(p)


def asave(p, a):
    json.dump(a, open(p + ".tmp", "w"), indent=1); os.replace(p + ".tmp", p)


def start_alert(p):
    subprocess.Popen([PY, SELF, "_alert", p], stdin=subprocess.DEVNULL, start_new_session=True)


def resume_alerts():
    """Alerts whose sender died (reboot) before they got through."""
    for p in glob.glob(os.path.join(MDIR, "alerts", "*.json")):
        try: a = json.load(open(p))
        except ValueError: continue
        if not (a["head"] and a["slack"]) and time.time() - a["ts"] < ALERT_FOR:
            start_alert(p)


def cmd_alert(p):
    lk = lock("alerts/" + os.path.basename(p) + ".lock")
    if not lk:
        return 0   # already being sent
    a = json.load(open(p))
    while True:
        if not a["head"]:   # only an explicit failure sends it again: a busy head must not get it twice
            st = fate(a["task"]) if a["task"] else "failed"
            if st == "asked":
                a["head"] = time.time(); log("alert reached head")
            elif st == "failed" and net_ok():
                a["task"] = ask("head", a["text"], dict(os.environ, AGENT_KEY="webdev"))   # team.py refuses script->head ("that's you"); send as Sindri
            asave(p, a)
        if not a["slack"]:
            seen = a["slack_tried"] and already_posted(a["stamp"])   # a lost reply can hide a post that did land
            if a["slack_tried"] and seen is None:
                pass   # Slack can't be read: try again later
            else:
                a["slack_tried"] = True; asave(p, a)
                if seen or post(a["text"]):
                    a["slack"] = time.time()
            asave(p, a)
        if a["head"] and a["slack"]:
            return 0
        if time.time() - a["ts"] >= ALERT_FOR:
            log("alert NOT delivered after 24 h: head=%s slack=%s" % (bool(a["head"]), bool(a["slack"]))); return 1
        nap(ALERT_EVERY)


def already_posted(stamp):
    r = subprocess.run([PY, SLACK, "read", "#web-dev", "50"], capture_output=True, text=True)
    return (stamp in r.stdout) if r.returncode == 0 else None


def post(text):
    r = subprocess.run([PY, SLACK, "send", "#web-dev", text, "--as", "webdev"], capture_output=True, text=True)
    log("slack #web-dev: rc=%d %s" % (r.returncode, (r.stdout or r.stderr).strip()[-200:]))
    return r.returncode == 0


def wait_finish(day, since, deadline, t):
    """The manifest once `finish` was called or time is up. None = the task was dropped before webdev ever saw it."""
    end = time.time() + deadline
    while time.time() < end:
        m = load(day)
        if m.get("finished") and m["finished_ts"] >= since:
            return m
        if fate(t) == "failed":
            return None
        nap(POLL)
    return load(day)


def cmd_run():
    lk = lock(".run.lock")   # held until this process ends, also while it waits for internet
    if not lk:
        log("a daily-previews run is already in progress (running or waiting for internet), not starting a second one"); return 0
    resume_alerts()
    day = today()
    m = load(day)
    if m.get("started_ts") and not m.get("result") and time.time() - m["started_ts"] < DEADLINE + RETRY_DEADLINE + 3600:
        log("run for %s already in progress (started %s), not starting a second one" % (day, m.get("started")))
        return 0
    began = time.time()
    online = wait_net(day)
    if not online or past_cutoff(day):
        why = "no internet" if not online else "it was past %d:00 ET before the run could start" % START_CUTOFF
        return give_up(day, "SKIPPED: " + why, ["- nothing was queued, 0 previews built by this run"], "SKIPPED: " + why)
    m = load(day)
    m.update(day=day, started=datetime.now().isoformat(timespec="seconds"), started_ts=time.time(),
             claims=[c for c in m["claims"] if datetime.fromisoformat(c["at"]).timestamp() >= began],   # built by hand during the wait
             attempts=[], finished=None, finished_ts=None, blocked=None, result=None)
    save(m)
    problems = []
    for attempt in (1, 2):
        undelivered = lambda: give_up(day, "FAIL", problems + ["- attempt %d could not be delivered to webdev (no internet or the bridge was down) by %d:00 ET" % (attempt, START_CUTOFF)],
                                      "FAILED on attempt %d" % attempt)
        while True:
            if not wait_net(day):
                return undelivered()
            m = load(day); m.update(finished=None, finished_ts=None); save(m)   # each attempt must call finish itself
            since = time.time()
            text = TASK % dict(want=WANT, self=SELF, day=day) if attempt == 1 else RETRY % dict(self=SELF, day=day, problems="\n".join(problems))
            t = queue_webdev(text, day)
            if t:
                m = load(day)
                m["attempts"].append({"n": attempt, "queued": datetime.now().isoformat(timespec="seconds"), "queued_ok": True, "task": t["id"]}); save(m)
                m = wait_finish(day, since, DEADLINE if attempt == 1 else RETRY_DEADLINE, t)
                if m is not None:
                    break
                m = load(day); m["attempts"].pop(); save(m)
                log("task %s was dropped before webdev saw it: not counted as attempt %d" % (t["id"], attempt))
            if past_cutoff(day):
                return undelivered()
            nap(QUEUE_AGAIN)
        ok, lines, problems = verify(m, wait_live=LIVE_WAIT)
        for l in lines:
            log("attempt %d: %s" % (attempt, l))
        if ok:
            m = load(day); m["result"] = "PASS (attempt %d)" % attempt; save(m)
            built = [l[5:] for l in lines if l.startswith("PASS ")]
            post("Daily previews %s: verified %d built + live + in previews.json%s\n%s" % (
                day, len(built), " (after 1 retry)" if attempt == 2 else "",
                "\n".join(built) + ("\nBLOCKED: " + m["blocked"] if m.get("blocked") else "")))
            return 0
        log("attempt %d FAILED verification:\n%s" % (attempt, "\n".join(problems)))
    return give_up(day, "FAIL", problems, "FAILED after 1 retry")


def give_up(day, result, problems, headline):
    m = load(day); m["result"] = result; m["problems"] = problems; save(m)
    alert("DAILY PREVIEWS %s %s (runner %s). Problems:\n%s\nManifest: %s. Log: /tmp/daily-previews.log"
          % (day, headline, SELF, "\n".join(problems), mpath(day)))
    return 1


def main(a):
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); return 0
    cmd = a[0]
    if cmd == "run":
        return cmd_run()
    if cmd == "_alert":
        return cmd_alert(a[1])
    if cmd == "claim":
        if len(a) != 3:
            sys.exit("usage: claim <domain> <slug>")
        domain, slug = a[1].lower().strip(), a[2].strip().strip("/")
        m = load(today())
        m["claims"] = [c for c in m["claims"] if c["slug"] != slug] + [{"domain": domain, "slug": slug, "at": datetime.now().isoformat(timespec="seconds")}]
        save(m)
        p = check(domain, slug)
        print("claimed %s -> %s; check now: %s" % (domain, slug, "PASS" if not p else "FAIL: " + "; ".join(p)))
        return 0
    if cmd == "finish":
        m = load(today())
        if "--blocked" in a:
            i = a.index("--blocked"); m["blocked"] = " ".join(a[i + 1:]).strip() or "no reason given"
        m["finished"], m["finished_ts"] = datetime.now().isoformat(timespec="seconds"), time.time()
        # Not closed while something is missing (12-31: finish ran before email-preview.jpg existed and burned the retry).
        # A page that is only not live yet is fine: the runner waits LIVE_WAIT for GitHub Pages.
        ok, lines, problems = verify(m, live=False)
        if not ok and "--blocked" not in a:
            print("\n".join(["NOT FINISHED, the run is still open. Fix this, then run finish again (or finish --blocked \"exact reason\"):"] + problems))
            return 1
        save(m)
        ok, lines, problems = verify(m)
        print("\n".join(lines + (["OK"] if ok else ["PROBLEMS:"] + problems)))
        return 0
    if cmd == "verify":
        m = load(a[1] if len(a) > 1 else today())
        ok, lines, problems = verify(m)
        print("\n".join(lines + (["OK"] if ok else ["PROBLEMS:"] + problems)))
        return 0 if ok else 1
    if cmd == "status":
        print(json.dumps(load(a[1] if len(a) > 1 else today()), indent=1)); return 0
    sys.exit("unknown command %s (see --help)" % cmd)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
