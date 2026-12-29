#!/usr/bin/env python3
"""Dec-3 sale sprint sender (Zayden approved 11-27 via head: "dont show me just send it"). Copy = SALE-SPRINT-DEC3.md.

Run by launchd (com.webblaze.sprint) every 15 min on Mon Nov 30 + Tue Dec 1. Each touch sends AT MOST ONCE, only
inside its window (America/New_York, whatever timezone the Mac is in), and only if every guard passes:
  - the lead has NOT written to us since our last email (a reply = HOLD + flag head, never auto-answer)
  - Timur only: Cornifer's same-morning rank file exists and shows rank <= 10 (else HOLD + flag head)
  - inside the window; if the window has passed unsent -> HOLD + flag head once (e.g. the Mac was asleep)
After a send: verify it landed, append to LEAD-STATUS (SPRINT LOG), tell head with the message ID.

  python3 sprint_send.py --dry        show what would happen right now, send nothing
  python3 sprint_send.py              normal run (launchd)
  python3 sprint_send.py --status     print each touch's state
"""
import imaplib, json, os, re, smtplib, subprocess, sys, time, urllib.parse, urllib.request, socket
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from zoneinfo import ZoneInfo

socket.setdefaulttimeout(60)
HERE = os.path.dirname(os.path.abspath(__file__))
ET = ZoneInfo("America/New_York")
STATE = os.path.join(HERE, "replies", "sprint_state.json")
LOG = os.path.join(HERE, "replies", "sprint_send.log")
CORNIFER_TIMUR = os.path.join(HERE, "callbriefs", "cpa-inc-rank-20261130.json")
TEAM = os.path.expanduser("~/claude-telegram-bot/team.py")
K = open(os.path.expanduser("~/.instantly-key")).read().strip()
GPW = open(os.path.expanduser("~/.maya-gmail-pass")).read().strip()

TOUCHES = [
    {"id": "dexa", "date": "2026-11-30", "lead": "info@dexaglass.com", "inbox": "zayden.zukerman@trywebblaze.com",
     "text": "Hi Jay, are you still thinking about getting Dexa into the top 3 for glass shops in Boca? If you start by Thursday the 3rd, your first month is $247 instead of $497. Happy to do a quick 20-minute call."},
    {"id": "sherry", "date": "2026-11-30", "lead": "sherry@sijoneslawfirm.com", "inbox": "zayden.zukerman@nowwebblaze.com",
     "text": "Hi Sherry, did that answer how I'd do it? If it helps, it's $497/mo, month-to-month, and if you start by Thursday the 3rd your first month is $247. Want to grab 20 minutes this week?"},
    {"id": "timur", "date": "2026-11-30", "gmail": True, "lead": "cpa@cpa.inc",
     "orig_mid": "<179458405196.85405.628757722077464687@webblaze.io>",
     "orig_subject": "The offer you asked for — CPA Inc, #17 to top 3"},
    # 2026-11-30 head task 1130-155127: Instantly is closing, so these two now go from zayden@webblaze.io (Gmail), in-thread,
    # with "This is my direct email, so reply here." added. The Instantly versions are CANCELLED (replaced here).
    {"id": "anthony", "date": "2026-12-01", "gmail_thread": "anthony", "lead": "anthony@rocconstructiongrp.com",
     "body_file": "replies/sprint_anthony_gmail.txt"},
    {"id": "twochicks", "date": "2026-12-01", "gmail_thread": "twochicks", "lead": "info@twochicksmoving.com",
     "body_file": "replies/sprint_twochicks_gmail.txt"},
]
WINDOW = (9, 0), (12, 0)          # ET: plan says ~9-10am; allow until noon if the Mac woke late


