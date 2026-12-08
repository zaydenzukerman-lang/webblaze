#!/usr/bin/env python3
"""Offline tests for the 12-08 bounce fix (head 1208-142502-6917): address gate, half-volume caps, auto-pause,
short-email signature. No network, no file writes.  Run: python3 test_email_gate.py"""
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
eq(S.email_gate("insuredfl.@gmail.com", L()), "bad syntax", "dot before @")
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

for d, want in [("2026-12-08", (4, 4, 10, False)), ("2026-12-09", (2, 2, 5, True)), ("2026-12-11", (2, 2, 5, True)), ("2026-12-14", (4, 4, 10, False))]:
    eq("" if S.caps(d) == want else "caps %s = %s" % (d, S.caps(d)), "", "caps " + d)

def mk(i, day, b):
    x = dict(steps=[dict(n=0, sent_at=day + "T09:31:00")])
    if b: x["bounces"] = [dict(to="a@b.c", sent_day=day)]
    return x
eq(str(S.day_bounce_rates([mk(i, "2026-12-09", i == 0) for i in range(5)])), "(5, 1)", "rate counts the send day")
eq("" if S.day_bounce_rates([mk(i, "2026-12-07", i == 0) for i in range(5)]) == {} else "counted", "", "days before restart ignored")

x = dict(domain="example.com", to="info@example.com", business="Example Co", owner_first="Ana", problems=[["insecure", 7, 'no https; browsers show "Not secure"']], steps=[], slug="")
for st, photo in [(0, True), (1, False), (2, False)]:
    b = S.draft(x, st)[1]
    eq("" if (S.SIG_IMG in b) == photo and S.SIG_TEXT[:40] in b else "photo=%s" % (S.SIG_IMG in b), "", "site A step %d photo=%s" % (st, photo))
eq("" if "&#128197;" not in S.cal_button() else "emoji", "", "no emoji in the button")
print("\n%s" % ("ALL PASS" if not fails else "%d FAILED" % fails)); sys.exit(1 if fails else 0)
