#!/usr/bin/env python3
"""
WebBlaze feeder — keeps the Instantly campaign stocked with fresh leads.

Reads new rows that maps_leadgen.py appends to leads_maps_master.csv, skips anything already
fed / blocklisted / junk, and adds them to the campaign (Instantly also skips anyone already
in the workspace). Remembers what it fed in .fed_emails so it never double-adds.

Runs every 2 hours via launchd (com.webblaze.feeder). Manual: python3 feed_campaign.py
"""
import csv, io, json, os, re, time, urllib.request, urllib.error
# 2026-11-16: tightened — local part must end alnum (no "insuredfl.@gmail.com"), every domain label
# must start+end alnum (no "@-uwz8kfngb.iqvuv" / "@-.ztxno"). These passed the old regex, got 400
# "Invalid email address" from Instantly, were never FED-listed, and retried forever (stuck-3 bug).
EMAIL_OK = re.compile(r'^[a-z0-9](?:[a-z0-9._%+\-]*[a-z0-9_%+\-])?@(?:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?\.)+[a-z]{2,}$')
EMAIL_FIND = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*\.[a-zA-Z]{2,}')

HERE = os.path.dirname(os.path.abspath(__file__))
KEY  = open(os.path.expanduser("~/.instantly-key")).read().strip()
CID  = "5da84137-14a1-49ca-bd7e-b70c74132501"   # WebBlaze Miami Outreach
UA   = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MASTER = os.path.join(HERE, "leads_maps_master.csv")
FED    = os.path.join(HERE, ".fed_emails")
LOG    = os.path.join(HERE, "feeder.log")
from site_audit import audit, hook, load_cache, CACHE
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.expanduser("~/webblaze/prospecting")); from suppression import is_suppressed
MAX_PER_RUN = 1500     # safety cap per run

def log(m):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), m); print(line)
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")

def api(path, method="GET", body=None):
    # 2026-11-27: never re-upload a lead we deleted to free lead-cap slots (suppression_deleted.txt)
    if path == "leads" and method == "POST" and isinstance(body, dict) and is_suppressed(body.get("email")):
        return None, ("suppressed", "in suppression_deleted.txt (deleted 11-27), not re-uploaded")
    h = {"Authorization": "Bearer " + KEY, "User-Agent": UA}
    data = None
    if body is not None: h["Content-Type"] = "application/json"; data = json.dumps(body).encode()
    err = None
    for attempt in range(6):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(
                "https://api.instantly.ai/api/v2/" + path, data=data, method=method, headers=h), timeout=30).read() or b"{}"), None
        except urllib.error.HTTPError as e:
            if e.code == 429: err = (429, 'rate limited'); time.sleep(3 * (attempt + 1)); continue
            return None, (e.code, e.read().decode()[:160])
        except Exception as e:
            time.sleep(2); err = str(e)
    return None, ("net", err)

# 2026-12-07 do-not-email breach (dascorplumbing.com opted out 09-09, got a sequencer step 0 on 12-07): the Instantly
# API has returned 402 since the plan ended 12-03, so blocklist() came back EMPTY and every opt-out gate was off.
# Now the blocklist is ALWAYS the union of the offline opt-out sources + whatever the live API still returns, and each
# opted-out email also blocks its business domain (never a freemail domain). Never let this go back to API-only.
OFFLINE_BL   = os.path.join(HERE, "backups", "instantly_final_20261130", "blocklist.csv")   # final Instantly export, 11-30
CLOSER_LOG   = os.path.join(HERE, "closer.log")                 # "NEGATIVE -> removed + blocklisted: <email>" lines
LOCAL_OPTOUT = os.path.join(HERE, "optouts_local.txt")         # opt-outs caught after 12-03 (sequence check(), by hand)
FREEMAIL = {"gmail.com","yahoo.com","hotmail.com","outlook.com","aol.com","icloud.com","live.com","msn.com","comcast.net","bellsouth.net",
            "att.net","ymail.com","me.com","mac.com","verizon.net","cox.net","earthlink.net","sbcglobal.net","protonmail.com","proton.me",
            "rocketmail.com","mail.com","gmx.com","zoho.com","hotmail.es","yahoo.es","aim.com","optonline.net","juno.com"}

def _bl_add(out, v):
    v = (v or "").strip().lower().strip('"<>(),;:.')
    if not v or (" " in v): return
    out.add(v)
    if "@" in v:
        d = v.split("@")[-1]
        if d and "." in d and d not in FREEMAIL: out.add(d)

def offline_blocklist():
    out = set()
    if not os.path.exists(OFFLINE_BL): raise RuntimeError("offline blocklist missing: " + OFFLINE_BL)   # never gate blind
    for r in csv.DictReader(io.open(OFFLINE_BL, encoding="utf-8")): _bl_add(out, r.get("bl_value"))
    if os.path.exists(CLOSER_LOG):
        for m in re.finditer(r"NEGATIVE -> removed \+ blocklisted: (\S+)", io.open(CLOSER_LOG, encoding="utf-8", errors="ignore").read()):
            _bl_add(out, m.group(1))
    if os.path.exists(LOCAL_OPTOUT):
        for l in io.open(LOCAL_OPTOUT, encoding="utf-8"):
            if not l.startswith("#"): _bl_add(out, l.split()[0] if l.split() else "")
    return out

def add_optout(value, why=""):
    """Record an opt-out locally (Instantly's blocklist API is dead since 12-03). Also tries the API, harmlessly."""
    v = (value or "").strip().lower()
    if not v: return
    with io.open(LOCAL_OPTOUT, "a", encoding="utf-8") as f: f.write("%s\t%s\t%s\n" % (v, time.strftime("%Y-%m-%d"), why.replace("\n", " ")[:80]))
    try: api("block-lists-entries", "POST", {"bl_value": v})
    except Exception: pass