def log(m):
    line = "[%s ET] %s" % (datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S"), m); print(line)
    open(LOG, "a").write(line + "\n")


def tell_head(msg):
    try: subprocess.run(["python3", TEAM, "ask", "head", msg], capture_output=True, timeout=60)
    except Exception as e: log("team.py failed: %s" % e)


def iapi(path):
    return json.load(urllib.request.urlopen(urllib.request.Request("https://api.instantly.ai/api/v2/" + path,
                       headers={"Authorization": "Bearer " + K, "User-Agent": "Mozilla/5.0"})))


def thread(lead):
    return sorted(iapi("emails?" + urllib.parse.urlencode({"lead": lead, "limit": 20})).get("items", []), key=lambda e: e["timestamp_email"])


def optout_guard(t):
    """12-29 Hermes (head 1229-192145-222d): the sequencer's own do-not-email gate (exact address + whole business domain).
    Can't read the list = do not send. Runs before both direct sends (Gmail + Instantly); gmail_thread_send.py has its own."""
    try:
        import sequence; opt = sequence.optout_hit("", t["lead"])
    except Exception as e:
        opt = "opt-out check failed (%s)" % (str(e) or type(e).__name__)
    return (False, "DO NOT EMAIL %s - %s" % (t["lead"], opt)) if opt else (True, "ok")


def instantly_guard(t):
    """Returns (ok, reason). Not ok if the lead's newest email is from THEM (they wrote since our last touch)."""
    its = thread(t["lead"])
    if not its: return False, "no thread found"
    last = its[-1]
    frm = (last.get("from_address_email") or "").lower()
    ours = frm.endswith(("webblaze.com", "webblaze.io"))
    body_now = (last.get("content_preview") or "") + str((last.get("body") or {}).get("text") or "") + str((last.get("body") or {}).get("html") or "")
    if ours and t["text"][:40] in body_now: return False, "ALREADY_SENT"
    if not ours: return False, "they wrote last (%s at %s): '%s'" % (frm, last["timestamp_email"], (last.get("content_preview") or "")[:120])
    if (last.get("from_address_email") or "").lower() != t["inbox"]:
        return False, "our last email on the thread came from %s, expected %s" % (last.get("from_address_email"), t["inbox"])
    return True, "ok"


def gmail_timur_guard():
    M = imaplib.IMAP4_SSL("imap.gmail.com"); M.login("zayden@webblaze.io", GPW); M.select("INBOX", readonly=True)
    typ, data = M.search(None, '(FROM "cpa.inc" SINCE 13-Nov-2026)')
    M.select('"[Gmail]/Sent Mail"', readonly=True)
    typ2, sent = M.search(None, '(TO "cpa@cpa.inc" SINCE 28-Nov-2026)'); M.logout()
    if sent and sent[0]: return False, "ALREADY_SENT"
    n = len(data[0].split()) if data and data[0] else 0
    if n: return False, "Timur has emailed us since the offer (%d message(s)) - check the inbox" % n
    if not os.path.exists(CORNIFER_TIMUR): return False, "Cornifer's Monday rank file is missing (%s)" % CORNIFER_TIMUR
    c = json.load(open(CORNIFER_TIMUR))
    if c.get("date") != "2026-11-30": return False, "Cornifer file is not from Mon 11-30 (date=%s)" % c.get("date")
    if not isinstance(c.get("rank"), int) or c["rank"] > 10: return False, "Timur's rank is %s today (needs <= 10 for this copy)" % c.get("rank")
    for k in ("top3_reviews_min", "top3_reviews_max"):
        if not isinstance(c.get(k), int): return False, "Cornifer file missing %s" % k
    return True, "ok"


def timur_text():
    c = json.load(open(CORNIFER_TIMUR))
    still = " and are still getting new ones" if c.get("top3_active") else ""
    return ("Timur,\n\nQuick update since I sent the plan: when I checked this morning, you were #%d for \"cpa firm Fort Myers,\" "
            "up from #13 to #17 when we first looked. That tells me you're close.\n\n"
            "The firms in the top 3 have %d to %d reviews%s. Your newest is about three years old. That gap is most of what's "
            "left, and it's the first thing the program fixes.\n\nIf you want to talk it through, I'm free this week. "
            "Just reply with a time that works.\n\nZayden\n") % (c["rank"], c["top3_reviews_min"], c["top3_reviews_max"], still)


def send_instantly(t):
    html = "<p>%s</p>\n<p>Zayden</p>\n" % t["text"].replace("&", "&amp;").replace("<", "&lt;")
    p = os.path.join(HERE, "replies", "sprint_%s.html" % t["id"]); open(p, "w").write(html)
    py = "/opt/homebrew/bin/python3"; script = os.path.join(HERE, "instantly_reply.py")
    pre = subprocess.run([py, script, t["lead"], p], capture_output=True, text=True, timeout=180)   # dry run, no send
    pre_out = (pre.stdout + pre.stderr)
    to_ok = ("TO: %s" % t.get("replier", t["lead"])) in pre_out
    if ("FROM inbox: %s" % t["inbox"]) not in pre_out or not to_ok:
        return None, "pre-check failed (wrong inbox/recipient), NOT sent: %s" % pre_out[:200]
    out = ""
    for attempt in range(3):
        r = subprocess.run([py, script, t["lead"], p, "--send"], capture_output=True, text=True, timeout=180)
        out = (r.stdout + r.stderr).strip()
        if out.splitlines() and out.splitlines()[-1].startswith("SENT"):
            time.sleep(15)
            last = thread(t["lead"])[-1]
            if last.get("from_address_email") == t["inbox"] and t["text"][:30] in (last.get("content_preview") or "") + str((last.get("body") or {}).get("text") or ""):
                return last.get("message_id") or last.get("id"), "sent + verified on thread"
            return last.get("message_id") or "?", "sent (verification inconclusive, check thread)"
        time.sleep(60)
        ok, why = instantly_guard(t)
        if why == "ALREADY_SENT": return "see thread", "sent (found on thread after a failed-looking attempt)"
    return None, "send failed 3x: %s" % out[-300:]


def send_timur(t):
    text = timur_text()
    msg = EmailMessage()
    msg["From"] = formataddr(("Zayden Zukerman", "zayden@webblaze.io")); msg["To"] = t["lead"]
    msg["Subject"] = "Re: " + t["orig_subject"]; msg["In-Reply-To"] = t["orig_mid"]; msg["References"] = t["orig_mid"]
    msg["Message-ID"] = make_msgid(domain="webblaze.io"); msg.set_content(text)
    from email_v2 import SIG
    body = "".join("<p style=\"margin:0 0 14px\">%s</p>" % para.replace("\n", "<br>") for para in text.strip().split("\n\n")[:-1])
    msg.add_alternative('<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222">%s<p style="margin:0 0 14px">Zayden</p>%s</div>' % (body, SIG), subtype="html")
    s = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60); s.login("zayden@webblaze.io", GPW); s.send_message(msg); s.quit()
    time.sleep(5)
    M = imaplib.IMAP4_SSL("imap.gmail.com"); M.login("zayden@webblaze.io", GPW); M.select('"[Gmail]/Sent Mail"', readonly=True)
    typ, data = M.search(None, '(HEADER Message-ID "%s")' % msg["Message-ID"]); M.logout()
    return msg["Message-ID"], "sent + verified in Gmail Sent" if data and data[0] else "sent (not in Sent yet)"


