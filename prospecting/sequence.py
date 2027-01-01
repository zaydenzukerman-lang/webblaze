#!/usr/bin/env python3
"""
Personal-email sequencer: owner-named, problem-proven emails from zayden@webblaze.io, no preview, goal = a booked call.

  python3 sequence.py queue [--limit 10]      pull top LeadFinder leads not yet in the sequence -> drafts -> sequence/approve.html
  python3 sequence.py approve [--skip a.com,b.com]   approve everything queued (minus skips)
  python3 sequence.py send [--dry-run]         send what is due: step 0 (approved), step 1 (+3 days), step 2 (+7 days); stops on reply/booking
  python3 sequence.py check                    scan Gmail for replies, bookings, bounces (bounce -> lead marked bounced, never re-pitched; 2+ bounces in a day or >3% over 7 days w/ 30+ sends -> sequence/PAUSED)
  python3 sequence.py status                   one-screen summary
  python3 sequence.py test <email>             send step 0 for the first queued lead to <email> (to see it)

Rules baked in: DAILY_CAP sends/day, 20s between sends, every email has an opt-out line, nothing is claimed that LeadFinder didn't verify.
"""
import argparse, email, html, imaplib, json, os, re, smtplib, subprocess, sys, time
os.environ["TZ"] = "America/New_York"; time.tzset()   # 12-21 Garbo (head 1221-213151-2e88): the Mac follows Zayden's location (Europe/Berlin 12-21).
# Every clock read below (today, NO_SEND_DAYS, due dates, FU_MIN_GAP, bounce windows, sent_at stamps) is Miami time, whatever the Mac says.
import comp_name_clean   # 12-13 Cornifer: tidy keyword-stuffed Maps competitor names for the step-0 line
import socket; socket.setdefaulttimeout(90)  # 2026-11-02: an IMAP read hung 3 days after the Mac slept mid-connection; never block forever
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
DIR = os.path.join(HERE, "sequence"); os.makedirs(DIR, exist_ok=True)
DB = os.path.join(DIR, "leads.json"); APPROVE = os.path.join(DIR, "approve.html"); LOG = os.path.join(DIR, "sequence.log")
LF_LEADS = os.path.join(HERE, "leadfinder", "leads.json"); LF_SENT = os.path.join(HERE, "leadfinder", "sent_personal.json")
USER = "zayden@webblaze.io"; NAME = "Zayden Zukerman"
PW = open(os.path.expanduser("~/.maya-gmail-pass")).read().strip()
CAL = "https://calendly.com/zayden-webblaze/30min"
SEO_SHARE = 6             # head 1216-152506-56b2: was 4. +2 = the site-track first-email slots moved to the $99 Fix-Up (2-week test
                          # from Thu 12-17, report replies per offer ~12-31). Revert = SEO_SHARE 4, SITE_CAP 4, SITE_PREVIEW_ONLY False.
                          # 12-07: restored after Instantly dedupe (instantly_hit/hold_instantly_dupes); sim showed 0 overlap
DAILY_CAP = 10            # raise to 20 once a business mailing address is in the footer (CAN-SPAM)
SITE_PREVIEW_ONLY = True  # head 1216-152506-56b2: site-track first emails ONLY carry a daily preview (daily_previews.py, 2/day, Zayden's
                          # standing system, untouched). Non-preview site leads no longer get a cold first email (those slots = $99 track).
SITE_CAP = 2              # head 1216-152506-56b2: was 4 -> 2 = the 2 daily previews; the other 2 moved to SEO_SHARE ($99). Orig: head 12-07 (1207-183608): NEW site-track first emails/day. zayden@webblaze.io is the only inbox.
                          # Ramp +2/day per week ONLY if bounces stay under 2% and no spam blocks. SEO = SEO_SHARE; totals = TOTAL_CAP.
TOTAL_CAP = 16            # head 1210-031323-3746: FULL-cap days send at most this many emails in total. Follow-ups go first
                          # (hot leads, then oldest due); new first emails fill what is left, up to NEW_CAP. Half-cap days unchanged.
NEW_CAP = 8               # head 1210-031323-3746: max NEW first emails on a full day (on top of SITE_CAP/SEO_SHARE/DAILY_CAP)
SITE_SKIP_NICHE = r"attorney|lawyer|law firm|law office|\blegal\b"   # head 12-07 (1207-183608): attorney/law-office leads held off the site track

# head 12-08 (1208-142502-6917): sending was paused 12-08 for 4 bounces in a week (6.6%). Restart at HALF volume for the
# first 3 send days, then normal caps. During half volume DAILY_CAP counts EVERY email (follow-ups first), not just new
# ones, so the whole day really is half (last week ~10/day).
# Auto-pause (head 12-08 1208-144239-9ddc; a %/day rule tripped on noise: 1 bounce in 5 = 20%): pause when ONE send day
# has >= BOUNCE_PAUSE_DAY bounces, OR the rolling BOUNCE_WINDOW_DAYS window has >= BOUNCE_MIN_SENDS sends and a bounce
# rate over BOUNCE_PAUSE_PCT. Only send days from RESTART_DAY on count. Pausing writes sequence/PAUSED; every run stops
# until a person deletes it. Each trigger is logged in sequence/pause_log.json so deleting PAUSED doesn't re-trip on
# the same bounces -- only a NEW bounce can pause again.
RESTART_DAY = "2026-12-09"
HALF_UNTIL = "2026-12-11"         # Wed 12-09, Thu 12-10, Fri 12-11 at half caps; Mon 12-14 back to SITE_CAP/SEO_SHARE/DAILY_CAP
NO_SEND_DAYS = {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"}   # head 1210-212137-8950: closed-office holidays, send nothing (check() still runs)
HOLIDAY_WEEK = ("2026-12-22", "2026-12-30")   # head 1219-030651-e480: KEEP sending; first emails sent in this range get tag "holiday-week" so the mid-Jan readout can split them out
BOUNCE_PAUSE_DAY = 2              # bounces on one send day
BOUNCE_PAUSE_PCT = 3.0            # rolling-window bounce rate...
BOUNCE_MIN_SENDS = 30             # ...only once the window has this many sends
BOUNCE_WINDOW_DAYS = 7
PAUSE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sequence", "PAUSED")
SENT_DAY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sequence", "last_send_day")   # 12-21: one send run per Miami day
SEND_WINDOW = ((9, 30), (16, 0))   # 12-21 head 2e88 + 0320 (widened to 12:00: Mac sleeps on battery while he travels): send only Mon-Fri inside this window, Miami time. launchd fires every 30 min; this gate decides.
# 12-22 head 1222-211219-c01e: TEMPORARILY 9:30-16:00 ET while the Mac is on Berlin time (every missed window = lid closed; he opens it
# Berlin evenings = Miami early afternoon). PUT IT BACK TO (12, 0) when the Mac is back on Miami time. The marker-trust window
# (marker_untrusted) follows automatically: window start .. end + 1 h (now 9:30-17:00, back to 9:30-13:00 on revert).
def send_gate(n=None):
    """None = OK to send now; else the reason to skip. Miami clock (TZ pinned above). A window missed (Mac asleep) = no send that day;
    due dates are >= checks, so the next send day picks the missed emails up, oldest first, under the normal caps."""
    n = n or datetime.now()
    if n.weekday() >= 5: return "weekend (%s)" % n.strftime("%a %Y-%m-%d %H:%M ET")
    if not (SEND_WINDOW[0] <= (n.hour, n.minute) < SEND_WINDOW[1]): return "outside %d:%02d-%d:%02d ET (%s)" % (SEND_WINDOW[0] + SEND_WINDOW[1] + (n.strftime("%a %Y-%m-%d %H:%M ET"),))
    last = (open(SENT_DAY_FILE).read().split("\n", 1)[0].strip() if os.path.exists(SENT_DAY_FILE) else "")   # line 1 = day; line 2 = who wrote it
    if last == n.strftime("%Y-%m-%d"):
        why = marker_untrusted(last)
        if not why: return "already ran a send today (%s)" % last
        log("DAY MARKER IGNORED (%s) -> sending" % why)          # head 1222-145031-31a5: a stray sim-written marker never skips a real send day
    return None
def marker_untrusted(day):
    """'' = trust the marker. Else why not: the file's own mtime (Miami time) must fall on `day`, a weekday, at or after the
    window opens (a real run writes it when it finishes, so up to ~15 min past 12:00 is normal)."""
    m = _rdt.datetime.fromtimestamp(os.stat(SENT_DAY_FILE).st_mtime, _RZ("America/New_York"))
    if m.strftime("%Y-%m-%d") != day: return "says %s but written %s ET" % (day, m.strftime("%a %Y-%m-%d %H:%M"))
    if m.weekday() >= 5: return "written on a weekend (%s)" % m.strftime("%a %H:%M")
    if not (SEND_WINDOW[0] <= (m.hour, m.minute) < (SEND_WINDOW[1][0] + 1, SEND_WINDOW[1][1])): return "written %s ET, outside the send window" % m.strftime("%H:%M")
    return ""
import datetime as _rdt, tempfile as _rtmp   # private aliases: sims patch sequence.datetime / sequence.time, not these
from zoneinfo import ZoneInfo as _RZ
def real_miami_now():
    """12-22 Garbo (Mimir 1222-144840-8153): wall clock from the KERNEL (mtime of a fresh temp file), not time.time()/
    datetime.now(), which replays fake. A Hermes replay faked Tue 09:30 on Mon 18:08 ET and wrote '2026-12-22' into the
    real marker, so Tue's real send would have skipped."""
    fd, p = _rtmp.mkstemp(prefix="seq_clock_"); os.close(fd)
    try: ts = os.stat(p).st_mtime
    finally: os.unlink(p)
    return _rdt.datetime.fromtimestamp(ts, _RZ("America/New_York"))
def mark_sent_day(today, started, sent):
    """Write the once-a-day marker ONLY for a real run: SEQUENCE_SIM unset, and the run really STARTED (kernel clock) on
    `today`, a weekday, inside SEND_WINDOW. A skipped write is harmless (later fires are outside the window or capped);
    a wrong write skips a real send day."""
    s = started; bad = []
    if os.environ.get("SEQUENCE_SIM"): bad.append("SEQUENCE_SIM set")
    if s.strftime("%Y-%m-%d") != today: bad.append("real date %s != run date %s" % (s.strftime("%Y-%m-%d"), today))
    if s.weekday() >= 5: bad.append("real day is a weekend")
    if not (SEND_WINDOW[0] <= (s.hour, s.minute) < SEND_WINDOW[1]): bad.append("real start %s ET outside window" % s.strftime("%H:%M"))
    if bad: log("DAY MARKER NOT WRITTEN (%s)" % "; ".join(bad)); return False
    open(SENT_DAY_FILE, "w").write("%s\nreal run pid %d, started %s ET, sent %d\n" % (today, os.getpid(), s.strftime("%H:%M:%S"), sent))
    return True
MAIL_ERRS = []           # 01-01-2027 Garbo: temporary Gmail/SMTP failures in THIS run (contact_guard + the send loop)
MAIL_TRIES_DAY = 3       # a run with such failures leaves the day open for the next 30-min fire, at most this many runs a day (Gmail locks busy IMAP)
def mail_temporary(e):
    """True = worth another run today (connection lost, 4xx 'try later'); False = a real refusal (5xx, bad recipient)."""
    if isinstance(e, smtplib.SMTPServerDisconnected): return True
    if isinstance(e, smtplib.SMTPResponseException): return 400 <= (e.smtp_code or 0) < 500
    return isinstance(e, OSError) and not isinstance(e, smtplib.SMTPException)
def mail_retry_today(today):
    """Before: Gmail down at 9:30 = 'nothing sent this run', yet the day marker was still written, so the whole send day was lost.
    True = don't write the marker, the next fire tries again. Safe to repeat: the caps count today's sends and contact_guard reads Gmail Sent."""
    if not MAIL_ERRS: return False
    f = SENT_DAY_FILE + ".retry"; old = (open(f).read().split() if os.path.exists(f) else [])
    n = (int(old[1]) if len(old) == 2 and old[0] == today and old[1].isdigit() else 0) + 1
    if n >= MAIL_TRIES_DAY: log("MAIL ERRORS %d, try %d of %d -> done for today (%s)" % (len(MAIL_ERRS), n, MAIL_TRIES_DAY, MAIL_ERRS[0])); return False
    if not os.environ.get("SEQUENCE_SIM"): open(f, "w").write("%s %d\n" % (today, n))
    log("MAIL ERRORS %d, try %d of %d -> day stays open, next run tries again (%s)" % (len(MAIL_ERRS), n, MAIL_TRIES_DAY, MAIL_ERRS[0])); return True
PAUSE_LOG = os.path.join(os.path.dirname(PAUSE_FILE), "pause_log.json")
def caps(day=None):
    """(site_cap, seo_share, daily_cap, cap_followups) for `day` (YYYY-MM-DD, default today)."""
    day = day or time.strftime("%Y-%m-%d")
    if RESTART_DAY <= day <= HALF_UNTIL: return SITE_CAP // 2, SEO_SHARE // 2, DAILY_CAP // 2, True
    return SITE_CAP, SEO_SHARE, DAILY_CAP, False


def law_hold(L):
    """Site track: law lead held? (head 1207-183608). Niche label OR domain/page title, because the Maps niche label misses
    lawyers (12-08 head 1208-103045-b5c0: taxattorneyfortlauderdale.com was filed as 'tax preparation'). Same check as
    Cornifer's site_candidates.py refill gate. Returns the reason or ''."""
    if re.search(SITE_SKIP_NICHE, (L.get("niche") or "").lower()): return "niche says law"
    if re.search(SITE_SKIP_NICHE, ((L.get("domain") or "") + " | " + (L.get("title") or "")).lower()): return "domain/title says law"
    return ""
STEP_DAYS = {1: 3, 2: 7}  # follow-ups: days after step 0
FU_MIN_GAP = 2  # 12-14 Hermes: min days between any two emails to the same lead
P = 'style="margin:0 0 14px"'
from email_v2 import SIG  # headshot signature
# head 12-08 (6917): grovelaundry's 12-07 follow-up was blocked 550 5.7.1 "SPAM-like characteristics" (carrierzone filter);
# the 12-01 first email to the same inbox went through. SpamAssassin (Postmark spamcheck, placeholder lead) scores the
# long first email 0 but every SHORT email 1.0-1.3 for one rule: HTML_IMAGE_ONLY (headshot image + under ~2400 bytes of
# text). Same signature without the photo scores 0. So short emails (follow-ups, version B) get the text signature.
SIG_IMG = SIG
SIG_TEXT = SIG.split("<tr>", 1)[0] + "<tr>\n" + SIG.split("</td>\n", 1)[1]     # same block minus the photo cell
SIG_MIN_TEXT = 900      # visible characters needed for the photo signature (calibrated on SpamAssassin: A step 0 = 1121 -> 0 points; follow-ups 350-530 and B 706 -> 1.0-1.3)
import site_verify  # head 12-08 (1208-104945-5647): site-track verdict cache (leadfinder/site_verify.json)
sys.path.insert(0, os.path.join(HERE, "seo")); import greet_rules   # head 1210-034638-95a1: who we greet + owner-address rules


def jload(p, d):
    try: return json.load(open(p))
    except Exception: return d
def jsave(p, o): json.dump(o, open(p, "w"), indent=1)
def log(m):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), m); print(line, flush=True); open(LOG, "a").write(line + "\n")
def now(): return datetime.now().isoformat(timespec="seconds")


# ---------- copy ----------
def title_line(d, ev):
    """Subject + sentence for a bad homepage <title>. 12-31 Sindri 97a3: it said 'the page title Google shows is "Home"', but we only
    read the <title> on the site (Google often rewrites titles), so say only that. Also: a WordPress default title usually DOES hold the
    business name ('Foo - Just another WordPress site'), and titles are cut at 60 characters by leadfinder: never quote a cut one."""
    subj, why = "Your website's page title", "That's the text in the browser tab, and Google can use it in search results."
    if "no <title>" in ev: return subj, "I was on %s and noticed your homepage has no page title. %s" % (d, why)
    m = re.search(r'"(.*)"', ev); t = m.group(1).strip() if m else ""
    if re.search(r"just another wor", t, re.I): return subj, 'I was on %s and noticed the page title on your homepage still says "Just another WordPress site". %s' % (d, why)
    generic = r"home|index|untitled|welcome|my ?site|new page|website|home page|default"
    if t and all(re.fullmatch(generic, x.strip(), re.I) for x in re.split(r"[|\u2013\u2014-]", t)):
        return subj, 'I was on %s and noticed the page title on your homepage is "%s", instead of your business name. %s' % (d, t, why)
    if t and len(t) < 60: return subj, 'I was on %s and noticed the page title on your homepage is "%s". %s' % (d, t, why)
    return "Quick question about %s" % d, "I was looking at %s and had a few ideas for making it bring in more customers." % d


def old_footer(ev):
    """Is the footer year old enough to name? The rule lives in claim_check.old_year(), so the send-time check and the email text always agree."""
    import claim_check; return claim_check.old_year(claim_check._year(ev), datetime.now())


