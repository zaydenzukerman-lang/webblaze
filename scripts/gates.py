#!/usr/bin/env python3
"""All pre-ship checks for a preview in one command. Changes nothing on the site.

Usage: python3 ~/webblaze/scripts/gates.py <slug> [more...]        run everything on docs/<slug>, save the result
       ... <slug> --only lawcheck,telcheck                         run only these, keep the other saved results
       ... <slug> --accept slopcheck "their own logo font"         a human looked: this FAIL is fine, and why (saved with the result)
       ... <slug> --status                                         instant: is there a saved PASS for the files as they are now?
       ... <slug> --fresh                                          redo everything. Normally a gate that already passed on the same
                                                                   files is skipped, so after a cut-off run just start it again
Exit: 0 = PASS, 1 = a gate FAILED, 2 = something was NOT CHECKED (crash, time cap, tool missing). Not checked is never a pass.

The result sits in _w/gates/<slug>.json with a fingerprint of every file in docs/<slug>: change one file and it is stale.
So a caller (daily_previews.py finish) only needs status(slug): no browser, no waiting.
WARN gates never block: they depend on other people's servers or need a human read.
"""
import functools, hashlib, http.server, json, os, re, signal, socketserver, subprocess, sys, threading, time

ROOT = os.path.expanduser("~/webblaze")
DOCS, SCRIPTS, OUT = ROOT + "/docs", ROOT + "/scripts", ROOT + "/_w/gates"
CAP = 480          # seconds per gate before it counts as NOT CHECKED
SLOP_ALL = 15      # more pages than this: design score on the homepage only
RAW = ("import sys,os;sys.path.insert(0,%r);import factcheck as F\n"
       "b=sys.argv[1];o={os.path.relpath(os.path.join(d,f),b):open(os.path.join(d,f),encoding='utf-8').read() for d,_,fs in os.walk(b) for f in fs if f.endswith('.html')}\n"
       "assert o;c=F.compare({},o)[2]\n"
       "for r,x in sorted(c.items()): print('FAIL raw code shown as text on',r,x)\n"
       "print(len(o),'files read,',len(c),'with raw code');sys.exit(bool(c))") % SCRIPTS

# name, blocks?, arguments. {s} slug, {d} docs/<slug>, {b} local web address. Fast ones first, one at a time: the Mac is busy.
GATES = [
    ("lawcheck", 1, ["lawcheck.py", "{d}"]),
    ("linkcheck", 1, ["linkcheck.py", "{d}"]),
    ("echocheck", 1, ["echocheck.py", "{s}"]),
    ("telcheck", 1, ["telcheck.py", "{s}"]),
    ("footeryear", 1, ["footeryear.py", "--check", "{s}"]),
    ("specrules", 1, ["specrules.py", "{s}", "--check"]),
    ("viewtrans", 1, ["viewtrans.py", "{s}", "--check"]),
    ("ogcard", 1, ["ogcard.py", "{s}", "--check"]),
    ("rawcode", 1, ["-c", RAW, "{d}"]),
    ("a11y", 1, ["a11ycheck.py", "{d}"]),
    ("a11y-phone", 1, ["a11ycheck.py", "{d}", "--mobile"]),
    ("perfcheck", 1, ["perfcheck.py", "{d}", "--pages", "--scroll"]),
    ("formcheck", 1, ["formcheck.py", "{s}"]),
    ("slopcheck", 1, ["slopcheck.py", "{s}", "--all", "--base={b}"]),
    ("wrapflip", 0, ["wrapflip.py", "{s}"]),
    ("extlinks", 0, ["extlinks.py", "{s}"]),
]
NAMES = [g[0] for g in GATES]


def fingerprint(slug):
    h, base, n = hashlib.sha256(), os.path.join(DOCS, slug), 0
    for d, ds, fs in os.walk(base):
        ds.sort()
        for f in sorted(fs):
            if f == ".DS_Store": continue
            p = os.path.join(d, f); n += 1
            h.update(os.path.relpath(p, base).encode() + b"\0" + hashlib.sha256(open(p, "rb").read()).digest())
    return h.hexdigest() if n else None


