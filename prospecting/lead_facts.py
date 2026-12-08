"""Niche + city from EVIDENCE, not from the search words (head 1208-120531-1480).

Root cause this fixes: maps_leadgen.py / leadfinder.scrape_rich write the Google Maps SEARCH QUERY into the lead's
niche/city ("moving company" + "Kendall FL"), so any business Maps shows for that search inherits that label
(Trustar TITLE company -> 'moving company'; MM BodyWorks massage -> 'auto body shop'; WOW Laser -> 'dentist').

Sources, weakest to strongest:
  maps   = the search query niche/city (one vote, never proof)
  reg    = Florida registry (sunbiz) entity name / address (no SIC codes exist in sunbiz)
  site   = the business's own domain, name, <title>, og:site_name, <h1>, meta description, page text, printed address
Niche: site confirms maps -> keep the maps label. Site clearly says something else -> site label, unless maps AND the
       registry agree against it (then blank). Site ambiguous or silent while maps and registry disagree -> blank ('').
       Site silent and nothing contradicts maps -> maps label, basis 'maps search only'.
City:  address printed on the site (most mentions; query city then registry city break ties) > Maps card address >
       Maps search area > registry address.
"""
import re, os, html, sqlite3, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))

# (key, label, pattern). Labels for maps_leadgen.NICHES map back onto these families via the same patterns.
FAMILIES = [
    ("title", "title company", r"title compan|title insurance|title agenc|closing services|real estate closings?"),
    ("legal", "attorney", r"attorney|lawyer|law firm|law office|law group|\blaw\b|\blegal\b|\besq\b"),
    ("dental", "dentist", r"dentist|dental|\bdds\b|\bd\.d\.s|\bdmd\b|d\.m\.d|periodont|orthodont|endodont|implant dentistry"),
    ("chiro", "chiropractor", r"chiropract"),
    ("massage", "massage & physical therapy", r"massage|bodywork|physical therap|physiotherap|\blmt\b|sports therap"),
    ("laser", "laser skin clinic", r"laser hair|laser skin|laser clinic|laser center|hair removal|med ?spa|medical spa|skin treatment|skin care|skincare|aesthetic|botox|coolpeel|\blaser\b"),
    ("accounting", "accounting & tax", r"tax prep|tax return|tax service|income tax|tax professional|bookkeep|accounting|accountant|\bcpa\b|c\.p\.a"),
    ("insurance", "insurance agency", r"insurance"),
    ("tag", "auto tag agency", r"tag agenc|auto tag|tag (?:and|&) title|vehicle registration"),
    ("roofing", "roofing contractor", r"roofing|roofer|\broof"),
    ("plumbing", "plumber", r"plumb"),
    ("hvac", "hvac contractor", r"\bhvac|air condition|\ba/?c repair|\bac (?:repair|service|install)|heating (?:and|&) cooling"),
    ("autobody", "auto body shop", r"auto ?body|body shop|collision"),
    ("autorepair", "auto repair shop", r"auto repair|auto service|car repair|mechanic|transmission|brake"),
    ("autoglass", "auto glass", r"auto glass|windshield"),
    ("upholstery", "upholstery shop", r"upholster"),
    ("welding", "welding shop", r"welding|welder|fabricat"),
    ("electric", "electrician", r"electrician|electrical contract|electrical service"),
    ("landscape", "landscaping company", r"landscap|lawn"),
    ("pest", "pest control", r"pest|extermin|termite"),
    ("cabinet", "cabinet maker", r"cabinet|millwork"),
    ("furniture", "furniture & interiors", r"furniture|interior design|interiors\b"),
    ("organizer", "professional organizer", r"professional organiz|organizing|home organiz|closet organiz"),
    ("sign", "sign shop", r"sign shop|\bsigns\b|signage"),
    ("machine", "machine shop", r"machine shop|machining|\bcnc\b"),
    ("locksmith", "locksmith", r"locksmith"),
    ("flooring", "flooring contractor", r"flooring|\bfloors\b"),
    ("pool", "pool service", r"\bpools?\b"),
    ("garage", "garage door repair", r"garage door"),
    ("appliance", "appliance repair", r"appliance"),
    ("tree", "tree service", r"tree (?:service|trimming|removal|care)|arborist"),
    ("fence", "fence company", r"\bfenc"),
    ("concrete", "concrete contractor", r"concrete"),
    ("painting", "painting contractor", r"painting|painters?\b"),
    ("tile", "tile contractor", r"\btile"),
    ("glass", "glass shop", r"glass|glazing|mirror"),
    ("drycleaner", "dry cleaner", r"dry clean|laundr"),
    ("print", "print shop", r"printing|print shop|\bprints?\b"),
    ("florist", "florist", r"florist|flowers"),
    ("jewelry", "jewelry store", r"jewel"),
    ("pet", "pet grooming", r"groom|\bpets?\b"),
    ("food", "catering & restaurant", r"cater|restaurant|bistro|\bcafe|eatery|gourmet|\bchef\b|bakery"),
    ("towing", "towing service", r"towing|tow truck"),
    ("pressure", "pressure washing", r"pressure wash|power wash"),
    ("handyman", "handyman service", r"handyman"),
    ("windows", "window installation", r"impact window|window install|windows and doors|hurricane (?:window|shutter)"),
    ("irrigation", "irrigation contractor", r"irrigation|sprinkler"),
    ("paving", "paving contractor", r"paving|pavers|asphalt"),
    ("cleaning", "cleaning service", r"cleaning service|janitorial|maid service|house cleaning|commercial cleaning"),
    ("moving", "moving company", r"moving compan|\bmovers\b|relocation services"),
    ("stone", "marble and granite", r"granite|marble|countertop"),
    ("awning", "awning company", r"awning"),
    ("screen", "screen enclosure", r"screen enclosure|pool enclosure|screen room"),
    ("fitness", "gym & fitness", r"fitness|\bgym\b|personal train"),
]
FAM_RE = [(k, lab, re.compile(p, re.I)) for k, lab, p in FAMILIES]
def _top_alts(p):
    out, depth, cur = [], 0, ""
    for ch in p:
        depth += ch == "("; depth -= ch == ")"
        if ch == "|" and depth == 0: out.append(cur); cur = ""
        else: cur += ch
    return out + [cur]