def problem_lines(L):
    """Turn LeadFinder's verified findings into subject + 1-2 plain sentences. Evidence only."""
    d = L["domain"]; kinds = {k: e for k, _, e in L.get("problems", [])}
    if "hacked" in kinds:
        subj, line = "%s has hidden spam links" % d, "I was looking at %s and found hidden links on your homepage to sites selling fake Oakleys, cheap jerseys and Pandora jewelry. Visitors can't see them, but Google can, and it usually means the site was hacked at some point. That can hurt how you show up in searches." % d if "oakley" in kinds["hacked"] else "I was looking at %s and found hidden spam links on your homepage (%s). Visitors can't see them, but Google can, and it usually means the site was hacked at some point." % (d, kinds["hacked"].split("to ", 1)[-1])
    elif "cert" in kinds:
        m = re.search(r"expired (\w+ +\d+ [\d:]+ \d{4})", kinds["cert"])
        exp = datetime.strptime(m.group(1).replace("  ", " "), "%b %d %H:%M:%S %Y") if m else None
        # 2026-12-07: "expired" was printed from the cert's notAfter even when that date is in the FUTURE (the real fault was a
        # hostname mismatch: a shared-host *.bizland.com cert). Only say "expired" when it really has; otherwise say what's wrong.
        if exp and exp < datetime.now(): when = " The site's security certificate expired on %s." % exp.strftime("%B %-d, %Y")
        elif "mismatch" in kinds["cert"].lower(): when = " The security certificate on it belongs to a different website, not yours."
        else: when = ""
        subj, line = "%s shows a security warning" % d, "I pulled up %s and browsers show a security warning before the site even opens.%s That warning scares a lot of people away before they call." % (d, when)
    elif "insecure" in kinds:
        subj, line = '%s shows "Not secure"' % d, 'I pulled up %s and Chrome labels it "Not secure" in the address bar, because the site has no security certificate. A lot of people close a page when they see that.' % d
    elif "down" in kinds:
        subj, line = "%s won't load" % d, "I tried to open %s a couple of times and it wouldn't load, so anyone searching for you right now hits a dead end." % d
    elif "placeholder" in kinds:
        # 12-13 Hermes: never print LeadFinder's raw evidence when it isn't a clean phrase. It can be a cut-off page snippet
        # ('"FL Backsaver | Just another WordPress site Home About Us Our F"') or carry a site_verify note ('"Lorem ipsum" (in a
        # slider/tab/hover box)'). A clean quote prints as before; a messy one prints only the stock phrase inside it, else none.
        ev = re.search(r'"([^"]*)"', kinds["placeholder"]); ev = ev.group(1).strip() if ev else ""
        if re.fullmatch(r"lorem ipsum( dolor sit amet)?|((web ?)?site is )?under construction|just another wordpress site", ev, re.I): q = ev
        else:
            pm = re.search(r"lorem ipsum|just another wordpress site|under construction", ev, re.I)
            q = {"lorem ipsum": "Lorem ipsum", "just another wordpress site": "Just another WordPress site"}.get(pm.group(0).lower(), "under construction") if pm else ""
        subj, line = "Your website still has placeholder text", "I was on %s and noticed it still shows template placeholder text%s." % (d, ' ("%s")' % q if q else "")
    elif "localfile" in kinds:
        subj, line = "An image on %s isn't loading for visitors" % d, "I was on %s and one of the images loads from a file on your own computer, so visitors see a blank spot where it should be." % d
    elif "mobile" in kinds:
        subj, line = "%s on a phone" % d, "I pulled up %s on my phone and it isn't built for mobile, so everything is tiny and hard to tap. Most of your customers are finding you from their phones." % d
    elif "outdated" in kinds and old_footer(kinds["outdated"]):
        y = re.search(r"(\d{4})", kinds["outdated"]).group(1)
        subj, line = "Your website still says %s" % y, "I was on %s and noticed the bottom of the site still says %s. When people see an old year, a lot of them assume the business might be closed." % (d, y)
    elif "brokenimg" in kinds:
        # 12-11 Hermes (head 1211-211037-5bdf): never print LeadFinder's raw evidence (it's a file hash: '1 broken image (e.g. aadc63d8...)').
        # Audit + browser re-check only load https://<domain>, so 'homepage' is true. No visual consequence claimed (not observed).
        one = re.match(r"\s*1 broken image\b", kinds["brokenimg"])
        subj = ("A broken image on %s" if one else "Broken images on %s") % d
        line = ("I was on %s and noticed one of the images on your homepage doesn't load." if one else "I was on %s and noticed some of the images on your homepage don't load.") % d
    elif "title" in kinds:
        subj, line = title_line(d, kinds["title"])
    elif "slow" in kinds:
        subj, line = "%s took a while to load" % d, "I pulled up %s and it %s. Most people give up on a site after about 3 seconds." % (d, kinds["slow"])
    else:
        subj, line = "Quick question about %s" % d, "I was looking at %s and had a few ideas for making it bring in more customers." % d
    extra = [k for k in ("mobile", "outdated") if k in kinds and k not in subj.lower() and k not in line.lower()]
    if "mobile" in extra and "mobile" not in line: line += " It also isn't built for phones."
    if "outdated" in extra and "says" not in line and old_footer(kinds["outdated"]): line += " And the footer still says %s." % re.search(r"(\d{4})", kinds["outdated"]).group(1)
    return subj, line


def cal_button():
    return f"""<table cellpadding="0" cellspacing="0" style="margin:6px 0 8px"><tr><td bgcolor="#F7551F" style="background:#F7551F;border-radius:10px">
<a href="{CAL}" target="_blank" style="display:inline-block;padding:15px 26px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#ffffff;text-decoration:none">Book a call with me on Calendly</a>
</td></tr></table>
<p style="margin:0 0 16px;font-size:13px;color:#666">Or open this link: <a href="{CAL}" style="color:#666">{CAL.replace('https://', '')}</a></p>"""


OPTOUT = '<p style="margin:14px 0 0;font-size:12px;color:#888">Not interested? Just reply "no" and I won\'t email you again.</p>'


def nice_biz(name, domain):
    """'ACCOMPTAX, INC.' -> 'Accomptax'. Registry names are uppercase with legal suffixes."""
    n = re.sub(r"[,.]?\s*\b(inc|llc|l\.l\.c|corp|corporation|co|p\.?a|pllc|ltd|lc)\b\.?$", "", (name or domain).strip(), flags=re.I).strip(" ,.")
    if re.search(r"(&|\band)$", n, re.I): n = (name or domain).strip(" ,.")     # 6917: 'FRANCO & CO' was printed 'Franco &'
    if n.isupper(): n = " ".join(w if w in ("LLC", "PA", "CPA", "AC", "DJ", "USA") else w.capitalize() for w in n.split())
    return n or domain


GENERIC_LOCAL = ("info", "contact", "office", "admin", "hello", "sales", "support", "team", "mail", "frontdesk", "front",
                 "service", "reception", "appointments", "billing", "help", "inquiries", "enquiries", "booking", "web")

def biz_name(L):
    """Business name fit to print, or "" -> templates use neutral wording ("your business").
    2026-12-07 (head): 33 live leads were greeted with a bare domain ("recycler.car-part.com's site") and SEO names
    cut at 60 chars ("Steiger Facial Plastic Surgery: Dr. Jaco..."). Never print a domain or a cut-off name."""
    b = (L.get("business") or "").strip()
    parts = [x.strip() for x in re.split(r"\s+[|\u2013\u2014-]\s+|:\s+", b)] if re.search(r"\s+[|\u2013\u2014-]\s+|:\s+", b) else [b]
    b = parts[0]
    if len(parts) > 1 and re.fullmatch(r"[A-Z&]{2,6}", b) and len(parts[1]) > len(b): b = parts[1]   # 12-16 Garbo: "TCLG | The Campbell Law Group P.A." printed "Tclg"
    if not b or len(b) >= 60: return ""
    if b.lower() == L["domain"].lower() or re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", b.lower()): return ""
    return nice_biz(b, L["domain"])


def name_mismatch(L):
    """Reason string if the greeting name clearly doesn't belong to the address we send to, else "".
    2026-12-07: a lead's yahoo.com address (another person's name) was greeted "Hi Mark," (name guessed from the website, email found elsewhere)."""
    first, last = (L.get("owner_first") or "").strip().lower(), (L.get("owner_last") or "").strip().lower()
    if not first: return ""
    local = (L.get("to") or "").split("@")[0].lower(); letters = re.sub(r"[^a-z]", "", local)
    if not letters or letters.startswith(GENERIC_LOCAL + ("atendimento", "contato", "oficina", "ventas")): return ""
    if first[:3] in letters or (len(last) >= 3 and last[:4] in letters): return ""
    if len(letters) <= 3 and letters[0] == first[0] and (not last or letters[-1] == last[0]): return ""   # initials, e.g. rj@ = Robert J.
    label = re.sub(r"[^a-z]", "", L["domain"].split(".")[0].lower())
    words = re.findall(r"[a-z]{4,}", (L.get("business") or "").lower())
    if (len(label) >= 5 and (label[:5] in letters or letters[:5] in label)) or any(w in letters for w in words): return ""
    return "greeting %r but the address is %s" % (L.get("owner_first"), L.get("to"))


def greet_first(L):
    """First name for "Hi X," or "" (-> "Hi,") when missing or it doesn't match the address.
    head 1210-034638-95a1 (B): no usable owner name -> greet the address owner if the local-part is a plain first name (robert@)."""
    f = "" if name_mismatch(L) or L.get("greet_ok") is False else (L.get("owner_first") or "").strip()   # c5aa: site track rule
    return f or greet_rules.local_first(L.get("to"))


PUBLIC = os.path.join(HERE, "..", "public"); PREVIEWS = os.path.join(DIR, "previews.json")   # {domain: slug}

def preview_url(L):
    slug = L.get("slug") or jload(PREVIEWS, {}).get(L["domain"])
    if slug and os.path.exists(os.path.join(PUBLIC, slug, "email-preview.jpg")):
        return "https://webblaze.io/%s/" % slug
    return None


OWN_PHOTOS = os.path.join(DIR, "own_photos.json")   # {domain: {"own": n, "photos": n, "checked": day, "note": ...}}
def own_stuff(L):
    """What step 0 says the preview was built from. Default 'text' (always true). 'text and photos' only when own_photos.json
    marks this domain as checked AND most of its photos are the client's real ones: their people, office or work (stock/template
    pictures, logos, badges and maps don't count). File missing/broken/odd entry -> 'text', never an error. Head 1230-030734-8085."""
    try:
        m = json.load(open(OWN_PHOTOS))[L["domain"]]
        if m["checked"] and m["photos"] >= m["own"] > m["photos"] / 2: return "text and photos"
    except Exception: pass
    return "text"


def preview_added(pv):
    """{domain: unix time it was first added to previews.json} from git history (head 1209-101409-fd0a: oldest built
    preview sends first, score only breaks ties). Not committed yet -> now (newest). git missing -> file order."""
    now_ = time.time(); out = {}
    try:
        r = subprocess.run(["git", "log", "--reverse", "--format=__C %ct", "-p", "--", os.path.abspath(PREVIEWS)],
                           cwd=DIR, capture_output=True, text=True, timeout=30)
        ts = now_
        for line in r.stdout.splitlines():
            if line.startswith("__C "): ts = float(line[4:]); continue
            m = re.match(r'^\+\s*"([^"]+)"\s*:', line)
            if m and m.group(1) in pv: out.setdefault(m.group(1), ts)
    except Exception:
        return {d: now_ + i for i, d in enumerate(pv)}
    return {d: out.get(d, now_) for d in pv}


NORTH_TOWNS = {"fort pierce fl"}   # 12-12 Hermes wb-7: north of 27N but not in seo/city_centers.json yet


def seo_region(L):
    """'South Florida' unless the lead's town is north of 27N (Kissimmee, Orlando, Tampa Bay, Jacksonville, Treasure Coast)
    -> 'Florida'. 12-12 Hermes wb-7: a Kissimmee firm was told 'I help South Florida businesses'. Unknown town = South Florida."""
    city = (L.get("city") or "").lower().strip()
    if city in NORTH_TOWNS: return "Florida"
    p = jload(os.path.join(HERE, "seo", "city_centers.json"), {}).get(city)
    return "Florida" if p and p[0] >= 27.0 else "South Florida"


# head 1216-150527-1f65 (Zayden approved): SEO-track cold emails lead with the "$99 Google Maps Fix-Up" (one-time, credited to
# month 1 if they start the monthly plan within 30 days). Reply "yes" -> Zayden sends a FreshBooks invoice. Never promise a rank,
# calls, reviews or Google approval speed (ENTRY-OFFER-PLAN-1216 never-promise list). A lead keeps the offer its step 0 went out
# with (steps[0]["offer"]), so a follow-up never mentions an offer the first email didn't make. "" = back to the old call ask.
SEO_OFFER = "fix99"
def seo_offer(L):
    st = L.get("steps") or []
    return (st[0].get("offer") or "") if st else SEO_OFFER

# head 1216-154154-9091 (Zayden's lead criterion: strong in one area, weak in the one we sell; name the strength).
# Review strength vs the top 3 on the SAME search. Thresholds (Garbo, head asked me to choose): rating >= 4.5, >= 20 reviews,
# and reviews >= half the top 3's median review count ("close to or above"). "better" = rating >= EVERY top-3 rating AND
# reviews >= EVERY top-3 count (only then the email says "as good as or better"). Any missing number = no strength claim.
STRONG_RATING, STRONG_MIN_REVIEWS, STRONG_MEDIAN_FRAC = 4.5, 20, 0.5
def _num(v):
    try: return float(str(v).replace(",", ""))
    except (TypeError, ValueError): return None
def review_strength(rating, reviews, comps):
    """'better' | 'strong' | None from (rating, review count, top-3 competitor dicts with rating/reviews)."""
    r, n = _num(rating), _num(reviews); top = (comps or [])[:3]
    if r is None or n is None or len(top) < 3: return None
    cr = [_num(c.get("rating")) for c in top]; cn = [_num(c.get("reviews")) for c in top]
    if any(v is None for v in cr + cn): return None
    import statistics
    if r < STRONG_RATING or n < STRONG_MIN_REVIEWS or n < STRONG_MEDIAN_FRAC * statistics.median(cn): return None
    return "better" if r >= max(cr) and n >= max(cn) else "strong"
def live_strength(x):
    """Strength for the email = ONLY numbers from today's live Maps re-pull (recheck_rank stores live_rating/live_reviews
    and the live top 3). No live pull today -> None (v1 opening, no strength named)."""
    if (x.get("live_checked") or "")[:10] != time.strftime("%Y-%m-%d"): return None
    return review_strength(x.get("live_rating"), x.get("live_reviews"), x.get("competitors"))
def pool_strength(L):
    """Same rule on the stored pool numbers: only used to PREFER strong leads in queue(); the email re-checks live."""
    return review_strength(L.get("rating"), L.get("reviews") if L.get("reviews") is not None else L.get("my_reviews"), L.get("competitors"))

_COMP_CRED = re.compile(r",\s*(CPAs?|DMD|DDS|D\.?C|M\.?D|DPM|Esq|P\.?L|Co|Attorneys? at Law)\.?\s*$", re.I)
def _comp_tail(n, q):
    """Top-3 name for the list: drop a trailing ', CPA'/', DMD'/', Esq.' (like ', P.A.' above), and a ONE-comma keyword/place
    tail ('Brightway Insurance, Cooper City'). Names with 2+ commas or brackets are left whole (the list switches to ';')."""
    n = _COMP_CRED.sub("", n)
    if n.count(",") == 1 and "(" not in n and comp_name_clean.generic(n.split(",")[1], q): n = n.split(",")[0].strip()
    return n

_SHARED_HOST = re.compile(r"(^|\.)(facebook|instagram|linktr|google|yelp|wixsite|square|business\.site|godaddysites|weebly|squarespace|carrd|sites\.google|tiktok|youtube|x\.com|twitter)\.", re.I)
def _comp_dedupe(names, domains):
    """Keep the first name per website domain (blank domain = always kept), so one practice isn't listed 2-3 times.
    Social/site-builder hosts (instagram.com is the 'website' of 35 pool competitors) never merge: different businesses share them."""
    out, seen = [], set()
    for n, d in zip(names, domains + [""] * len(names)):
        d = (d or "").lower().removeprefix("www.")
        if _SHARED_HOST.search(d + "."): d = ""
        if d and d in seen: continue
        if d: seen.add(d)
        out.append(n)
    return out

