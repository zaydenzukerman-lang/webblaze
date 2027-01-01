"""Chain / franchise / corporate-parent gate for EVERY lead pool (SEO track, site track, staging).

2026-12-08 (Cornifer, head 1208-001343-a87e): multi-location chains and franchises won't buy local SEO from a
cold email (the location manager can't, the corporate office already has an agency). Drop a lead when:
  1. KNOWN: its domain is a known chain/franchise/corporate parent (KNOWN below; exact domain or a subdomain of it).
     Seeded with head's examples (atria, atlas senior living, morselife, rlcommunities) + national brands.
     Regional multi-location firms are caught by rule 2/3 instead.
  2. MAPS: 5+ separate Google Maps listings (distinct place ids AND distinct ~1 km pins) link to the same domain,
     counted over every Maps search we ever cached (seo/maps_cache.json) + every lead's competitor list.
  3. SITE: the homepage shows a franchise ('each office is independently owned', 'franchise opportunities',
     'own a franchise') or says 5+ locations in chain wording ('40+ locations', 'over 15 offices across Florida').
     Location-page links are NOT a signal (single-shop contractors have /locations/<town> SEO pages).
SHARED: a domain that 3+ differently-named Maps listings use (calendly.com, a pool-lead marketplace) isn't the
business's own site; the email would go to the wrong place. Dropped too (different reason).

SMALL GROUP exception (head 1208-030224-db77): rules 2/3 don't drop an owner-run group of <=6 locations, all in
Florida, with no franchise wording and not on KNOWN (small_group()). Hidden franchises/brands go on KNOWN by hand.

check(L) -> (ok, why). Never fails open into a drop: an unreadable homepage just skips signal 3.
Homepage results cached in seo/chain_site_cache.json (per domain).
"""
import html as H, json, os, re, ssl, threading, urllib.request
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_CACHE = os.path.join(HERE, "chain_site_cache.json")
MAPS_CACHE = os.path.join(HERE, "maps_cache.json")
POOLS = [os.path.join(HERE, "leads.json"), os.path.join(HERE, "..", "leadfinder", "leads.json")]
MIN_LOC = 5

