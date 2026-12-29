#!/usr/bin/env python3
"""Send ONE approved email from zayden@webblaze.io (Gmail) as a reply inside a lead's existing thread.
Thread data (their address, their last Message-ID, subject) comes from replies/gmail_move_threads.json, captured from
the Instantly export so it works after Instantly closes. Head-approved 11-30 (task 1130-155127): exact texts only.

  python3 gmail_thread_send.py <key> <body.txt>            dry run: prints headers + text, checks guards
  python3 gmail_thread_send.py <key> <body.txt> --send     sends once, verifies in Gmail Sent, prints MID
Guards (any fail = exit 2, nothing sent): recipient + In-Reply-To present and well-formed; nothing already sent by
us from Gmail to this address since 11-30 (no double send); no NEW mail from them in Gmail since we captured the
thread (if they wrote, a human must look first; All Mail + Spam since 12-17); contact_rules 2-day / max-3
across every tool (12-17); not on the opt-out list, address or domain (12-29)."""
import imaplib, json, os, re, smtplib, sys, time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
USER = "zayden@webblaze.io"; PW = open(os.path.expanduser("~/.maya-gmail-pass")).read().strip()
THREADS = json.load(open(os.path.join(HERE, "replies", "gmail_move_threads.json")))


def guard(t):
    """Allowed only if we are answering THEIR newest email and have not already answered it.
    (2026-11-30: a blanket 'anything sent since 11-30' rule would block every approved follow-up.)"""
    if not re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", (t["to"] or "").lower()): return "bad recipient %r" % t["to"]
    if not re.fullmatch(r"<[^<>\s]+@[^<>\s]+>", t.get("in_reply_to") or ""): return "bad In-Reply-To %r" % t.get("in_reply_to")
    # 12-29 Hermes (head 1229-191858-ba24): the sequencer's own do-not-email gate (exact address + whole business domain).
    # Can't read the list = do not send.
    try:
        import sequence; opt = sequence.optout_hit("", t["to"])
    except Exception as e:
        return "OPT-OUT check failed (%s) - not sending" % (str(e) or type(e).__name__)
    if opt: return "DO NOT EMAIL %s - %s" % (t["to"], opt)
    import email as _em
    from email.utils import parsedate_to_datetime as _pd
    M = imaplib.IMAP4_SSL("imap.gmail.com"); M.login(USER, PW)
    def msgs(box, q):
        M.select(box, readonly=True); typ, d = M.search(None, q); out = []
        for i in (d[0].split() if d and d[0] else []):
            typ, x = M.fetch(i, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID DATE)])"); h = _em.message_from_bytes(x[0][1])
            out.append(((h["Message-ID"] or "").strip(), _pd(h["Date"])))
        return sorted(out, key=lambda z: z[1])
    # 12-17 Garbo: was INBOX only, so a reply that went to Spam or got archived was missed (we'd answer an OLDER email).
    # Now All Mail (minus our own) + Spam; business = whole domain, freemail = that exact address (contact_rules.terms).
    import contact_rules
    term = contact_rules.terms([t["to"]])[0]
    inbound = sorted(msgs('"[Gmail]/All Mail"', '(FROM "%s" NOT FROM "%s" SINCE 30-Nov-2026)' % (term, USER))
                     + msgs('"[Gmail]/Spam"', '(FROM "%s" SINCE 30-Nov-2026)' % term), key=lambda z: z[1])
    outbound = msgs('"[Gmail]/Sent Mail"', '(TO "%s" SINCE 30-Nov-2026)' % t["to"])
    M.logout()
    if inbound:
        newest_mid, newest_at = inbound[-1]
        if t["in_reply_to"] != newest_mid:
            return "they have a NEWER email (%s at %s) than the one this replies to - a human must look first" % (newest_mid, newest_at)
        if outbound and outbound[-1][1] > newest_at: return "ALREADY_SENT (we already answered their %s email)" % newest_at
    elif outbound:
        return "ALREADY_SENT (%d Gmail email(s) to %s since 11-30 and no new email from them)" % (len(outbound), t["to"])
    # 12-17 Garbo: Zayden's 2-day rule + head's max-3-unanswered, across EVERY tool and thread to this person/company
    # (head 1216-150527-1f65). Any IMAP trouble = do not send (fail closed).
    try:
        why = contact_rules.verdict(contact_rules.history([t["to"]]))
    except Exception as e:
        return "CONTACT RULES check failed (%s) - not sending" % (str(e) or type(e).__name__)
    if why: return "CONTACT RULES: " + why
    return None


def build(t, text):
    from email_v2 import SIG
    msg = EmailMessage()
    msg["From"] = formataddr(("Zayden Zukerman", USER)); msg["To"] = t["to"]
    subj = t["subject"] or ""
    msg["Subject"] = subj if subj.lower().startswith("re:") else "Re: " + subj
    msg["In-Reply-To"] = t["in_reply_to"]; msg["References"] = t["in_reply_to"]
    msg["Message-ID"] = make_msgid(domain="webblaze.io")
    msg.set_content(text.strip() + "\n")
    paras = [p.strip() for p in text.strip().split("\n\n") if p.strip()]
    html = "".join('<p style="margin:0 0 14px">%s</p>' % p.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>") for p in paras)
    msg.add_alternative('<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222">%s%s</div>' % (html, SIG), subtype="html")
    return msg


def main():
    key, body_path, go = sys.argv[1], sys.argv[2], "--send" in sys.argv
    t = THREADS[key]; text = open(body_path).read()
    msg = build(t, text)
    print("FROM: %s | TO: %s | SUBJECT: %s | In-Reply-To: %s\n---\n%s---" % (msg["From"], msg["To"], msg["Subject"], msg["In-Reply-To"], text.strip() + "\n"))
    why = guard(t)
    if why: print("BLOCKED:", why); sys.exit(2)
    if not go: print("(dry run - guards passed, add --send)"); return
    s = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60); s.login(USER, PW); s.send_message(msg); s.quit()
    time.sleep(5)
    M = imaplib.IMAP4_SSL("imap.gmail.com"); M.login(USER, PW); M.select('"[Gmail]/Sent Mail"', readonly=True)
    typ, d = M.search(None, '(HEADER Message-ID "%s")' % msg["Message-ID"]); M.logout()
    print("SENT %s | %s" % (msg["Message-ID"], "VERIFIED in Gmail Sent" if d and d[0] else "NOT YET in Sent"))


if __name__ == "__main__":
    main()
