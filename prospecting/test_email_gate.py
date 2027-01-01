#!/usr/bin/env python3
"""Offline tests for the 12-08 bounce fix (head 1208-142502-6917): address gate, half-volume caps, auto-pause,
short-email signature. No network; file writes only in a temp dir.  Run: python3 test_email_gate.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sequence as S

S.mx_hosts_ok = lambda d: {"nomx.com": "no MX record", "deadmx.com": "MX host does not resolve (x)"}.get(d, "")
S.log = lambda m: None
S._BOUNCED = ({"info@bounced.com"}, {"bounced.com", "bouncedsite.com"})
fails = 0
def eq(got, want, name):
    global fails
    ok = (want in got) if want else (got == "")
    if not ok: fails += 1
    print("%s %-55s %r" % ("ok  " if ok else "FAIL", name, got))

L = lambda **k: dict(dict(domain="biz.com", email="info@biz.com", problems=[]), **k)
eq(S.email_gate("info@​biz.com", L()), "non-ASCII", "zero-width space")
eq(S.email_gate("info@psp-lawoffice", L()), "bad syntax", "no TLD")
eq(S.email_gate("acmefl.@gmail.com", L()), "bad syntax", "dot before @")
eq(S.email_gate("mail:x@yahoo.com", L()), "bad syntax", "mailto junk")
eq(S.email_gate("info@bounced.com", L()), "bounced before", "address bounced before")
eq(S.email_gate("bob@bouncedsite.com", L(domain="bouncedsite.com", email="bob@bouncedsite.com")), "bounced before", "domain bounced before")
eq(S.email_gate("info@nomx.com", L(domain="nomx.com", email="info@nomx.com")), "no MX", "no MX")
eq(S.email_gate("info@deadmx.com", L(domain="deadmx.com", email="info@deadmx.com")), "does not resolve", "MX host dead")
eq(S.email_gate("john@biz.com", L()), "guessed", "address not on site = guess")
eq(S.email_gate("info@biz.com", L(problems=[["insecure", 7, ""]])), "role inbox", "info@ + no https (site track)")
eq(S.email_gate("office@biz.com", L(email="office@biz.com", problems=[["outdated", 5, "(c) 2021"]])), "role inbox", "office@ + outdated")
eq(S.email_gate("info@biz.com", L(problems=[["insecure", 7, ""]]), track="seo"), "", "SEO track role inbox allowed")
eq(S.email_gate("info@biz.com", L(problems=[["mobile", 6, ""]])), "", "role inbox, site not neglected")
eq(S.email_gate("owner@gmail.com", L(email="owner@gmail.com", problems=[["insecure", 7, ""]])), "", "freemail on neglected site")
eq(S.email_gate("info@biz.com", None, first_touch=False), "", "follow-up: syntax/MX/bounce only")

full, half = (S.SITE_CAP, S.SEO_SHARE, S.DAILY_CAP, False), (S.SITE_CAP // 2, S.SEO_SHARE // 2, S.DAILY_CAP // 2, True)   # 01-01-2027: from the live caps (changed 12-16), not hardcoded
for d, want in (("2026-12-08", full), ("2026-12-09", half), ("2026-12-11", half), ("2026-12-14", full)):
    eq("" if S.caps(d) == want else "caps %s = %s" % (d, S.caps(d)), "", "caps " + d)

def mk(i, day, b):
    x = dict(steps=[dict(n=0, sent_at=day + "T09:31:00")])
    if b: x["bounces"] = [dict(to="a@b.c", sent_day=day)]
    return x
eq(str(S.day_bounce_rates([mk(i, "2026-12-09", i == 0) for i in range(5)])), "(5, 1)", "rate counts the send day")
eq("" if S.day_bounce_rates([mk(i, "2026-12-07", i == 0) for i in range(5)]) == {} else "counted", "", "days before restart ignored")

# 9ddc auto-pause rule: 2+ bounces in one day, or >3% over 7 days with 30+ sends
def days(spec):  # spec: [(day, sends, bounces)] -> fake db
    db = []
    for d, n, b in spec: db += [mk(0, d, i < b) for i in range(n)]
    return db
PR = lambda spec, today, h=(): S.pause_reason(days(spec), today, set(h))[1]
eq(PR([("2026-12-09", 5, 1)], "2026-12-09"), "", "1 bounce in 5 (20%) does NOT pause")
eq(PR([("2026-12-09", 5, 2)], "2026-12-09"), "2 bounces in one day", "2 bounces in one day pauses")
eq(PR([("2026-12-09", 5, 1), ("2026-12-10", 5, 1), ("2026-12-11", 5, 1)], "2026-12-11"), "", "1/day x3 at 15 sends: under 30 sends, no pause")
eq(PR([("2026-12-14", 10, 1), ("2026-12-15", 10, 0), ("2026-12-16", 10, 0)], "2026-12-16"), "1 bounce out of 30", "7-day: 1 in 30 (3.3%) with 30 sends pauses")
eq(PR([("2026-12-14", 10, 1), ("2026-12-15", 10, 0), ("2026-12-16", 9, 0)], "2026-12-16"), "", "7-day: 29 sends, under minimum, no pause")
eq(PR([("2026-12-14", 10, 1), ("2026-12-15", 10, 0), ("2026-12-16", 10, 0), ("2026-12-17", 10, 0)], "2026-12-17"), "", "7-day: 1 in 40 (2.5%) no pause")
eq(PR([("2026-12-14", 10, 1), ("2026-12-15", 10, 1), ("2026-12-16", 10, 0), ("2026-12-17", 10, 0)], "2026-12-17"), "2 bounces out of 40", "7-day: 2 in 40 (5%) pauses")
eq(PR([("2026-12-14", 10, 1), ("2026-12-15", 10, 0), ("2026-12-16", 10, 0), ("2026-12-23", 30, 0)], "2026-12-23"), "", "7-day: old bounce rolls out of the window")
eq(PR([("2026-12-08", 30, 5), ("2026-12-09", 5, 0)], "2026-12-09"), "", "days before restart ignored (both rules)")
eq(PR([("2026-12-09", 5, 2)], "2026-12-10", ["day:2026-12-09:2"]), "", "handled trigger does not re-pause after PAUSED deleted")
eq(PR([("2026-12-09", 5, 3)], "2026-12-10", ["day:2026-12-09:2"]), "3 bounces in one day", "a NEW bounce on that day re-pauses")
W = [("2026-12-14", 10, 1), ("2026-12-15", 10, 0), ("2026-12-16", 10, 0)]
eq(PR(W, "2026-12-17"), "1 bounce out of 30", "7-day still over 3% the next day (control)")
eq(PR(W, "2026-12-17", ["window:1:2026-12-14"]), "", "handled window trigger does not re-pause next day")

import tempfile  # bounce_pause side effects in a temp dir: writes PAUSED + log once, alert spawned once
_t = tempfile.mkdtemp(); S.PAUSE_FILE = os.path.join(_t, "PAUSED"); S.PAUSE_LOG = os.path.join(_t, "pause_log.json")
_calls = []; S.subprocess.Popen = lambda *a, **k: _calls.append(a)
db2 = days([("2026-12-09", 5, 2)])
eq(S.bounce_pause(db2), "2 bounces", "bounce_pause trips"); eq("" if os.path.exists(S.PAUSE_FILE) and len(_calls) == 1 else "no file/alert", "", "PAUSED written + 1 alert")
os.remove(S.PAUSE_FILE)
eq(S.bounce_pause(db2), "", "after PAUSED deleted, same bounces don't re-pause"); eq("" if not os.path.exists(S.PAUSE_FILE) and len(_calls) == 1 else "re-paused", "", "no 2nd file/alert")

x = dict(domain="example.com", to="info@example.com", business="Example Co", owner_first="Ana", problems=[["insecure", 7, 'no https; browsers show "Not secure"']], steps=[], slug="")
for st, photo in [(0, True), (1, False), (2, False)]:
    b = S.draft(x, st)[1]
    eq("" if (S.SIG_IMG in b) == photo and S.SIG_TEXT[:40] in b else "photo=%s" % (S.SIG_IMG in b), "", "site A step %d photo=%s" % (st, photo))
eq("" if "&#128197;" not in S.cal_button() else "emoji", "", "no emoji in the button")
print("\n%s" % ("ALL PASS" if not fails else "%d FAILED" % fails)); sys.exit(1 if fails else 0)
