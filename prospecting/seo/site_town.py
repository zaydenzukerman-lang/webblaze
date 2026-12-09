"""Site-vs-listing town guard (Cornifer, head 1209-030437-2bdd, Hermes wb-1 12-09).

francoandcompany.com: GBP address 3470 NW 82nd Ave, Doral (geo gate passed on that), but the website is Miramar
everywhere (title, only address 2407 Main Street, Miramar 33025). '#13 for podiatrist in Doral' to a Miramar practice
= wrong-town email.

Rule: the homepage PRINTS a Florida address (FL + ZIP, or 'City, FL') but never names the query town or the GBP
address city (and never prints the GBP ZIP or one of the query town's own ZIPs) -> HOLD for hand review. Never an
auto-drop. A hand verdict in seo/town_hold.json ("ok" / "drop") overrides the rule.

Patterns are imported, not copied: geo_gate (ADDR_RE, parse_address, _norm, _town_key, ALIASES, MIAMI_ZIP_TOWNS) and
site_verify (ST_ZIP_RE, zip_zone).

check(L, html) -> (verdict, why): verdict None = no opinion (no page / no FL address printed), True = OK, False = HOLD.
"""
import html as H, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); PROS = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, PROS)
import geo_gate, site_verify

HOLD_FILE = os.path.join(HERE, "town_hold.json")
FL_ST = ("fl", "fla", "florida")


def visible(html):
    """Visible homepage text (original case: site_verify.ST_ZIP_RE is case-sensitive) + <title> + meta description."""
    h = html or ""
    t = re.sub(r"(?is)<(script|style|noscript|template|svg)\b.*?</\1>", " ", h)
    meta = " ".join(re.findall(r"""(?is)<meta[^>]+name=["']description["'][^>]+content=["']([^"']*)""", h))
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t) + " " + meta)).strip()


def fl_addresses(text):
    """-> sorted list of 'City, FL 33025' / 'FL 33025' strings the page prints (Florida only)."""
    out = set()
    for st, z in site_verify.ST_ZIP_RE.findall(text):
        if st.rstrip(".").lower() in FL_ST and site_verify.zip_zone(z): out.add("FL " + z)
    for m in geo_gate.ADDR_RE.finditer(text):
        city, z = m.group(1).strip(), m.group(2)
        if not z:   # 'Miami , Florida - 33126': ZIP a few chars on. No ZIP at all = a word list ('Delaware, Florida, Georgia',
            zm = re.match(r"[\s,.\-–]{0,6}(\d{5})(?!\d)", text[m.end():m.end() + 12])   # 'Dental Association, Florida'), not an address
            z = zm.group(1) if zm else None
        if z and site_verify.zip_zone(z) and len(city) <= 30 and not re.search(r"\d", city): out.add("%s, FL %s" % (city, z))
    return sorted(out)


def _variants(town):
    """Spellings of one town that count as naming it: its key, every alias pointing at it, and the bare query form."""
    k = geo_gate._town_key(town)
    if not k: return set()
    return {k, geo_gate._norm(town)} | {a for a, v in geo_gate.ALIASES.items() if v == k}


def towns_of(L):
    """(query town, GBP address city, GBP ZIP) for a lead."""
    # L["city"] IS the query town ('Doral FL', the same value geo_gate checked); else the query minus its niche.
    qtown = re.sub(r"\s*\b(?:FL|Florida)\b\s*$", "", (L.get("city") or "").strip(), flags=re.I)
    if not qtown:
        q = re.sub(r",?\s*\b(?:FL|Florida)\b\s*$", "", (L.get("query") or "").strip(), flags=re.I)
        n = (L.get("niche") or "").strip()
        qtown = q[len(n):].strip() if n and q.lower().startswith(n.lower()) else ""
    gcity, gzip = geo_gate.parse_address(L.get("geo_addr") or "")
    return qtown.strip(), (L.get("geo_addr_city") or gcity or "").strip(), (gzip or "")


def hand_verdicts():
    try: return json.load(open(HOLD_FILE))
    except Exception: return {}


