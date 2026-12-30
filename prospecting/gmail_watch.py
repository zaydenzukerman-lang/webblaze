#!/usr/bin/env python3
"""Watch Zayden's own Gmail (zayden@webblaze.io) for replies from leads.

Why (2026-11-27): Chris Coles replied "Sure. Send me an invite for another call." on Nov 20 5:28pm and nobody saw it
for 7 days. closer.py only reads the Instantly unibox, sequence.py only its own sequence leads, and my "watching" was a
manual backlog line no session ran. This runs every 15 min (launchd com.webblaze.gmailwatch).

A message is flagged when it's from a person (not automation) AND either:
  - the sender's email or domain appears in LEAD-STATUS.md, or
  - the sequencer has ever emailed that address or domain (sequence/leads.json), or
  - it replies to (In-Reply-To / References) a message we sent from this account (last 180 days).
Flag = team.py task to head + email (Garbo) with the sender, subject and the new text. NEVER replies to anyone.
Read-only: uses BODY.PEEK, so it never marks mail as read.

  python3 gmail_watch.py            # normal run
  python3 gmail_watch.py --dry      # show what it would flag, change nothing
  python3 gmail_watch.py --seed     # mark everything currently in the inbox as already seen (first install)
"""
import email, imaplib, json, os, re, socket, subprocess, sys, time
os.environ["TZ"] = "America/New_York"; time.tzset()   # 12-21 Garbo: Mac TZ follows Zayden (Berlin 12-21); this runs on Miami time
from email.header import decode_header, make_header
from email.utils import parseaddr

HERE = os.path.dirname(os.path.abspath(__file__))
USER = "zayden@webblaze.io"
PW = open(os.path.expanduser("~/.maya-gmail-pass")).read().strip()
SEEN = os.path.join(HERE, ".gmail_watch_seen.json")
LOG = os.path.join(HERE, "gmail_watch.log")
LEADSTATUS = os.path.join(HERE, "LEAD-STATUS.md")
TEAM = os.path.expanduser("~/claude-telegram-bot/team.py")
LOOKBACK_DAYS = 14
SENT_LOOKBACK_DAYS = 180   # 12-29 (Garbo): was 14 too, so a late reply to an email older than 2 weeks matched nothing
SEQ_DB = os.path.join(HERE, "sequence", "leads.json")
EXTRA_DOMAINS = {"euroautopartsdepot.com", "integramarinas.com", "williamsislandmarina.com"}
# Leads whose replies/bookings also go straight to Mimir (head 11-30: Chris "books or names a time" -> head + Mimir at once)
MIMIR_DOMAINS = {"savingspestcontrol.com", "wearebuggedout.com"}
OUR_DOMAINS = ("webblaze.io", "meetwebblaze.com", "nowwebblaze.com", "appwebblaze.com", "getwebblaze.com",
               "hubwebblaze.com", "trywebblaze.com", "hqwebblaze.com", "prowebblaze.com")
AUTO_SENDERS = ("noreply", "no-reply", "donotreply", "mailer-daemon", "postmaster", "calendar-notification",
                "notifications@", "dmarc", "@google.com", "@calendly.com", "@instantly.ai", "@freshbooks.com",
                "@stripe.com", "@accounts.google.com")
AUTO_SUBJECTS = ("accepted:", "declined:", "invitation:", "updated invitation", "report domain:", "dmarc",
                 "delivery status notification", "undeliverable", "automatic reply", "out of office")


def log(m):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), m); print(line)
    open(LOG, "a").write(line + "\n")


def hdr(v):
    try: return str(make_header(decode_header(v or "")))
    except Exception: return v or ""


FREE = {"gmail.com", "yahoo.com", "aol.com", "hotmail.com", "outlook.com", "icloud.com", "bellsouth.net", "comcast.net",
        "att.net", "msn.com", "me.com", "live.com", "ymail.com"}


def seq_keys():
    """12-29 (Garbo): (emails, domains) of every business the sequencer has emailed. sequence.py check() only looks at
    status sent/bounced, so once a lead was 'done' (all follow-ups out) a late or brand-new email from them reached nobody."""
    try: db = json.load(open(SEQ_DB, encoding="utf-8"))
    except Exception as e: log("sequence/leads.json unreadable (%s): LEAD-STATUS leads only this run" % e); return set(), set()
    db = [x for x in db if any(s.get("sent_at") for s in x.get("steps") or [])]
    emails = {(x.get("to") or "").lower() for x in db} - {""}
    domains = {(x.get("domain") or "").lower() for x in db} | {e.split("@")[-1] for e in emails}
    return emails, domains - FREE - {""}


def seq_lead(frm, refs):
    """The sequencer lead this mail belongs to: by the email it answers, else by sender address, else by business domain."""
    try: db = [x for x in json.load(open(SEQ_DB, encoding="utf-8")) if x.get("steps")]
    except Exception: return None
    rids = set(re.findall(r"<[^>]+>", refs)); d = frm.split("@")[-1]
    return next((x for x in db if any((s.get("message_id") or "").lower() in rids for s in x["steps"])), None) or \
           next((x for x in db if (x.get("to") or "").lower() == frm), None) or \
           next((x for x in db if d not in FREE and d in ((x.get("domain") or "").lower(), (x.get("to") or "").lower().split("@")[-1])), None)