KNOWN = set("""
atriaseniorliving.com atlasseniorliving.com morselife.org rlcommunities.com brookdale.com sunriseseniorliving.com
discoveryseniorliving.com sonidaseniorliving.com lcsnet.com ericksonseniorliving.com watercrestseniorliving.com
seniorlifestyle.com allegro.com acts-retirement.org mbkseniorliving.com sagelifestyle.com aspendental.com
heartland.com coastdentalcare.com greatexpressions.com 1stfamilydental.com smiledirectclub.com safelite.com
caliber.com carstar.com maaco.com mavis.com tirekingdom.com glassusa.com meineke.com midas.com uhaul.com
allied.com twomenandatruck.com cubesmart.com publicstorage.com extraspace.com geico.com primerica.com
goosehead.com rate.com revolutionmortgage.com edwardjones.com ameriprise.com northwesternmutual.com
visitingangels.com homeinstead.com rightathome.net comfortkeepers.com interimhealthcare.com seniorhelpers.com
brightstarcare.com amedisys.com encompasshealth.com baptisthealth.net holy-cross.com hearusa.com trulynolen.com
callnorthwest.com moneymart.com atax.com libertytax.com californiaclosets.com closetfactory.com
alliant.com hilbgroup.com pgwautoglass.com chisouthfl.org alliancespinejoint.com miamiwellness.com spinewellnessamerica.com
implantcenterofmiami.com securespace.com vidavitalmedical.com thepalace.org 50floor.com goarmstrong.com gentlegiant.com
merceradvisors.com tshc.com hearinglife.com ubreakifix.com
inspiredclosets.com navsav.com oxstrongmoving.com nuworldtitle.com fla4braces.com
suddath.com footprintsfloors.com assistinghandsnaples.com assistinghands.com 100percentchiropractic.com
betterpt.com betterhealthcare.co
rebath.com bathfitter.com kitchentuneup.com kitchensolvers.com tesla.com sunrun.com sunpower.com servpro.com puroclean.com
groundworks.com
promdhealth.com relivehealth.com relivewellington.com
""".split())
# 12-20 (Cornifer, head 930f): national franchises/brands seen in the new maps_leadgen niches (kitchen/bath remodel, solar)
#   + restoration/foundation searches. Their Maps listing count in our cache is <5, so rule 2 never caught them.
# 12-08 (head 1208-030224-db77) hand-checked: hidden franchise / national brand with no franchise wording on the homepage.
#   inspiredclosets = 78 showrooms in 30+ states; navsav = Texas HQ, agencies in AL/GA/NY/NC/SC...; oxstrongmoving = /franchising
#   page + NJ territories; nuworldtitle = offices in PA, NJ, TX + 12 FL; fla4braces = 25 offices (Orthodontic Specialists of FL).
# 12-08 (head 1208-060500-31d5, Hermes wb2 0610): betterpt.com = canonical betterhealthcare.co, a national patient-experience
#   SaaS, not a local Jupiter clinic (was site pool #20).
# 12-30 (Hermes, head 1230-092937-f32f), all confirmed: suddath = branches in GA/TX/NC/FL...; footprintsfloors = '150 franchise
#   territories across 40 states' on its own site; assistinghandsnaples = the Naples franchise of Assisting Hands Home Care (232
#   locations, no franchise wording on its homepage); 100percentchiropractic = franchise, about 120 clinics in 27 states.
# 12-31 (Cornifer): promdhealth = 13+ offices in MD/VA/DC/DE/TX/FL; relivewellington = the Wellington office of Relive Health
#   (relivehealth.com/franchise), its own homepage says nothing about it.
# Hand-checked groups that are NOT small owner-run FL groups (more than 6 locations, or locations outside Florida) that the
# Maps count / homepage text can't see. They don't drop a lead on their own; they only block the small-group exception.
NOT_SMALL = set("""
tritonagency.com omeganationaltitle.com perfectpaverco.com eliteroofleakrepair.com bluescience.com rocketcooling.com
lighthousestorage.com maschmeyer.com carlosesandoval.com
""".split())
#   triton = FL+TN+KY offices; omega = 13 FL branches (Tallahassee HQ); perfectpaver = FL/GA/OH/IN/IL; eliteroof = 11 FL locations;
#   bluescience = TX/FL/AZ/GA; rocketcooling = 8 offices (PSL..Key West); lighthousestorage = So. California + FL;
#   maschmeyer = FL+GA ready-mix (acquisitions); carlosesandoval = 5 FL offices + a Medellin, Colombia office.
# hand-checked false positives of the homepage text signal (12-08): never dropped by rule 3
ALLOW = set("""
seacoastconstruction.net
""".split())

# 'independently owned and operated' alone is NOT a franchise signal: single shops say 'proud to be independently owned
# -- not a corporate chain'. It counts only as 'each <office/studio> is independently owned' (franchise disclaimer).
FRANCHISE = re.compile(r"\beach\s+(?:[\w\u00ae'\u2019.-]+\s+){0,3}(?:is\s+)?independently owned|franchises? (?:is|are) independently owned|"
                       r"network of independently owned|independently owned and operated franchise|"
                       r"franchise (opportunit|information|inquir|info)|own(ing)? a franchise|become a franchisee|"
                       r"franchising opportunit|insurance franchise", re.I)
LOC_LINK = re.compile(r"href=[\"'](?:https?://(?:www\.)?([^/\"']+))?/(?:locations?|communities|our-communities|community|offices|"
                      r"branches|clinics|find-a-location|our-locations|senior-living)/([a-z0-9][a-z0-9-]{2,})/?[\"'#?]", re.I)
# 'N locations' counts only with chain wording: 'N+ locations', or 'over/our/with/across ... N offices', or
# 'N offices across/in/nationwide'. Phone numbers ('232.3378 Offices'), dates ('Jun 11 LOCATIONS', '2024 Locations'),
# 'one of 300 offices doing X', 'serving 35 locations' (= service-area towns) and 'offices just like ours' don't count.
LOC_TEXT = re.compile(r"(?:(?<=\s)|^)(\d{1,3}(?:,\d{3})?)(\+?)\s+(?:convenient\s+|south florida\s+|florida\s+)?(locations|offices|clinics|branches|stores)\b(.{0,24})", re.I)
LOC_PRE = re.compile(r"(?:over|than|with|our|its|has|have|at|all|nearly|almost|to|operates|operating|now)\s*$", re.I)
LOC_POST = re.compile(r"^\s*(?:across|in\b|throughout|nationwide|statewide|coast|including|are\b|around)", re.I)
LOC_NEG_PRE = re.compile(r"(?:one of|serving|serve|of|\d[\d.)\s-]*|jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)\s*$", re.I)


