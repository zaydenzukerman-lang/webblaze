"""
Stage 3 — crawl a lead's website (homepage + about/team/contact pages) and extract:
  * business-name candidates (JSON-LD name/legalName, og:site_name, <title>, footer (c) line, "X LLC" strings)
  * addresses (zip codes, street numbers) for registry matching
  * people with owner-ish roles (owner, founder, president, CEO, principal, Dr., attorney)
  * emails on the site, split into role accounts vs personal-looking ones

Politeness: honest UA, robots.txt respected, 1 request/sec per domain, 12s timeout, max 6 pages.
Raw HTML is cached gzipped in data/site_cache/<domain>.json.gz so re-extraction is free.
"""
import gzip, html as htmlmod, json, os, re, ssl, time, urllib.parse, urllib.request, urllib.robotparser
from common import SITE_CACHE

UA = "Mozilla/5.0 (compatible; WebBlazeOwnerFinder/1.0; +https://webblaze.io)"
TIMEOUT = 12
MAX_PAGES = 6
LINK_HINT = re.compile(r"about|team|staff|our-story|story|meet|who-we-are|leadership|founder|owner|attorney|lawyer|"
                       r"doctor|dentist|dr-|our-firm|people|contact|bio|company|history|management", re.I)
CTX = ssl.create_default_context()
CTX_NOVERIFY = ssl._create_unverified_context()


# ----------------------------------------------------------------------------- fetching
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.5"})
    for ctx in (CTX, CTX_NOVERIFY):
        try:
            r = urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx)
            ct = r.headers.get("Content-Type", "")
            if "html" not in ct and "text" not in ct and ct:
                return "", r.geturl()
            return r.read(1_500_000).decode("utf-8", "ignore"), r.geturl()
        except ssl.SSLError:
            continue
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                continue
            raise
    return "", url


def _robots(base):
    rp = urllib.robotparser.RobotFileParser()
    try:
        txt, _ = _get(base + "/robots.txt")
        rp.parse(txt.splitlines())
    except Exception:
        rp.parse([])
    return rp


def crawl(domain, website=None, refresh=False):
    """Return {url: html} for up to MAX_PAGES pages; cached on disk."""
    path = os.path.join(SITE_CACHE, domain + ".json.gz")
    if os.path.exists(path) and not refresh:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    pages, base = {}, None
    for start in ([website] if website else []) + ["https://" + domain, "https://www." + domain, "http://" + domain]:
        try:
            html, final = _get(start)
            if html:
                p = urllib.parse.urlparse(final)
                base = "%s://%s" % (p.scheme, p.netloc)
                pages[final] = html
                break
        except Exception:
            time.sleep(1)
    if base:
        rp = _robots(base)
        links = []
        home = next(iter(pages.values()))
        for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', home, re.I | re.S):
            href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
            u = urllib.parse.urljoin(base + "/", href)
            pu = urllib.parse.urlparse(u)
            if pu.netloc.removeprefix("www.") != urllib.parse.urlparse(base).netloc.removeprefix("www."):
                continue
            if re.search(r"\.(pdf|jpe?g|png|gif|zip|docx?)$", pu.path, re.I):
                continue
            if LINK_HINT.search(pu.path) or LINK_HINT.search(text):
                u = u.split("#")[0]
                if u not in links and u not in pages:
                    links.append(u)
        # about/team pages first, contact last
        links.sort(key=lambda u: (0 if re.search(r"about|team|meet|owner|founder|story|leader|attorney|doctor|bio", u, re.I)
                                  else 1, len(u)))
        for u in links[:MAX_PAGES - 1]:
            if not rp.can_fetch(UA, u):
                continue
            time.sleep(1.0)  # 1 req/sec/domain
            try:
                h, final = _get(u)
                if h:
                    pages[final] = h
            except Exception:
                pass
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(pages, f)
    return pages


