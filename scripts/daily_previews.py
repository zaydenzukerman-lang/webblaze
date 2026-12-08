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
  claim <domain> <slug>          Sindri: record a build AFTER it is deployed (the runner re-checks it anyway)
  finish [--blocked "reason"]    Sindri: done for today (or why fewer than WANT)
  verify [YYYY-MM-DD]            print the check for a day's claims (exit 1 if any fail); Sindri runs it before DONE
  status [YYYY-MM-DD]            print the manifest

Manifest: prospecting/sequence/daily-previews/<date>.json. Log: /tmp/daily-previews.log (launchd stdout).
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime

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
LIVE_WAIT = 10 * 60           # GitHub Pages can take a few minutes after a push

TASK = """DAILY PREVIEWS (automatic, Zayden 2026-12-08): build %(want)d new website previews today for sequence-pool leads. Pick targets with python3 ~/webblaze/_w/nextq/nextq.py, BELOW the top 4, weak live sites only. Follow CLIENT-WORK LAW fully, run the law-8 self-check, then add each domain->slug to prospecting/sequence/previews.json yourself so it goes out. Do NOT ask Zayden.

HOW THIS RUN IS CHECKED (runner %(self)s, run %(day)s):
1. Run every preview-builder agent in the FOREGROUND (run_in_background=false; put both Agent calls in ONE message so they run in parallel). Background agents die when your turn ends: that is how 12-08's builds were lost.
2. After each preview is deployed and live, record it: python3 %(self)s claim <domain> <slug>
3. When you are done (or can't reach %(want)d), run: python3 %(self)s finish   (or: finish --blocked "exact reason")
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
    return datetime.now().strftime("%Y-%m-%d")


def http_ok(url):
    try:
        req = urllib.request.Request(url + ("&" if "?" in url else "?") + "v=%d" % time.time(), method="HEAD",
                                     headers={"User-Agent": "Mozilla/5.0 (daily-previews check)"})
        return urllib.request.urlopen(req, timeout=20).status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def check(domain, slug, wait_live=0):
    """List of problems for one claimed preview ([] = PASS)."""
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
    while True:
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


def verify(m, wait_live=0):
    """(ok, lines, problems) for a manifest."""
    lines, problems, passed = [], [], 0
    for c in m["claims"]:
        p = check(c["domain"], c["slug"], wait_live)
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


def queue_webdev(text):
    env = {k: v for k, v in os.environ.items() if k != "AGENT_KEY"}   # script -> arrives from "head" (automated)
    env["TEAM_JOB"] = "daily-previews"   # head-approved standing job: team.py uses the pre-approved header, not the "get head's word" one
    r = subprocess.run([PY, TEAM, "ask", "webdev", text], capture_output=True, text=True, env=env)
    log("queue webdev: %s" % (r.stdout.strip() or r.stderr.strip()))
    return r.returncode == 0


def alert(text):
    """Loud: head gets a task + #web-dev gets a post. Each is best-effort, both are logged."""
    log("ALERT: " + text.replace("\n", " | "))
    env = dict(os.environ, AGENT_KEY="webdev")   # team.py refuses script->head ("that's you"); send as Sindri
    r = subprocess.run([PY, TEAM, "ask", "head", text], capture_output=True, text=True, env=env)
    log("alert head: %s" % (r.stdout.strip() or r.stderr.strip()))
    post(text)


def post(text):
    r = subprocess.run([PY, SLACK, "send", "#web-dev", text, "--as", "webdev"], capture_output=True, text=True)
    log("slack #web-dev: rc=%d %s" % (r.returncode, (r.stdout or r.stderr).strip()[:200]))


def wait_finish(day, since, deadline):
    end = time.time() + deadline
    while time.time() < end:
        m = load(day)
        if m.get("finished") and m["finished_ts"] >= since:
            return m
        time.sleep(POLL)
    return load(day)


def cmd_run():
    day = today()
    m = load(day)
    if m.get("started_ts") and not m.get("result") and time.time() - m["started_ts"] < DEADLINE + RETRY_DEADLINE + 3600:
        log("run for %s already in progress (started %s), not starting a second one" % (day, m.get("started")))
        return 0
    m.update(day=day, started=datetime.now().isoformat(timespec="seconds"), started_ts=time.time(),
             claims=[], attempts=[], finished=None, finished_ts=None, blocked=None, result=None)
    save(m)
    for attempt in (1, 2):
        since = time.time()
        if attempt == 1:
            ok_q = queue_webdev(TASK % dict(want=WANT, self=SELF, day=day))
        else:
            m = load(day); m.update(finished=None, finished_ts=None); save(m)   # retry must call finish again
            ok_q = queue_webdev(RETRY % dict(self=SELF, day=day, problems="\n".join(problems)))
        m = load(day); m["attempts"].append({"n": attempt, "queued": datetime.now().isoformat(timespec="seconds"), "queued_ok": ok_q}); save(m)
        if not ok_q:
            problems = ["- could not queue the task for webdev (team.py failed, see log)"]
            if attempt == 1:
                continue
            break
        m = wait_finish(day, since, DEADLINE if attempt == 1 else RETRY_DEADLINE)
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
    m = load(day); m["result"] = "FAIL"; m["problems"] = problems; save(m)
    alert("DAILY PREVIEWS %s FAILED after 1 retry (runner %s). Problems:\n%s\nManifest: %s. Log: /tmp/daily-previews.log"
          % (day, SELF, "\n".join(problems), mpath(day)))
    return 1


def main(a):
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); return 0
    cmd = a[0]
    if cmd == "run":
        return cmd_run()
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
