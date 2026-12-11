"""Offline test for sequence.recheck_rank() strike rules (12-11, head 1211-151716-4369).
Only real lead verdicts (LeadMiss: town not placed / listing not in the loaded results) count toward RECHECK_TRIES.
Network/browser errors, captcha and 0-row pages retry with no strike; 3 send days of those in a row -> one STUCK log line, never a drop.
Stubs maps_rank/seo_instantly, fakes log + clock; touches no files (md5-checked)."""
import sys, os, types, hashlib, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.chdir(HERE)
watch = ["sequence/leads.json", "seo/leads.json", "sequence/sequence.log"]
md5 = lambda: {p: hashlib.md5(open(p, "rb").read()).hexdigest() for p in watch if os.path.exists(p)}
before = md5()
mr = types.ModuleType("maps_rank"); si = types.ModuleType("seo_instantly"); si.MAX_POS = 20
sys.modules["maps_rank"] = mr; sys.modules["seo_instantly"] = si
mr.city_from_query = lambda q: "Palm Beach Gardens"; mr.city_centre = lambda c: (26.8, -80.1) if c else None
mr.find = lambda rows, key: next((r for r in rows if r.get("domain") == key), None)
import sequence as S
LOGS = []; S.log = LOGS.append
_sleep, _strf = time.sleep, time.strftime
DAY = ["2026-12-14"]
time.sleep = lambda s: None
time.strftime = lambda f, t=None: DAY[0] if (t is None and f == "%Y-%m-%d") else (_strf(f) if t is None else _strf(f, t))
def mode(kind):
    def s(q, a, b):
        if kind == "dns": raise Exception("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://www.google.com/maps/...\nCall log: ...")
        if kind == "captcha": return {"rows": [], "blocked": True}
        if kind == "empty": return {"rows": [], "blocked": False}
        rows = [{"pos": i, "name": "x%d" % i, "domain": ("t.com" if (kind == "hit" and i == 9) else "o%d.com" % i)} for i in range(1, 21)]
        return {"rows": rows, "blocked": False}
    return s
lead = lambda: {"domain": "t.com", "query": "probate attorney Palm Beach Gardens, FL", "pos": 12, "status": "approved", "rank_recheck": True, "rank_recheck_fails": 2}
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: fails.append(name)
try:
    for kind, exp in [("dns", ("approved", 2)), ("captcha", ("approved", 2)), ("empty", ("approved", 2)), ("miss", ("skipped", 3))]:
        mr.search = mode(kind); x = lead(); r = S.recheck_rank(x)
        check("%s -> %s, fails %s" % (kind, exp[0], exp[1]), (r, x["status"], x.get("rank_recheck_fails")) == (False,) + exp)
    mr.search = mode("hit"); x = lead(); x["rank_recheck_netdays"] = ["2026-12-11"]
    r = S.recheck_rank(x, dry=True)   # dry: the success path would rewrite seo/leads.json otherwise
    check("hit -> sent, strikes + netdays cleared", r and x["status"] == "approved" and "rank_recheck_fails" not in x and "rank_recheck_netdays" not in x and x["pos"] == 9)
    # streak: network skips on 3 different send days -> STUCK line, never dropped; same-day repeats don't count twice
    mr.search = mode("dns"); x = lead(); LOGS.clear()
    for d in ["2026-12-14", "2026-12-14", "2026-12-15", "2026-12-16"]:
        DAY[0] = d; S.recheck_rank(x)
    stuck = [l for l in LOGS if "RANK RECHECK STUCK" in l]
    check("3 send days of network skips -> 1 STUCK line, still approved, fails 2", len(stuck) == 1 and x["status"] == "approved" and x["rank_recheck_fails"] == 2 and x["rank_recheck_netdays"] == ["2026-12-14", "2026-12-15", "2026-12-16"])
    mr.search = mode("miss"); S.recheck_rank(x)
    check("a real verdict ends the streak", "rank_recheck_netdays" not in x and x["status"] == "skipped")
finally:
    time.sleep, time.strftime = _sleep, _strf
check("files unchanged (md5)", md5() == before)
print("ALL PASS" if not fails else "FAILED: %s" % fails); sys.exit(1 if fails else 0)