def loc_text(text):
    for m in LOC_TEXT.finditer(text):
        n = int(m.group(1).replace(",", ""))
        if n < MIN_LOC or n > 5000 or m.group(1).startswith("0"):
            continue
        pre = text[max(0, m.start() - 30):m.start()]
        if LOC_NEG_PRE.search(pre) or re.search(r"just like|like ours", m.group(4), re.I):
            continue
        if m.group(2) == "+" or LOC_PRE.search(pre) or LOC_POST.search(m.group(4)):
            return m.group(0)[:60].strip()
    return ""
LOC_SKIP = {"contact", "directions", "map", "hours", "near-me", "all", "search", "page", "feed"}

_lock = threading.Lock()
_site = None
_maps = None


def _dom(d):
    return (d or "").lower().strip().removeprefix("www.")


def known(d):
    d = _dom(d)
    return any(d == k or d.endswith("." + k) for k in KNOWN)


def maps_index():
    """domain -> {fid: (pin, name)} over every cached Maps search + every pool lead's own listing and competitors."""
    global _maps
    if _maps is not None:
        return _maps
    idx = defaultdict(dict)

    def add(d, u, n):
        d = _dom(d)
        f = re.search(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)", u or "")
        g = re.search(r"!3d(-?[\d.]+)!4d(-?[\d.]+)", u or "")
        if d and f and g:
            idx[d][f.group(1)] = ((round(float(g.group(1)), 2), round(float(g.group(2)), 2)), (n or "").strip())
    try:
        for v in json.load(open(MAPS_CACHE)).values():
            for r in v.get("results", []):
                add(r.get("domain"), r.get("maps"), r.get("name"))
    except Exception:
        pass
    try:                                       # 12-31: websites read off listing pages (cards without a Website button)
        for r in json.load(open(os.path.join(HERE, "place_sites.json"))).values():
            add(r.get("domain"), r.get("maps"), r.get("name"))
    except Exception:
        pass
    for p in POOLS:
        try:
            for L in json.load(open(p)):
                add(L.get("domain"), L.get("my_maps") or L.get("maps"), L.get("maps_name") or L.get("name"))
                for c in L.get("competitors", []) or []:
                    add(c.get("domain"), c.get("maps"), c.get("name"))
        except Exception:
            pass
    _maps = idx
    return idx


def _norm(n):
    return re.sub(r"[^a-z0-9]", "", n.lower())


def maps_signal(d):
    """(n_locations, n_names, shared?) for domain d."""
    v = maps_index().get(_dom(d), {})
    pins = {p for p, _ in v.values()}
    n = min(len(v), len(pins))
    names = {_norm(x) for _, x in v.values() if x}
    # shared domain: 3+ listings at 3+ different pins whose names share no 5-letter stem with each other or the
    # domain (same-pin listings with different names = one practice's doctor listings, not a shared domain)
    lab = re.sub(r"[^a-z0-9]", "", _dom(d).split(".")[0])
    odd = {}
    for p, x in v.values():
        k = _norm(x)
        if k and k[:5] not in lab and lab[:5] not in k:
            odd.setdefault(k[:5], set()).add(p)
    shared = len(odd) >= 3 and len(set().union(*odd.values())) >= 3
    return n, len(names), shared


def _site_load():
    global _site
    if _site is None:
        try:
            _site = json.load(open(SITE_CACHE))
        except Exception:
            _site = {}
    return _site


def site_save():
    if os.environ.get("SEO_CACHE_READONLY") == "1": return   # 12-09 (head ee3e): dry runs / sims never write the cache
    with _lock:
        tmp = "%s.%d.tmp" % (SITE_CACHE, threading.get_ident())
        json.dump(_site_load(), open(tmp, "w"), indent=0)
        os.replace(tmp, SITE_CACHE)