def check(L, html):
    d = (L.get("domain") or "").lower()
    hv = hand_verdicts().get(d) or {}
    if hv.get("verdict") == "ok": return True, "hand OK: " + hv.get("why", "")[:80]
    if hv.get("verdict") == "drop": return False, "hand DROP: " + hv.get("why", "")[:80]
    if not html: return None, "no homepage read"
    text = visible(html)
    addrs = fl_addresses(text)
    if not addrs: return None, "no FL address printed"
    qtown, gcity, gzip = towns_of(L)
    names = _variants(qtown) | _variants(gcity)
    if not names: return None, "no query town / GBP city on the lead"
    nt = " " + geo_gate._norm(re.sub(r"[^\w\s,.-]", " ", text)) + " "
    hit = next((n for n in sorted(names) if (" %s " % n) in nt), None)
    if hit: return True, "site names '%s'" % hit
    zips = {re.sub(r"\D", "", a)[-5:] for a in addrs}
    good = ({gzip} if gzip else set()) | geo_gate.MIAMI_ZIP_TOWNS.get(geo_gate._town_key(qtown), set())
    if zips & good: return True, "site prints ZIP %s" % sorted(zips & good)[0]
    return False, "site prints %s but never names %s" % ("; ".join(addrs[:3]), " / ".join(sorted({qtown, gcity} - {""})))


def record_hold(L, why, by):
    """Add a HOLD to seo/town_hold.json for hand review (once per domain; never overwrites a hand verdict)."""
    d = (L.get("domain") or "").lower(); hv = hand_verdicts()
    if d in hv: return
    qtown, gcity, gzip = towns_of(L)
    hv[d] = dict(verdict="hold", why=why, when=time.strftime("%Y-%m-%d %H:%M"), by=by, query=L.get("query", ""),
                 gbp_addr=L.get("geo_addr", ""), gbp_city=gcity, maps_name=L.get("maps_name") or L.get("name", ""))
    json.dump(hv, open(HOLD_FILE, "w"), indent=1)


def _selftest():
    franco = dict(domain="francoandcompany.com", query="podiatrist Doral, FL", city="Doral FL", geo_addr_city="Doral",
                  geo_addr="Address: 3470 NW 82nd Ave Ste 110, Doral, FL 33122")
    cases = [
        ("Miramar site, Doral listing", franco, "<title>Podiatrist &amp; Med Spa in Miramar, FL</title><p>2407 Main Street, Miramar, FL 33025</p>", False),
        ("site names Doral", franco, "<p>Serving Doral since 2001. 3470 NW 82nd Ave, Doral, FL 33122</p>", True),
        ("Miami postal address, Doral ZIP", franco, "<p>8000 NW 25th St, Miami, FL 33122</p>", True),
        ("no address printed", franco, "<p>Call us today (305) 555-1212</p>", None),
        ("lower-case 'fl' only", franco, "<p>miramar fl</p>", None),
        ("Ft vs Fort", dict(domain="x.com", query="dentist Fort Lauderdale, FL", geo_addr_city="Fort Lauderdale"),
         "<p>100 Las Olas Blvd, Ft. Lauderdale, FL 33301</p>", True),
        ("alias Lake Worth", dict(domain="y.com", query="plumber Lake Worth Beach, FL", geo_addr_city="Lake Worth Beach"),
         "<p>12 Main St, Lake Worth, FL 33460</p>", True),
        ("query town only (no GBP city)", dict(domain="z.com", query="veterinarian Estero, FL", niche="veterinarian"),
         "<p>21000 S Tamiami Trl, Estero, FL 33928</p>", True),
        ("word list, no ZIP", franco, "<p>We serve Arizona, Connecticut, Delaware, Florida, Georgia</p>", None),
        ("'Miami , Florida - 33126'", dict(domain="p.com", city="Homestead FL", geo_addr_city="Homestead"),
         "<p>701 NW 57 Avenue, Suite 200 , Miami , Florida - 33126</p>", False),
        ("town only in <script>", franco, "<script>var t='Doral'</script><p>2407 Main Street, Miramar, FL 33025</p>", False),
    ]
    bad = 0
    for name, L, html, want in cases:
        got, why = check(dict(L, domain="selftest-" + L["domain"]), html)
        ok = got == want; bad += not ok
        print("%-34s want=%-5s got=%-5s %s  %s" % (name, want, got, "OK" if ok else "FAIL", why))
    print("SELFTEST", "OK" if not bad else "FAIL (%d)" % bad)
    return bad


if __name__ == "__main__":
    sys.exit(_selftest())
