#!/usr/bin/env python3
"""Competitor-name cleaner for the Maps step-0 email (Cornifer wb-7 2026-12-11; proposal for head, sequence.py is head's).

Problem: 77 of 237 pickable SEO leads quote a keyword-stuffed Maps name in "below X, Y and Z", e.g.
  'Dentist Palm Beach Gardens | Steven Weiss DDS', 'POGO Security - Surveillance Cameras - Access Control - CCTV',
  'JC Florida Pool Service , LLC', 'Santos Brothers Automotive . Auto repair shop.'
Rule: split on spaced separators ( | - – — / : ' . '); keep the FIRST segment, unless it is made only of query / trade / place words AND a later
segment is clearly a firm or person (DDS, PLLC, Law Group...): 'Business Lawyer Miami - Cueto Law Group' -> 'Cueto Law Group',
but 'Bonita Springs Screens: Lanai Pool Cage...' -> 'Bonita Springs Screens' (town+trade brands stay). Also fixes ' ,' spacing, trailing commas, 'P.A..', and comma-stuffed
names ('Drywall Repair Service,Drywall Company,...').

  python3 comp_name_clean.py --selftest
  python3 comp_name_clean.py --pool      # read-only: before/after for every messy top-3 name in the pickable pool
"""
import re, sys

SEP = re.compile(r"\s+[|–—/-]\s+|:\s+|\s+\.\s+")
MARK = re.compile(r"\b(DDS|DMD|MD|M\.D|DPM|DVM|CPA|PLLC|P\.?A\b|LLC|LLP|Inc|Law (Firm|Group|Offices?)|Associates)\b")
GENERIC = set("""a an the of and & in at for by your our best top usa us fl florida south north east west southwest
central palm beach beaches county miami dade broward gardens springs office offices location
lawyer lawyers attorney attorneys law legal firm group injury divorce family criminal defense dui business employment
estate probate immigration accident personal dentist dentists dental dentistry pediatric kids children implant implants
orthodontics orthodontist surgery surgeon surgeons oral facial maxillofacial cosmetic plastic chiropractor chiropractic
podiatrist podiatry foot ankle doctor dr clinic center centre medical health care service services company co repair
installation install contractor contractors home inspection inspections inspector plumber plumbing roofing roofer hvac
ac air conditioning pool pools moving movers mover storage security camera cameras cctv tree auto glass window tinting
cleaning restoration mold water damage near me""".split())


def _words(s): return [w for w in re.findall(r"[a-z0-9&']+", s.lower()) if w not in ("s",)]


def generic(seg, query=""):
    """True if every word of the segment is a query word, a trade word or a place word (= SEO keywords, not a brand)."""
    q = set(_words(query)); ws = _words(seg)
    return bool(ws) and all(w in GENERIC or w in q or w.rstrip("s") in q for w in ws)


def clean(name, query=""):
    n = (name or "").strip()
    n = re.sub(r"\s+,", ",", n)
    n = re.sub(r",\s*(FL|Fla\.?|Florida)\.?\s*$", "", n, flags=re.I)   # 12-13 wb-3: 'Gameday Men's Health Palm Beach Gardens, FL' (comma split the list)
    if len(re.findall(r",(?=[A-Za-z])", n)) >= 2:            # 'Service,Drywall Company,Drywall Contractor'
        n = n.split(",")[0]
    if SEP.search(n):
        segs = [s.strip(" ,.") for s in SEP.split(n) if s.strip(" ,.")]
        pick = segs[0] if segs else None
        if pick and generic(pick, query):      # keyword phrase first -> jump to a later segment only if it is clearly a firm/person
            pick = next((s for s in segs[1:] if not generic(s, query) and MARK.search(s)), pick)
        if pick: n = pick + ("." if pick.endswith((" P.A", " M.D", " Inc")) else "")
    n = re.sub(r",(?=[A-Za-z])", ", ", n).strip(" ,;")
    return re.sub(r"\.{2,}$", ".", n)


# 12-13 wb-4: public / government listings Google shows for a trade search are not competitors
# ('water treatment' -> city utility + wastewater plant, 'mens health clinic' -> Army clinic, 'tax preparation' -> Tax Collector).
PUBLIC_NAME = re.compile(r"\b(utilities|wastewater|water reclamation|reclamation facility|treatment plant|water plant|tax collector|"
                         r"county (government|clerk|office)|city of|public works|army|navy|air force|coast guard|veterans affairs|"
                         r"VA (medical|clinic|hospital)|tricare|health department|department of)\b", re.I)


def is_public(c):
    """True for a government / utility / military listing (competitor dict with name + domain)."""
    dom = (c.get("domain") or "").lower().split("/")[0]
    return bool(PUBLIC_NAME.search(c.get("name") or "") or re.search(r"\.(gov|mil)$", dom))


def real_competitors(comps):
    """comps minus public listings; falls back to the full list if that would leave none (never an empty 'below' line)."""
    keep = [c for c in comps if not is_public(c)]
    return keep or list(comps)