def draft_seo_fix99(L, step, first, hi, biz, real, q, pos, clist, nnames=3):
    who = html.escape(biz) if real else "you"; who_t = biz if real else "you"
    sv = live_strength(L) if step == 0 else None
    if step == 0 and sv:   # head 9091 email 1 v2 (Zayden saw head's wording; only merge fields/grammar/verifiability adjusted)
        rt = "%.1f" % _num(L["live_rating"]); nr = "{:,}".format(int(_num(L["live_reviews"])))
        subject = ("%s, %s stars but #%d on Google Maps" % (first, rt, pos)) if first else (("%s: %s stars but #%d on Google Maps" % (biz, rt, pos)) if real else "%s stars but #%d on Google Maps" % (rt, pos))
        how = "which is as good as or better than the top 3 above you" if sv == "better" else "which is strong"
        paras = ['%s %s %s stars from %s reviews, %s. But when I searched "%s" on Google Maps, you came up #%d, behind %s%s Most people pick from the first few results.' % (biz if real else "You", "has" if real else "have", rt, nr, how, q, pos, clist, "" if clist.endswith(".") else "."),
                 "I'm Zayden, a teenager in %s who fixes Google Business Profiles. For $99, one time, I'll fix the things on your profile that are holding it back, and set you up so a happy customer can leave a review in one tap (a link plus a QR card for your counter)." % seo_region(L),
                 "You get before-and-after screenshots, and in 2 weeks I re-run the same search and send you the result, good or bad. If you're not happy with the work, I refund the $99.",
                 'If you start my monthly plan within 30 days, the $99 comes off the first month. Want it? Just reply "yes" and I\'ll send the invoice.']
    elif step == 0:   # head 9091: no strength we can verify today -> v1's opening (rank + top 3), v2 body
        subject = ("%s, you're #%d on Google Maps" % (first, pos)) if first else (("%s is #%d on Google Maps" % (biz, pos)) if real else "You're #%d on Google Maps" % pos)
        lead_in = " The top 3 were " if nnames >= 3 else (" The top 3 spots went to " if nnames == 2 else " The top 3 spots all went to ")   # Hermes wb-3 12-19: one practice can hold 2-3 of the spots
        top = (lead_in + "%s%s" % (clist, "" if clist.endswith(".") else ".")) if clist else ""
        paras = ['When I searched "%s" on Google Maps, %s came up #%d.%s Most people pick from the first few results.' % (q, who_t, pos, top),
                 "I'm Zayden, a teenager in %s who fixes Google Business Profiles. For $99, one time, I'll fix the things on your profile that are holding it back, and set you up so a happy customer can leave a review in one tap (a link plus a QR card for your counter)." % seo_region(L),
                 "You get before-and-after screenshots, and in 2 weeks I re-run the same search and send you the result, good or bad. If you're not happy with the work, I refund the $99.",
                 'If you start my monthly plan within 30 days, the $99 comes off the first month. Want it? Just reply "yes" and I\'ll send the invoice.']
    elif step == 1:
        subject = None
        paras = ['Bumping this in case it got buried. The $99 Google Maps fix-up for %s is still open: I fix up the profile, you get before-and-after screenshots, and I re-check the "%s" search 2 weeks later. If you\'re not happy with the work, I refund the $99. Just reply "yes" and I\'ll send the invoice.' % (who_t, q)]   # head 9091: refund line
    else:
        subject = None
        paras = ['I\'ll stop emailing after this one. If you ever want your Google Business Profile fixed up for $99, reply "yes" anytime and I\'ll send the invoice. Good luck with %s.' % (biz if real else "the business")]
    body = "<p %s>%s</p>\n" % (P, hi) + "".join("<p %s>%s</p>\n" % (P, html.escape(t, quote=False)) for t in paras) + '<p style="margin:0 0 14px">Thanks,<br>Zayden</p>%s%s' % (SIG, OPTOUT)
    text = hi + "\n\n" + "\n\n".join(paras) + "\n\nThanks,\nZayden" + ("\nWebBlaze | webblaze.io\n\nNot interested? Just reply \"no\" and I won't email you again." if step == 0 else "")
    return subject, body, text

def draft_seo(L, step, first, hi, biz, real=True):
    """Good website, not in Google Maps' top 3. Pitch = Maps/SEO. Proof = the exact search we ran."""
    q, pos = L["query"], L["pos"]; comps = [re.sub(r",\s*(P\.?\s?A|P\.?L\.?L\.?C|L\.?L\.?C|L\.?L\.?P|Inc|Corp)\.*\s*$", "", re.sub(r"\.{2,}$", ".", comp_name_clean.clean(c["name"], q)), flags=re.I) for c in comp_name_clean.real_competitors(L.get("competitors", []))][:3]   # 12-11 Hermes wb-6: Maps names like Robbins, P.A.. -> P.A. | 12-19 Cornifer (head 7ce0): drop public listings (wastewater plant, utility, .gov) from the top-3 line
    comps = [_comp_tail(c, q) for c in comps]   # Hermes 12-18/12-19: 'Accountit, CPA' / 'Brightway Insurance, Cooper City' read as extra firms in the list
    n0 = len(comps); comps = _comp_dedupe(comps, [c.get("domain", "") for c in comp_name_clean.real_competitors(L.get("competitors", []))][:3])   # Hermes wb-3 12-19: same practice 2-3x in the top 3 (Del Toro Insurance x2, Doral Foot & Ankle + its own Dr.) -> name it once
    sep, last = ("; ", "; and ") if any("," in c for c in comps) else (", ", " and ")   # a name that really has a comma ('Steinger, Greene & Feiner') -> semicolon list
    clist = sep.join(comps[:-1]) + last + comps[-1] if len(comps) > 1 else (comps[0] if comps else "")
    if seo_offer(L) == "fix99": return draft_seo_fix99(L, step, first, hi, biz, real, q, pos, clist, len(comps) if len(comps) < n0 else 3)   # 'spots went to' wording ONLY when names merged; else the old 'The top 3 were'
    if step == 0:
        subject = ("%s, you're #%d on Google Maps" % (first, pos)) if first else (("%s is #%d on Google Maps" % (biz, pos)) if real else "You're #%d on Google Maps" % pos)
        line = 'Your website looks great. But when I searched "%s" on Google Maps, %s came up #%d, below %s%s Most people never scroll past the top 3, so a lot of those customers end up calling them.' % (q, html.escape(biz), pos, html.escape(clist), "" if clist.endswith(".") else ".")   # 12-11 Hermes wb-6: 'Karp Law Firm, P.A..' (684 pool leads end in '.')
        body = f"""<p {P}>{hi}</p>
<p {P}>{line}</p>
<p {P}>I'm a teenager who helps {seo_region(L)} businesses climb into those top spots on Google Maps and Google search. That means a fully optimized Business Profile, more reviews, and pages on your site that match what people actually search for.</p>
<p {P}>Want me to show you exactly why they're ranking above you and what I'd change? It's a quick call, and you'll walk away with the list either way.</p>
{cal_button()}
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = (f"{hi}\n\n" + re.sub(r"<[^>]+>", "", html.unescape(line)) + "\n\nI'm a teenager who helps " + seo_region(L) + " businesses climb into those top spots on Google Maps and Google search. That means a fully optimized Business Profile, more reviews, and pages on your site that match what people actually search for.\n\n"
                "Want me to show you exactly why they're ranking above you and what I'd change? It's a quick call, and you'll walk away with the list either way.\n\nBook a call: " + CAL + "\n\nThanks,\nZayden Zukerman\nWebBlaze | webblaze.io\n\nNot interested? Just reply \"no\" and I won't email you again.")
        return subject, body, text
    if step == 1:
        b = f"<p {P}>{hi}</p><p {P}>Bumping this in case it got buried. Happy to walk you through exactly what's keeping {html.escape(biz)} out of the top 3 on Google Maps. It takes about 15 minutes and you keep the list either way.</p>{cal_button()}<p style=\"margin:0 0 14px\">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"
        t = f"{hi}\n\nBumping this in case it got buried. Happy to walk you through exactly what's keeping {biz} out of the top 3 on Google Maps. It takes about 15 minutes and you keep the list either way.\n\nBook a call: {CAL}\n\nThanks,\nZayden"
        return None, b, t
    b = f"<p {P}>{hi}</p><p {P}>I'll stop emailing after this one. If you ever want more people finding {html.escape(biz)} on Google Maps, you can grab a time with me anytime:</p>{cal_button()}<p style=\"margin:0 0 14px\">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"
    t = f"{hi}\n\nI'll stop emailing after this one. If you ever want more people finding {biz} on Google Maps, you can grab a time with me anytime: {CAL}\n\nThanks,\nZayden"
    return None, b, t

# head 12-08 (1208-142222-bf26): site step 0 (no preview) = 150 sends, 0 replies. Variant B = shorter, one ask: reply "yes"
# (no call booking, no Maps/language extras). 50/50 by domain hash; the step-0 record stores v="A"/"B" so replies can be
# counted per variant (report: python3 sequence.py --ab). ON since 12-08 6917 (head: Version B approved).
AB_SITE0 = True      # head 12-08 (1208-142502-6917): "Version B approved: run it 50/50 against the current first email"
def ab_variant(L):
    """'A' or 'B' for a site lead's no-preview first email. Already sent -> whatever it got. Not sent -> hash split if AB_SITE0."""
    st = L.get("steps") or []
    if st: return st[0].get("v") or "A"
    if not AB_SITE0 or L.get("kind") == "seo" or preview_url(L): return "A"
    import hashlib
    return "B" if int(hashlib.md5(L["domain"].lower().encode()).hexdigest(), 16) % 2 else "A"

def draft(L, step):
    """Subject, html, text for one email. Short emails swap the photo signature for the text one (6917 spam fix)."""
    subject, body, text = _draft(L, step)
    if SIG_IMG in body and len(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))) < SIG_MIN_TEXT:
        body = body.replace(SIG_IMG, SIG_TEXT)
    return subject, body, text

def _draft(L, step):
    # 12-10 (head 1210-120319-2a4a): NO free-first-month offer anymore (pricing since 12-07: Maps $497/mo, 30-day money-back).
    # Arm A keeps the call ask + money-back only: no prices, no deadline. Arm B never had an offer.
    first = greet_first(L); hi = "Hi %s," % first if first else "Hi,"
    real = biz_name(L); biz = real or "your business"     # never a bare domain / cut-off name (head 12-07)
    subj, line = problem_lines(L)
    url = preview_url(L)
    if L.get("kind") == "seo":
        return draft_seo(L, step, first, hi, biz, real)
    if step == 0 and url:
        subject = "%s, I rebuilt your website" % first if first else "I rebuilt your website"
        body = f"""<p {P}>{hi}</p>
<p {P}>{html.escape(line)}</p>
<p {P}>So I rebuilt it for you for free, using your own {own_stuff(L)}. Click the picture to see it:</p>
<p style="margin:0 0 16px"><a href="{url}" target="_blank"><img src="{url}email-preview.jpg" alt="Your new website: click to open" width="560" style="width:560px;max-width:100%;height:auto;border:1px solid #ddd;border-radius:8px;display:block"></a></p>
<p {P}>I'm a teenager who builds websites for South Florida businesses. If you like it, I'll make any changes you want on a quick call and handle moving it over for you. You don't pay anything until it's live and you love it, and there's a 30-day money-back guarantee. I can also put your site in any language your customers speak, like Spanish, Haitian Creole or Portuguese, at no extra cost.</p>
<p style="margin:0 0 4px"><b>Pick any time that works for you:</b></p>
{cal_button()}
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = f"{hi}\n\n{line}\n\nSo I rebuilt it for you for free, using your own {own_stuff(L)}. See it here: {url}\n\nI'm a teenager who builds websites for South Florida businesses. If you like it, I'll make any changes you want on a quick call and handle moving it over for you. You don't pay anything until it's live and you love it, and there's a 30-day money-back guarantee. I can also put your site in any language your customers speak, like Spanish, Haitian Creole or Portuguese, at no extra cost.\n\nBook a call: {CAL}\n\nThanks,\nZayden Zukerman\nWebBlaze | webblaze.io\n\nNot interested? Just reply \"no\" and I won't email you again."
    elif step == 0 and ab_variant(L) == "B":
        subject = ("%s, %s" % (first, subj[0].lower() + subj[1:])) if first else subj      # same subject as A: the test is the body
        who = html.escape(biz) if real else "you"
        body = f"""<p {P}>{hi}</p>
<p {P}>{html.escape(line)}</p>
<p {P}>I'm Zayden, a teenager in South Florida who builds websites for local businesses. I'd like to build {who} a new version of the site with your own photos and wording, and send you a short video of it before you decide anything. You don't pay anything until it's live and you like it.</p>
<p {P}>Want me to make it? Just reply "yes".</p>
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = f"{hi}\n\n{line}\n\nI'm Zayden, a teenager in South Florida who builds websites for local businesses. I'd like to build {biz if real else 'you'} a new version of the site with your own photos and wording, and send you a short video of it before you decide anything. You don't pay anything until it's live and you like it.\n\nWant me to make it? Just reply \"yes\".\n\nThanks,\nZayden Zukerman\nWebBlaze | webblaze.io\n\nNot interested? Just reply \"no\" and I won't email you again."
    elif step == 1 and ab_variant(L) == "B":
        subject = None  # same thread; B never offered a call, so the bump repeats B's one ask
        body = f"""<p {P}>{hi}</p>
<p {P}>Bumping this in case it got buried. I'm still happy to build {html.escape(biz) if real else "you"} a new version of the site and send you the video. Nothing to pay until it's live. Just reply "yes".</p>
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = f"{hi}\n\nBumping this in case it got buried. I'm still happy to build {biz if real else 'you'} a new version of the site and send you the video. Nothing to pay until it's live. Just reply \"yes\".\n\nThanks,\nZayden"
    elif step == 0:
        subject = ("%s, %s" % (first, subj[0].lower() + subj[1:])) if first else subj
        body = f"""<p {P}>{hi}</p>
<p {P}>{html.escape(line)}</p>
<p {P}>I'm a teenager who builds websites for South Florida businesses. I'd like to build {(html.escape(biz) + ' a new version of the site') if real else 'you a new version of your site'}, using your own photos and wording, so you can see exactly what you'd get before deciding anything.</p>
<p {P}>Here's how it works: on a quick call you tell me what you want the site to do. Then I build it and send you a short video walking you through it. You don't pay anything until it's live and you love it, and there's a 30-day money-back guarantee. I can also put your site in any language your customers speak, like Spanish, Haitian Creole or Portuguese, at no extra cost.</p>
<p style="margin:0 0 4px"><b>Pick any time that works for you:</b></p>
{cal_button()}
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = f"{hi}\n\n{line}\n\nI'm a teenager who builds websites for South Florida businesses. I'd like to build {(biz + ' a new version of the site') if real else 'you a new version of your site'}, using your own photos and wording, so you can see exactly what you'd get before deciding anything.\n\nHere's how it works: on a quick call you tell me what you want the site to do. Then I build it and send you a short video walking you through it. You don't pay anything until it's live and you love it, and there's a 30-day money-back guarantee. I can also put your site in any language your customers speak, like Spanish, Haitian Creole or Portuguese, at no extra cost.\n\nBook a call: {CAL}\n\nThanks,\nZayden Zukerman\nWebBlaze | webblaze.io\n\nNot interested? Just reply \"no\" and I won't email you again."
    elif step == 1:
        subject = None  # same thread
        body = f"""<p {P}>{hi}</p>
<p {P}>{("Bumping this in case it got buried. The new site I built for you is still up here: <a href=\"%s\">%s</a>. Nothing to pay until it's live." % (url, url.replace("https://", ""))) if url else ("Bumping this in case it got buried. The offer still stands: a quick call, you tell me what you want %s to do, I build it and send you a video walkthrough. Nothing to pay until it's live." % (html.escape(biz + "'s site") if real else "your site"))}</p>
<p style="margin:0 0 4px"><b>And there's still a 30-day money-back guarantee. Pick any time that works for you:</b></p>
{cal_button()}
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        # 12-10 (head 1210-122501-d065): the plain-text bump now carries the preview link like the HTML part (it used to say only "the offer still stands")
        lead = ("Bumping this in case it got buried. The new site I built for you is still up here: %s. Nothing to pay until it's live." % url) if url else ("Bumping this in case it got buried. The offer still stands: a quick call, you tell me what you want %s to do, I build it and send you a video walkthrough. Nothing to pay until it's live." % ((biz + "'s site") if real else "your site"))
        text = f"{hi}\n\n{lead}\n\nAnd there's still a 30-day money-back guarantee.\n\nBook a call: {CAL}\n\nThanks,\nZayden"
    else:
        subject = None
        body = f"""<p {P}>{hi}</p>