# ----------------------------------------------------------------------------- extraction
OWNER_ROLES = r"(?i:co-?owner|owner(?:\s*(?:&|and)\s*(?:founder|operator|president|ceo))?|founder(?:\s*(?:&|and)\s*(?:ceo|president|owner))?|co-?founder|" \
              r"president(?:\s*(?:&|and)\s*ceo)?|ceo|chief executive officer|principal|managing (?:partner|member|attorney|director)|" \
              r"proprietor|general manager|operator)"
ROLE_RE = re.compile(OWNER_ROLES, re.I)
NAME = r"((?:Dr\.? +)?[A-Z][a-z'’]+(?: [A-Z]\.?)?(?: +(?:de |del |la |van |von |da )?[A-Z][a-zA-Z'’\-]+){1,2})"
PEOPLE_PATTERNS = [
    re.compile(NAME + r"\s*(?:,|-|–|—|\||:|\n|(?i:\bis\b)(?: the)?(?: proud)?|(?i:\bour\b))\s*(?i:the\s+)?(" + OWNER_ROLES + r")\b"),
    re.compile(r"\b(" + OWNER_ROLES + r")\s*(?:,|:|-|–|—|\||\n)?\s*(?i:is\s+)?" + NAME),
    re.compile(r"\b(?i:founded|started|established|owned|run|operated)\s+(?:in\s+\d{4}\s+)?(?i:by)\s+" + NAME),
    re.compile(r"\b(?i:meet)\s+(?:(?i:our|the)\s+\w+\s+)?" + NAME),
    re.compile(r"\b(?:(?i:my name is)|I am|I'm)\s+" + NAME),
    re.compile(r"\b(Dr\.? +[A-Z][a-z'’]+(?: +[A-Z]\.)? +[A-Z][a-zA-Z'’\-]+)"),
    re.compile(NAME + r",?\s+(?:Esq\.?|Esquire|D\.?D\.?S\.?|D\.?M\.?D\.?|D\.?C\.?|CPA|EA)\b"),
    re.compile(r"\b(?:Attorney|Lawyer)\s+" + NAME),
]
NOT_NAME = set("""about contact home our the and with for from your call today free estimate services service us team
meet welcome read more learn view page menu click here best top new miami florida south north west east beach palm
broward dade county fort lauderdale boca raton coral gables springs doral hialeah aventura jupiter delray pompano
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september
october november december office hours family law firm group llc inc corp company roofing plumbing dental insurance
tax services privacy policy terms all rights reserved copyright website design powered by site map blog news reviews
testimonials gallery portfolio careers faq frequently asked questions schedule appointment book now get quote
emergency repair air conditioning heating cooling auto body shop pest control pool cleaning lawn care landscaping
experience years quality customer satisfaction licensed insured certified professional owner founder president ceo
principal managing partner member director general manager operator proprietor this that these those why how what
when where who which our story history mission vision values doctor attorney lawyer esq contractor builder
st street ave avenue blvd road rd suite ste way drive dr lane ln court ct place pl highway hwy parkway pkwy
google facebook instagram yelp linkedin twitter youtube tiktok houzz bbb angi angie thumbtack nextdoor
""".split())
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*\.[a-zA-Z]{2,}")
ZIP_RE = re.compile(r"\b(?:FL|Florida)\.?,?\s+(3[234]\d{3})(?:-\d{4})?\b")
STREET_RE = re.compile(r"\b(\d{2,6})\s+(?:[NSEW]\.?\s+|(?:North|South|East|West)\s+)?(?:[NSEW]{2}\s+)?[\w.]+(?:\s+[\w.]+){0,3}\s+"
                       r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Ct|Court|Pl|Place|Hwy|Highway|Way|"
                       r"Pkwy|Parkway|Ter|Terrace|Trl|Trail|Cir|Circle)\b\.?", re.I)
LEGAL_RE = re.compile(r"([A-Z0-9][\w&'’.\-]*(?:\s+(?:[A-Z0-9&][\w&'’.\-]*|of|and|the|de|la)){0,6}),?\s+"
                      r"(LLC|L\.L\.C\.|Inc\.?|Incorporated|Corp\.?|Corporation|P\.A\.|PLLC|P\.L\.|Co\.)(?=[\s,.<|)]|$)")
