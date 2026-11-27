#!/usr/bin/env python3
"""Free Instantly lead-cap slots by deleting DONE leads only (head's order 2026-11-27). Works from the backup CSV.

  python3 free_lead_slots.py backups/instantly_leads_20261127.csv            # dry run: counts + samples, deletes nothing
  python3 free_lead_slots.py backups/instantly_leads_20261127.csv --delete   # suppress first, then delete

DELETE only if NOT protected and one of:
  A) in a COMPLETED campaign (Dais or old test campaigns)
  B) bounced (lead status -1)
  C) finished every step (lead status 3) with no reply
PROTECTED (never deleted): any reply (reply count, last-reply time, or ANY interest status), unsubscribed (-2),
active/paused (1/2 = steps still pending), not in a campaign (list-only), email or domain in LEAD-STATUS.md.
Every deleted email is appended to suppression_deleted.txt BEFORE its delete call, so the feeders can't re-add it.
"""
import csv, json, os, re, socket, sys, time, urllib.request, urllib.error
from collections import Counter
from suppression import add as suppress_add, suppressed

socket.setdefaulttimeout(60)
HERE = os.path.dirname(os.path.abspath(__file__))
COMPLETED_CAMPAIGNS = {
    "844dfb52-b74e-41de-b57c-4ee095903889": "Dais founding", "78c0dafe-6976-4429-be0b-f49a91020355": "Dais civic",
    "47811f8f-3dbb-4cea-8e7c-b6b89ee2a391": "Dais agenda", "096c7a1e-522b-42ad-9f5c-2dfb6b151a98": "Dais newsroom",
    "cdb58ef2-829d-4792-bc0f-d790df281729": "test MAILTESTER", "c65800a9-eb6f-40ab-9d61-197d59ec10df": "test SIG",
    "acdb0838-6f25-4650-a68c-5eeed8edbea7": "test PLAIN", "422e4b88-58c7-4e86-b73a-9181ed9dc439": "test OLDCOPY",
}
LIVE_CAMPAIGNS = {"5da84137-14a1-49ca-bd7e-b70c74132501": "Main", "c8265542-8e61-4a4e-9c8a-7bfef06d93fc": "SEO/Maps"}
OUR = ("webblaze.io", "meetwebblaze.com", "nowwebblaze.com", "appwebblaze.com", "getwebblaze.com", "hubwebblaze.com",
       "trywebblaze.com", "hqwebblaze.com", "prowebblaze.com")
FREE = {"gmail.com", "yahoo.com", "aol.com", "hotmail.com", "outlook.com", "icloud.com", "bellsouth.net", "comcast.net"}


def num(v):
    try: return int(float(v))
    except (TypeError, ValueError): return None


def leadstatus_keys():
    t = open(os.path.join(HERE, "LEAD-STATUS.md"), encoding="utf-8").read().lower()
    em = {e for e in re.findall(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", t) if not e.endswith(OUR)}
    return em, {e.split("@")[1] for e in em} - FREE


def decide(r, ls_emails, ls_domains):
    e = (r["email"] or "").strip().lower(); dom = e.split("@")[-1]
    st = num(r["status"]); camp = r["campaign"] or ""
    if num(r["email_reply_count"]) or r["timestamp_last_reply"] or r["lt_interest_status"] not in ("", None):
        return "KEEP replied/interest"
    if st == -2: return "KEEP unsubscribed"
    if e in ls_emails or dom in ls_domains: return "KEEP in LEAD-STATUS"
    if not camp: return "KEEP list-only"
    if st in (1, 2): return "KEEP steps pending"
    if camp in COMPLETED_CAMPAIGNS: return "DEL completed campaign (%s)" % COMPLETED_CAMPAIGNS[camp]
    if st == -1: return "DEL bounced"
    if st == 3: return "DEL finished all steps, no reply (%s)" % LIVE_CAMPAIGNS.get(camp, camp[:8])
    return "KEEP other (status %s)" % r["status"]


def main():
    src, go = sys.argv[1], "--delete" in sys.argv
    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    ls_e, ls_d = leadstatus_keys()
    plan = [(r, decide(r, ls_e, ls_d)) for r in rows]
    c = Counter(d for _, d in plan)
    print("backed up rows:", len(rows))
    for k, v in sorted(c.items()): print("  %6d  %s" % (v, k))
    dels = [r for r, d in plan if d.startswith("DEL")]
    print("TO DELETE:", len(dels), "| KEEP:", len(rows) - len(dels))
    # safety cross-check: nobody in the delete set may be protected by any rule
    bad = [r["email"] for r in dels if num(r["email_reply_count"]) or r["lt_interest_status"] not in ("", None)
           or (r["email"] or "").lower() in ls_e or num(r["status"]) in (1, 2, -2)]
    assert not bad, "PROTECTED lead in delete set: %s" % bad[:5]
    if not go:
        for r, d in plan[:0]: pass
        print("DRY RUN, nothing deleted."); return
    K = open("/Users/zaydenzukerman/.instantly-key").read().strip()
    HD = {"Authorization": "Bearer " + K, "User-Agent": "Mozilla/5.0"}
    done = set(); log = open(os.path.join(HERE, "backups", "deleted_leads_20261127.log"), "a")
    ok = fail = 0
    for i, r in enumerate(dels):
        suppress_add([r["email"]])                                # suppress BEFORE deleting
        for attempt in range(6):
            try:
                urllib.request.urlopen(urllib.request.Request("https://api.instantly.ai/api/v2/leads/" + r["id"], method="DELETE", headers=HD))
                ok += 1; log.write("%s\t%s\t%s\n" % (r["id"], r["email"], r["campaign"])); break
            except urllib.error.HTTPError as e:
                if e.code == 404: ok += 1; break                  # already gone
                if e.code == 429: time.sleep(4 * (attempt + 1)); continue
                fail += 1; log.write("FAIL %s %s %s\n" % (r["id"], r["email"], e.code)); break
            except Exception:
                time.sleep(3 * (attempt + 1))
        else:
            fail += 1; log.write("FAIL %s %s timeout\n" % (r["id"], r["email"]))
        if i % 500 == 0: print("deleted", ok, "failed", fail, flush=True); log.flush()
    log.close()
    print("DONE deleted %d, failed %d, suppression list now %d" % (ok, fail, len(suppressed())), flush=True)


if __name__ == "__main__":
    main()