<p {P}>I'll stop emailing after this one. If a new website ever comes up for {html.escape(biz)}, you can grab a time with me anytime:</p>
{cal_button()}
<p style="margin:0 0 14px">Thanks,<br>Zayden</p>{SIG}{OPTOUT}"""
        text = f"{hi}\n\nI'll stop emailing after this one. If a new website ever comes up for {biz}, you can grab a time with me anytime: {CAL}\n\nThanks,\nZayden"
    return subject, body, text


# ---------- queue / approve ----------
FREEMAIL = {"gmail.com","yahoo.com","hotmail.com","outlook.com","aol.com","icloud.com","bellsouth.net","msn.com","live.com","comcast.net","att.net"}

# 2026-12-07 (head task 1207-020856): the SEO track re-emailed leads the Instantly campaigns had already contacted
# (Instantly API is 402 since 12-03, so there is no live check). Offline dedupe against the final Instantly data:
# any email/domain in seo/instantly_loaded.json, or any lead with a last-contact date in the 11-30 export.
INSTANTLY_LOADED = os.path.join(HERE, "seo", "instantly_loaded.json")
INSTANTLY_CSV = os.path.join(HERE, "backups", "instantly_final_20261130", "leads.csv")
INSTANTLY_BL = os.path.join(HERE, "backups", "instantly_final_20261130", "blocklist.csv")
_BL = None
def optout_hit(domain, *emails):
    """12-07 do-not-email gate (dascorplumbing breach): reason string if this business opted out ANYWHERE (offline
    Instantly blocklist + closer.log negatives + optouts_local.txt + live API if it ever works again), else ''.
    Raises if the offline blocklist is missing: never send blind."""
    global _BL
    if _BL is None:
        import feed_campaign; _BL = feed_campaign.blocklist()
        if len(_BL) < 100: raise RuntimeError("blocklist looks empty (%d entries)" % len(_BL))
    for e in (p for v in emails for p in re.split(r"[\s,;]+", (v or "").strip())):
        e = e.strip().lower()
        if not e: continue
        if e in _BL: return "opted out: %s" % e
        d = e.split("@")[-1] if "@" in e else ""
        if d and d in _BL: return "opted out: domain %s" % d
    d = _host(domain)
    return ("opted out: domain %s" % d) if d and d in _BL else ""
def reset_blocklist():
    global _BL; _BL = None
def hold_optouts(db):
    """Any approved/sent/bounced lead whose business is on the opt-out list -> status 'optout' (no step of any kind)."""
    n = 0
    for x in db:
        if x["status"] not in ("approved", "sent", "bounced", "held"): continue
        why = optout_hit(x["domain"], x.get("to"), x.get("fallback"))
        if why:
            x["status"] = "optout"; x["notes"] = ((x.get("notes") or "") + " | DO-NOT-EMAIL %s: %s" % (now()[:10], why)).strip(" |"); n += 1
            log("DO-NOT-EMAIL -> optout %s (%s)" % (x["domain"], why))
    return n
# 12-08 (head 1208-033346-a96e): blfmiami.com shared its admin@ inbox with a dropped attorney lead. Any lead whose email
# (or own domain) matches a seo/niche_dropped.json entry is the same dropped business: never queued, never sent, no follow-ups.
NICHE_DROPPED = os.path.join(HERE, "seo", "niche_dropped.json")
_ND = None
def niche_drop_hit(domain, *emails):
    """Reason string if this lead matches a niche_dropped entry (exact email, or exact business domain), else ''.
    Raises if the file is missing or empty: never send blind."""
    global _ND
    if _ND is None:
        em, dom = {}, {}
        for e in json.load(open(NICHE_DROPPED)):
            l = e.get("lead") or {}; o = l.get("owner") or {}; d = _host(l.get("domain") or l.get("website"))
            tag = "%s (%s)" % (d or l.get("name", "?"), (e.get("rule") or e.get("why") or "")[:40])
            for v in [l.get("email"), o.get("best_email"), o.get("lead_email"), o.get("alt_emails")] + list(l.get("other_emails") or []):
                for p in re.split(r"[\s,;]+", (v or "").strip().lower()):
                    if "@" in p: em.setdefault(p, tag)
            if d and "." in d: dom.setdefault(d, tag)
        if len(em) < 100: raise RuntimeError("niche_dropped data looks empty (%d emails)" % len(em))
        _ND = (em, dom)
    em, dom = _ND
    for e in (p for v in emails for p in re.split(r"[\s,;]+", (v or "").strip().lower())):
        if e and e in em: return "email %s = dropped %s" % (e, em[e])
    d = _host(domain)
    return ("domain %s = dropped %s" % (d, dom[d])) if d in dom else ""
def hold_niche_drops(db):
    """New email to a dropped business -> 'held'; already-sent one -> no_followup (stays 'sent' so replies are still caught)."""
    n = 0
    for x in db:
        if x["status"] not in ("approved", "sent") or (x["status"] == "sent" and x.get("no_followup")): continue
        why = niche_drop_hit(x["domain"], x.get("to"), x.get("fallback"))
        if not why: continue
        if x["status"] == "approved": x["status"] = "held"
        else: x["no_followup"] = True
        x["notes"] = ((x.get("notes") or "") + " | NICHE DROP %s: %s" % (now()[:10], why)).strip(" |"); n += 1
        log("NICHE DROP %s %s (%s)" % ("held" if x["status"] == "held" else "no follow-ups", x["domain"], why))
    return n
_FREE_ALL = FREEMAIL | {"ymail.com","me.com","mac.com","verizon.net","cox.net","earthlink.net","sbcglobal.net","protonmail.com","proton.me",
                        "rocketmail.com","mail.com","gmx.com","zoho.com","hotmail.es","yahoo.es","aim.com","optonline.net","juno.com"}
_INSTANTLY = None
def _host(u):
    u = re.sub(r"^https?://", "", (u or "").strip().lower()).split("/")[0].split("?")[0]
    return u[4:] if u.startswith("www.") else u
def instantly_seen():
    """(emails, domains) Instantly already contacted. Raises if the data files are missing: never send blind."""
    global _INSTANTLY
    if _INSTANTLY is None:
        import csv; csv.field_size_limit(10**9)
        em, dom = set(), set()
        def add(e, *ds):
            e = (e or "").strip().lower()
            if "@" in e: em.add(e); ds = ds + (e.split("@")[-1],)
            for d in map(_host, ds):
                if d and "." in d and d not in _FREE_ALL: dom.add(d)
        for e in json.load(open(INSTANTLY_LOADED)): add(e)
        with open(INSTANTLY_CSV, encoding="utf-8", errors="ignore") as f:
            for r in csv.DictReader(f):
                if (r.get("timestamp_last_contact") or "").strip(): add(r.get("email"), r.get("company_domain"), r.get("website"))
        with open(INSTANTLY_BL, encoding="utf-8", errors="ignore") as f:   # 12-07 breach: 17 blocklisted leads had no last_contact
            for r in csv.DictReader(f): add(r.get("bl_value"))
        if len(em) < 1000: raise RuntimeError("Instantly dedupe data looks empty (%d emails)" % len(em))
        _INSTANTLY = (em, dom)
    return _INSTANTLY
def instantly_hit(domain, *emails):
    """Reason string if Instantly already contacted this business (domain or any of its emails), else ''."""
    em, dom = instantly_seen()
    for e in (p for v in emails for p in re.split(r"[\s,;]+", (v or "").strip())):   # fields can hold "a@x, b@x"
        e = e.strip().lower()
        if e and e in em: return "email %s in Instantly" % e
        d = e.split("@")[-1] if "@" in e else ""
        if d and d not in _FREE_ALL and d in dom: return "email domain %s in Instantly" % d
    d = _host(domain)
    return ("domain %s in Instantly" % d) if d in dom else ""
def hold_instantly_dupes(db):
    """Last check before sending: a new email (any track) or an SEO follow-up to an Instantly-contacted lead -> 'held'."""
    n = 0
    for x in db:
        if not (x["status"] == "approved" or (x["status"] == "sent" and x.get("kind") == "seo")): continue
        why = instantly_hit(x["domain"], x.get("to"), x.get("fallback"))
        if why:
            x["status"] = "held"; x["notes"] = ((x.get("notes") or "") + " | INSTANTLY DUPE %s: %s" % (now()[:10], why)).strip(" |"); n += 1
            log("INSTANTLY DUPE held %s (%s)" % (x["domain"], why))
    return n

# 12-08 (wb-2): cesarhurtadodds.com's only on-site email was its WEB DESIGNER's ("Project carried out by SAI GROUP ...
# Email: <their gmail>"), so the site track was about to pitch a rival web shop about its own client's site.
# Live homepage read: an address that sits in a designer/agency credit is never the business's. Fetch fail = no verdict.
CREDIT_RE = re.compile(r"(carried out|designed|developed|built|created|made|crafted|maintained|managed|hosted|powered|"
                       r"website|web design|site|seo|marketing)\s+(?:by|:)", re.I)
_PAGE, _RAW = {}, {}
# 12-08 wb-2: pinellasinsurancesolutions.com was due a 'security warning' email, but its "site" is the host's default page
# (meta refresh to /cgi-sys/defaultwebpage.cgi): no website at all -> same as 'did not load' -> call list, not email.
PARKED_RE = re.compile(r"defaultwebpage\.cgi|suspendedpage\.cgi|future home of something quite cool|this domain (?:is|has been) parked|"
                       r"domain (?:is|may be) for sale|buy this domain|account has been suspended|<title>\s*index of /|"
                       # 12-08 (head 1208-180659-9a1a, Hermes wb-6): shieldrichardsonlaw.com = 183-byte Network Solutions parked
                       # <frameset> -> searchvity.com/?dn=..., and the SEO opener said 'Your website looks great'.
                       r"searchvity", re.I)
# 12-08 (head 1208-180959-9991): a bare <frameset> is also how real businesses do registrar frame-forwarding, so it only
# counts as parked when the fetched body is tiny (< 2 KB; Shield's parked frameset = 183 bytes). Never permanently drop a real site.
FRAMESET_RE, FRAMESET_MAX = re.compile(r"<frameset", re.I), 2048
def site_parked(L):
    """Reason if the lead's homepage (live read) is a hosting default/parked/suspended page, else ''. Fetch fail = ''."""
    url = L.get("website") or "https://" + L["domain"]
    designer_email(L, "probe@invalid")            # fills the page cache
    raw = _RAW.get(url, "")
    m = PARKED_RE.search(raw[:20000])
    if m: return "homepage is a hosting placeholder (%s)" % m.group(0)[:40]
    body = re.sub(r"\A<!-- final-url: [^\n]*-->\n", "", raw)       # strip our own final-url marker before measuring
    if FRAMESET_RE.search(body) and len(body.encode("utf-8")) < FRAMESET_MAX:
        return "homepage is a hosting placeholder (<frameset, %d bytes)" % len(body.encode("utf-8"))
    return ""
def designer_email(L, addr):
    """Reason string if `addr` appears on the lead's homepage inside a web-designer/agency credit, else ''."""
    a = (addr or "").strip().lower()
    url = L.get("website") or "https://" + L["domain"]
    if url not in _PAGE:
        import urllib.request
        # 12-10 (head 1210-121237-f892, Hermes 410e): send real browser headers (glinskycpa/kwalandoliva answer a UA-only request
        # with an EMPTY 202, which used to pass silently), and fall back to http:// when https fails: the 'insecure' leads
        # (smilemiami, statiacpa, lrmcpa...) have no working https, so every check on them was 'no verdict'. An empty body is a
        # failed fetch, not a pass. https gets 10 s before the http retry, so an http-only lead costs ~10 s, not 25.
        def _get(u, t):
            h = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36",
                 "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
            r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=t, context=__import__("ssl")._create_unverified_context())
            b = r.read(8_000_000).decode("utf-8", "ignore")
            if not b.strip(): raise ValueError("empty body (HTTP %s)" % r.status)
            return r, b
        try:
            if not url.startswith("https://"): resp, raw = _get(url, 25)
            else:
                try: resp, raw = _get(url, 10)
                except Exception: resp, raw = _get("http://" + url[len("https://"):], 25)
            _RAW[url] = "<!-- final-url: %s -->\n" % resp.geturl() + raw      # an HTTP redirect to defaultwebpage.cgi counts too
            _PAGE[url] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)))).lower()
        except Exception as e:
            log("DESIGNER CHECK fetch failed %s (%s): no verdict" % (L["domain"], str(e)[:60])); _PAGE[url] = ""
    t = _PAGE[url]
    if "@" not in a or a == "probe@invalid": return ""
    me, dom = _host(L.get("domain") or L.get("website")), a.split("@", 1)[1]
    if dom == me or (dom not in _FREE_ALL and _lab(dom) == _lab(me)): return ""   # 12-08 (a438): own-domain inbox is never the designer's (evergreenturf 'site by')
    for m in re.finditer(re.escape(a), t):
        ctx = t[max(0, m.start() - 250):m.start()]
        c = list(CREDIT_RE.finditer(ctx))
        if c: return "on-site credit '%s'" % ctx[c[-1].start():][:70].strip()
    if a not in t:   # 12-08 (head 1208-060500-31d5): only in page code (inline CSS/@font-face license comment), never shown to visitors
        raw = _RAW.get(url, "").lower()
        for m in re.finditer(re.escape(a), raw):
            if FONT_RE.search(raw[max(0, m.start() - 400):m.end() + 100]): return "font/CSS license text in page code"
    return ""

# 12-08 (head 1208-060500-31d5, Hermes wb2_site_pick_check_0610): font authors' addresses ride in on @font-face/OFL license
# comments and get scraped as the business email (impallari@ x6 SEO leads, wweeiihhuuaanngg@ x4, anapbm@ x2), plus the
# cesarhurtadodds designer. Hard list for the known ones; the shared-email net below catches the rest.
# 12-08 (head 1208-101200-a438): bare "font"/"license" hit soshandyman's old <font size> tag; real license comments say
# "this font software is licensed under the SIL Open Font License" / "Reserved Font Name".
FONT_RE = re.compile(r"@font-face|font software|open font licen[cs]e|\bofl\b|reserved font name|typeface|glyph|foundry", re.I)
# 01-01-2027 (head e004): this repo is PUBLIC, so the addresses live in bad_emails.local.json (gitignored): {address: why}.
# Add new ones THERE, never in this file. Missing or empty file = stop: never send without the list.
BAD_EMAILS = {e.strip().lower() for e in json.load(open(os.path.join(HERE, "bad_emails.local.json"), encoding="utf-8"))}
if not BAD_EMAILS: raise RuntimeError("bad_emails.local.json is empty: refusing to run without the do-not-use list")
# One address on 2+ UNRELATED businesses = not this business's inbox (font designers, theme demo addresses, web agencies,
# placeholders: in leads_maps_master.csv one template address sits on 180 domains, two font authors' on 47 and 34, a 'you@' placeholder on 29).
# Related = same domain label (first 5 letters), a subdomain of it, or same phone. Never blocked: an address on the lead's own
# (brand) domain, or a freemail whose name spells the lead's domain (acmechiro@ a freemail, on acmechiro.com).
SHARED_SRC = [os.path.join(HERE, "leads_maps_master.csv"), LF_LEADS, os.path.join(HERE, "leadfinder", "pool_extra.json"),
              os.path.join(HERE, "seo", "leads.json"), os.path.join(HERE, "seo", "niche_dropped.json")]
_SHARED = None
def _lab(d): return re.sub(r"[^a-z0-9]", "", _host(d).split(".")[0])[:5]
def _phone(p): return re.sub(r"\D", "", p or "")[-10:]
def _shared_index():
    """{email: {domain: phone}} over every lead file we have. Raises if it looks empty: never pick blind."""
    global _SHARED
    if _SHARED is None:
        idx = {}
        def add(v, dom, ph):
            d = _host(dom)
            if not d or "." not in d: return
            for e in re.split(r"[\s,;]+", (v or "").strip().lower()):
                if "@" in e: idx.setdefault(e, {}).setdefault(d, _phone(ph))
        import csv; csv.field_size_limit(10**9)
        with open(SHARED_SRC[0], encoding="utf-8", errors="ignore") as f:
            for r in csv.DictReader(f): add(r.get("email"), r.get("domain") or r.get("website"), r.get("phone"))
        for p in SHARED_SRC[1:]:
            for x in jload(p, []):
                L = x.get("lead", x); o = L.get("owner") or {}; dom = L.get("domain") or L.get("website")
                for v in [L.get("email"), o.get("best_email"), o.get("lead_email"), o.get("alt_emails")] + list(L.get("other_emails") or []):
                    add(v if isinstance(v, str) else " ".join(v or []), dom, L.get("phone"))
        if len(idx) < 1000: raise RuntimeError("shared-email index looks empty (%d emails)" % len(idx))
        _SHARED = idx
    return _SHARED
def shared_email(L, addr):
    """Reason string if `addr` is a known designer/font address, or sits on 2+ unrelated lead businesses, else ''."""
    a = (addr or "").strip().lower()
    if "@" not in a: return ""
    if a in BAD_EMAILS: return "known designer/font-license address"
    me = _host(L.get("domain") or L.get("website")); ph = _phone(L.get("phone"))
    loc, dom = a.split("@", 1); full = re.sub(r"[^a-z0-9]", "", me.split(".")[0])
    if dom == me or (dom not in _FREE_ALL and _lab(dom) == _lab(me)): return ""            # on its own (brand) domain
    if len(full) >= 6 and full in re.sub(r"[^a-z0-9]", "", loc): return ""                 # acmeagency@ a freemail, on acmeagency.com
    others = [d for d, p in _shared_index().get(a, {}).items()
              if d != me and _lab(d) != _lab(me) and not d.endswith("." + me) and not me.endswith("." + d)
              and not (ph and p and p == ph)]
    if others: return "same address on %d other business%s (%s)" % (len(others), "es" if len(others) > 1 else "", ", ".join(sorted(others)[:3]))
    return ""
def bad_email(L, addr):
    """One call for both tracks: shared/known-bad address (offline) first, then the live homepage designer/font read."""
    return shared_email(L, addr) or designer_email(L, addr)
def hold_bad_emails(db):
    """Pre-send: an approved, not-yet-sent record whose 'to' is a designer/font/shared address -> fallback, else 'held'."""
    n = 0
    for x in db:
        if x["status"] != "approved" or x.get("steps"): continue
        L = dict(domain=x["domain"], phone=x.get("phone", ""))
        why = shared_email(L, x.get("to"))
        if not why: continue
        fb = x.get("fallback") or ""
        if fb and not shared_email(L, fb): x["to"], x["fallback"] = fb, ""; act = "to -> fallback %s" % fb
        else: x["status"] = "held"; act = "held"
        x["notes"] = ((x.get("notes") or "") + " | BAD EMAIL %s: %s" % (now()[:10], why)).strip(" |"); n += 1
        log("BAD EMAIL %s %s (%s)" % (act, x["domain"], why))
    return n

# 12-07 (Hermes wb-7): site-track bounce rate 16% (23/146) vs ~2% norm, and webblaze.io is the ONLY sending domain.
# Abandoned site -> abandoned inbox: footer (c) <=2019 bounced 16/70 (23%), 'did not load' too. Those leads go to a call
# list instead (sequence/call_list.json). On past sends this rule catches 18 of 23 site bounces and 0 human replies.
STALE_YEAR = 2019
CALL_LIST = os.path.join(DIR, "call_list.json")
def site_stale(L):
    """Reason string if this site-track lead's site is too dead to trust its inbox, else ''."""
    for k, _, e in L.get("problems", []):
        if k == "down": return "site did not load"
    pk = site_parked(L)                       # 12-08 (head 1208-060500-31d5): cPanel default / parked / suspended page = did not load
    if pk: return "site did not load (%s)" % pk
    for k, _, e in L.get("problems", []):
        if k == "outdated":
            m = re.search(r"\b(19\d\d|20\d\d)\b", e or "")
            if m and int(m.group(1)) <= STALE_YEAR: return "footer copyright %s" % m.group(1)
    return ""
def site_town_hold(L):
    """12-09 (head 1209-030437-2bdd, francoandcompany: GBP Doral, site Miramar everywhere): reason if the lead's homepage prints a
    Florida address but never names the query town or the GBP address city (seo/site_town.py), else ''. A hold is recorded in
    seo/town_hold.json for hand review, never auto-dropped; a hand 'ok' there lets the lead through. Fetch fail = no verdict."""
    sys.path.insert(0, os.path.join(HERE, "seo")); import site_town
    url = L.get("website") or "https://" + L["domain"]
    designer_email(L, "probe@invalid")            # fills the page cache (same homepage read as site_parked)
    ok, why = site_town.check(L, _RAW.get(url) or None)
    if ok is not False: return ""
    site_town.record_hold(L, why, "sequence.queue")
    return why
