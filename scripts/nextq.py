"""Next preview targets: sendable sequence-pool leads (not in sequence db, not sent, not opted out, live site not stale).
Usage: python3 ~/webblaze/scripts/nextq.py   -> lists previews.json status + top 12 targets. Daily previews pick BELOW the top 4."""
import sys, re, json, os
sys.path.insert(0, os.path.expanduser("~/webblaze/prospecting"))
import sequence as s
db = s.jload(s.DB, []); have = {x["domain"] for x in db}
sent = set(s.jload(s.LF_SENT, [])); pv = s.jload(s.PREVIEWS, {})
pool = sorted(s.jload(s.LF_LEADS, []), key=lambda L: (L["domain"] not in pv, -L["score"]))
print("pool", len(pool), "db", len(db), "previews", len(pv))
for d,slug in pv.items():
    r = next((x for x in db if x["domain"]==d), None)
    print(" PV", d, slug, "db-status:", r and r["status"], "steps:", r and len(r.get("steps",[])))
n=0
for L in pool:
    if L["domain"] in have or L["domain"] in sent or L.get("replied"): continue
    if re.search(s.SITE_SKIP_NICHE, (L.get("niche") or "").lower()): continue
    o = L.get("owner") or {}; to, fb = s.pick_to(o, L)
    if not to: continue
    if s.instantly_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue
    if s.optout_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue
    why = s.site_stale(L)
    if why: continue
    n+=1
    print(n, L["score"], L["domain"], "|", L.get("name"), "|", L.get("niche"), "|", L.get("city"), "|", to, "|", (L.get("problems") or [])[:3])
    if n>=12: break