DOMAIN_WORDS = {k: [a.replace(" ", "").lower() for a in _top_alts(p.replace("\\b", "")) if re.fullmatch(r"[A-Za-z ]{6,}", a)] for k, _, p in FAMILIES}
WEIGHT = {"title": 3, "name": 2, "domain": 2, "og": 2, "h1": 2, "meta": 1.5}   # page text adds up to 1.5 (0.25 per mention)

STRIP = re.compile(r"<(script|style|noscript|svg|template)[^>]*>.*?</\1>|<!--.*?-->|<[^>]+>", re.I | re.S)
ADDR = re.compile(r"((?:[A-Za-z.']+ ){0,5}[A-Za-z.']+),?\s+(?:FL|Fla\.?|Florida)\.?,?\s+(3[234]\d{3})\b")
LOCALITY = re.compile(r'"addressLocality"\s*:\s*"([^"]{2,40})"')


def families(text):
    t = text or ""
    return {k for k, _, rx in FAM_RE if rx.search(t)}


def maps_family(niche):
    f = families(niche)
    return min(f, key=lambda k: [x[0] for x in FAMILIES].index(k)) if f else None


def label(key):
    return next(lab for k, lab, _ in FAMILIES if k == key)


# ---------- city names (sunbiz FL cities with real volume + our search list) ----------
_CITIES = None
def cities():
    global _CITIES
    if _CITIES is None:
        s = set()
        try:
            db = sqlite3.connect(os.path.join(HERE, "ownerfinder", "data", "sunbiz.db"))
            s = {c for (c,) in db.execute("select upper(trim(city)) from ent where zip like '3%' group by 1 having count(*) >= 50")}
        except Exception: pass
        try: s |= {x.strip().upper().removesuffix(" FL") for x in open(os.path.join(HERE, "miami-cities.txt")) if x.strip()}
        except Exception: pass
        _CITIES = s
    return _CITIES


def city_name(words):
    """Longest trailing run of words that is a known FL city: 'North Federal Highway Lake Worth Beach' -> 'Lake Worth Beach'."""
    w = re.sub(r"[^A-Za-z.' ]", " ", words or "").split()
    for n in range(min(4, len(w)), 0, -1):
        c = " ".join(w[-n:]).upper().strip(".")
        if c in cities(): return c.title().replace("'S", "'s")
    return ""


