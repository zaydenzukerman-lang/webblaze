"""Next preview targets: sendable sequence-pool leads (not in sequence db, not sent, not opted out, live site not stale).
Usage: python3 ~/webblaze/scripts/nextq.py   -> lists previews.json status + top 12 targets (nextq.py 30 = top 30; built ones end with BUILT). Daily previews pick BELOW the top 4."""
import sys, re, json, os, time
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 12  # 12-10 head: nextq.py 30 for a deeper list
sys.path.insert(0, os.path.expanduser("~/webblaze/prospecting"))
import sequence as s, claim_check
try:
    sys.path.insert(0, os.path.join(os.path.dirname(s.__file__), "seo")); import chain_rules
except Exception:
    chain_rules = None
db = s.jload(s.DB, []); have = {x["domain"] for x in db}
sent = set(s.jload(s.LF_SENT, [])); pv = s.jload(s.PREVIEWS, {})
# 12-09 wb-4: same order as sequence.queue() (head e94b6a4): built previews oldest-first by previews.json git add date, score breaks ties
pva = s.preview_added(pv) if hasattr(s, "preview_added") else {}
pool = sorted(s.jload(s.LF_LEADS, []), key=lambda L: (L["domain"] not in pv, pva.get(L["domain"], 0), -L["score"]))
on_call = {c.get("domain") for c in s.jload(s.CALL_LIST, [])}
pooled = {L["domain"] for L in pool}
# 12-31 wb-5: the pool is only as fresh as the last FINISHED rank (no internet at 06:00 ET = run skipped, old leads.json stays)
ranked = os.path.getmtime(s.LF_LEADS) if os.path.exists(s.LF_LEADS) else 0
age = (time.time() - ranked) / 3600
print("pool", len(pool), "db", len(db), "previews", len(pv), "| last rank finished %.0f h ago" % age)
if age > 30: print("STALE POOL: the daily rank has not finished in %.0f h; read the end of prospecting/sequence/leadfinder-cron.log" % age)
unsent = []
for d,slug in pv.items():
    r = next((x for x in db if x["domain"]==d), None)
    # 12-11 wb-3: 'approved' = already queued in leads.json (steps 0), waiting for a send slot -- NOT dropped by a gate.
    # Queued leads never appear in the target list below (that list = leads queue() could still pick).
    tag = " QUEUED (waits for a send slot)" if r and r["status"] == "approved" else ""
    # 12-15 wb-3: a preview leadfinder no longer pins into leads.json was dropped by a gate (overseastax: its only claim, a
    # 2021 footer, became (c) 2026 -> 'CLAIM GONE'). It can't send, so it doesn't count toward the pace rule.
    gone = not r and d not in sent and d not in on_call and d not in pooled
    # 12-31 wb-5: built after the last finished rank = not judged yet. It still counts as unsent. (susichcpa/wlrcpa read as "dropped" for 2 days)
    if gone and pva.get(d, 0) > ranked: gone = False; tag = " WAITING FOR A RANK (built after the last one; check with pinsim.py)"
    if gone: tag = " NOT IN POOL (a gate dropped it, can't send; see leadfinder-cron.log)"
    if (not r or r["status"] == "approved") and d not in sent and d not in on_call and not gone: unsent.append(d)   # call-list leads never get the email
    print(" PV", d, slug, "db-status:", r and r["status"], "steps:", r and len(r.get("steps",[])), tag)
# pace rule (ROLE): more than 8 unsent previews = build none, polish instead
print("UNSENT previews: %d (queued %d) -> %s" % (len(unsent), sum(1 for x in db if x["domain"] in unsent and x["status"] == "approved"),
      "PACE RULE: work blocks build none (daily job still builds its 2)" if len(unsent) > 8 else "ok to build (max 3/weekday total)"))
n=0
for L in pool:
    if L["domain"] in have or L["domain"] in sent or L.get("replied"): continue
    # 12-09 wb-4: queue() also refuses law holds, chains, and leads without a pass/call site_verify verdict
    if hasattr(s, "law_hold") and s.law_hold(L): continue
    sv = s.site_verify.verdict_for(L["domain"]) if hasattr(s, "site_verify") else {"verdict": "pass"}
    if not sv or sv.get("verdict") not in ("pass", "call"): continue
    if chain_rules and chain_rules.check(L)[0] is False: continue
    # 01-01-2027: same gate as queue() (Garbo 5beb90ae): only problem = a footer too recent to name -> never emailed, so never build it (wowlaser)
    claims = (sv.get("problems") or []) if sv.get("claims") == sorted(p[0] for p in L.get("problems") or []) else (L.get("problems") or [])
    if any(p[0] == "outdated" for p in claims) and not claim_check.real_kinds(claims): continue
    if re.search(s.SITE_SKIP_NICHE, (L.get("niche") or "").lower()): continue
    o = L.get("owner") or {}; to, fb = s.pick_to(o, L)
    if not to: continue
    if s.instantly_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue
    if s.optout_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue
    why = s.site_stale(L)
    if why: continue
    # 12-09 Garbo: same send-time gates as sequence.queue(), so no preview is built for a lead the sequencer refuses
    # (mmbodyworks got a preview 12-09 06:22 while already on the call list: info@ on a neglected site, owner address guessed)
    if L["domain"] in on_call: continue
    if s.niche_drop_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue
    if fb and (s.bad_email(L, fb) or s.email_gate(fb, L)): fb = ""
    if s.bad_email(L, to) or s.email_gate(to, L):
        if not fb: continue
        to, fb = fb, ""
    n+=1
    print(n, L["score"], L["domain"], "|", L.get("name"), "|", L.get("niche"), "|", L.get("city"), "|", to, "|", (L.get("problems") or [])[:3], "| BUILT" if L["domain"] in pv else "")
    if n>=LIMIT: break