def seo_parked_drop(L, pk):
    """SEO lead whose homepage is parked: out of the SEO pool for good (seo/niche_dropped.json, rule 'parked site') and onto
    the call list as a website prospect (they need a site, not Maps work)."""
    global _ND
    nd = jload(NICHE_DROPPED, [])
    if not any(_host((e.get("lead") or {}).get("domain")) == _host(L["domain"]) for e in nd):
        nd.append(dict(when=now().replace("T", " "), by="sequence.queue (head 1208-180659-9a1a)", rule="parked site",
                       why=pk + ": the SEO opener 'Your website looks great' would be false; website prospect -> call list",
                       pool="seo/leads.json", lead=L))
        jsave(NICHE_DROPPED, nd); _ND = None
    to_call_list(dict(L, name=L.get("maps_name") or L.get("name")), "parked site (%s), needs a website" % pk)
    log("PARKED SITE -> niche_dropped + call list %s (%s)" % (L["domain"], pk))
def to_call_list(L, why):
    cl = jload(CALL_LIST, [])
    if any(c["domain"] == L["domain"] for c in cl): return
    o = L.get("owner") or {}
    cl.append(dict(domain=L["domain"], business=L.get("name") or o.get("sunbiz_name") or L["domain"], phone=L.get("phone", ""),
                   owner=(o.get("owner_first", "") + " " + o.get("owner_last", "")).strip(), niche=L.get("niche", ""), city=L.get("city", ""),
                   reason=why, problems=[e for _, _, e in L.get("problems", [])], added=now()))
    jsave(CALL_LIST, cl)

_MX = {}
def mx_ok(addr):
    """12-07 (Hermes wb-7): pre-send MX lookup. False = the recipient domain can't take mail (NXDOMAIN, no MX record,
    null MX, dead nameservers). Would have stopped qualitycloset x2 + josephlawoffices. Timeouts fail OPEN (logged)."""
    d = (addr or "").split("@")[-1].strip().lower()
    if not d or d in _FREE_ALL: return bool(d)
    if d in _MX: return _MX[d]
    import dns.resolver, dns.exception
    try:
        ans = dns.resolver.resolve(d, "MX", lifetime=8)
        ok = any(str(r.exchange).strip(".") for r in ans)          # RFC 7505 null MX ('0 .') = no mail
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers): ok = False
    except dns.exception.DNSException as e: log("MX lookup inconclusive for %s (%s) -> allowed" % (d, type(e).__name__)); ok = True
    _MX[d] = ok
    if not ok: log("NO MX: %s" % d)
    return ok


# ---------- head 12-08 (1208-142502-6917): one address gate before EVERY send ----------
# The 4 bounces of 12-01..12-08: taxeztaxeztaxez info@ (552 mailbox full), boldwaterpools info@ (Google 5.1.3 no such
# user), cronybodyworks info@ (O365 5.1.10 not found), grovelaundry (550 5.7.1 spam-like, content: see SIG_TEXT). All
# three dead addresses were printed on the business's own site and had working MX, so syntax+MX alone would not have
# stopped them. History (237 first emails): a role inbox (info@/sales@/...) on the SITE track bounced 22/52 = 42%;
# role inbox + site with no https/cert error 17/39 = 44%, + footer year outdated 16/31 = 52%; personal/owner addresses
# 7/76 = 9%; SEO track 5/87 = 6%. Abandoned site -> abandoned role inbox, so those leads go to the call list.
# RCPT probing was tested and dropped: Outlook rejects this IP (Spamhaus PBL) and Google accepts random names here.
ROLE_LOCAL = re.compile(r"(info|contact|contactus|office|admin|hello|sales|support|team|mail|email|frontdesk|front|service|"
                        r"services|quotes?|reception|appointments?|billing|help|inquir(y|ies)|enquir(y|ies)|marketing|"
                        r"accounting|orders|customerservice|webmaster|general|booking|bookings)\d*")
NEGLECT = {"cert", "insecure", "outdated", "down", "localfile", "placeholder"}
# 12-17 Garbo wb-4: + "placeholder" (Lorem ipsum left on the live site = template never finished, so the info@ it prints
# can be template filler too). roofing-masters.com's info@ (placeholder only) bounced 550 No Such User on 12-17; site-track
# role inbox + placeholder bounced 3/6 all-time vs personal address + placeholder 0/5. Those leads go to the call list.
EMAIL_RE = re.compile(r"[a-z0-9](?:[a-z0-9._%+-]{0,62}[a-z0-9_+-])?@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
GATE_LOG = os.path.join(DIR, "email_gate.json")      # {address: {reason, domain, at}}: every address the gate refused
_BOUNCED = None
def bounced_index(db=None):
    """(addresses, domains) that ever bounced from this inbox: status 'bounced', a 'bounces' record, or a 'bounced X -> resend' note."""
    global _BOUNCED
    if _BOUNCED is None or db is not None:
        a, d = set(), set()
        for x in (db if db is not None else jload(DB, [])):
            hits = [b.get("to", "") for b in x.get("bounces") or []]
            if x.get("status") == "bounced": hits.append(x.get("to", ""))
            hits += re.findall(r"bounced ([^\s@]+@[^\s]+)", x.get("notes") or "")
            hits += re.findall(r"bounced\b[^|]*?\b([\w.+-]+@[\w.-]+\.[a-z]{2,})", x.get("notes") or "", re.I)
            for h in hits:
                h = h.strip().lower().rstrip(".,;)")
                if "@" in h: a.add(h); d.add(x["domain"].lower())
        _BOUNCED = (a, d)
    return _BOUNCED
_MXH = {}
def mx_hosts_ok(dom):
    """'' if `dom` has a real MX whose host resolves; else the reason. DNS timeout = reason too (fail CLOSED: retried next run)."""
    if dom in _MXH: return _MXH[dom]
    import dns.resolver, dns.exception
    why = ""
    try:
        hosts = [str(r.exchange).strip(".") for r in dns.resolver.resolve(dom, "MX", lifetime=8)]
        hosts = [h for h in hosts if h]
        if not hosts: why = "null MX (domain takes no mail)"
        else:
            for h in hosts[:3]:
                try: dns.resolver.resolve(h, "A", lifetime=8); break
                except dns.exception.DNSException:
                    try: dns.resolver.resolve(h, "AAAA", lifetime=8); break
                    except dns.exception.DNSException: continue
            else: why = "MX host does not resolve (%s)" % hosts[0]          # svfloor 11-30: MX set, host dead -> 4.4.3 bounce
            # 12-18 Hermes (head d134): MX = the domain itself (netsurancefl.com -> WP Engine web IPs) usually means a web
            # host with no mail server. Only then, try port 25; closed -> a DNS-style retry, so gate_retry gives it
            # GATE_RETRY_DAYS send days before it is held (a real self-hosted server with a blip gets a second look).
            if not why and all(h.lower() in (dom.lower(), "www." + dom.lower()) for h in hosts):
                import socket
                try: socket.create_connection((hosts[0], 25), timeout=6).close()
                except OSError: why = "MX is the website host itself, port 25 closed (%s), retry next run" % hosts[0]
    except dns.resolver.NXDOMAIN: why = "domain does not exist"
    except dns.resolver.NoAnswer: why = "no MX record"
    except dns.exception.DNSException as e: why = "MX lookup failed (%s), retry next run" % type(e).__name__
    # 12-11 Hermes wb-3: NoNameservers (every server SERVFAILed) used to read 'no MX record'. At 09:30:15 our DNS blipped
    # (google.com failed 10 s later) and trustartitle + browardmedicalandrehab (both 3 Proofpoint MX) lost their follow-ups.
    if not why.endswith("retry next run"): _MXH[dom] = why     # a retry answer is asked again at the last look
    return why
def site_emails(L):
    """Addresses printed on the lead's own site (or found there by ownerfinder). Anything else is a guess."""
    o = L.get("owner") or {}; out = set()
    vals = [L.get("email")] + list(L.get("other_emails") or [])
    if (o.get("email_basis") or "").startswith(("found-on-site", "site-personal")): vals.append(o.get("best_email"))
    for v in vals:
        for e in re.split(r"[\s,;]+", (v if isinstance(v, str) else " ".join(v or [])).strip().lower()):
            if "@" in e: out.add(e.strip(".,;"))
    return out
GATE_RETRY_DAYS = 2   # 12-11 Hermes wb-3: a DNS failure on this many send days -> treated as a real gate failure
def gate_retry(x, why):
    """True = a DNS failure ('retry next run'): leave the lead as it is, not sent today, asked again next send day.
    The same kind of failure on GATE_RETRY_DAYS send days -> False (held / no_followup as before; a dead domain stays dead).
    A pass ('' from email_gate) clears the dates (head 1211-093451-cd72), so only failures on back-to-back send days add up."""
    if not why.endswith("retry next run"): return False
    x["gate_retry"] = sorted(set((x.get("gate_retry") or []) + [now()[:10]]))
    return len(x["gate_retry"]) < GATE_RETRY_DAYS
def email_gate(addr, L=None, first_touch=True, track="site"):
    """'' = OK to send; else the reason. Every check is offline except DNS.
    first_touch=False (follow-up to an inbox that already took step 0): syntax, MX, past bounce only."""
    a = (addr or "").strip()
    if not a.isascii(): return "non-ASCII / hidden character in address"     # info@\u200bmoversofmiami.com
    a = a.lower()
    if not EMAIL_RE.fullmatch(a) or ".." in a or len(a) > 254 or len(a.split("@")[0]) > 64: return "bad syntax"
    loc, dom = a.split("@", 1)
    ba, bd = bounced_index()
    if a in ba: return "this address bounced before"
    why = mx_hosts_ok(dom)
    if why: return why
    if not first_touch or L is None: return ""
    ld = (L.get("domain") or "").lower()
    if ld in bd: return "another address at %s bounced before" % ld
    if a not in site_emails(L): return "guessed (not printed on their site)"
    if track == "site" and ROLE_LOCAL.fullmatch(loc) and dom not in _FREE_ALL:
        bad = sorted({p[0] for p in L.get("problems") or []} & NEGLECT) or (["parked"] if site_parked(L) else [])
        if bad: return "role inbox on a neglected site (%s): 44-59%% bounced" % ",".join(bad)
    why = mx_first_send(dom)
    if why: mx_skip_log(a, ld or dom, why)
    return why
# head 1218-151316-3201 (option A): before any FIRST send, skip a lead whose MX is the bare domain (web host / cPanel
# box: 4 of 7 bounced on 273 sent, netsurancefl + roofing-masters + valuemax + taxez) or whose MX hosts all refuse port 25.
# Leads are plentiful, a bounce risks the sender -> a few good leads lost is OK. Every skip -> sequence/mx_gate_skips.json.
MX_SKIP_LOG = os.path.join(DIR, "mx_gate_skips.json")   # {address: {domain, reason, first, last, n}}
_P25 = {}
def mx_first_send(dom):
    if dom in _P25: return _P25[dom]
    import dns.resolver, dns.exception, socket
    try: hosts = [str(r.exchange).strip(".").lower() for r in sorted(dns.resolver.resolve(dom, "MX", lifetime=8), key=lambda r: r.preference)]
    except dns.exception.DNSException: return ""            # mx_hosts_ok() already ruled on missing / failed MX
    hosts = [h for h in hosts if h]
    if not hosts: return ""
    if all(h in (dom, "www." + dom) for h in hosts): why = "MX is the bare domain (%s): web host, not a mail service" % hosts[0]
    else:
        why = "no MX host accepts port 25 (%s), retry next run" % ",".join(hosts[:2])
        for h in hosts[:2]:
            try: socket.create_connection((h, 25), timeout=6).close(); why = ""; break
            except OSError: pass
    if not why.endswith("retry next run"): _P25[dom] = why
    return why
def mx_skip_log(addr, domain, why):
    g = jload(MX_SKIP_LOG, {}); e = g.get(addr) or dict(domain=domain, first=now(), n=0)
    e.update(reason=why, last=now(), n=e.get("n", 0) + 1); g[addr] = e; jsave(MX_SKIP_LOG, g)
def gate_log(addr, why, domain):
    g = jload(GATE_LOG, {}); g[(addr or "").strip().lower()] = dict(reason=why, domain=domain, at=now()); jsave(GATE_LOG, g)


def pick_to(o, L):
    """Recipient for a personal email from zayden@webblaze.io. Guessed addresses (first@domain) bounced ~20%
    (Oct 21-28: 10 bounces) and bounces hurt webblaze.io itself, so: an owner email FOUND on their site wins,
    otherwise the business inbox listed on their site. Never send to an unverified guess. Returns (to, fallback)."""
    def one(v):   # 12-07: a few SEO leads carry "a@x.com, b@x.com" -> ONE address (the owner's if it is named), never a list
        xs = [e for e in re.split(r"[\s,;]+", (v or "").strip()) if "@" in e]
        first = (o.get("owner_first") or "").lower()
        return next((e for e in xs if first and first in e.split("@")[0].lower()), xs[0] if xs else "")
    best, biz, basis = one(o.get("best_email")), one(L.get("email")), o.get("email_basis", "")
    def ours(e):   # address must belong to THIS business (federatedtitletrust.com once came with an events company's address)
        d = e.split("@")[-1].lower(); lab = re.sub(r"[^a-z0-9]", "", L["domain"].split(".")[0].lower()); dl = re.sub(r"[^a-z0-9]", "", d.split(".")[0])
        return d in FREEMAIL or dl[:5] == lab[:5]
    if biz and not ours(biz): biz = ""
    if best and (basis.startswith("found-on-site") or basis.startswith("site-personal")):
        return best, (biz if biz != best else "")
    return biz, ""


def queue(limit):
    db = jload(DB, []); have = {x["domain"] for x in db}
    used_to = {(x.get(k) or "").strip().lower() for x in db for k in ("to", "fallback")} - {""}   # 12-08 Hermes wb-3: one cold pitch per INBOX (sister sites share info@)
    sent_lf = set(jload(LF_SENT, [])); added = []
    owner_key = lambda f, l: " ".join((f or "").lower().split() + (l or "").lower().split()) if (f or "").strip() and (l or "").strip() else ""
    used_owner = {owner_key(x.get("owner_first"), x.get("owner_last")) for x in db} - {""}   # 595b: one cold pitch per OWNER (dentist with 2 sites)
    pv = jload(PREVIEWS, {})
    pva = preview_added(pv)   # head 1209-101409-fd0a: built previews oldest-first (lobaina/neatwithknight were starved by newer, higher scores)
    pool = sorted(jload(LF_LEADS, []), key=lambda L: (L["domain"] not in pv, pva.get(L["domain"], 0), -L["score"]))   # leads with a finished preview go first
    for L in pool:
        if L["domain"] in have or L["domain"] in sent_lf: continue
        if SITE_PREVIEW_ONLY and L["domain"] not in pv: continue   # head 56b2: site track = preview emails only (pool is preview-first, so this cuts the tail)
        if L.get("replied"): continue   # 12-07: desk keeps past repliers for Zayden's personal touch; never a cold email
        if law_hold(L): continue   # head 12-07: law leads held (same as the SEO attorney drop); 12-08 b5c0: niche OR domain/title
        sys.path.insert(0, os.path.join(HERE, "seo")); import chain_rules
        if chain_rules.check(L)[0] is False: continue   # head 12-08 (1208-001343-a87e): chains/franchises never get a cold email (both tracks)
        # head 12-08 (1208-104945-5647): every site lead needs a site_verify verdict (South FL from its own site, slow re-timed 3x,
        # claims re-read in a real browser). No verdict = not sent (leadfinder.rank writes them); hold/drop = never sent.
        sv = site_verify.verdict_for(L["domain"])
        if not sv: log("NOT VERIFIED skip %s (run site_verify)" % L["domain"]); continue
        if sv.get("verdict") not in ("pass", "call"): log("VERIFY %s skip %s (%s)" % (sv.get("verdict"), L["domain"], sv.get("why", "")[:90])); continue
        if sv.get("claims") == sorted(p[0] for p in L.get("problems") or []): L = dict(L, problems=sv.get("problems") or [])   # cite only claims that held up
        import claim_check   # 01-01-2027 (Sindri ea33): the only problem is a footer too recent to name -> the email would name no problem. Wait, it counts again once the year is old enough
        if any(p[0] == "outdated" for p in L.get("problems") or []) and not claim_check.real_kinds(L["problems"], datetime.now()): log("RECENT FOOTER skip %s (no other problem to name)" % L["domain"]); continue
        o = L.get("owner") or {}
        to, fb = pick_to(o, L)
        if not to or not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}", to.strip().lower()): continue   # 12-07: 'info@psp-lawoffice' (no TLD) slipped through
        if instantly_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue   # 12-07: never re-pitch an Instantly lead
        if optout_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue    # 12-07: never email an opt-out
        if niche_drop_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue   # 12-08: never email a niche_dropped business
        if fb and bad_email(L, fb): fb = ""                                    # 12-08 wb-2: never pitch the site's web designer / a font author / a shared address
        dz = bad_email(L, to)
        if dz:
            log("BAD EMAIL skip %s -> %s (%s)" % (L["domain"], to, dz))
            if not fb: continue
            to, fb = fb, ""
        why = site_stale(L)                                                  # 12-07 Hermes wb-7: dead site -> dead inbox -> call, don't email
        if why: to_call_list(L, why); log("STALE SITE -> call list %s (%s)" % (L["domain"], why)); continue
        if fb and email_gate(fb, L): fb = ""                               # 6917: syntax, MX, guessed, bounced, role-on-neglected-site
        gz = email_gate(to, L)
        if gz:
            gate_log(to, gz, L["domain"]); log("EMAIL GATE skip %s -> %s (%s)" % (L["domain"], to, gz))
            if not fb:
                if gz.startswith("role inbox"): to_call_list(L, gz)
                continue
            to, fb = fb, ""
        # Business name: the Google Maps listing name first (what the owner calls it), registry name second.
        # Never a name scraped off the site (pgtcpa.com came back as "Intuit Inc." from a QuickBooks badge).
        label = re.sub(r"[^a-z0-9]", "", L["domain"].split(".")[0])
        cands = [L.get("name"), o.get("sunbiz_name"), o.get("business")]
        biz = next((c for c in cands if c and (re.sub(r"[^a-z0-9]", "", c.lower())[:5] in label or label[:5] in re.sub(r"[^a-z0-9]", "", c.lower()) or c == L.get("name"))), L.get("name") or L["domain"])
        if to.strip().lower() in used_to: log("SHARED INBOX skip %s -> %s" % (L["domain"], to)); continue   # 12-08 Hermes wb-3
        if fb and fb.strip().lower() in used_to: fb = ""
        ok_ = owner_key(o.get("owner_first"), o.get("owner_last"))
        if ok_ and ok_ in used_owner: log("SAME OWNER skip %s (%s already pitched)" % (L["domain"], ok_)); continue
        rec = dict(domain=L["domain"], business=biz[:60], owner_first=o.get("owner_first", ""), owner_last=o.get("owner_last", ""),
                   to=to, fallback=fb, email_basis=o.get("email_basis", ""),
                   niche=L.get("niche", ""), city=L.get("city", ""), phone=L.get("phone", ""), problems=L.get("problems", []), score=L["score"],
                   status="approved", steps=[], created=now(), notes="", slug=pv.get(L["domain"], ""),   # Zayden 10-14: send without an approval step
                   greet_ok=greet_rules.site_greet_ok(o, to, L["domain"]))   # head 1210-061010-c5aa: registry-only names -> "Hi,"
        db.append(rec); added.append(rec); used_to |= {to.strip().lower(), (fb or "").strip().lower()} - {""}
        if ok_: used_owner.add(ok_)
        if len(added) >= limit: break
    # SEO track: good websites that aren't in Google Maps' top 3 (seo/leads.json from seofinder.py)
    seo_room = max(0, caps()[1] + SEO_SPARE - sum(1 for x in db if x["status"] == "approved" and x.get("kind") == "seo"))   # Hermes wb-7 12-17: +1 spare so a send-day rank drop is backfilled
    seo_pool = jload(os.path.join(HERE, "seo", "leads.json"), [])
    # head 9091: review-strong leads first. 12-29 Hermes: then stored rank #4-#13 before #14-#20. Send-day re-pull keeps 24 of 27 leads stored at #4-#13
    # but only 13 of 24 stored at #14-#20 (51 leads, 12-07..12-29), and each drop past SEO_SPARE is an empty slot. Stable inside each group.
    seo_pool = sorted(seo_pool, key=lambda L: (pool_strength(L) is None, (L.get("pos") or 99) > 13))
    for L in seo_pool:
        if seo_room <= 0: break
        if L["domain"] in have or L["domain"] in sent_lf or not L.get("pos"): continue
        o = L.get("owner") or {}; to, fb = pick_to(dict(o, best_email=""), L)   # 95a1: owner address only via greet_rules.better_to
        bt = greet_rules.better_to(o, to, L["domain"], site_emails(L) | set(o.get("site_emails") or []), ROLE_LOCAL)
        if bt: to, fb = bt, (to or "")                                        # info@ -> jsloto@ (owner's own, printed on their site)
        if not to: continue
        import seo_instantly
        # 12-09 (head 1209-000407-2975, Hermes wb-0): offline lead bar BEFORE the live MX lookup, so leads that can never send
        # (pos #21+, geo False, chain...) aren't MX-checked + gate-logged every run. to OR fb: the gate below may swap fb in.
        if not (seo_instantly.ok_lead(L, to) or (fb and seo_instantly.ok_lead(L, fb))): continue
        if fb and email_gate(fb, L, track="seo"): fb = ""                      # 6917 gate (was mx_ok only, 12-07 Hermes wb-7)
        gz = email_gate(to, L, track="seo")
        if gz:
            gate_log(to, gz, L["domain"]); log("EMAIL GATE skip %s -> %s (%s)" % (L["domain"], to, gz))
            if not fb: continue
            to, fb = fb, ""
        if instantly_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue   # 12-07: never re-pitch an Instantly lead
        if optout_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue    # 12-07: never email an opt-out
        if niche_drop_hit(L["domain"], to, fb, L.get("email"), o.get("best_email")): continue   # 12-08: never email a niche_dropped business
        if fb and shared_email(L, fb): fb = ""                                 # 12-08 (head 31d5): font author / shared address (offline, cheap)
        dz = shared_email(L, to)
        if dz:
            log("BAD EMAIL skip %s -> %s (%s)" % (L["domain"], to, dz))
            if not fb: continue
            to, fb = fb, ""
        if not seo_instantly.ok_lead(L, to): continue          # same quality bar as the Instantly SEO campaign (#4-#20, real local business)
        if fb and designer_email(L, fb): fb = ""                               # 12-08 wb-2: live homepage read only for leads that pass ok_lead
        dz = designer_email(L, to)
        if dz:
            log("BAD EMAIL skip %s -> %s (%s)" % (L["domain"], to, dz))
            if not fb or not seo_instantly.ok_lead(L, fb): continue
            to, fb = fb, ""
        pk = site_parked(L)   # 12-08 (head 1208-180659-9a1a): parked homepage = 'Your website looks great' is false. Checks the lead's
        if pk:                # website/domain only, NEVER the email domain (doraladvisors.com is a parked MAIL domain; site is fine).
            seo_parked_drop(L, pk); continue
        tz = site_town_hold(L)   # 12-09 (head 1209-030437-2bdd): site prints a FL address but never the query town / GBP city -> HOLD
        if tz: log("TOWN HOLD skip %s (%s) -> seo/town_hold.json for hand review" % (L["domain"], tz)); continue
        if to.strip().lower() in used_to: log("SHARED INBOX skip %s -> %s" % (L["domain"], to)); continue   # 12-08 Hermes wb-3
        if fb and fb.strip().lower() in used_to: fb = ""
        gok = greet_rules.owner_greet_ok(o, to, L["domain"])                             # 95a1 (A): a wrong name is worse than "Hi,"
        rec = dict(domain=L["domain"], kind="seo", business=(L.get("maps_name") or L.get("name") or o.get("sunbiz_name") or L["domain"])[:60], owner_first=o.get("owner_first", "") if gok else "", owner_last=o.get("owner_last", "") if gok else "",
                   to=to, fallback=fb, email_basis=o.get("email_basis", ""), niche=L.get("niche", ""), city=L.get("city", ""),
                   query=L["query"], pos=L["pos"], competitors=L.get("competitors", []), place_id=L.get("place_id", ""), problems=[], score=L.get("score", 0), status="approved", steps=[], created=now(), notes="", slug="")
        if L.get("rank_recheck"): rec["rank_recheck"] = L["rank_recheck"]   # 12-07: stale staged rank -> live re-pull in send() before drafting
        else: rec["rank_recheck"] = "pool rank from %s; re-pull before any number goes out" % (L.get("searched") or "unknown date")   # Cornifer 12-14: EVERY pool rank is stale by send day (9,844 unflagged, searched 11-05+)
        db.append(rec); added.append(rec); have.add(L["domain"]); seo_room -= 1; used_to |= {to.strip().lower(), (fb or "").strip().lower()} - {""}
    jsave(DB, db); log("queued %d (auto-approved)" % len(added)); build_approve(db)