def log_leadstatus(t, mid, note):
    p = os.path.join(HERE, "LEAD-STATUS.md"); s = open(p, encoding="utf-8").read()
    head = "## SPRINT LOG (Dec-3 sale sprint, sprint_send.py)"
    line = "- %s ET · %s (%s) · MID %s · %s" % (datetime.now(ET).strftime("%a %m-%d %H:%M"), t["id"], t["lead"], mid, note)
    s = s.replace(head, head + "\n" + line, 1) if head in s else s.replace("## RULES", head + "\n" + line + "\n\n## RULES", 1)
    open(p, "w", encoding="utf-8").write(s)


def main():
    dry, status_only = "--dry" in sys.argv, "--status" in sys.argv
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if status_only:
        for t in TOUCHES: print(t["id"], t["date"], st.get(t["id"], "pending"))
        return
    now = datetime.now(ET); today = now.strftime("%Y-%m-%d"); hm = (now.hour, now.minute)
    for t in TOUCHES:
        if st.get(t["id"], {}).get("state") in ("sent", "held"): continue
        if t["date"] != today:
            if t["date"] < today:
                st[t["id"]] = {"state": "held", "why": "day passed unsent (Mac asleep?)"}
                if not dry: tell_head("SPRINT: %s touch to %s did NOT go out on %s (day passed, Mac likely asleep). Holding; tell me if you want it sent now." % (t["id"], t["lead"], t["date"]))
            continue
        if hm < WINDOW[0]: continue
        if hm >= WINDOW[1]:
            why_late = "missed 9-12 ET window" + (" (Cornifer's rank file never arrived)" if t.get("gmail") and not os.path.exists(CORNIFER_TIMUR) else "")
            st[t["id"]] = {"state": "held", "why": why_late}
            log("HOLD %s: %s" % (t["id"], why_late))
            if not dry: tell_head("SPRINT: %s touch to %s missed its 9am-12pm ET window today (Mac asleep/offline?). Holding, not sending late. Want it sent now?" % (t["id"], t["lead"]))
            continue
        if t.get("gmail_thread"):                       # Gmail in-thread send via gmail_thread_send.py (has its own guards)
            gts = ["/opt/homebrew/bin/python3", os.path.join(HERE, "gmail_thread_send.py"), t["gmail_thread"], os.path.join(HERE, t["body_file"])]
            pre = subprocess.run(gts, capture_output=True, text=True, timeout=180); pout = pre.stdout + pre.stderr
            if "ALREADY_SENT" in pout:
                st[t["id"]] = {"state": "sent", "mid": "see Gmail Sent", "at": now.isoformat(), "note": "already in Gmail Sent"}; continue
            if pre.returncode != 0:
                why = (re.search(r"BLOCKED: (.*)", pout) or re.search(r"(.*)$", pout.strip())).group(1)
                st[t["id"]] = {"state": "held", "why": why}; log("HOLD %s: %s" % (t["id"], why))
                if not dry: tell_head("SPRINT HOLD: %s (Gmail) NOT sent: %s. If they wrote, it's yours (don't auto-answer)." % (t["id"], why))
                continue
            if dry: print("WOULD SEND (Gmail) %s:\n%s" % (t["id"], pout)); continue
            r = subprocess.run(gts + ["--send"], capture_output=True, text=True, timeout=180); rout = r.stdout + r.stderr
            m = re.search(r"SENT (<[^>]+>) \| (.*)", rout)
            if not m:
                log("FAILED %s: %s" % (t["id"], rout[-200:])); tell_head("SPRINT: %s Gmail send FAILED: %s" % (t["id"], rout[-200:])); continue
            mid, note = m.group(1), "Gmail in-thread, " + m.group(2)
            st[t["id"]] = {"state": "sent", "mid": mid, "at": now.isoformat(), "note": note}; json.dump(st, open(STATE, "w"), indent=1)
            log("SENT %s to %s | %s | %s" % (t["id"], t["lead"], mid, note)); log_leadstatus(t, mid, note)
            tell_head("SPRINT SENT: %s to %s at %s ET from zayden@webblaze.io (in-thread), MID %s (%s). Logged in LEAD-STATUS." % (t["id"], t["lead"], now.strftime("%H:%M"), mid, note))
            continue
        try:
            ok, why = optout_guard(t)
            if ok: ok, why = gmail_timur_guard() if t.get("gmail") else instantly_guard(t)
        except Exception as e:
            log("guard error %s: %s (will retry next run)" % (t["id"], e)); continue
        if not ok and why == "ALREADY_SENT":      # a previous run sent it but didn't record it: record, never resend
            st[t["id"]] = {"state": "sent", "mid": "see thread", "at": now.isoformat(), "note": "found on thread (earlier run)"}
            log("SENT %s already on the thread; recorded, not resent" % t["id"]); continue
        if not ok and why.startswith(("Cornifer's Monday rank file is missing", "Cornifer file is not from")):
            log("WAIT %s: %s (will re-check every 15 min until noon ET)" % (t["id"], why)); continue
        if not ok:
            st[t["id"]] = {"state": "held", "why": why}; log("HOLD %s: %s" % (t["id"], why))
            if not dry: tell_head("SPRINT HOLD: %s touch to %s NOT sent: %s. If they replied, it's yours (don't auto-answer)." % (t["id"], t["lead"], why))
            continue
        if dry:
            print("WOULD SEND %s to %s now:\n%s\n" % (t["id"], t["lead"], timur_text() if t.get("gmail") else t["text"])); continue
        try:
            mid, note = send_timur(t) if t.get("gmail") else send_instantly(t)
        except Exception as e:
            log("send error %s: %s (will retry next run)" % (t["id"], e)); continue
        if not mid:
            log("FAILED %s: %s" % (t["id"], note)); tell_head("SPRINT: %s send FAILED: %s. Will retry next run." % (t["id"], note)); continue
        st[t["id"]] = {"state": "sent", "mid": mid, "at": now.isoformat(), "note": note}
        json.dump(st, open(STATE, "w"), indent=1)
        log("SENT %s to %s | %s | %s" % (t["id"], t["lead"], mid, note)); log_leadstatus(t, mid, note)
        tell_head("SPRINT SENT: %s to %s at %s ET, MID %s (%s). Logged in LEAD-STATUS." % (t["id"], t["lead"], now.strftime("%H:%M"), mid, note))
    if not dry: json.dump(st, open(STATE, "w"), indent=1)
    # one end-of-day summary once every touch for today is settled
    todays = [t for t in TOUCHES if t["date"] == today]
    if todays and not dry and all(st.get(t["id"], {}).get("state") in ("sent", "held") for t in todays) and not st.get("summary_" + today):
        lines = ["%s: %s%s" % (t["id"], st[t["id"]]["state"].upper(), (" MID " + st[t["id"]].get("mid", "")) if st[t["id"]]["state"] == "sent" else " (" + st[t["id"]].get("why", "") + ")") for t in todays]
        tell_head("SPRINT DAY REPORT %s: " % today + " | ".join(lines))
        st["summary_" + today] = True; json.dump(st, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    if not ({"--status", "--dry"} & set(sys.argv)):   # 12-10 (head 1210-120319-2a4a): the $247-by-Dec-3 offer expired; never send again
        sys.exit(0)
    main()
