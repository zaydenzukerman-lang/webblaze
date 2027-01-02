#!/usr/bin/env python3
"""Mobile Lighthouse scores you can quote: fixed version, several runs, nothing cached.

usage: lhcheck.py <url> [<url> ...] [--runs 3] [--cpu 1|4] [--desktop]

Prints every run plus the median, the Lighthouse version, and how fast this machine was (benchmarkIndex).
  * Only compare scores that show the SAME version: newer versions often score the same page higher.
  * Lighthouse slows the CPU 4x to imitate a phone. A busy Mac is already slow, so 4x on top invents blocking time.
    BUSY = benchmarkIndex under 1000: re-run with --cpu 1, or when the Mac is quiet. Don't quote a BUSY score.
Exit 1 = a page could not be measured, or a result is BUSY. These are lab numbers, not real visitors (say "lab").
"""
import json, os, re, statistics, subprocess, sys, tempfile

VERSION = "13.9.1"   # change on purpose only, and then re-measure every number you still quote
CATS = ["performance", "accessibility", "best-practices", "seo"]
MET = {"LCP": "largest-contentful-paint", "TBT": "total-blocking-time", "CLS": "cumulative-layout-shift"}


def one(url, cpu, desktop):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "r.json")
        cmd = ["npx", "--yes", "lighthouse@" + VERSION, url, "--only-categories=" + ",".join(CATS), "--quiet",
               "--no-enable-error-reporting", "--chrome-flags=--headless=new", "--output=json", "--output-path=" + out]
        cmd += ["--preset=desktop"] if desktop else ["--throttling.cpuSlowdownMultiplier=%s" % cpu]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            r = json.load(open(out))
        except subprocess.TimeoutExpired:
            return None, "took over 240 s"
        except (OSError, ValueError):
            return None, (p.stderr.strip().splitlines() or ["no report written"])[-1][:200]
    return parse(r)


def parse(r):
    """Report -> (numbers, None) or (None, why). A missing score is an error, never a 0."""
    if r.get("runtimeError"): return None, r["runtimeError"].get("code", "runtime error")
    c = {k: (r.get("categories", {}).get(k) or {}).get("score") for k in CATS}
    if c["performance"] is None: return None, "no performance score in the report"
    a = r["audits"]
    res = {k: None if v is None else round(v * 100) for k, v in c.items()}
    res.update({k: a.get(v, {}).get("numericValue") for k, v in MET.items()})
    res["fails"] = sorted({x["id"] for k in CATS[1:] for x in r["categories"].get(k, {}).get("auditRefs", [])
                           if x["weight"] and a.get(x["id"], {}).get("score") is not None and a[x["id"]]["score"] < 1})
    res.update(version=r["lighthouseVersion"], bi=r["environment"]["benchmarkIndex"], final=r.get("finalDisplayedUrl", ""))
    return res, None


def main(a):
    def opt(n, d): return a[a.index(n) + 1] if n in a else d
    runs, cpu, desk = int(opt("--runs", 3)), opt("--cpu", "4"), "--desktop" in a
    skip = {a.index(n) + 1 for n in ("--runs", "--cpu") if n in a}
    urls = [x for i, x in enumerate(a) if not x.startswith("--") and i not in skip]
    if not urls: print(__doc__); return 2
    bad = 0
    for u in urls:
        u = u if re.match("https?://", u) else "https://" + u
        ok = []
        for i in range(runs):
            r, err = one(u, cpu, desk)
            if err: print("  run %d FAILED: %s" % (i + 1, err), flush=True); continue
            ok.append(r)
            print("  run %d: perf %d  LCP %.1fs  TBT %dms  CLS %.3f  (benchmarkIndex %d)" % (i + 1, r["performance"], r["LCP"] / 1000, r["TBT"], r["CLS"], r["bi"]), flush=True)
        if len(ok) < runs: bad = 1
        if not ok: print("NOT MEASURED %s" % u, flush=True); continue
        med = lambda k: statistics.median(x[k] for x in ok)
        busy = not desk and cpu != "1" and med("bi") < 1000; bad |= busy
        others = "  ".join("%s %s" % (k, "?" if any(x[k] is None for x in ok) else "%d" % med(k)) for k in CATS[1:])
        print("%s %s: perf %d (runs %s)  LCP %.1fs  %s | lighthouse %s, %s, cpu %sx, %d of %d runs" % (
            "BUSY" if busy else "OK  ", u, med("performance"), "/".join(str(x["performance"]) for x in ok), med("LCP") / 1000, others,
            ok[0]["version"], "desktop" if desk else "mobile", "1" if desk else cpu, len(ok), runs), flush=True)
        f = sorted({x for r in ok for x in r["fails"]})
        if f: print("     lost points on: " + ", ".join(f), flush=True)
        if ok[0]["final"].rstrip("/") != u.rstrip("/"): print("     measured after a redirect: " + ok[0]["final"], flush=True)
    return int(bad)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