SEO_SPARE = 1        # Hermes wb-7 12-17: 1 extra approved SEO lead; only sends if a same-day rank re-pull drops one of the SEO_SHARE picks (seo0 is still capped at seo_share)
RECHECK_MAX = 8      # live Maps re-pulls per run (each is one headless browser search, ~30-60s)
RECHECK_TRIES = 3    # a lead whose re-pull fails this many runs is dropped (status 'skipped'); network/browser errors don't count (12-11)


class LeadMiss(RuntimeError):
    """A rank re-pull that worked but can't use this lead (town not placed / listing not found). Only these count toward RECHECK_TRIES."""


def recheck_rank(x, dry=False):
    """12-07 (head task 2275): a lead flagged rank_recheck gets a live town-centred Maps re-pull before any
    rank number goes into an email. True = fresh rank stored + flag cleared (here and in seo/leads.json).
    False = don't send it today (flag kept, retried next run; dropped after RECHECK_TRIES failures, or at once
    if the fresh rank is outside #4-#20, where the SEO pitch no longer fits)."""
    q, old = x.get("query", ""), x.get("pos")
    try:
        sys.path.insert(0, os.path.join(HERE, "seo")); import maps_rank, seo_instantly
        pt = maps_rank.city_centre(maps_rank.city_from_query(q) or x.get("city", ""))
        if not pt: raise LeadMiss("town not placed")
        for n in (1, 2):   # one retry: headless Chromium sometimes dies mid-scroll ("Target page ... closed")
            try: r = maps_rank.search(q, pt[0], pt[1]); break
            except Exception:
                if n == 2: raise
                time.sleep(5)
        if r.get("blocked"): raise RuntimeError("Maps blocked (captcha)")
        if not r.get("rows"): raise RuntimeError("Maps loaded 0 results")
        hit = (x.get("place_id") and maps_rank.find(r["rows"], x["place_id"])) or maps_rank.find(r["rows"], x["domain"])
        if not hit: raise LeadMiss("listing not in the %d loaded results" % len(r["rows"]))
    except Exception as e:
        if not isinstance(e, LeadMiss):   # 12-11 Hermes: our DNS/network/browser/captcha trouble says nothing about the lead -> retry next run, no strike
            log("RANK RECHECK skip %s (stored #%s): %s -> not sent today (network/browser, no strike)" % (x["domain"], old, str(e).split("\n")[0][:160]))
            days = x.setdefault("rank_recheck_netdays", [])   # head 4369: flag (log only, never drop) a lead stuck on network skips 3 send days running
            if time.strftime("%Y-%m-%d") not in days: days.append(time.strftime("%Y-%m-%d"))
            if len(days) >= 3: log("RANK RECHECK STUCK %s: network/browser skip on %d send days in a row (%s) -> someone look at it (not dropped)" % (x["domain"], len(days), ", ".join(days[-3:])))
            return False
        x.pop("rank_recheck_netdays", None)   # a real verdict ends the network-skip streak
        x["rank_recheck_fails"] = x.get("rank_recheck_fails", 0) + 1
        gone = x["rank_recheck_fails"] >= RECHECK_TRIES and not dry
        if gone: x["status"] = "skipped"; x["notes"] = (x.get("notes", "") + " RANK RECHECK failed %dx" % RECHECK_TRIES).strip()
        log("RANK RECHECK skip %s (stored #%s): %s%s" % (x["domain"], old, e, " -> dropped" if gone else " -> not sent today"))
        return False
    new = hit["pos"]
    if new <= 3 or new > seo_instantly.MAX_POS:
        if not dry: x["status"] = "skipped"; x["notes"] = (x.get("notes", "") + " RANK RECHECK now #%d" % new).strip()
        log("RANK RECHECK skip %s: #%s -> #%d, outside #4-#%d -> dropped" % (x["domain"], old, new, seo_instantly.MAX_POS)); return False
    comps = [dict(pos=c["pos"], name=c["name"], domain=c.get("domain", ""), rating=c.get("rating"), reviews=c.get("reviews"), maps=c.get("maps", ""))
             for c in r["rows"] if c["pos"] < new][:3]
    x.update(live_rating=hit.get("rating"), live_reviews=hit.get("reviews"), live_checked=now())   # head 9091: the lead's OWN live numbers (strength line)
    x.update(pos=new, competitors=comps, shown=len(r["rows"]), rank_checked=now()); x.pop("rank_recheck", None); x.pop("rank_recheck_fails", None); x.pop("rank_recheck_netdays", None)
    log("RANK RECHECK ok %s: #%s -> #%d (%d loaded)" % (x["domain"], old, new, len(r["rows"])))
    if not dry:   # clear the flag at the source too, so nothing else quotes the stale number
        p = os.path.join(HERE, "seo", "leads.json"); pool = jload(p, None)
        if pool:
            for L in pool:
                if L.get("domain") == x["domain"] and L.get("rank_recheck"):
                    L.update(pos=new, competitors=comps, shown=len(r["rows"]), searched=time.strftime("%Y-%m-%d"), rank_checked=now()); L.pop("rank_recheck", None)
            json.dump(pool, open(p + ".tmp", "w"), indent=2); os.replace(p + ".tmp", p)
    return True


CLAIM_HOLD_DAYS = 2   # head 1210-120352-b022: a claim that could not be checked on this many send days -> call list
def claim_recheck(due, dry=False):
    """Head 1210-120352-b022 (Garbo 1d92): site problems drift (12-10 re-audit: 3 desk leads' headline problems were gone).
    Right before drafting, every SITE-track FIRST email (step 0) in today's final list gets a live re-audit (claim_check.py,
    the same rules the 06:00 leadfinder desk re-check uses). Only the day's new site sends are audited; a lead taken out
    leaves its slot empty today. Follow-ups, the SEO track, caps and greetings are untouched.
      ok         -> sent, citing only the claims that still hold, with today's evidence (gone side lines are dropped)
      gone       -> not sent: status 'skipped', 'CLAIM GONE', call list (headline gone, or no real problem line left)
      unverified -> not sent today ('CLAIM UNVERIFIED', audit could not run after 1 retry); tried again next send day,
                    the 2nd held send day -> 'skipped' + call list. We never send a claim we could not check that day.
      none       -> the email cites no problem ('Quick question about ...'): nothing to check, sent as before.
    -> (due, changed)"""
    import claim_check
    from concurrent.futures import ThreadPoolExecutor
    sys.modules.setdefault("sequence", sys.modules[__name__])   # leadfinder.deep_audit imports sequence: reuse this module
    todo = [x for x, n in due if n == 0 and (x.get("kind") or "site") != "seo"]
    if not todo: return due, False
    nowdt = datetime.now(); today = nowdt.strftime("%Y-%m-%d")
    with ThreadPoolExecutor(4) as ex: res = dict(zip([x["domain"] for x in todo], ex.map(lambda x: claim_check.check(x["domain"], x.get("problems") or [], now=nowdt), todo)))
    out, changed = [], False
    for x, n in due:
        if n != 0 or (x.get("kind") or "site") == "seo": out.append((x, n)); continue
        r = res[x["domain"]]; v = r["verdict"]
        if v == "none": log("CLAIM NONE %s: no problem claim, sent as before" % x["domain"]); out.append((x, n)); continue
        if v == "ok":
            log("CLAIM OK %s: %s%s" % (x["domain"], r["headline"], " (dropped %s)" % ",".join(r["dropped"]) if r["dropped"] else ""))
            if not dry: x["problems"] = r["problems"]; x["claim_checked"] = now(); x.pop("claim_unverified", None); changed = True
            out.append((x, n)); continue
        if v == "gone":
            log("CLAIM GONE %s: %s -> skipped + call list" % (x["domain"], r["why"]))
            if not dry:
                x["status"] = "skipped"; x["notes"] = ((x.get("notes") or "") + " | CLAIM GONE %s: %s" % (today, r["why"])).strip(" |")
                to_call_list(dict(x, name=x.get("business")), "CLAIM GONE: %s (cold email not sent)" % r["why"]); changed = True
            continue
        days = sorted(set((x.get("claim_unverified") or []) + [today]))
        if len(days) >= CLAIM_HOLD_DAYS:
            log("CLAIM UNVERIFIED %s: %s, held %d send days -> skipped + call list" % (x["domain"], r["why"], len(days)))
            if not dry:
                x["claim_unverified"] = days; x["status"] = "skipped"
                x["notes"] = ((x.get("notes") or "") + " | CLAIM UNVERIFIED %s: %d send days" % (today, len(days))).strip(" |")
                to_call_list(dict(x, name=x.get("business")), "CLAIM UNVERIFIED %d send days: %s" % (len(days), r["why"])); changed = True
        else:
            log("CLAIM UNVERIFIED %s: %s -> held to next send day" % (x["domain"], r["why"]))
            if not dry: x["claim_unverified"] = days; changed = True
    return out, changed


def build_approve(db):
    q = [x for x in db if x["status"] in ("queued", "approved") and not x["steps"]]
    cards = ""
    for x in q:
        subject, body, _ = draft(x, 0)
        basis = "found on their site" if x["email_basis"].startswith("found-on-site") else "pattern guess (bounce -> %s)" % (x["fallback"] or "none")
        cards += f"""<div class=c><div class=m><b>{html.escape(x['business'])}</b> · {html.escape(x['niche'])} · {html.escape(x['city'])} · score {x['score']}<br>
<b>To:</b> {html.escape(x['to'])} <small>({basis})</small> &nbsp; <b>Subject:</b> {html.escape(subject)}<br><small>proof: {html.escape('; '.join(e for _,_,e in x['problems'])[:200])}</small>
<br><code>skip: {x['domain']}</code></div><div class=mail>{body}</div></div>"""
    open(APPROVE, "w").write(f"""<!doctype html><meta charset=utf-8><title>Approve today's batch</title><style>
body{{font-family:-apple-system,sans-serif;background:#f4f6f8;padding:28px;max-width:760px;margin:auto;color:#1d2733}}
.c{{background:#fff;border-radius:14px;margin:18px 0;box-shadow:0 2px 10px rgba(0,0,0,.06);overflow:hidden}}.m{{padding:14px 20px;border-bottom:1px solid #eef1f4;font-size:14px}}
.mail{{padding:20px 24px;font:15px/1.55 Arial;color:#222}}code{{background:#eef1f4;padding:2px 6px;border-radius:6px;font-size:12px}}</style>
<h1>Next batch: {len(q)} emails</h1><p>These go out automatically at 9:30 AM on weekdays (cap {DAILY_CAP}/day). Tell Claude "skip X" to pull one.</p>{cards}""")