PUBLIC_CASES = [  # (name, domain, want is_public)
    ("Bonita Springs Utilities, Inc.", "bsu.us", True),
    ("Bonita Springs East Wastewater Reclamation Facility", "bsu.us", True),
    ("George T. Lohmeyer Regional Wastewater Treatment Plant", "", True),
    ("Army Health Clinic SOUTHCOM", "southcomclinic.tricare.mil", True),
    ("Tax Collector Office Dariel Fernandez", "mdctaxcollector.gov", True),
    ("Lee County Tax Collector - Bonita Springs", "leetc.com", True),
    ("Kinetico Water Systems of SWFL", "kineticoswfl.com", False),
    ("Water Treatment Resource", "", False),
    ("Estero Animal Hospital", "esteroanimalhospital.com", False),
    ("Emerald Park of Hollywood Assisted Living", "", False),
    ("Park Family & Cosmetic Dentist", "", False),
    ("Florida Men's Health Center", "", False),
    ("Certain Homes", "certainhomes.us", False),
    ("Navy Federal Credit Union", "navyfederal.org", True),   # not a trade competitor either
]

CASES = [
    ("Dentist Palm Beach Gardens | Steven Weiss DDS", "dentist Palm Beach Gardens, FL", "Steven Weiss DDS"),
    ("Business Lawyer Miami - Cueto Law Group", "business attorney Miami, FL", "Cueto Law Group"),
    ("Wellington Divorce Lawyers | Cabanas Law Firm", "divorce attorney Wellington, FL", "Cabanas Law Firm"),
    ("USA Employment Lawyers - Jordan Richards, PLLC", "employment attorney Kendall, FL", "Jordan Richards, PLLC"),
    ("POGO Security - Surveillance Cameras - Access Control - CCTV", "security camera installation Miami, FL", "POGO Security"),
    ("Boca Isles Dental: All-On-4 Dental Implant Center", "dental implants Boca Raton, FL", "Boca Isles Dental"),
    ("24/7 Logistic Services | Hollywood, FL", "moving company Hollywood, FL", "24/7 Logistic Services"),
    ("Endodontic Associates of the Palm Beaches, P.A. | West Palm Beach office", "endodontist West Palm Beach, FL",
     "Endodontic Associates of the Palm Beaches, P.A."),
    ("JC Florida Pool Service , LLC", "pool service Country Club, FL", "JC Florida Pool Service, LLC"),
    ("Santos Brothers Automotive . Auto repair shop.", "auto repair shop Florida City, FL", "Santos Brothers Automotive"),
    ("Popeyes Moving Company Of The Great State Of Florida LLC,", "moving company Davie, FL",
     "Popeyes Moving Company Of The Great State Of Florida LLC"),
    ("Garcia and Sons Drywall Repair Service,Drywall Company,Drywall Contractor,Drywall in Stuart FL", "drywall Stuart, FL",
     "Garcia and Sons Drywall Repair Service"),
    ("Karp Law Firm, P.A..", "probate attorney Palm Beach Gardens, FL", "Karp Law Firm, P.A."),
    ("The Law Office of Nicole C. Morris, P.A.", "probate attorney Palm Beach Gardens, FL", "The Law Office of Nicole C. Morris, P.A."),
    ("Doane and Doane, PA", "probate attorney Palm Beach Gardens, FL", "Doane and Doane, PA"),
    ("OMS Associates-Dr. Ramon Perez Rosich", "oral surgeon Miami, FL", "OMS Associates-Dr. Ramon Perez Rosich"),
    ("Bonita Springs Screens: Lanai Pool Cage & Patio Sunroom builders", "screen enclosure Bonita Springs, FL", "Bonita Springs Screens"),
    ("Naples Screens: Patio & Pool Enclosures, Lanai Sunroom Builders", "screen enclosure Naples, FL", "Naples Screens"),
    ("West Palm Beach Oral & Maxillofacial Surgery - Dr. Monika Kunder Ducharme", "oral surgeon West Palm Beach, FL",
     "West Palm Beach Oral & Maxillofacial Surgery"),
    ("Gameday Men's Health Palm Beach Gardens, FL", "mens health clinic Palm Beach Gardens, FL",
     "Gameday Men's Health Palm Beach Gardens"),
    ("ClearChoice Dental Implant Center - West Palm Beach", "dental implants West Palm Beach, FL", "ClearChoice Dental Implant Center"),
    ("Harbourside Chiropractic & Rehabilitation | Chiropractor Jupiter Florida", "chiropractor Jupiter, FL",
     "Harbourside Chiropractic & Rehabilitation"),
]


def selftest():
    bad = 0
    for raw, q, want in CASES:
        got = clean(raw, q)
        if got != want: bad += 1; print("FAIL %r -> %r (want %r)" % (raw, got, want))
    for n, d, want in PUBLIC_CASES:
        if is_public(dict(name=n, domain=d)) != want: bad += 1; print("FAIL is_public %r -> %r" % (n, not want))
    allpub = [dict(name="Army Health Clinic", domain="x.mil")]
    if real_competitors(allpub) != allpub or len(real_competitors([allpub[0], dict(name="Acme Plumbing")])) != 1: bad += 1; print("FAIL real_competitors")
    n = len(CASES) + len(PUBLIC_CASES) + 1
    print("selftest %d/%d PASS" % (n - bad, n))
    return bad == 0


def pool():
    import os
    os.environ["SEO_CACHE_READONLY"] = "1"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import town_scan
    seen, leads = set(), set()
    for L in town_scan.pickable():
        for c in (L.get("competitors") or [])[:3]:
            raw = c["name"]; new = clean(raw, L.get("query", ""))
            if new != raw.strip():
                leads.add(L["domain"])
                if raw not in seen: seen.add(raw); print("%r\n   -> %r" % (raw, new))
    print("\n%d pickable leads change, %d distinct names" % (len(leads), len(seen)))


if __name__ == "__main__":
    if "--pool" in sys.argv: pool()
    else: sys.exit(0 if selftest() else 1)