def norm_city(c):
    return re.sub(r"\s+(FL|Florida)$", "", (c or "").strip(), flags=re.I).strip().lower()


# ---------- site facts (stored in deep_cache[d]["facts"]) ----------
def site_facts(html_):
    h = html_ or ""
    def first(rx):
        m = re.search(rx, h, re.I | re.S); return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip() if m else ""
    title = first(r"<title[^>]*>(.*?)</title>")
    meta = first(r"<meta[^>]+name=[\"']description[\"'][^>]*content=[\"']([^\"']*)") or first(r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*name=[\"']description")
    og = first(r"<meta[^>]+property=[\"']og:site_name[\"'][^>]*content=[\"']([^\"']*)")
    h1 = [re.sub(r"\s+", " ", html.unescape(STRIP.sub(" ", z))).strip()[:160] for z in re.findall(r"<h1[^>]*>(.*?)</h1>", h, re.I | re.S)][:3]
    vis = re.sub(r"\s+", " ", html.unescape(STRIP.sub(" ", h)))
    cs = [c for c in (city_name(m.group(1)) for m in ADDR.finditer(vis)) if c]
    cs += [c for c in (city_name(x) for x in LOCALITY.findall(h)) if c]
    hits = {k: len(rx.findall(vis[:60000])) for k, _, rx in FAM_RE}
    vend = {k: len(rx.findall(vis[:60000])) for k, rx in VENDOR_TEXT.items()}
    return {"title": title[:160], "meta": meta[:300], "og": og[:80], "h1": h1, "cities": cs[:12],
            "text_hits": {k: v for k, v in hits.items() if v}, "vendor": {k: v for k, v in vend.items() if v}, "ok": bool(h)}


# 12-08 (head 1208-123509-7d3f): software/SaaS vendors land in Maps searches for the niches they sell to (betterpt.com =
# BetterHealthcare patient-intake software, labeled 'chiropractor'). A vendor's page NAMES a product in its title/meta/og/h1
# AND pushes a demo or free trial. A real clinic or contractor does neither, so both are required before a lead is dropped.
VENDOR_ID = re.compile(r"\bsoftware\b|\bsaas\b|\bplatform\b|\bcrm\b|\behr\b|\bemr\b|practice management|patient (?:engagement|intake|acquisition)"
                       r"|digital patient experience|healthcare organizations|for (?:clinics|practices|providers|agencies|contractors|businesses)\b"
                       r"|all-in-one (?:app|solution)|\bapp for\b", re.I)
VENDOR_TEXT = {"demo": re.compile(r"\b(?:request|book|schedule|get|watch|see) (?:a |the |your )?(?:free |live )?demo\b", re.I),
               "trial": re.compile(r"free trial|start (?:for )?free\b|try (?:it )?(?:for )?free\b", re.I),
               "platform": re.compile(r"\bplatform\b", re.I), "software": re.compile(r"\bsoftware\b", re.I)}


def software_vendor(facts):
    """Reason string if the site is a software/SaaS vendor, else ''. Needs a product word in the page identity AND a demo/trial CTA."""
    if not facts or not facts.get("ok"): return ""
    ident = " | ".join([facts.get("title", ""), facts.get("meta", ""), facts.get("og", "")] + list(facts.get("h1") or []))
    m = VENDOR_ID.search(ident); v = facts.get("vendor") or {}
    if m and (v.get("demo") or v.get("trial")):
        return "software vendor: %r in title/meta/h1 + %d demo / %d free-trial buttons" % (m.group(0), v.get("demo", 0), v.get("trial", 0))
    return ""


def fetch_html(d, fetch=None):
    """Homepage HTML. Python's urllib gets dropped by some hosts (coolhomerepair, smcairconditioning:
    RemoteDisconnected) that serve curl fine, so curl is the fallback."""
    if fetch:
        for u in ("https://" + d, "http://" + d):
            try: return fetch(u)
            except Exception: continue
    # 12-08 (cb3e): these hosts also drop curl when it claims to be Chrome; a Safari UA and curl's own UA both get the page
    for ua in ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15", None):
        for u in ("https://" + d, "http://" + d):
            try:
                r = subprocess.run(["curl", "-sL", "--compressed", "-m", "20", "--max-filesize", "3000000"] + (["-A", ua] if ua else []) + [u],
                                   capture_output=True, timeout=25)
                if r.returncode == 0 and len(r.stdout) > 500: return r.stdout.decode("utf-8", "ignore")
            except Exception: continue
    return ""


# ---------- resolution ----------
def site_scores(row, facts):
    sc = {}
    def add(text, w):
        for k in families(text): sc[k] = sc.get(k, 0) + w
    f = facts or {}
    add(f.get("title", ""), WEIGHT["title"])
    nm = row.get("name") or ""
    if nm and nm.lower() != row.get("domain", "").lower(): add(nm, WEIGHT["name"])
    lab = (row.get("domain") or "").split(".")[0].replace("-", " ")
    for k, words in DOMAIN_WORDS.items():   # domain labels are glued words: only whole literal keywords of 6+ letters ('law' never hits 'lawncare')
        if any(w in lab.replace(" ", "") for w in words): sc[k] = sc.get(k, 0) + WEIGHT["domain"]
    add(f.get("og", ""), WEIGHT["og"])
    add(" | ".join(f.get("h1") or []), WEIGHT["h1"])
    add(f.get("meta", ""), WEIGHT["meta"])
    for k, n in (f.get("text_hits") or {}).items(): sc[k] = sc.get(k, 0) + min(n, 6) * 0.25
    return sc


def resolve_niche(row, facts, reg_name=""):
    """-> (niche, basis). '' = sources disagree and nothing settles it (never a guess)."""
    q = row.get("maps_niche", row.get("niche", "")) or ""
    mf = maps_family(q)
    rf = families(re.sub(r"\b(LLC|INC|CORP|P\.?A|PLLC|CO)\b\.?", "", reg_name or "", flags=re.I))
    sc = site_scores(row, facts)
    top = max(sc.values()) if sc else 0
    ranked = sorted(sc.items(), key=lambda kv: -kv[1])
    if top >= 1:
        if mf and sc.get(mf, 0) >= 0.5 * top: return q, "site confirms maps"
        best, second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0)
        if best[1] - second < 1: return "", "unknown: site ambiguous (%s)" % ", ".join("%s %.1g" % kv for kv in ranked[:3])
        if mf and mf in rf and best[0] not in rf: return "", "unknown: maps+registry say %s, site says %s" % (mf, best[0])
        return label(best[0]), "site (maps said %r)" % q
    if rf and mf and mf not in rf: return "", "unknown: maps %s vs registry %s, site silent" % (mf, "/".join(sorted(rf)))
    if mf and mf in rf: return q, "maps + registry"
    if not mf and len(rf) == 1: return label(next(iter(rf))), "registry name"
    return q, "maps search only" if q else "unknown"