def says_stop(msg, frm, subj):
    """12-30 (Garbo): True if a PERSON's new text is an opt-out (same rules as sequence.check()). Auto-replies and newsletters
    ("unsubscribe" in the footer) never count."""
    if (msg.get("Auto-Submitted") or "no").strip().lower() != "no": return False
    if msg.get("List-Unsubscribe") or msg.get("List-Id") or (msg.get("Precedence") or "").strip().lower() in ("bulk", "list", "junk"): return False
    import closer
    text = new_text(body_text(msg))
    return bool(text) and closer.classify(frm, subj, text) == "negative"


def suppress(x, frm, subj):
    """12-30 (Garbo): put a cold lead's opt-out on the do-not-email list right away. sequence.check() only does that for leads
    whose follow-ups are still running, so a late "stop" from a finished lead was never recorded. Returns what was added."""
    import feed_campaign
    have = feed_campaign.offline_blocklist(); added = []
    for v in dict.fromkeys([(x.get("to") or "").lower(), frm, (x.get("domain") or "").lower()]):
        if v and v not in have and v not in FREE:
            feed_campaign.add_optout(v, "gmail_watch: " + subj[:60]); added.append(v)
    return added


def lead_keys():
    txt = open(LEADSTATUS, encoding="utf-8").read().lower()
    emails = set(re.findall(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", txt))
    emails = {e for e in emails if not e.endswith(OUR_DOMAINS)}
    domains = {e.split("@")[1] for e in emails}
    # 2026-12-16: lead domains with no email address in LEAD-STATUS (Euro Auto Parts: email euroapd.com, site euroautopartsdepot.com)
    return emails, (domains - FREE) | EXTRA_DOMAINS


def body_text(msg):
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            try: return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore")
            except Exception: pass
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            try: return re.sub(r"<[^>]+>", " ", part.get_payload(decode=True).decode("utf-8", "ignore"))
            except Exception: pass
    return ""


def new_text(t):
    return re.split(r"\n\s*On .{5,160}wrote:|\n-{2,}\s*Original Message|\nFrom: ", t, maxsplit=1)[0].strip()


def fetch_headers(M, ids):
    """[(seq, Message-ID header bytes)] for ids, in ONE IMAP FETCH."""
    if not ids: return []
    typ, d = M.fetch(b",".join(ids), "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
    return [(it[0].split()[0], it[1]) for it in (d or []) if isinstance(it, tuple)]


def connect(tries=6, wait=5):
    """12-23 (Garbo): right after the Mac wakes, launchd fires this before Wi-Fi is up, so DNS fails (exit 1).
    Retry DNS failures only, for ~25 s; anything else, or the last failure, still raises."""
    for n in range(tries):
        try: return imaplib.IMAP4_SSL("imap.gmail.com", timeout=60)
        except socket.gaierror:
            if n == tries - 1: raise
            time.sleep(wait)


def main():
    dry, seed = "--dry" in sys.argv, "--seed" in sys.argv
    seen = set(json.load(open(SEEN))) if os.path.exists(SEEN) else set()
    emails, domains = lead_keys()
    cold_emails, cold_domains = seq_keys()
    # 12-20 (Garbo): 60 s socket timeout. A lid-closed Mac sleeps mid-run; with no timeout the run hung until wake and
    # launchd skips every 15-min interval while it hangs. Now it fails fast and the next interval starts clean.
    M = connect(); M.login(USER, PW)
    since = time.strftime("%d-%b-%Y", time.localtime(time.time() - LOOKBACK_DAYS * 86400))
    M.select('"[Gmail]/Sent Mail"', readonly=True)
    typ, data = M.search(None, "(SINCE %s)" % time.strftime("%d-%b-%Y", time.localtime(time.time() - SENT_LOOKBACK_DAYS * 86400)))
    our_mids = set()
    # 12-20 (Garbo): ONE batched header fetch instead of one round trip per message (~250 trips = ~50 s, longer than
    # a lid-closed Mac's ~45 s DarkWake, so every run died mid-way). Same regex, same set.
    for seq, hb in fetch_headers(M, data[0].split() if data and data[0] else []):
        m = re.search(rb"<[^>]+>", hb)
        if m: our_mids.add(m.group(0).decode().lower())
    flagged = []
    # 2026-12-07: also scan Spam (Dascor's reply landed there and was never seen). Same rules, same seen-set.
    for box in ("INBOX", '"[Gmail]/Spam"'):
      M.select(box, readonly=True)
      typ, data = M.search(None, "(SINCE %s)" % since)
      spam = "Spam" in box
      ids = data[0].split() if data and data[0] else []
      # 12-20 (Garbo): batched Message-ID pre-check; full download ONLY for mail not in the seen-set. A message the
      # pre-check can't read (no Message-ID) still gets the full fetch, so the rules below run exactly as before.
      pre = {seq: (email.message_from_bytes(hb).get("Message-ID") or "").strip().lower() for seq, hb in fetch_headers(M, ids)}
      for i in ids:
          if pre.get(i) and pre[i] in seen: continue
          typ, d = M.fetch(i, "(BODY.PEEK[])")
          msg = email.message_from_bytes(d[0][1])
          mid = (msg.get("Message-ID") or "").strip().lower()
          if not mid or mid in seen: continue
          seen.add(mid)
          if seed: continue
          frm = parseaddr(msg.get("From") or "")[1].lower()
          subj = hdr(msg.get("Subject"))
          if not frm or frm.endswith(OUR_DOMAINS): continue
          cold = frm in cold_emails or frm.split("@")[-1] in cold_domains
          known = frm in emails or frm.split("@")[-1] in domains or cold
          calendar = subj.lower().startswith(("accepted:", "invitation:", "updated invitation", "new event:"))
          # 2026-11-30: Chris Coles' first booking arrived as a Google Calendar "Accepted:" FROM his own address.
          # From a known lead, a calendar email IS the booking signal -> flag it, never skip it.
          if calendar and known:
              flagged.append((frm, subj, msg.get("Date"), new_text(body_text(msg))[:400], "BOOKING (calendar email from a known lead)" + (" + FOUND IN SPAM" if spam else "")))
              continue
          # 2026-12-16 (head c268): a Calendly booking/cancel ("New Event: <name> - <time>") comes FROM @calendly.com and
          # was dropped by AUTO_SENDERS. Any booking is top priority -> flag it to head with the exact text.
          if frm.endswith("calendly.com") and subj.lower().startswith(("new event:", "canceled:", "cancelled:", "updated event:", "rescheduled")):
              flagged.append((frm, subj, msg.get("Date"), new_text(body_text(msg))[:2000], "BOOKING (Calendly)" + (" + FOUND IN SPAM" if spam else "")))
              continue
          if any(a in frm for a in AUTO_SENDERS): continue
          if any(subj.lower().startswith(a) or a in subj.lower() for a in AUTO_SUBJECTS): continue
          refs = " ".join([msg.get("In-Reply-To") or "", msg.get("References") or ""]).lower()
          is_reply = any(r in our_mids for r in re.findall(r"<[^>]+>", refs))
          in_status = frm in emails or frm.split("@")[-1] in domains
          if not (is_reply or in_status or cold): continue
          auto = (msg.get("Auto-Submitted") or "no").strip().lower() != "no"   # 12-29: "Office Closed Re: ..." has no usual out-of-office subject
          why = " + ".join(x for x, ok in (("known lead (LEAD-STATUS)", in_status), ("business we cold-emailed (sequencer)", cold and not in_status), ("reply to our email", is_reply), ("looks like an AUTO-REPLY", auto), ("FOUND IN SPAM", spam)) if ok)
          # 12-30 (Garbo): a "stop" from a cold sequencer lead is suppressed on the spot. Warm leads (LEAD-STATUS) and anything
          # that isn't an answer to our mail only get a label: those are decided by hand.
          try:
              if says_stop(msg, frm, subj):
                  x = seq_lead(frm, refs)
                  if x and not in_status and (is_reply or subj.lower().startswith("re:")):
                      got = ["(dry run)"] if dry else suppress(x, frm, subj)
                      why += " + OPT-OUT: %s is on the do-not-email list%s, no reply needed" % (x.get("domain"), " (added %s)" % ", ".join(got) if got else " already")
                  else: why += " + LOOKS LIKE A STOP (not suppressed, check by hand)"
          except Exception as e: log("opt-out check failed for %s: %s" % (frm, e)); why += " + OPT-OUT CHECK FAILED, read it by hand"
          flagged.append((frm, subj, msg.get("Date"), new_text(body_text(msg))[:2000], why))
    M.logout()
    for frm, subj, date, text, why in flagged:
        (print if dry else log)("FLAG %s | %s | %s | %s" % (frm, subj, date, why))
        task = ("New reply in ZAYDEN'S GMAIL (zayden@webblaze.io), not Instantly. From: %s | Subject: %s | Date: %s | Why flagged: %s.\n"
                "Their EXACT words:\n%s\n\nEvery human reply from a LEAD-STATUS lead is flagged, yes or no. Garbo brings a draft; nothing is sent without head's OK."
                % (frm, subj, date, why, text))
        if not dry:
            mimir = frm.split("@")[-1] in MIMIR_DOMAINS or why.startswith("BOOKING")
            for who in ("head", "email") + (("support",) if mimir else ()):
                try: subprocess.run(["python3", TEAM, "ask", who, task], capture_output=True, timeout=60)
                except Exception as e: log("team.py %s failed: %s" % (who, e))
    if dry:
        print("DRY: would flag %d message(s); seen-set NOT saved" % len(flagged)); return
    json.dump(sorted(seen), open(SEEN, "w"))
    log("%s: %d flagged, %d seen total" % ("seeded" if seed else "checked", len(flagged), len(seen)))


if __name__ == "__main__":
    main()