def approve(skips):
    db = jload(DB, []); n = 0
    for x in db:
        if x["status"] in ("queued", "approved") and not x["steps"]:
            if x["domain"] in skips: x["status"] = "skipped"
            else: x["status"] = "approved"; n += 1
    jsave(DB, db); log("approved %d, skipped %d" % (n, len(skips)))


# ---------- gmail ----------
def imap(box="INBOX"):
    m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(USER, PW); m.select(box, readonly=True); return m

def hdr(v): return str(make_header(decode_header(v or "")))

def body_text(msg):
    if msg.is_multipart():
        for p in msg.walk():
            if p.get_content_type() == "text/plain": return p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
        return ""
    return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")


def instantly_engaged(x):
    """2026-11-05: this personal sequence and the Instantly campaigns are separate reply-tracking
    silos. check() used to only scan the zayden@webblaze.io Gmail thread for replies, so a lead who
    replied on an INSTANTLY thread instead (exactly how Kenaz Cohen's lead was created in the first
    place -- email_basis 'replied-on-instantly') stayed status 'sent' forever and kept getting
    auto-bumped on schedule, even after he'd already replied and declined the website. This looks the
    lead up directly in Instantly (any campaign, not just the one it came from) by email/domain and
    returns (True, reason) if they've already replied or been blocklisted ANYWHERE. Call before every
    send, not just bumps -- an 'approved' lead that already replied on Instantly before we ever sent
    step 0 should never get step 0 either."""
    import feed_campaign
    dom = (x.get("domain") or "").lower()
    candidates = [e.lower() for e in (x.get("to"), x.get("fallback")) if e]
    try:
        if optout_hit(dom, *candidates):
            return True, "blocklisted"
    except Exception as e:
        log("instantly_engaged: blocklist check failed for %s: %s" % (dom, e))
    for term in candidates or [dom]:
        try:
            d, err = feed_campaign.api("leads/list", "POST", {"search": term, "limit": 5})
            if err or not d: continue
            for it in d.get("items", []):
                lead_email = (it.get("email") or "").lower()
                if lead_email not in candidates and dom and dom not in lead_email: continue
                if (it.get("email_reply_count") or 0) > 0:
                    return True, "replied-on-instantly (%s)" % (it.get("timestamp_last_reply") or "")
        except Exception as e:
            log("instantly_engaged: lookup failed for %s: %s" % (term, e))
    return False, ""


def sync_instantly_status(db, save=True):
    """Cross-silo fix: before any send/bump decision, catch leads that engaged on the Instantly side
    (reply or opt-out) that our Gmail-only check() would otherwise miss. Does NOT fire the
    telegram-ping / call-brief side effects check() uses for brand-new live replies -- this is just
    catching up stale status on something that (by definition) already happened and was likely
    already handled by hand; it should be quiet, not re-alert."""
    watched = [x for x in db if x["status"] in ("sent", "bounced", "approved")]
    # 2026-12-07: Instantly plan ended 12-03 -> every call is 402 (~2s each, ~3 per lead = ~8 min wasted per run,
    # and it can never find anything). Probe once; if the workspace is unpaid/unauthorized, skip the whole sync.
    import feed_campaign
    _, err = feed_campaign.api("leads/list", "POST", {"search": "probe@webblaze.io", "limit": 1})
    if err and err[0] in (401, 402, 403):
        log("SYNC skipped: Instantly API %s (plan ended 12-03)" % err[0]); return db
    for x in watched:
        engaged, reason = instantly_engaged(x)
        if not engaged: continue
        if reason == "blocklisted":
            x["status"] = "optout"; x["notes"] = ((x.get("notes") or "") + " | SYNCED FROM INSTANTLY: blocklisted/opted out elsewhere").strip()
        else:
            x["status"] = "replied"; x["notes"] = ((x.get("notes") or "") + " | SYNCED FROM INSTANTLY: %s" % reason).strip()
        log("SYNC: %s (%s) -> %s [%s]" % (x["business"], x["domain"], x["status"], reason))
    if save: jsave(DB, db)
    return db


SCAN_BOXES = ["[Gmail]/All Mail", "[Gmail]/Spam"]   # 12-07: All Mail = inbox + archived; Spam is NOT in All Mail

def scan_boxes(since):
    """12-07 (head task 1207-035637-af0e): check() only read INBOX, so the taxez 552 bounce that Gmail filed in
    Spam was missed and the lead stayed 'sent' (follow-up still due). Read-only scan of All Mail (minus our own sent
    mail, else our follow-ups' In-Reply-To would look like replies) + Spam. Falls back to INBOX if All Mail can't open.
    Duplicate copies (same Message-ID) are skipped. Headers come in one batched fetch per box.
    Returns ([(box, uid, header_msg)], {box: imap_conn})."""
    msgs, conns, seen = [], {}, set()
    boxes = list(SCAN_BOXES)
    for box in boxes:
        try: m = imap('"%s"' % box if " " in box else box)
        except Exception as e:
            log("check: can't open %s (%s)" % (box, e))
            if box.endswith("All Mail") and "INBOX" not in boxes: boxes.append("INBOX")
            continue
        conns[box] = m
        q = ("SINCE", since, "NOT", "FROM", USER) if box.endswith("All Mail") else ("SINCE", since)
        _, data = m.uid("search", None, *q); uids = (data[0].split() if data and data[0] else [])[-1000:]
        if not uids: continue
        _, rows = m.uid("fetch", b",".join(uids), "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE IN-REPLY-TO MESSAGE-ID)])")
        for r in rows:
            if not isinstance(r, tuple): continue
            u = re.search(rb"UID (\d+)", r[0]); h = email.message_from_bytes(r[1])
            if not u: continue
            mid = (h["Message-ID"] or "").strip()
            if mid and mid in seen: continue
            seen.add(mid); msgs.append((box, u.group(1), h))
    return msgs, conns


def check(db=None, save=True):
    """Replies, bookings, bounces since each lead's step 0. Returns list of events."""
    db = db if db is not None else jload(DB, []); events = []
    sync_instantly_status(db, save=False)   # cross-silo fix: catch Instantly-side replies/opt-outs first
    if save: jsave(DB, db)
    live = [x for x in db if x["status"] in ("sent", "bounced") and x["steps"]]
    if not live: return events
    since = min(x["steps"][0]["sent_at"] for x in live)[:10]
    d = datetime.fromisoformat(since).strftime("%d-%b-%Y")
    msgs, conns = scan_boxes(d)
    bodies = {}                                  # 12-07: body cache -- check() used to re-fetch every bounce body once per live lead
    def fetch_full(box, u):
        if (box, u) not in bodies:
            _, y = conns[box].uid("fetch", u, "(BODY.PEEK[])"); bodies[(box, u)] = email.message_from_bytes(y[0][1])
        return bodies[(box, u)]
    for x in live:
        dom = x["domain"]; mids = {s.get("message_id") for s in x["steps"]}
        for box, u, h in msgs:
            frm = hdr(h["From"]).lower(); irt = (h["In-Reply-To"] or "").strip(); subj = hdr(h["Subject"])
            is_bounce = "mailer-daemon" in frm or "postmaster" in frm or re.search(r"delivery status notification|undeliverable|delivery has failed|returned mail|failure notice", subj, re.I)
            if not is_bounce and (("@" + dom) in frm or x["to"].lower() in frm or irt in mids):
                x["status"] = "replied"; x["notes"] = "reply %s: %s" % (hdr(h["Date"])[:16], subj[:60])
                try:                                                   # opt-out? -> blocklist in Instantly too, so no campaign ever emails them
                    body = body_text(fetch_full(box, u))
                    body = re.split(r"\n\s*On .{5,140}wrote:|\n>", body)[0]
                    import closer
                    if closer.classify(frm, subj, body) == "negative":
                        x["status"] = "optout"; x["notes"] += " | OPT-OUT"
                        import feed_campaign; feed_campaign.add_optout(x["to"], "sequence reply: " + subj[:60])   # 12-07: local file, API dead
                        reset_blocklist()
                        s2 = set(jload(LF_SENT, [])); s2.add(x["domain"]); jsave(LF_SENT, sorted(s2))
                        events.append(("optout", x, subj)); break
                except Exception as e: log("opt-out check failed for %s: %s" % (x["to"], e))
                events.append(("reply", x, subj)); break
            if "calendly" in frm and "new event" in subj.lower():
                t = body_text(fetch_full(box, u)).lower()
                if x["to"].lower() in t or ("@" + dom) in t:
                    x["status"] = "booked"; x["notes"] = "booked: " + subj[:70]; events.append(("booked", x, subj)); break
            if is_bounce and (irt in mids or True):
                t = body_text(fetch_full(box, u)).lower()
                # 12-18 (Garbo): a DELAY notice ("Delivery Status Notification (Delay)", 4.x.x, "will retry for N hours") is NOT a
                # bounce: netsurancefl's would have marked it bounced + tripped the day-rule auto-pause. If Gmail gives up it sends
                # a separate (Failure) notice, which still counts here.
                if (re.search(r"\bdelay(ed)?\b", subj, re.I) or re.search(r"delivery incomplete|will retry|action: delayed", t)) \
                        and not re.search(r"action: failed|failed permanently|wasn't delivered|could not be delivered", t):
                    continue
                if x["to"].lower() in t and x["status"] != "bounced":
                    events.append(("bounce", x, x["to"] + ("" if box == "INBOX" or box.endswith("All Mail") else " [found in %s]" % box)))
                    # 6917: no more resend-to-fallback after a bounce (the 10-11/11 resends bounced again); the bounce is kept
                    # in x['bounces'] with the day of the email that bounced, for the daily auto-pause rate.
                    x.setdefault("bounces", []).append(dict(to=x["to"], sent_day=x["steps"][-1]["sent_at"][:10] if x["steps"] else "", seen=now()))
                    x["status"] = "bounced"; x["notes"] = ((x.get("notes") or "") + " | BOUNCED %s %s" % (now()[:10], x["to"])).strip(" |")
                    break
    for c in conns.values():
        try: c.logout()
        except Exception: pass
    if save: jsave(DB, db)
    for ev, x, s in events: log("%s: %s (%s) %s" % (ev, x["business"], x["domain"], s[:50]))
    try:                                          # instant phone alert (2026-11-04)
        from tg_notify import ping
        for ev, x, s in events:
            if ev == "booked": ping("📅 CALL BOOKED: %s (%s)\n%s\nSay \"call brief %s\" and I'll prep you." % (x["business"], x["to"], s[:120], x["domain"]))
            elif ev == "reply": ping("💬 %s replied to your personal email (%s)\nSubject: %s\nSay \"handle %s\" and I'll draft a reply." % (x["business"], x["to"], s[:120], x["to"]))
    except Exception as e: log("telegram ping failed: %s" % e)
    for ev, x, s in events:                       # every booking or reply gets a call brief, opened right away
        if ev in ("booked", "reply"):
            try:
                import callbrief; path = callbrief.build(x["domain"])
                subprocess.run(["osascript", "-e", 'display notification "%s: call brief ready" with title "WebBlaze %s" sound name "Glass"' % (x["business"][:40].replace('"', "'"), ev.upper())])
            except Exception as e: log("call brief failed for %s: %s" % (x["domain"], e))
    return events


# ---------- send ----------
def send_one(x, step, smtp, to=None):
    subject, body, text = draft(x, step)
    msg = EmailMessage(); msg["From"] = formataddr((NAME, USER)); msg["To"] = to or x["to"]
    msg["Message-ID"] = make_msgid(domain="webblaze.io")
    if step == 0: msg["Subject"] = subject
    else:
        s0 = x["steps"][0]; msg["Subject"] = "Re: " + s0["subject"]; msg["In-Reply-To"] = s0["message_id"]; msg["References"] = s0["message_id"]
    msg.set_content(text); msg.add_alternative('<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222">%s</div>' % body, subtype="html")
    smtp.send_message(msg)
    rec = dict(n=step, sent_at=now(), message_id=msg["Message-ID"], subject=msg["Subject"], to=msg["To"])
    if step == 0 and x.get("kind") != "seo" and not preview_url(x): rec["v"] = ab_variant(x)    # bf26 A/B tag
    if step == 0 and x.get("kind") == "seo" and SEO_OFFER: rec["offer"] = SEO_OFFER                # 1f65: follow-ups match the first email's offer
    if step == 0 and x.get("kind") == "seo" and SEO_OFFER == "fix99": rec["copy"] = "v2-" + (live_strength(x) or "v1open"); rec["live"] = [x.get("live_rating"), x.get("live_reviews")]   # head 9091: readout per copy
    if step == 0 and HOLIDAY_WEEK[0] <= rec["sent_at"][:10] <= HOLIDAY_WEEK[1]: rec["tag"] = "holiday-week"   # head e480
    return rec


def day_bounce_rates(db, since=RESTART_DAY):
    """{day: (sends, bounces)} for send days >= since. Bounce counted on the day the bounced email went out."""
    out = {}
    for x in db:
        for s in x.get("steps") or []:
            d = s["sent_at"][:10]
            if d >= since: out.setdefault(d, [0, 0])[0] += 1
        for b in x.get("bounces") or []:
            d = b.get("sent_day") or ""
            if d >= since: out.setdefault(d, [0, 0])[1] += 1
    return {d: tuple(v) for d, v in sorted(out.items())}

def pause_reason(db, today=None, handled=()):
    """9ddc rule, no side effects. Returns (key, reason) for the first trigger not in `handled`, else ("", "").
    Day rule: a send day (>= RESTART_DAY) with >= BOUNCE_PAUSE_DAY bounces. Window rule: the last BOUNCE_WINDOW_DAYS
    calendar days (ending `today`, never before RESTART_DAY) have >= BOUNCE_MIN_SENDS sends and > BOUNCE_PAUSE_PCT bounced.
    Keys name the evidence (day / window bounce count + last bounce day) so a resumed pause only re-trips on a new bounce."""
    today = today or time.strftime("%Y-%m-%d")
    rates = day_bounce_rates(db)
    for d, (n, b) in rates.items():
        key = "day:%s:%d" % (d, b)
        if b >= BOUNCE_PAUSE_DAY and key not in handled:
            return key, "%s: %d bounces in one day (%d emails sent; limit %d bounces/day)" % (d, b, n, BOUNCE_PAUSE_DAY)
    start = max(RESTART_DAY, (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=BOUNCE_WINDOW_DAYS - 1)).strftime("%Y-%m-%d"))
    win = [(d, n, b) for d, (n, b) in rates.items() if start <= d <= today]
    n = sum(w[1] for w in win); b = sum(w[2] for w in win)
    if n >= BOUNCE_MIN_SENDS and 100.0 * b / n > BOUNCE_PAUSE_PCT:
        key = "window:%d:%s" % (b, max(w[0] for w in win if w[2]))
        if key not in handled:
            return key, "%s..%s: %d bounce%s out of %d emails = %.1f%% (limit %.0f%% once %d+ sent in %d days)" % (
                start, today, b, "" if b == 1 else "s", n, 100.0 * b / n, BOUNCE_PAUSE_PCT, BOUNCE_MIN_SENDS, BOUNCE_WINDOW_DAYS)
    return "", ""