def blocklist():
    out = offline_blocklist()
    cur = None
    while True:
        d, err = api("block-lists-entries?limit=100" + ("&starting_after=" + cur if cur else ""))
        if err or not d: break
        for i in d.get("items", []): _bl_add(out, i.get("bl_value"))
        cur = d.get("next_starting_after")
        if not cur or not d.get("items"): break
    return out

ROLE_JUNK = ("noreply", "no-reply", "donotreply", "postmaster", "mailer-daemon", "abuse@", "privacy@", "legal@", "careers@", "jobs@", "hr@")

PAUSED_LIST = "854841ad-c5b2-4129-ae79-d0f47f5bf96d"  # "WebBlaze - paused generic leads"

# 2026-11-05: list-quality check found 0 leads in either lead list had ever been run through
# Instantly's own (already-paid-for, Hypergrowth plan) email verification, and a 10-lead sample of
# queued leads came back 1 invalid (would have bounced), 6 catch-all (risky), 3 clean. Instantly's
# verify-email costs 0.25 credits/check and workspace had ~950 credits unused (~3,800 checks) —
# no need for Hunter. Gate added below: VERIFY_PER_RUN caps spend per run so an unattended cron
# job can't silently drain the credit balance; fails OPEN (any API error = feed anyway, same as
# before this change) so a verification hiccup never starves the campaign of leads.
VERIFY_PER_RUN = 150          # ~37.5 credits/run max, well under the ~950 balance
verified_this_run = 0

def verify_quality(email):
    """Returns (ok_to_feed, note). Only hard-skips on a confirmed 'invalid' result; everything
    else (verified, catch_all, risky, pending, or an API error) still feeds — this is a bounce
    filter, not a stricter gate than Instantly's own send pipeline already applies."""
    global verified_this_run
    if verified_this_run >= VERIFY_PER_RUN:
        return True, "skipped (per-run cap)"
    verified_this_run += 1
    d, err = api("email-verification", "POST", {"email": email})
    if err or not d:
        return True, "verify-api-error:%s" % (err,)
    status = d.get("verification_status", "")
    if status == "invalid":
        return False, "invalid"
    return True, status or "unknown"

def main():
    fed = set()
    if os.path.exists(FED):
        fed = {x.strip().lower() for x in io.open(FED, encoding="utf-8") if x.strip()}
    rows = list(csv.DictReader(io.open(MASTER, encoding="utf-8")))
    bl = blocklist()
    new, seen_now = [], set()
    for r in rows:
        m = EMAIL_FIND.search(r.get("email") or "")
        e = m.group(0).lower().rstrip(".") if m else ""
        if not e or not EMAIL_OK.match(e) or e in fed or e in seen_now: continue
        r["email"] = e
        if e in bl or e.split("@")[1] in bl: continue
        if any(j in e for j in ROLE_JUNK): continue
        seen_now.add(e); new.append(r)
    new = new[:MAX_PER_RUN]
    ok = skipped = fail = invalid = 0
    cache = load_cache()
    with io.open(FED, "a", encoding="utf-8") as f:
        for r in new:
            e = r["email"].strip().lower()
            feed_ok, note = verify_quality(e)
            if not feed_ok:
                invalid += 1; f.write(e + "\n"); log("skipped (verify: %s): %s" % (note, e)); continue
            dom = (r.get("domain") or e.split("@")[1]).lower()
            if dom not in cache: cache[dom] = audit(dom)
            kind, subj, line = hook(cache[dom])
            # Only businesses with a real, checked site problem go into the live campaign.
            # Generic leads (no problem found) are parked in a holding list (2026-10-09 decision:
            # they almost never reply, and they drag down reputation).
            # 2026-10-21 (Zayden): keep Instantly reaching NEW businesses every day. Generic leads now go live too,
            # except freemail addresses (gmail/yahoo/...), which stay parked.
            FREE = ("gmail.com", "yahoo.com", "hotmail.com", "aol.com", "outlook.com", "icloud.com", "bellsouth.net", "msn.com", "live.com", "comcast.net", "att.net")
            dest = {"list_id": PAUSED_LIST} if (kind == "fallback" and e.split("@")[1].lower() in FREE) else {"campaign": CID}
            d, err = api("leads", "POST", {
                **dest, "email": e, "company_name": r.get("name") or r.get("domain") or "",
                "website": r.get("website") or "", "skip_if_in_workspace": True,
                "custom_variables": {"niche": r.get("niche", ""), "city": r.get("city", ""),
                                     "hook_kind": kind, "hook_subject": subj, "hook_line": line}})
            if err:
                # Poison-pill any lead Instantly rejects as a bad request (e.g. "Invalid email
                # address"): write it to FED so it never retries — a 400 is deterministic, retrying
                # it every 2h forever just burns verify credits (2026-11-16 stuck-3 bug).
                if isinstance(err, tuple) and err[0] == 400:
                    f.write(e + "\n"); log("junk (400 from Instantly, FED-listed): %s %s" % (e, err[1][:80]))
                fail += 1; continue
            f.write(e + "\n")
            if d and d.get("status") == "skipped" or (d and d.get("skipped")): skipped += 1
            else: ok += 1
            time.sleep(0.15)
    json.dump(cache, open(CACHE, "w"))
    log("fed %d new leads (skipped %d already in workspace, %d invalid-on-verify, %d failed, %d verify checks used) | master rows %d | total fed %d"
        % (ok, skipped, invalid, fail, verified_this_run, len(rows), len(fed) + ok + skipped + invalid))

if __name__ == "__main__":
    main()
