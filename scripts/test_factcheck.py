#!/usr/bin/env python3
"""Tests for factcheck.compare(): invented facts must be caught, known noise must stay quiet. No network, no browser."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import factcheck as F

SITE = {"u": "Acme Paving of Miami. The President, Sam LoBue, runs twenty-four underground crews and eight survey crews. Seven ways to pay, $125. each. "
             "Call (305) 555-0101. Hours 9-5. Boca Raton, FL 33431\nPhone: 561-555-0102. Pony keg ¼ size. ABC's of Real Estate. Since 1982."}
bad = 0


def hits(body):
    f, _, code, gov = F.compare(SITE, {".": "<html><head><title>Acme Paving</title></head><body>%s</body></html>" % body})
    return sorted(v for _, v in f), code, gov


def check(name, body, want):
    global bad
    got = hits(body)[0]; ok = got == sorted(want); bad += not ok
    print("ok  " if ok else "FAIL", name, "" if ok else "want %s got %s" % (want, got))


# invented: must be reported
check("year", "<p>In business since 1974.</p>", ["1974"])
check("phone", "<p>Call (305) 555-0199 today.</p>", ["(305) 555-0199"])
check("zip next to a real phone", "<p>Boca Raton, FL 33999 (561) 555-0102</p>", ["33999"])
check("price", "<p>Plans from $49.99 a month.</p>", ["$49.99"])
check("price with cents", "<p>Only $126.00 today.</p>", ["$126"])
check("percent", "<p>We save you 37% on average.</p>", ["37%"])
check("email", "<p>Write to ceo@acme.com now.</p>", ["ceo@acme.com"])
check("person", "<p>Ask for Karen McFadden here.</p>", ["Karen McFadden"])
check("person after a button", '<p><a>Read more</a> about Karen Smithers</p>', ["Karen Smithers"])
check("fraction", "<p>A 3/8 inch base.</p>", ["3/8"])
check("digit is spelled, but about something else", "<p>Our 7 trucks are new.</p>", ["7"])
check("spelled number about something else", "<p>Our 24 trucks are new.</p>", ["24"])
check("number in a list that is not 01 02 03", "<p>01 Paving 02 Sealing 07 Trucks</p>", ["07"])
check("years after card numerals", "<p>01 Paving 02 Sealing with 30 years behind us</p>", ["30"])
check("IRS number inside a claim", "<p>We filed Form 7777 for clients last year.</p>", ["7777"])
# noise: must stay quiet
check("name with a capital inside", "<p>The owner is Sam LoBue, Jr.</p>", [])
check("spelled out on their site", "<div>24 Underground crews</div><div>8 Survey crews</div>", [])
check("card numerals", "<div><span>01</span> Paving <span>02</span> Crews <span>03</span> Estate</div>", [])
check("zip + phone side by side", "<p>Boca Raton, FL 33431 (561) 555-0102</p>", [])
check("quarter sign", "<p>Small (1/4) keg</p>", [])
check("hours", "<p>Mon to Fri, 9:00–5:00</p>", [])
check("other hours", "<p>Mon to Fri, 7:00\u20135:00</p>", ["7:00"])
check("other minutes", "<p>Mon to Fri, 9:00 - 5:45</p>", ["5:45"])
check("+1 phone", "<p>Call +1 (305) 555 0101</p>", [])
check("+1 wrong phone", "<p>Call +1 (305) 555 0109</p>", ["+1 (305) 555 0109"])
check("bold label next to a number", "<p><strong>Boca</strong>9-5</p>", [])
check("same price with cents", "<p>Only $125.00 today.</p>", [])
check("possessive", "<p>The ABC of it</p>", [])
check("our buttons", '<a class="skip" href="#m">Skip to content</a><p>Visit Miami. <a>Open in Google Maps</a></p>', [])
g = hits("<ul><li>Form 1099-INT</li><li>Publ 4012 (SP)</li><li>Form for 1099-INT</li></ul>"); ok = not g[0] and g[2] == {".": ["Form 1099-INT", "Publ 4012 (SP)", "Form for 1099-INT"]}; bad += not ok
print("ok  " if ok else "FAIL", "IRS list is counted, not reported", "" if ok else g)
c = hits("<p>Hello &lt;p class=x&gt; there</p>")[1]; bad += not c
print("ok  " if c else "FAIL", "raw code is still caught")
print("%d failed" % bad); sys.exit(bool(bad))
