"""Quick test for seo_instantly.ROLE_BAD (head 1208-101200-a438). Run: python3 seo/test_role_bad.py"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seo_instantly import ROLE_BAD
BLOCK = ["press@acme.com", "press.office@acme.com", "press-team@acme.com", "press_room@acme.com", "Press@Acme.com",
         "legal@pedroangulolaw.com", "hr@acme.com", "noreply@acme.com", "media@acme.com"]
PASS = ["pressurewashcapecoral@gmail.com", "pressureclean@acme.com", "info@acme.com", "john@acme.com"]
bad = [e for e in BLOCK if not ROLE_BAD.match(e)] + [e for e in PASS if ROLE_BAD.match(e)]
print("FAIL: " + ", ".join(bad) if bad else "OK: %d blocked, %d passed" % (len(BLOCK), len(PASS))); sys.exit(1 if bad else 0)
