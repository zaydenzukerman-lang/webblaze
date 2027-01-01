"""Tests for site_verify (head 1208-104945-5647): location from the site, 3x slow re-test, browser re-read of claims.
Offline: no network, no browser (browser results are faked). Cases follow real 12-08 hand-check pages; phone numbers are made up (area code kept, 200-00xx: 555 would be skipped by the reader).
Run: python3 seo/test_site_verify.py"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import site_verify as sv

bad = []
def check(name, got, want):
    if got != want: bad.append("%s: got %r, want %r" % (name, got, want))

# ---- 1. location: (page text, listing phone, expected zone, expected verdict) ----
LOC = [
    ("emuna: (305) 200-0001 AVENTURA, FL 33180", "", "sfl", "pass"),
    ("Coral Springs, FL 33065 | Call us today", "", "sfl", "pass"),                                     # ZIP only (mvaservicesllc)
    ("Hours Mon-Fri | Contact", "(954) 200-0002", "sfl", "pass"),                                       # Maps listing phone only
    ("Stuart, FL 34997 | 561-200-0003 | serving the Treasure Coast and Palm Beaches", "", "sfl", "pass"),  # completebackyard
    ("Palm City, FL 34990 (772) 200-0004 Winter Garden, FL 34787 (407) 200-0005 roofing in Palm Beach County", "", "near_serves_sfl", "pass"),  # walshroofing
    ("Sebastian, Florida 32958 (772) 200-0006 service all of Brevard and Indian River counties", "", "near", "hold"),
    ("Serving all of Southwest Florida 239-200-0007", "", "near", "hold"),                              # kingsofmarble
    ("Clearwater pavers (727) 200-0008", "", "fl", "hold"),                                             # westfloridapavers
    ("Panama City (850) 200-0009", "", "fl", "hold"),
    ("Acme HVAC is headquartered in Bath, Pennsylvania, Lehigh Valley", "", "out", "drop"),
    ("moving company in Houston, TX (281) 200-0010", "", "out", "drop"),
    ("Palm Desert, CA 92260 (760) 200-0011", "", "out", "drop"),
    ("Reading's best wildlife control 484-555-0100 x 610-200-0012", "", "out", "drop"),
    ("Florida's Trusted Pressure Washing experts. GET A FREE QUOTE", "", "unknown", "hold"),            # scrubforce homepage alone
    ("Design-build in Boca Raton and Delray Beach", "", "sfl_soft", "pass"),
    # false-positive guards: law-firm 'P.A.', doctor 'MD', toll-free and 555 numbers, a 305 number vs one out-of-state slip
    ("Jacquelyn L. Wooden, PA | Smith, MD | Call Us, OR email | 1-800-555-1234 | (305) 555-0199 | Miami, FL 33130", "", "sfl", "pass"),
    ("(305) 200-0013 North Miami Beach FL 33160 | we also did a job in Austin, TX", "", "sfl", "pass"),
    ("Office: (305) 200-0014 | Orlando branch (407) 200-0005 | Tampa (813) 200-0015", "", "mixed", "hold"),
]
for text, ph, zone, verdict in LOC:
    r = sv.location(text, "", ph)
    check("location zone [%s]" % text[:40], r["zone"], zone); check("location verdict [%s]" % text[:40], sv.LOC_VERDICT[r["zone"]], verdict)
check("tel: link", sv.location("Call now", '<a href="tel:+1-786-200-0016">Call</a>')["zone"], "sfl")
check("schema region", sv.location("", '{"addressRegion": "Texas", "postalCode": "77001"}')["zone"], "out")
check("zip zones", [sv.zip_zone(z) for z in ("33139", "33440", "34990", "32958", "32801", "77001")], ["sfl", "fl", "near", "near", "fl", None])

# ---- 2. slow: median of 3 ----
seq = iter([6.1, 0.9, 0.8]); check("cold first hit", sv.slow_retest("x", gap=0, timer=lambda u: next(seq))["slow"], False)   # beepbeep5star
seq = iter([5.0, 7.0, 6.2]); check("really slow", sv.slow_retest("x", gap=0, timer=lambda u: next(seq))["slow"], True)       # mvaservices
def boom(u): raise TimeoutError()
check("timeouts count as slow", sv.slow_retest("x", gap=0, timer=boom)["slow"], True)

# ---- 3. claims re-read in a (faked) browser ----
def recheck(problems, br, timer=None):
    kept, dropped = sv.recheck_problems(dict(domain="x.com", problems=problems), dict(dict(loaded=True, status=200, final="https://x.com/", blocked=False), **br), timer=timer)
    return [p[0] for p in kept], [p[0] for p in dropped]
check("brokenimg: 0 in browser", recheck([["brokenimg", 4, "1 broken image"]], dict(broken=[])), ([], ["brokenimg"]))            # kalmaspas
check("brokenimg: real", recheck([["brokenimg", 4, "1 broken image"]], dict(broken=["https://x.com/logo.png"])), (["brokenimg"], []))
check("brokenimg: bot check", recheck([["brokenimg", 4, "1"]], dict(blocked=True, html="")), ([], ["brokenimg"]))
check("outdated: shows 2026", recheck([["outdated", 6, "2019"]], dict(text="© 2013 - %d Brickell" % sv.YEAR)), ([], ["outdated"]))
check("outdated: shows 2018", recheck([["outdated", 6, "2018"]], dict(text="Copyright © 2018 Hunte")), (["outdated"], []))
check("outdated: no year visible", recheck([["outdated", 3, "2024"]], dict(text="Reviews December 6, 2024")), ([], ["outdated"]))
check("placeholder: hidden section", recheck([["placeholder", 8, "Lorem"]], dict(placeholder=[])), ([], ["placeholder"]))       # hoffendenlaw
check("placeholder: hover box", recheck([["placeholder", 8, "Lorem"]], dict(placeholder=[{"text": "Lorem Ipsum", "how": "in a slider/tab/hover box"}])), (["placeholder"], []))
check("title: real title now", recheck([["title", 3, "no <title>"]], dict(title="A First Choice Healthcare Systems")), ([], ["title"]))
check("title: still generic", recheck([["title", 4, "Just another WordPress site"]], dict(title="Camila Martin Law – Just another WordPress site")), (["title"], []))
check("mobile: viewport added by script", recheck([["mobile", 6, "no viewport"]], dict(phone_viewport=True)), ([], ["mobile"]))
check("mobile: still none", recheck([["mobile", 6, "no viewport"]], dict(phone_viewport=False)), (["mobile"], []))
check("down: loads now", recheck([["down", 10, "did not load"]], dict(html="<html>Light Chiropractic</html>")), ([], ["down"]))   # lightchiropracticcare
check("down: parked page", recheck([["down", 10, "did not load"]], dict(html='<a href="/cgi-sys/defaultwebpage.cgi">')), (["down"], []))
check("slow: cold hit", recheck([["slow", 3, "6 s"]], {}, timer=lambda u: 0.8), ([], ["slow"]))
check("cert kept as-is", recheck([["cert", 8, "expired"]], {}), (["cert"], []))

# ---- 4. verdicts (browser faked) ----
def fake_read(page):
    return lambda browser, d, **k: dict(dict(domain=d, loaded=True, status=200, final="https://%s/" % d, blocked=False, title="T", html="", broken=[], placeholder=[]), **page)
def verdict(lead, page):
    real = sv.browser_read; sv.browser_read = fake_read(page)
    try: return sv.verify(dict(lead, domain="x.com"), browser=None)["verdict"]
    finally: sv.browser_read = real
check("verdict pass", verdict(dict(problems=[["outdated", 6, "2018"]]), dict(text="(954) 200-0017 © 2018")), "pass")
check("verdict hold (Tampa)", verdict(dict(problems=[["outdated", 6, "2018"]]), dict(text="(813) 200-0015 © 2018")), "hold")
check("verdict drop (out of state)", verdict(dict(problems=[["outdated", 6, "2018"]]), dict(text="Houston, TX 77001 © 2018")), "drop")
check("verdict drop (not reproduced)", verdict(dict(problems=[["brokenimg", 4, "1"]]), dict(text="(305) 200-0018")), "drop")
check("verdict call (down)", verdict(dict(problems=[["down", 10, "x"]], phone="(954) 200-0019"), dict(loaded=False, error="ERR_NAME_NOT_RESOLVED")), "call")
check("verdict retry (no load, not down)", verdict(dict(problems=[["outdated", 6, "2018"]]), dict(loaded=False, error="Timeout")), "hold")

# ---- 5. no place on the site -> the Google listing decides (head 1208-113748-e8be) ----
sv_text = dict(text="Contact us  © 2018")
def verdict_g2(listing):
    real = sv.browser_read; sv.browser_read = fake_read(sv_text)
    try: return sv.verify(dict(domain="x.com", problems=[["outdated", 6, "2018"]]), browser=None, gbp=lambda b, d, n, c: listing)
    finally: sv.browser_read = real
check("gbp: 305 phone = pass", verdict_g2(dict(found=True, name="Acme Cleaning", address="", phone="(305) 200-0020"))["verdict"], "pass")                       # neatwithknight
check("gbp: Boca address = pass", verdict_g2(dict(found=True, name="Acme Roofing", address="100 N Federal Hwy, Boca Raton, FL 33431", phone="(561) 200-0021"))["verdict"], "pass")
check("gbp: Tampa listing = hold", verdict_g2(dict(found=True, name="X", address="1 Main St, Tampa, FL 33602", phone="(813) 555-0100"))["verdict"], "hold")
check("gbp: Texas listing = drop", verdict_g2(dict(found=True, name="X", address="1 Main St, Houston, TX 77001", phone="(281) 200-0010"))["verdict"], "drop")
check("gbp: no listing = hold", verdict_g2(dict(found=False))["verdict"], "hold")
check("gbp: why names the listing", verdict_g2(dict(found=True, name="Acme Roofing", address="", phone="(561) 200-0021"))["why"].startswith("Google listing 'Acme Roofing'"), True)

# ---- 6. missing values never crash (head 1208-141837-de06: moversofmiami.com 'NoneType'.strip) ----
# moversofmiami: browser gets 403 (blocked), https re-read fails on the host's cert, http = cPanel default page.
real_pr = sv.plain_read
try:
    sv.plain_read = lambda d: None      # plain re-read failed on both https and http
    check("title: blocked + plain read failed (was a crash)", recheck([["title", 3, "no <title>"]], dict(blocked=True, title="403 Forbidden", html="")), ([], ["title"]))
    check("brokenimg: blocked + plain read failed", recheck([["brokenimg", 4, "1"]], dict(blocked=True)), ([], ["brokenimg"]))
    sv.plain_read = lambda d: '<html><head><META HTTP-EQUIV="refresh" CONTENT="0;URL=/cgi-sys/defaultwebpage.cgi"></head></html>'
    check("title: blocked + plain page has no <title>", recheck([["title", 3, "no <title>"]], dict(blocked=True, title="403 Forbidden")), (["title"], []))
    check("verdict: blocked + plain = cPanel default page -> call, not an email",
          verdict(dict(problems=[["title", 3, "no <title>"]], phone="(305) 555-0123"), dict(status=403, blocked=True, title="403 Forbidden", text="403 Forbidden")), "call")
finally:
    sv.plain_read = real_pr
check("title: browser title None", recheck([["title", 3, "no <title>"]], dict(title=None)), (["title"], []))
check("title: blocked + plain_html given, <title></title>", recheck([["title", 3, "no <title>"]], dict(blocked=True, plain_html="<title></title>")), (["title"], []))
check("location: all None", sv.location(None, None, None)["zone"], "unknown")
check("gbp_location: None listing", sv.gbp_location(None)["zone"], "unknown")
check("gbp_location: None fields", sv.gbp_location(dict(found=True, name=None, address=None, phone=None))["zone"], "unknown")
check("parked: None html/final", sv.parked(dict(loaded=True, final=None, html=None)), "")
check("err1: empty exception message", sv._err1(Exception()), "Exception")
class _V(sv.Verifier):
    def browser(self): return None
real_v = sv.verify; sv.verify = lambda lead, br: (_ for _ in ()).throw(ValueError())
try: check("Verifier: empty-message crash -> hold", _V(cache_path="/nonexistent/x.json", save=False).check(dict(domain="x.com", problems=[]))["verdict"], "hold")
finally: sv.verify = real_v
check("verdict: lead with None name/city/phone", verdict(dict(problems=[["outdated", 6, "2018"]], name=None, city=None, phone=None), dict(text="(954) 200-0017 \u00a9 2018", title=None)), "pass")

print("FAIL:\n  " + "\n  ".join(bad) if bad else "OK: %d location cases + slow/claim/verdict checks" % len(LOC)); sys.exit(1 if bad else 0)