def site_signal(d, url=None, refresh=False, save=True):
    """{'ok', 'franchise': str, 'loc_links': [slugs], 'loc_text': str} from the homepage (cached)."""
    d = _dom(d); c = _site_load()
    if d in c and not refresh:
        return c[d]
    r = {"ok": False, "franchise": "", "loc_links": [], "loc_text": "", "err": ""}
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    for u in ([url] if url else []) + ["https://" + d, "https://www." + d, "http://" + d]:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"})
            page = urllib.request.urlopen(req, timeout=15, context=ctx).read(1500000).decode("utf-8", "ignore")
        except Exception as e:
            r["err"] = str(e)[:100]; continue
        text = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page))))
        f = FRANCHISE.search(text)
        slugs = sorted({m.group(2).lower() for m in LOC_LINK.finditer(page)
                        if (not m.group(1) or d in m.group(1).lower()) and m.group(2).lower() not in LOC_SKIP})
        r = {"ok": True, "franchise": f.group(0) if f else "", "loc_links": slugs[:40], "loc_text": loc_text(text), "err": ""}
        break
    with _lock:
        c[d] = r
    if save:
        site_save()
    return r


MAX_SMALL = 6
# a location count or place that says the group reaches outside Florida
NON_FL = re.compile(r"\b(states|nationwide|national|country|countries|worldwide|world|u\.?s\.?a?\b|united states|europe|canada|"
                    r"georgia|alabama|carolina|sc|nc|ga|al|tx|texas|ny|new york|nj|new jersey|tn|tennessee|quebec|montreal|toronto|"
                    r"puerto rico|pr)\b", re.I)


def in_florida(p):
    """Rough Florida box for a (lat, lng) Maps pin; cuts the Georgia/Alabama strip north of the FL line."""
    la, lo = p
    if not (24.3 <= la <= 31.0 and -87.7 <= lo <= -79.8):
        return False
    return not (lo > -85.0 and la > 30.72)


def small_group(d, n, s):
    """2026-12-08 (head 1208-030224-db77): SMALL OWNER-RUN GROUP exception. An owner-run local group (2-6 offices,
    all in Florida, no franchise wording, not a known brand) CAN buy local SEO; the 'corporate already has an agency'
    logic only fits real chains. True = keep a lead the Maps-count or 'N locations' signal would drop.
    s = site_signal dict (or None when the homepage wasn't read: the Maps count alone decides, franchise wording is
    checked later by the full site=True check in ok_lead/sequence)."""
    if known(d) or d in NOT_SMALL or n > MAX_SMALL:
        return False
    if s and s.get("franchise"):
        return False
    lt = (s or {}).get("loc_text", "")
    if lt:
        m = re.match(r"(\d{1,3}(?:,\d{3})?)", lt)
        if not m or int(m.group(1).replace(",", "")) > MAX_SMALL or NON_FL.search(lt):
            return False
    pins = {p for p, _ in maps_index().get(d, {}).values()}
    return all(in_florida(p) for p in pins)


def check(L, site=True, refresh=False):
    """(False, why) = chain/franchise/shared domain -> drop. (True, '') = fine (incl. a small owner-run FL group)."""
    d = _dom(L.get("domain"))
    if not d:
        return True, ""
    if known(d):
        return False, "chain rule: known chain/franchise/corporate parent (%s)" % d
    n, nn, shared = maps_signal(d)
    if shared:
        return False, "shared-domain rule: %d differently-named Maps listings use %s (not this business's own site)" % (n, d)
    if n > MAX_SMALL:
        return False, "chain rule: %d separate Google Maps listings link to %s" % (n, d)
    s = None
    if site and d not in ALLOW:
        # loc_links (location/community page links) are kept in the cache for review only: on single-shop contractor
        # sites they are usually city SEO pages (/locations/boca-raton), so they never drop a lead on their own.
        s = site_signal(d, L.get("website"), refresh)
        if s.get("franchise"):
            return False, "chain rule: homepage says '%s' (franchise)" % s["franchise"]
    if n >= MIN_LOC or (s and s.get("loc_text")):
        if small_group(d, n, s):
            return True, ""
        if n >= MIN_LOC:
            return False, "chain rule: %d separate Google Maps listings link to %s" % (n, d)
        return False, "chain rule: homepage says '%s'" % s["loc_text"]
    return True, ""
