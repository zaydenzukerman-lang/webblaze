"""Read-only: will these previews be pinned by the next leadfinder rank, who would the sequencer email, and what would step 0 say?
Usage: python3 scripts/pinsim.py <domain> [domain...]   (writes nothing, sends nothing)"""
import sys, argparse, json
sys.path.insert(0, "/Users/zaydenzukerman/webblaze/prospecting")
import leadfinder as lf, sequence as s
lf.DRY = True; lf.SITE_EMAILS = True
s.mx_skip_log = s.gate_log = s.to_call_list = lambda *a, **k: None
s.log = lambda m: print("  [seq]", m)
doms = set(sys.argv[1:])
a = argparse.Namespace(limit=80, deep=1500, niche="", city="", owners=True, refresh=False, deep_extra=0, reviews=False, dry_run=True, verify=True)
final = lf.rank(a, only=doms)
got = {L["domain"]: L for L in final}
sys.path.insert(0, "/Users/zaydenzukerman/webblaze/prospecting/seo"); import chain_rules
db = s.jload(s.DB, [])
used = {(x.get(k) or "").lower() for x in db for k in ("to", "fallback")}
for d in sorted(doms):
    L = got.get(d); print("\n==", d, "PINNED" if L and L.get("preview_ok") else "NOT IN LEADS")
    if not L: continue
    o = L.get("owner") or {}; to, fb = s.pick_to(o, L)
    print(" owner:", o.get("owner_first"), o.get("owner_last"), "| best:", o.get("best_email"), "|", o.get("email_basis"), "| maps email:", L.get("email"))
    print(" site emails:", o.get("site_emails"))
    print(" to:", to, "| fallback:", fb, "| name:", L.get("name"), "| problems:", L["problems"], "| verify:", L.get("verify"))
    for lab, f in (("law", lambda: s.law_hold(L)), ("chain", lambda: chain_rules.check(L)), ("instantly", lambda: s.instantly_hit(d, to, fb, L.get("email"), o.get("best_email"))),
                   ("optout", lambda: s.optout_hit(d, to, fb, L.get("email"), o.get("best_email"))), ("niche_drop", lambda: s.niche_drop_hit(d, to, fb, L.get("email"), o.get("best_email"))),
                   ("bad_email", lambda: s.bad_email(L, to)), ("stale", lambda: s.site_stale(L)), ("email_gate", lambda: s.email_gate(to, L)), ("shared inbox", lambda: to.lower() in used),
                   ("greet_ok", lambda: s.greet_rules.site_greet_ok(o, to, d))):
        try: print("  %-12s %r" % (lab, f()))
        except Exception as e: print("  %-12s ERROR %s" % (lab, e))
import html as H, re
pv = s.jload(s.PREVIEWS, {})
for d in sorted(got):
    L = got[d]; o = L.get("owner") or {}; to, fb = s.pick_to(o, L)
    rec = dict(domain=d, business=(L.get("name") or d)[:60], owner_first=o.get("owner_first",""), owner_last=o.get("owner_last",""), to=to, fallback=fb, email_basis=o.get("email_basis",""),
               niche=L.get("niche",""), city=L.get("city",""), phone="", problems=L["problems"], score=L["score"], status="approved", steps=[], created=s.now(), notes="", slug=pv.get(d,""), greet_ok=s.greet_rules.site_greet_ok(o, to, d))
    print("\n#### DRAFT", d, "| preview_url:", s.preview_url(rec))
    r = s.draft(rec, 0)
    for part in (r if isinstance(r, (tuple, list)) else [r]):
        t = str(part); print(re.sub(r"\n\s*\n+", "\n", H.unescape(re.sub(r"<[^>]+>", " ", t)))[:1500] if "<" in t else t[:1500]); print("--")