def resolve_city(row, facts, reg_city="", maps_addr=""):
    """-> (city 'X FL', basis). Site address > Maps card address > Maps search area > registry."""
    q = row.get("maps_city", row.get("city", "")) or ""
    cs = (facts or {}).get("cities") or []
    if cs:
        n = {}
        for c in cs: n[c] = n.get(c, 0) + 1
        hit = [c for c in n if norm_city(c) == norm_city(q)]
        if hit: return hit[0] + " FL", "site address (matches maps)"
        best = max(n.values()); top = [c for c in n if n[c] == best]
        if len(top) == 1: return top[0] + " FL", "site address"
        hit = [c for c in top if norm_city(c) == norm_city(reg_city)]
        if hit: return hit[0] + " FL", "site address (registry breaks tie %s)" % "/".join(top)
        return top[0] + " FL", "site address (first of %s)" % "/".join(top)
    c = city_name(maps_addr)
    if c: return c + " FL", "maps address"
    if q: return q, "maps search area"
    if reg_city: return reg_city.title() + " FL", "registry"
    return "", "unknown"


def registry_city(addr):
    """'1215 SW 26TH AVENUE, POMPANO BEACH 33069' -> 'Pompano Beach'."""
    m = re.search(r",\s*([^,]+?)\s+3\d{4}", addr or "")
    return city_name(m.group(1)) if m else ""
