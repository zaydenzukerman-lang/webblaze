#!/usr/bin/env python3
"""READ-ONLY post-run check for the Gmail sequencer (head 1208-144239-9ddc). No writes, no sends, no Instantly API.
Did the 9:30 run send, how many site first emails went out as A vs B, follow-ups/SEO, gate skips, bounces/replies
(Gmail All Mail + Spam), PAUSED state and the pause rule.   Run: python3 post_send_check.py [YYYY-MM-DD]"""
import email, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.chdir(HERE)
day = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y-%m-%d"); sys.argv = sys.argv[:1]
import sequence as S
from datetime import datetime

cron = [l.rstrip() for l in open("sequence/sequence-cron.log", errors="ignore") if l.startswith("[" + day)]
sent_log = [l for l in cron if "] sent step" in l]
db = S.jload(S.DB, [])
rows = [(x, s) for x in db for s in (x.get("steps") or []) if s["sent_at"][:10] == day]
first = [(x, s) for x, s in rows if s["n"] == 0]
site0 = [(x, s) for x, s in first if x.get("kind") != "seo"]
ab = {}
for x, s in site0: k = s.get("v") or ("preview" if S.preview_url(x) else "A(untagged)"); ab[k] = ab.get(k, 0) + 1
out = []
out.append("RUN %s: launchd last exit=%s | cron lines today=%d" % (day, (subprocess.run(["launchctl", "list"], capture_output=True, text=True).stdout.split("com.webblaze.sequence")[0].splitlines() or ["?"])[-1].split("\t")[1:2], len(cron)))
out.append("SENT %d (log lines %d): site first %d %s | SEO first %d | follow-ups %d | caps today %s" % (
    len(rows), len(sent_log), len(site0), ab, len(first) - len(site0), len(rows) - len(first), S.caps(day)[:3]))
for x, s in rows: out.append("  step %d %-4s %-34s %s" % (s["n"], s.get("v", "") if s["n"] == 0 else "", x["to"], x.get("kind") or "site"))
for tag in ("SEND FAILED", "EMAIL GATE", "AUTO-PAUSE", "PAUSED", "Traceback", "Error"):
    hits = [l for l in cron if tag in l]
    if hits: out.append("%s x%d: %s" % (tag, len(hits), " || ".join(h[-150:] for h in hits[:5])))
# bounces + replies since the send day, Gmail All Mail (minus our own) + Spam -- read-only
to_day = {x["to"].lower(): x for x, s in rows}
msgs, conns = S.scan_boxes(datetime.strptime(day, "%Y-%m-%d").strftime("%d-%b-%Y"))
bounced, replies = set(), []
for box, u, h in msgs:
    frm = S.hdr(h["From"]).lower(); subj = S.hdr(h["Subject"])
    if "mailer-daemon" in frm or "postmaster" in frm or re.search(r"delivery status notification|undeliverable|delivery has failed|returned mail|failure notice", subj, re.I):
        _, f = conns[box].uid("fetch", u, "(BODY.PEEK[])"); t = S.body_text(email.message_from_bytes(f[0][1])).lower()
        bounced |= {a + ("" if box.endswith("All Mail") or box == "INBOX" else " [in %s]" % box) for a in to_day if a in t}
    else:
        hit = next((x for x in db if x.get("steps") and (x["to"].lower() in frm or "@" + x["domain"].lower() in frm)), None)
        if hit: replies.append("%s (%s) %s" % (frm, hit["domain"], subj[:60]))
for c in conns.values():
    try: c.logout()
    except Exception: pass
recorded = [b["to"] for x in db for b in x.get("bounces") or [] if b.get("sent_day") == day]
out.append("BOUNCED (today's sends, found in Gmail): %d %s | recorded in leads.json: %d" % (len(bounced), sorted(bounced), len(recorded)))
out.append("MAIL FROM SEQUENCER LEADS since %s: %d" % (day, len(replies))); out += ["  " + r for r in replies]
out.append("PAUSED file: %s | pause rule now: %s" % (os.path.exists(S.PAUSE_FILE), S.pause_reason(db)[1] or "no trigger"))
print("\n".join(out))
