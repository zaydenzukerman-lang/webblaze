#!/usr/bin/env python3
"""Full backup of every Instantly lead -> CSV (2026-11-27, before freeing lead-cap slots).
  python3 export_leads.py backups/instantly_leads_20261127.csv"""
import csv, json, socket, sys, time, urllib.request, urllib.error
socket.setdefaulttimeout(60)
K = open("/Users/zaydenzukerman/.instantly-key").read().strip()
HD = {"Authorization": "Bearer " + K, "User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}
FIELDS = ["id", "email", "campaign", "list_id", "status", "lt_interest_status", "email_reply_count", "email_open_count",
          "email_click_count", "timestamp_created", "timestamp_updated", "timestamp_last_contact", "timestamp_last_reply",
          "verification_status", "esp_code", "first_name", "last_name", "company_name", "company_domain", "website",
          "phone", "status_summary", "payload"]


def page(cur):
    body = {"limit": 100}
    if cur: body["starting_after"] = cur
    for attempt in range(8):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(
                "https://api.instantly.ai/api/v2/leads/list", data=json.dumps(body).encode(), method="POST", headers=HD)))
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(5 * (attempt + 1)); continue
            raise
        except Exception:
            time.sleep(4 * (attempt + 1))
    raise RuntimeError("page failed 8x at cursor %s" % cur)


out = sys.argv[1]
n, cur, seen = 0, None, set()
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    while True:
        d = page(cur)
        items = d.get("items", [])
        for x in items:
            if x["id"] in seen: continue
            seen.add(x["id"])
            row = {k: x.get(k) for k in FIELDS}
            row["status_summary"] = json.dumps(x.get("status_summary") or {})
            row["payload"] = json.dumps(x.get("payload") or {}, ensure_ascii=False)
            w.writerow(row); n += 1
        f.flush()
        cur = d.get("next_starting_after")
        if n % 2000 < 100: print("exported", n, flush=True)
        if not cur or not items: break
print("DONE exported", n, "leads ->", out, flush=True)