def saved(slug):
    try: return json.load(open("%s/%s.json" % (OUT, slug)))
    except (OSError, ValueError): return {}


def save(slug, r):
    os.makedirs(OUT, exist_ok=True); p = "%s/%s.json" % (OUT, slug)
    json.dump(r, open(p + ".tmp", "w"), indent=1); os.replace(p + ".tmp", p)


def problems(r):
    """[(gate, state)] that stop a PASS."""
    out = []
    for n, blocks, _ in GATES:
        g = r.get("gates", {}).get(n)
        st = g["state"] if g else "NOT CHECKED"
        if blocks and st != "PASS" and not (st == "FAIL" and n in r.get("accepted", {})): out.append((n, st))
    return out


def status(slug):
    """(ok, one line). ok only if every blocking gate passed on exactly the files that are in docs/<slug> now."""
    fp, r = fingerprint(slug), saved(slug)
    if not fp: return False, "no docs/%s" % slug
    if not r: return False, "gates.py was never run on %s" % slug
    if r["files"] != fp: return False, "%s changed after its checks: run gates.py again" % slug
    bad = problems(r)
    return not bad, "; ".join("%s %s" % b for b in bad) or "all checks passed " + r["at"]


def run(args, cap):
    """(exit code or None for the time cap, output). Kills the whole group, so no browser is left behind."""
    p = subprocess.Popen([sys.executable] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         text=True, errors="replace", cwd=ROOT, start_new_session=True)
    try: out, _ = p.communicate(timeout=cap); return p.returncode, out
    except subprocess.TimeoutExpired:
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        return None, p.communicate()[0] or ""


def judge(rc, out):
    found = re.search(r"^\s*(FAIL|MISSING)\b", out, re.M)
    if rc is None: return "NOT CHECKED", "stopped at the time cap"
    # exit 0 = the checker itself got to its end (a helper thread may still have complained); with a finding it is a real FAIL
    if rc and not found and "Traceback (most recent call last)" in out: return "NOT CHECKED", "crashed: " + out.strip().splitlines()[-1][:160]
    if re.search(r"^ERR ", out, re.M) and not found: return "NOT CHECKED", re.search(r"^ERR .*", out, re.M)[0][:160]
    if rc not in (0, 1) or not out.strip(): return "NOT CHECKED", "exit %s: %s" % (rc, out.strip()[-160:])
    lines = out.strip().splitlines()
    return ("PASS" if rc == 0 else "FAIL"), next((l for l in lines if l.startswith("== ")), lines[-1])[:160]


