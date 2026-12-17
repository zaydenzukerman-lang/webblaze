"""Per-person email spacing + cap, read from Gmail itself (so it covers EVERY tool: sequencer, hand sends, re-opens,
post-call, Instantly-era Gmail). head 1216-150527-1f65:
  - Zayden (hard rule): never more than one email to the same person within 2 days (repeated emails look desperate).
  - head: max 3 emails per person while they haven't answered, then stop.
  - a COLD first email never goes to anyone we've emailed before or who has ever written to us (open thread).
Replying to THEIR newer email is always allowed by the 2-day rule (it's our turn in a conversation).

  from contact_rules import history, verdict
  h = history(["jo@acme.com"], ["acme.com"])          # raises on IMAP trouble -> caller must NOT send (fail closed)
  why = verdict(h, cold_first=True)                    # None = OK to send, else the reason

CLI (read-only): python3 contact_rules.py ADDRESS [DOMAIN ...]
"""
import email, imaplib, os, re, sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

USER = "zayden@webblaze.io"
GAP_DAYS = 2      # calendar days: sent Mon -> earliest next is Wed (never back-to-back days, never same day)
MAX_UNANSWERED = 3
FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "bellsouth.net", "msn.com",
            "live.com", "comcast.net", "att.net", "ymail.com", "me.com", "mac.com", "verizon.net", "cox.net", "earthlink.net",
            "sbcglobal.net", "protonmail.com", "proton.me", "googlemail.com", "yahoo.co.uk", "rocketmail.com"}


def terms(addrs, domains=()):
    """Gmail search terms: a business domain covers everyone at the company; freemail = that exact address only."""
    out = set()
    for a in addrs:
        a = (a or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,24}", a): continue
        d = a.split("@", 1)[1]
        out.add(a if d in FREEMAIL else d)
    for d in domains:
        d = re.sub(r"/.*$", "", re.sub(r"^(https?://)?(www\.)?", "", (d or "").strip().lower()))
        if re.fullmatch(r"[a-z0-9.\-]+\.[a-z]{2,24}", d) and d not in FREEMAIL: out.add(d)
    return sorted(out)


def _login():
    M = imaplib.IMAP4_SSL("imap.gmail.com"); M.login(USER, open(os.path.expanduser("~/.maya-gmail-pass")).read().strip()); return M


def _dates(M, box, raw):
    typ, _ = M.select(box, readonly=True)
    if typ != "OK": raise RuntimeError("can't open %s" % box)
    typ, d = M.uid("SEARCH", "X-GM-RAW", '"%s"' % raw)
    if typ != "OK": raise RuntimeError("search failed %s: %s" % (box, raw))
    uids = d[0].split() if d and d[0] else []
    out = {}
    if uids:
        typ, rows = M.uid("FETCH", b",".join(uids), "(BODY.PEEK[HEADER.FIELDS (DATE MESSAGE-ID)])")
        for r in rows:
            if not isinstance(r, tuple): continue
            h = email.message_from_bytes(r[1])
            try: dt = parsedate_to_datetime(h["Date"])
            except Exception: continue
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            out[(h["Message-ID"] or "").strip() or ("uid", box, len(out))] = dt
    return out


def history(addrs, domains=(), M=None):
    """{'terms', 'sent': [dt], 'inbound': [dt]} across All Mail (+ Spam for inbound). Drafts never count. Raises on error."""
    ts = terms(addrs, domains)
    if not ts: raise ValueError("no address/domain to search")
    own = M is None
    M = M or _login()
    try:
        sent = _dates(M, '"[Gmail]/All Mail"', "from:me -in:drafts {to:%s cc:%s}" % (" to:".join(ts), " cc:".join(ts)))
        inbound = _dates(M, '"[Gmail]/All Mail"', "-from:me {from:%s}" % " from:".join(ts))
        inbound.update(_dates(M, '"[Gmail]/Spam"', "{from:%s}" % " from:".join(ts)))
    finally:
        if own:
            try: M.logout()
            except Exception: pass
    return dict(terms=ts, sent=sorted(sent.values()), inbound=sorted(inbound.values()))


def verdict(h, cold_first=False, now=None, gap_days=GAP_DAYS, max_unanswered=MAX_UNANSWERED, cold_followup=False):
    """None = OK to send one email now. Otherwise a short reason (caller does not send).
    cold_followup=True (sequencer follow-ups): the cap counts EVERY email we ever sent them, not just unanswered ones."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None: now = now.astimezone()
    sent, inbound = h["sent"], h["inbound"]
    if cold_first and (sent or inbound):
        return "PRIOR CONTACT (%d sent by us%s, %d from them) - not a cold lead" % (
            len(sent), ", last %s" % sent[-1].astimezone().strftime("%m-%d") if sent else "", len(inbound))
    last_in = inbound[-1] if inbound else None
    unanswered = [s for s in sent if not last_in or s > last_in]
    if last_in and (not sent or last_in > sent[-1]):
        return None                                   # they wrote last: answering them is fine
    if unanswered:
        local_today = now.astimezone().date(); last = unanswered[-1].astimezone().date()
        if (local_today - last).days < gap_days:
            return "GAP: last email to them %s, next allowed %s (2-day rule)" % (last, last + timedelta(days=gap_days))
    if cold_followup and len(sent) >= max_unanswered:
        return "CAP: %d emails already sent to them in total (max %d) - stop" % (len(sent), max_unanswered)
    if len(unanswered) >= max_unanswered:
        return "CAP: %d unanswered emails already (max %d) - stop" % (len(unanswered), max_unanswered)
    return None


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    a = [x for x in sys.argv[1:] if "@" in x]; d = [x for x in sys.argv[1:] if "@" not in x]
    h = history(a, d)
    print("terms:", h["terms"])
    print("sent by us: %d %s" % (len(h["sent"]), [s.astimezone().strftime("%Y-%m-%d %H:%M") for s in h["sent"]]))
    print("from them: %d %s" % (len(h["inbound"]), [s.astimezone().strftime("%Y-%m-%d %H:%M") for s in h["inbound"]]))
    print("cold first email:", verdict(h, cold_first=True) or "OK")
    print("next email (follow-up/reply):", verdict(h) or "OK")