def bounce_pause(db):
    """6917/9ddc auto-pause: pause_reason() trips -> write PAUSE_FILE, log the trigger, alert. Returns reason or ''."""
    try: plog = json.load(open(PAUSE_LOG))
    except Exception: plog = []
    key, why = pause_reason(db, handled={p.get("key") for p in plog})
    if not key: return ""
    open(PAUSE_FILE, "w").write("AUTO-PAUSED %s\n%s\nDelete this file to resume sending (this trigger won't fire again; a new bounce can).\n" % (now(), why))
    plog.append(dict(key=key, why=why, at=now())); json.dump(plog, open(PAUSE_LOG, "w"), indent=1)
    log("AUTO-PAUSE: " + why)
    try:
        env = {k: v for k, v in os.environ.items() if k != "AGENT_KEY"}
        subprocess.Popen(["/opt/homebrew/bin/python3", os.path.expanduser("~/claude-telegram-bot/team.py"), "ask", "email",
                          "Cold sequencer AUTO-PAUSED (bounce guard, head 6917/9ddc): %s. File: prospecting/sequence/PAUSED. "
                          "Check which addresses bounced (sequence/leads.json 'bounces'), suppress them, find the cause, "
                          "report to head before deleting PAUSED." % why], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e: log("auto-pause alert failed: %s" % e)
    return why

def hold_gate(db):
    """6917 pre-send: approved first emails and due follow-ups through email_gate. First email fails -> 'held'
    (role inbox on a neglected site -> call list too). Follow-up fails -> no_followup (stays 'sent' so replies count)."""
    n = 0
    for x in db:
        if x["status"] == "approved" and not x.get("steps"):
            why = email_gate(x["to"], dict(x, email=x["to"]), True, x.get("kind") or "site")
            if not why and x.pop("gate_retry", None): n += 1     # cd72: a pass clears old DNS-failure days (n>0 -> saved)
            if why and gate_retry(x, why): n += 1; log("EMAIL GATE retry %s (%s): asked again at the last look / next send day" % (x["to"], why)); continue
            if why:
                x["status"] = "held"; x["notes"] = ((x.get("notes") or "") + " | EMAIL GATE %s: %s" % (now()[:10], why)).strip(" |")
                if why.startswith("role inbox"): to_call_list(dict(x, name=x.get("business")), why)
        elif x["status"] == "sent" and not x.get("no_followup"):
            why = email_gate(x["to"], None, False)
            if not why and x.pop("gate_retry", None): n += 1     # cd72: a pass clears old DNS-failure days (n>0 -> saved)
            if why and gate_retry(x, why): n += 1; log("EMAIL GATE retry %s (%s): asked again at the last look / next send day" % (x["to"], why)); continue
            if why: x["no_followup"] = True; x["notes"] = ((x.get("notes") or "") + " | EMAIL GATE %s: %s" % (now()[:10], why)).strip(" |")
        else: continue
        if why: n += 1; gate_log(x["to"], why, x["domain"]); log("EMAIL GATE %s %s (%s)" % (x["status"], x["to"], why))
    return n

LEAD_STATUS = os.path.join(HERE, "LEAD-STATUS.md")
def contact_guard(due, db, dry=False):
    """head 1216-150527-1f65, Zayden's hard rule: never more than one email to the same person in 2 days, max 3 emails per
    person, and no cold email to anyone in an open thread / already emailed today by ANY tool (hand sends, re-opens, post-call).
    Reads Gmail itself (contact_rules.history), not just this file's steps, plus LEAD-STATUS.md (warm leads are hand-handled).
    Fails closed: if Gmail or LEAD-STATUS can't be read, nothing is sent this run."""
    import contact_rules
    if not due: return due
    try: ls = open(LEAD_STATUS).read().lower()
    except Exception as e: log("CONTACT GUARD: can't read LEAD-STATUS.md (%s) -> nothing sent this run" % e); return []
    try: M = contact_rules._login()
    except Exception as e: MAIL_ERRS.append("login: %s" % str(e)[:80]); log("CONTACT GUARD: Gmail login failed (%s) -> nothing sent this run" % e); return []
    keep, tally = [], {}
    def stop(x, n, why, key):
        tally[key] = tally.get(key, 0) + 1
        log("CONTACT GUARD %s step %d -> %s: %s" % (x["domain"], n, x["to"], why))
        if dry: return
        if n == 0: x["status"] = "held"
        else: x["no_followup"] = True
        x["notes"] = ((x.get("notes") or "") + " | CONTACT GUARD %s: %s" % (now()[:10], why)).strip(" |")
    try:
        for x, n in due:
            addrs = [a for a in (x.get("to"), x.get("fallback")) if a]
            hit = next((t for t in addrs if re.search(r"(?<![a-z0-9._%+-])" + re.escape(t.lower()) + r"(?![a-z0-9-])", ls)), None) or \
                  (x["domain"] if re.search(r"(?<![a-z0-9.-])" + re.escape(x["domain"].lower()) + r"(?![a-z0-9-])", ls) else None)
            if hit: stop(x, n, "in LEAD-STATUS.md (%s) = warm lead, hand-handled" % hit, "lead_status"); continue
            if len(x.get("steps") or []) >= contact_rules.MAX_UNANSWERED: stop(x, n, "already %d steps" % len(x["steps"]), "cap"); continue
            try: h = contact_rules.history(addrs, [x["domain"]], M)
            except Exception as e:
                tally["error"] = tally.get("error", 0) + 1; MAIL_ERRS.append("history: %s" % str(e)[:80])
                log("CONTACT GUARD %s: Gmail history failed (%s) -> not sent this run (no strike)" % (x["domain"], str(e)[:120])); continue
            if n == 0:
                why = contact_rules.verdict(h, cold_first=True)
                if why: stop(x, n, why, "prior_contact"); continue
            else:
                if h["inbound"]: stop(x, n, "they have written to us (%d emails, last %s) = open thread, no cold follow-up" % (len(h["inbound"]), h["inbound"][-1].astimezone().strftime("%m-%d")), "open_thread"); continue
                why = contact_rules.verdict(h, cold_followup=True)
                if why and why.startswith("GAP"):
                    tally["gap"] = tally.get("gap", 0) + 1; log("CONTACT GUARD %s step %d: %s -> waits" % (x["domain"], n, why)); continue
                if why: stop(x, n, why, "cap"); continue
            keep.append((x, n))
    finally:
        try: M.logout()
        except Exception: pass
    log("CONTACT GUARD: %d due -> %d clear %s" % (len(due), len(keep), tally))
    return keep


def send(dry, any_time=False):
    why = None if any_time else send_gate()
    if why: print("[%s ET] send skipped: %s" % (time.strftime("%Y-%m-%d %H:%M"), why)); return   # stdout = cron log only, no sequence.log noise
    MAIL_ERRS.clear(); started = real_miami_now()                                   # 12-22: kernel clock at run start, for mark_sent_day()
    if os.path.exists(PAUSE_FILE):
        log("PAUSED (%s) -> nothing sent" % open(PAUSE_FILE).read().splitlines()[1:2]); print(open(PAUSE_FILE).read()); return
    db = jload(DB, []); check(db, save=True); db = jload(DB, [])
    bounced_index(db)                                            # 6917: fresh bounce memory for email_gate
    if bounce_pause(db): return                                   # 9ddc: 2+ bounces in a day / >3% over 7 days (30+ sends) -> stop
    if time.strftime("%Y-%m-%d") in NO_SEND_DAYS: log("HOLIDAY skip"); return   # head 8950: after check()/bounce_pause so replies + bounces still get recorded
    site_cap, seo_share, daily_cap, cap_fu = caps()
    if hold_gate(db) and not dry: jsave(DB, db)                  # 6917: address gate on everything already queued
    if hold_optouts(db) and not dry: jsave(DB, db)              # 12-07 do-not-email gate, runs whether or not Instantly's API works
    if hold_instantly_dupes(db) and not dry: jsave(DB, db)      # 12-07: free their slots before the top-up
    if hold_niche_drops(db) and not dry: jsave(DB, db)          # 12-08: niche_dropped businesses never get a new email or a follow-up
    if hold_bad_emails(db) and not dry: jsave(DB, db)           # 12-08 (head 31d5): designer/font/shared address -> fallback or held
    waiting = sum(1 for x in db if x["status"] == "approved")
    waiting_seo = sum(1 for x in db if x["status"] == "approved" and x.get("kind") == "seo")
    waiting_site = waiting - waiting_seo
    if (waiting_site < site_cap or waiting_seo < seo_share) and not dry:   # top up: site to SITE_CAP, SEO always gets its share
        queue(max(0, site_cap - waiting_site)); db = jload(DB, [])
    if hold_gate(db) and not dry: jsave(DB, db)                  # 6917: and on the fresh picks
    if hold_optouts(db) and not dry: jsave(DB, db)
    if hold_instantly_dupes(db) and not dry: jsave(DB, db)      # 12-07: last check right before building today's list
    if hold_niche_drops(db) and not dry: jsave(DB, db)          # 12-08: same, right before building today's list
    if hold_bad_emails(db) and not dry: jsave(DB, db)
    today = time.strftime("%Y-%m-%d"); sent_today = sum(1 for x in db for s in x["steps"] if s["sent_at"][:10] == today)
    due = []
    for x in db:
        if x["status"] == "approved": due.append((x, 0))
        elif x["status"] == "sent":
            if x.get("no_followup"): continue   # 12-07: wrong-niche step 0 (Hermes) -> stays 'sent' so replies are still caught, but no follow-ups
            n = len(x["steps"]); t0 = datetime.fromisoformat(x["steps"][0]["sent_at"])
            # 12-14 Hermes: due by DATE, not clock time (step 0s go out ~09:36 but the due check runs ~09:32, so every follow-up slipped a send day),
            # and never less than FU_MIN_GAP days after the LAST email (a cap-delayed step 1 was followed by step 2 the very next day 31 times).
            if n in STEP_DAYS and datetime.now().date() >= max((t0 + timedelta(days=STEP_DAYS[n])).date(),
                    (datetime.fromisoformat(x["steps"][-1]["sent_at"]) + timedelta(days=FU_MIN_GAP)).date()): due.append((x, n))
    due = contact_guard(due, db, dry)                             # head 1216-150527-1f65: 2-day spacing + 3-email cap + no cold email to open threads (reads Gmail)
    if not dry: jsave(DB, db)
    # Follow-ups: first in line under TOTAL_CAP on full days (head 1210-031323-3746), counted inside DAILY_CAP on half days; the other caps limit NEW emails.
    # Order: hot-lead follow-ups, other follow-ups, then new emails with a preview, then new without.
    due.sort(key=lambda t: (t[1] == 0, t[0].get("score", 0) < 99, not preview_url(t[0])))
    # reserve SEO_SHARE of today's new-email slots for SEO-track leads
    new0 = [d for d in due if d[1] == 0]; seo0 = []; tries = 0; rechecked = False; pulled = []
    # head 4369: SEO new-email room left today, same caps as below. 0 = skip the live Maps re-pulls (they can't lead to a send today).
    n0 = sum(1 for x in db for s in x["steps"] if s["sent_at"][:10] == today and s["n"] == 0); nfu = sum(1 for d in due if d[1])
    # KEEP IN STEP with the cap block below (half: daily_cap-new_today / daily_cap-sent_today; full: NEW_CAP / TOTAL_CAP; SEO: seo_share-seo_today). If those caps change and room0 doesn't, flagged leads silently never get re-checked.
    room0 = min(daily_cap - n0, seo_share - sum(1 for x in db for s in x["steps"] if s["sent_at"][:10] == today and s["n"] == 0 and x.get("kind") == "seo"),
                daily_cap - sent_today - nfu if cap_fu else min(NEW_CAP - n0, TOTAL_CAP - sent_today - nfu))
    if room0 <= 0 and any(d[0].get("kind") == "seo" and d[0].get("rank_recheck") for d in new0):
        log("RANK RECHECK none today: 0 SEO new-email room (follow-ups %d, sent today %d) -> flagged leads wait, no strike" % (nfu, sent_today))
    for d in [d for d in new0 if d[0].get("kind") == "seo"]:   # head 12-07: rank_recheck leads get a live Maps re-pull first, or wait
        if len(seo0) >= seo_share: break
        if d[0].get("rank_recheck"):
            if tries >= RECHECK_MAX or room0 <= 0: continue
            tries += 1; rechecked = True
            if not recheck_rank(d[0], dry): continue
            pulled.append(d[0])
        seo0.append(d)
    new0 = [d for d in new0 if d in seo0 or d[0].get("kind") != "seo" or not d[0].get("rank_recheck")]   # unchecked flagged leads never send
    if rechecked and not dry: jsave(DB, db)
    new_today = sum(1 for x in db for s in x["steps"] if s["sent_at"][:10] == today and s["n"] == 0)
    seo_today = sum(1 for x in db for s in x["steps"] if s["sent_at"][:10] == today and s["n"] == 0 and x.get("kind") == "seo")
    seo0 = seo0[:max(0, seo_share - seo_today)]   # head 12-07: SEO stays SEO_SHARE/day, spare SEO leads no longer fill site slots
    rest0 = [d for d in new0 if d[0].get("kind") != "seo" and (preview_url(d[0]) or not SITE_PREVIEW_ONLY)][:max(0, site_cap - (new_today - seo_today))]   # site first emails capped at SITE_CAP/day
    mix = [d for pair in __import__("itertools").zip_longest(rest0, seo0) for d in pair if d]   # 6917: site, SEO, site... so a small cap still feeds both (and the A/B)
    due = [d for d in due if d[1] != 0] + mix
    room_new = max(0, daily_cap - new_today)
    due = [d for d in due if d[1] != 0] + [d for d in due if d[1] == 0][:room_new]
    if cap_fu: due = due[:max(0, daily_cap - sent_today)]        # 6917 half-volume days: the cap counts follow-ups too (follow-ups first)
    else:   # head 1210-031323-3746: full days send at most TOTAL_CAP. Follow-ups first (hot leads, then oldest due); new first
            # emails fill what is left, max NEW_CAP. Overflow waits a day. A Monday with 0 new beats a queue that never empties.
        fu_due = lambda t: datetime.fromisoformat(t[0]["steps"][0]["sent_at"]) + timedelta(days=STEP_DAYS[t[1]])
        fu = sorted([d for d in due if d[1] != 0], key=lambda t: (t[0].get("score", 0) < 99, fu_due(t)))
        fu = fu[:max(0, TOTAL_CAP - sent_today)]
        room_total = max(0, TOTAL_CAP - sent_today - len(fu))
        due = fu + [d for d in due if d[1] == 0][:min(room_total, max(0, NEW_CAP - new_today))]
    due, ch = claim_recheck(due, dry)                            # head 1210-120352-b022: step-0 site claims re-audited live
    going = {x["domain"] for x, n in due if n == 0}             # Cornifer 12-13: re-pulled today but cut by the caps -> flag again,
    cut = [x for x in pulled if x["domain"] not in going]        # so the day it really sends gets its own fresh pull (no day-old rank)
    for x in cut: x["rank_recheck"] = True; log("RANK RECHECK %s: re-pulled but no room today -> flagged again for the send day" % x["domain"])
    if (ch or cut) and not dry: jsave(DB, db)
    room = len(due)
    log("due: %d (step0 %d, followups %d); sent today %d; cap room %d" % (len(due), sum(1 for _, n in due if n == 0), sum(1 for _, n in due if n), sent_today, room))
    for L, n in due:   # head 12-07: greeting name that doesn't match the address -> sent as "Hi," and logged for review
        why = name_mismatch(L)
        if why: log("NAME CHECK %s (step %d): %s -> greeting 'Hi,'" % (L["domain"], n, why))
    if dry:
        for x, n in due[:room]: print("  would send step", n, "->", x["to"], "|", x["business"], "| PREVIEW" if n == 0 and preview_url(x) else "")
        return
    smtp = None; sent_n = 0
    for x, n in due[:room]:
        why = optout_hit(x["domain"], x["to"], x.get("fallback"))      # 12-07: last gate, right before the SMTP send
        if why: x["status"] = "optout"; log("BLOCKED SEND %s: %s" % (x["to"], why)); jsave(DB, db); continue
        why = email_gate(x["to"], dict(x, email=x["to"]) if n == 0 else None, n == 0, x.get("kind") or "site")   # 6917 last look
        if not why: x.pop("gate_retry", None)                         # cd72: a pass clears old DNS-failure days (saved after the send)
        if why and gate_retry(x, why): log("BLOCKED SEND %s: %s (not sent today, retried next send day)" % (x["to"], why)); jsave(DB, db); continue
        if why:
            if n == 0: x["status"] = "held"
            else: x["no_followup"] = True
            x["notes"] = ((x.get("notes") or "") + " | EMAIL GATE %s: %s" % (now()[:10], why)).strip(" |")
            gate_log(x["to"], why, x["domain"]); log("BLOCKED SEND %s: %s" % (x["to"], why)); jsave(DB, db); continue
        if smtp is None: smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465); smtp.login(USER, PW)
        try:
            rec = send_one(x, n, smtp); x["steps"].append(rec); x["status"] = "sent" if n < 2 else "done"
            log("sent step %d -> %s (%s)" % (n, x["to"], x["business"]))
            sent_n += 1
            if n == 0:
                s = set(jload(LF_SENT, [])); s.add(x["domain"]); jsave(LF_SENT, sorted(s))
            jsave(DB, db); time.sleep(20)
        except Exception as e:
            log("SEND FAILED %s: %s" % (x["to"], e))
            if mail_temporary(e): MAIL_ERRS.append("send: %s" % str(e)[:80])
    try:
        if smtp: smtp.quit()
    except Exception: pass                                       # 01-01-2027: a dropped connection also fails on quit(); the emails are already saved
    if not mail_retry_today(today): mark_sent_day(today, started, sent_n)   # 12-21: later fires today skip (a crash before here = the next fire retries; caps stop doubles). 12-22: real runs only


def status():
    db = jload(DB, []); from collections import Counter
    c = Counter(x["status"] for x in db); print(dict(c), "| total", len(db))
    for x in db:
        if x["status"] in ("replied", "booked"): print("  ", x["status"].upper(), x["business"], x["to"], "|", x["notes"])
    ab = {}      # bf26: site step-0 A/B (only leads whose first email carries a v tag)
    for x in db:
        st = x.get("steps") or []
        if st and st[0].get("v"):
            r = ab.setdefault(st[0]["v"], [0, 0, 0]); r[0] += 1; r[1] += x["status"] in ("replied", "booked"); r[2] += x["status"] == "bounced"
    for v in sorted(ab): print("  A/B site step 0 variant %s: %d sent, %d replied, %d bounced" % (v, *ab[v]))


def wait_for_network(host="imap.gmail.com", minutes=20):
    """launchd fires right after the Mac wakes, before Wi-Fi is back (Oct 29: DNS error, no emails sent). Wait for it."""
    import socket, time as _t
    for _ in range(minutes * 6):
        try: socket.getaddrinfo(host, 993); return True
        except OSError: _t.sleep(10)
    return False


if __name__ == "__main__":
    wait_for_network()
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("queue").add_argument("--limit", type=int, default=10)
    sub.add_parser("approve").add_argument("--skip", default="")
    sp = sub.add_parser("send"); sp.add_argument("--dry-run", action="store_true"); sp.add_argument("--any-time", action="store_true", help="skip the 9:30-11:00 ET / once-a-day gate (manual dry runs)")
    sub.add_parser("check"); sub.add_parser("status"); sub.add_parser("test").add_argument("email")
    a = ap.parse_args()
    if getattr(a, "dry_run", False): os.environ["SEO_CACHE_READONLY"] = "1"   # 12-09 (head ee3e): dry run writes no seo/ caches
    if a.cmd == "queue": queue(a.limit)
    elif a.cmd == "approve": approve({s.strip().lower() for s in a.skip.split(",") if s.strip()})
    elif a.cmd == "send": send(a.dry_run, a.any_time)
    elif a.cmd == "check": check()
    elif a.cmd == "status": status()
    elif a.cmd == "test":
        db = jload(DB, []); x = next((x for x in db if x["status"] in ("queued", "approved")), None)
        if not x: print("nothing queued"); sys.exit()
        s = smtplib.SMTP_SSL("smtp.gmail.com", 465); s.login(USER, PW)
        print("sent test:", send_one(x, 0, s, to=a.email)["subject"]); s.quit()
    else: print(__doc__)