def serve():
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    class S(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
    s = S(("127.0.0.1", 0), functools.partial(Q, directory=DOCS)); threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def toolhash(args):
    """A checker that was edited since has to run again."""
    f = os.path.join(SCRIPTS, "factcheck.py" if args[0] == "-c" else args[0])
    return hashlib.sha256(open(f, "rb").read()).hexdigest()[:12] if os.path.exists(f) else None


def check(slug, only=None, cap=CAP, fresh=False):
    fp = fingerprint(slug)
    if not fp or not os.path.isfile("%s/%s/index.html" % (DOCS, slug)):
        print("NOT CHECKED %s: no docs/%s/index.html" % (slug, slug)); return 2
    r = saved(slug)
    if r.get("files") != fp: r = {"files": fp, "gates": {}, "accepted": {}}   # new files: old results and old OKs are void
    pages = sum(f == "index.html" for _, _, fs in os.walk("%s/%s" % (DOCS, slug)) for f in fs)
    srv = serve(); fill = dict(s=slug, d="%s/%s" % (DOCS, slug), b="http://127.0.0.1:%d/" % srv.server_address[1])
    print("== %s (%d pages)" % (slug, pages), flush=True)
    for name, blocks, args in GATES:
        if only and name not in only: continue
        th, old = toolhash(args), r["gates"].get(name, {})
        if blocks and not fresh and old.get("state") == "PASS" and th and old.get("tool") == th:
            print("  %-11s %-11s  --   already passed on these files" % ("PASS", name), flush=True); continue
        t = time.time()
        a = [x if x == RAW else x.format(**fill) for x in args]
        if name == "slopcheck" and pages > SLOP_ALL: a.remove("--all")
        if a[0] != "-c": a[0] = os.path.join(SCRIPTS, a[0])
        for _ in range(2):   # a crash under load gets one more try; a real FAIL or the time cap does not
            rc, out = run(a, cap); st, note = judge(rc, out)
            if st != "NOT CHECKED" or rc is None: break
        if name == "slopcheck" and pages > SLOP_ALL: note += " [homepage only]"
        full = "%s/%s.%s.txt" % (OUT, slug, name)   # whole output of anything that did not pass
        if st != "PASS": os.makedirs(OUT, exist_ok=True); open(full, "w").write(out)
        elif os.path.exists(full): os.remove(full)
        r["gates"][name] = {"state": st, "note": note, "secs": round(time.time() - t), "tool": th}
        r["at"] = time.strftime("%Y-%m-%d %H:%M"); save(slug, r)   # after each one: an interrupted run keeps what it has
        shown = st if blocks or st == "PASS" else "WARN"
        if shown == "FAIL" and name in r["accepted"]: shown = "ACCEPTED"
        print("  %-11s %-11s %4ds  %s" % (shown, name, time.time() - t, r["accepted"].get(name, note) if shown == "ACCEPTED" else note), flush=True)
        if st == "FAIL":
            for l in [l for l in out.splitlines() if re.search(r"FAIL|MISSING|BROKEN|DEAD|->", l)][:8]: print("      | " + l.strip()[:200])
    srv.shutdown()
    if fingerprint(slug) != fp:
        print("NOT CHECKED %s: files changed while the checks ran, run it again" % slug); return 2
    bad = problems(r)
    print("%s %s%s" % ("PASS" if not bad else "FAIL" if any(s == "FAIL" for _, s in bad) else "NOT CHECKED", slug,
                       ": " + ", ".join("%s %s" % b for b in bad) if bad else ""), flush=True)
    return 0 if not bad else 1 if any(s == "FAIL" for _, s in bad) else 2


def main(a):
    only, fresh = None, "--fresh" in a
    a = [x for x in a if x != "--fresh"]
    if "--only" in a:
        i = a.index("--only"); only = a[i + 1].split(","); del a[i:i + 2]
        if set(only) - set(NAMES): print("unknown gate, use: " + ", ".join(NAMES)); return 2
    if "--accept" in a:
        i = a.index("--accept"); gate, why = (a[i + 1:i + 3] + ["", ""])[:2]; del a[i:i + 3]
        r = saved(a[0]) if len(a) == 1 else {}
        if gate not in NAMES or len(why) < 8 or not r or r["files"] != fingerprint(a[0]) or r["gates"].get(gate, {}).get("state") != "FAIL":
            print("--accept needs one slug, a gate that FAILED on the current files, and a reason"); return 2
        r["accepted"][gate] = why; save(a[0], r); a.append("--status")
    st = "--status" in a; slugs = [os.path.basename(x.rstrip("/")) for x in a if not x.startswith("--")]
    if not slugs or [x for x in a if x.startswith("--") and x != "--status"]: print(__doc__); return 2
    if st:
        res = [status(s) for s in slugs]
        for s, (ok, line) in zip(slugs, res): print("%s %s: %s" % ("PASS" if ok else "NOT OK", s, line))
        return 0 if all(ok for ok, _ in res) else 1
    return max(check(s, only, fresh=fresh) for s in slugs)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