COPY_RE = re.compile(r"(?:©|&copy;|copyright)\s*(?:©)?\s*(?:\d{4}\s*(?:[-–]\s*\d{4})?)?\s*[,.]?\s*([^|<>\n]{3,80}?)(?:\.\s|\s*\||\s*all rights|\s*-\s|$)", re.I)


def visible_text(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|td|tr|section|span|a|strong|b|em)>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = htmlmod.unescape(h)
    h = re.sub(r"[ \t\xa0]+", " ", h)
    return re.sub(r"\n\s*\n+", "\n", h)


def jsonld(h):
    out = []
    for m in re.finditer(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', h):
        try:
            d = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                out.append(x)
                for v in x.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
    return out


def clean_person(name, firstnames):
    name = re.sub(r"\s+", " ", name.replace("’", "'")).strip(" ,.-")
    dr = name.lower().startswith("dr")
    name = re.sub(r"^Dr\.?\s+", "", name)
    parts = [p for p in name.split() if not re.fullmatch(r"[A-Z]\.?", p)]  # drop middle initials
    if len(parts) < 2 or len(parts) > 3:
        return None
    if any(p.lower().strip(".,") in NOT_NAME for p in parts):
        return None
    first, last = parts[0], parts[-1]
    if first.upper() not in firstnames:
        return None
    if not re.fullmatch(r"[A-Z][a-zA-Z'\-]+", last) or len(last) < 2:
        return None
    return {"first": first.title(), "last": last if not last.isupper() else last.title(), "dr": dr}


def extract(pages, firstnames, domain):
    names, legal, zips, streets, people, emails = [], [], set(), set(), [], set()
    for url, h in pages.items():
        txt = visible_text(h)
        for d in jsonld(h):
            t = d.get("@type")
            t = " ".join(t) if isinstance(t, list) else str(t or "")
            if any(k in t for k in ("Organization", "Business", "Store", "Service", "Contractor", "Dentist",
                                    "Attorney", "LegalService", "Physician", "Agent", "Plumber", "Electrician",
                                    "Roofing", "HVAC", "AutoRepair", "Locksmith", "Mover", "Florist", "Restaurant")):
                for k in ("legalName", "name", "alternateName"):
                    if isinstance(d.get(k), str):
                        (legal if k == "legalName" else names).append(d[k])
                for k in ("founder", "employee", "member"):
                    v = d.get(k)
                    for p in (v if isinstance(v, list) else [v]):
                        if isinstance(p, dict) and isinstance(p.get("name"), str):
                            people.append({"raw": p["name"], "role": k if k == "founder" else
                                           (p.get("jobTitle") or k), "src": "jsonld"})
            if "Person" in t and isinstance(d.get("name"), str) and ROLE_RE.search(str(d.get("jobTitle", ""))):
                people.append({"raw": d["name"], "role": d.get("jobTitle"), "src": "jsonld"})
            a = d.get("address")
            if isinstance(a, dict):
                if a.get("postalCode"):
                    zips.add(str(a["postalCode"])[:5])
                if a.get("streetAddress"):
                    m = re.match(r"\s*(\d{2,6})", str(a["streetAddress"]))
                    if m:
                        streets.add(m.group(1))
        for m in re.finditer(r'<meta[^>]+(?:property|name)=["\'](?:og:site_name|application-name)["\'][^>]+content=["\']([^"\']+)', h, re.I):
            names.append(htmlmod.unescape(m.group(1)))
        tm = re.search(r"(?is)<title[^>]*>(.*?)</title>", h)
        if tm and url == next(iter(pages)):
            for seg in re.split(r"\s+[|\-–—:]\s+|\s*\|\s*", htmlmod.unescape(tm.group(1)).strip()):
                if 2 < len(seg) < 70:
                    names.append(seg.strip())
        for m in COPY_RE.finditer(txt[-4000:] if len(txt) > 4000 else txt):
            s = m.group(1).strip(" .,")
            if s and not re.search(r"rights|reserved|powered|design", s, re.I):
                names.append(s)
        for m in LEGAL_RE.finditer(txt):
            s = re.sub(r"^(?:\d{4}\s*[-–]?\s*)+", "", (m.group(1) + " " + m.group(2)).strip())
            if 4 < len(s) < 80 and not re.match(r"(?i)(copyright|by|for|of|and|the|at|with|our|from|your)\b", s):
                legal.append(s)
        zips.update(ZIP_RE.findall(txt))
        for m in STREET_RE.finditer(txt):
            streets.add(m.group(1))
        for pat in PEOPLE_PATTERNS:
            for m in pat.finditer(txt):
                grp = [g for g in m.groups() if g]
                nm = next((g for g in grp if not ROLE_RE.fullmatch(g.strip())), None)
                role = next((g for g in grp if ROLE_RE.fullmatch(g.strip())), None)
                if nm:
                    if not role:
                        if "Dr" in m.group(0)[:3] or re.search(r"D\.?D\.?S|D\.?M\.?D|D\.?C\b", m.group(0)):
                            role = "doctor"
                        elif re.search(r"Esq|Attorney|Lawyer", m.group(0)):
                            role = "attorney"
                        elif re.search(r"founded|started|established", m.group(0), re.I):
                            role = "founder"
                        elif re.search(r"owned|run|operated", m.group(0), re.I):
                            role = "owner"
                        elif re.search(r"CPA|\bEA\b", m.group(0)):
                            role = "cpa"
                        else:
                            role = "mentioned"
                    people.append({"raw": nm, "role": role.lower(), "src": "text"})
        for m in re.finditer(r'mailto:([^"\'?>\s]+)', h, re.I):
            e = urllib.parse.unquote(m.group(1)).lower().strip()
            if "@" in htmlmod.unescape(e): emails.add(e)   # 12-31 Sindri 97a3: a script containing "mailto:" put its own code in the list (tastybakeryfl). Unescape first: some sites write the @ as &#64;
        for m in EMAIL_RE.finditer(txt):
            emails.add(m.group(0).lower().strip("."))
    # resolve people -> validated first/last
    seen, ppl = set(), []
    for p in people:
        c = clean_person(p["raw"], firstnames)
        if not c:
            continue
        key = (c["first"].lower(), c["last"].lower())
        role = p["role"] or ""
        if c["dr"] and role == "mentioned":
            role = "doctor"
        if key in seen:
            for q in ppl:  # keep the strongest role for duplicates
                if (q["first"].lower(), q["last"].lower()) == key and role_rank(role) < role_rank(q["role"]):
                    q["role"] = role
            continue
        seen.add(key)
        ppl.append({"first": c["first"], "last": c["last"], "role": role, "src": p["src"]})
    ppl.sort(key=lambda p: role_rank(p["role"]))
    dom = domain.lower().removeprefix("www.")
    site_emails = sorted(e for e in emails if e.endswith("@" + dom) and len(e) < 60)
    fl = {z for z in zips if z[:2] in ("32", "33", "34")}
    sofla = {z for z in fl if z[:3] in ("330", "331", "332", "333", "334")}
    return {"names": dedupe(names), "legal": dedupe(legal), "zips": sorted(sofla), "nonsofla": bool(fl) and not sofla,
            "streets": sorted(streets), "people": ppl, "emails": site_emails,
            "other_emails": sorted(e for e in emails if not e.endswith("@" + dom) and len(e) < 60)[:10],
            "pages": list(pages)}


def role_rank(role):
    r = (role or "").lower()
    for i, k in enumerate(("owner", "founder", "president", "ceo", "chief executive", "principal", "managing",
                           "proprietor", "doctor", "attorney", "cpa", "operator", "general manager", "employee",
                           "member", "mentioned")):
        if k in r:
            return i
    return 99


def dedupe(xs):
    out, seen = [], set()
    for x in xs:
        x = re.sub(r"\s+", " ", x).strip()
        if x and x.lower() not in seen:
            seen.add(x.lower()); out.append(x)
    return out[:15]
