"""Test for sequence.law_hold: site-track law hold by niche OR domain/title (head 1208-103045-b5c0).
Run: python3 seo/test_law_hold.py"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sequence import law_hold
HOLD = [dict(domain="taxattorneyfortlauderdale.com", niche="tax preparation", title="Tax Help Fort Lauderdale"),   # domain only
        dict(domain="kimberlyschultzlaw.com", niche="family law attorney", title=""),                            # niche only
        dict(domain="smithpa.com", niche="accountant", title="Smith P.A. | Personal Injury Lawyer Miami"),        # title only
        dict(domain="abc.com", niche="", title="ABC Law Firm"), dict(domain="abc.com", niche="", title="Law Offices of Ana Ruiz"),
        dict(domain="abc.com", niche="", title="Legal Help | ABC"), dict(domain="juancarlosperezattorney.com", niche="", title=None)]
PASS = [dict(domain="soshandyman.com", niche="handyman", title="SOS Handyman Weston"),
        dict(domain="lawncarepros.com", niche="lawn care", title="Lawn Care Pros"),                              # 'lawn' is not law
        dict(domain="illegalpetes.com", niche="restaurant", title="Illegal Pete's"),                             # \blegal\b
        dict(domain="paralegalservices.net", niche="", title="Document prep"),                                   # 'paralegal' isn't a law firm
        dict(domain="roofing-masters.com", niche="roofer", title="Home"), dict(domain="x.com")]                  # missing fields
bad = ["should hold: " + L["domain"] for L in HOLD if not law_hold(L)] + ["should pass: %s (%s)" % (L["domain"], law_hold(L)) for L in PASS if law_hold(L)]
print("FAIL: " + "; ".join(bad) if bad else "OK: %d held, %d passed" % (len(HOLD), len(PASS))); sys.exit(1 if bad else 0)
