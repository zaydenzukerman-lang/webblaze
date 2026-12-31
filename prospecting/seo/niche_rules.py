"""Title/H1 niche rules for niches where the Google category alone lets wrong businesses in.

2026-12-08 (head 1208-000411-8b61, from Hermes's niche check seo-nichecheck-hermes-2026-12-08.json):
  1. 'mens health clinic': the homepage <title> or an <h1> must show men's health
     (men's health / men's clinic / TRT / testosterone / low-T / ED / erectile / male health). Else drop.
     Google's category doesn't help: only 1 of 15 had a men's-health category, and the query pulled in
     urgent cares, general clinics and a family practice that treats men AND women.
  2. senior-living / ALF niches: drop when the title (or the Maps name) says placement / referral / advisor.
     Referral agencies list themselves as 'Assisted living facility' and then the email's 'competitors' are
     the facilities they refer people to.

  3. attorney niches (2026-12-08, head 1208-031843-8f00 from Hermes wb1_picks_11_30): if a lead passes ONLY because
     its GBP category names the pitched specialty, the homepage or its practice-areas page must mention that specialty
     at least once, else drop as 'attorney focus'. (Naples Law / Knott / Harris Guidi had GBP 'Employment attorney'
     and zero employment on their own site.) Leads whose category does NOT name the specialty passed the older
     headline/focus rule instead and are not touched here. Unreadable or near-empty homepage = keep (no evidence).

  4. any niche in FAMILY (2026-12-29, Cornifer): Google pads small-town lists with unrelated businesses, and the niche is only the
     search they showed up in ('tax preparation service Islamorada' gave a sandal shop, a museum and a motel). If the GBP category
     doesn't belong to the niche's family, the Maps name, homepage title or an <h1> must, else drop as 'wrong trade'.
     No category on the record = rule doesn't apply. Unreadable homepage: a vague category ('Store', 'Contractor') is kept, a
     clearly different one is dropped.
     4b. 'water treatment' (2026-12-29, Hermes 1229-212458-db8e): boat watermaker / desalination makers carry a normal water category
     ('Water purification company') but sell machines worldwide. Name, title or an <h1> says watermaker / desalination = drop, unless
     one of them also shows home water work (softener, whole house, well water, drinking water).
     4c. home trades in BOAT_NICHE (2026-12-30, Cornifer, from Hermes 1229-212642-6b02): name, title or an <h1> says boat / yacht /
     marine / vessel = drop (yacht plumbers, marine electricians), unless one of them also shows land work (residential, home, dock,
     seawall, boat lift, marine construction...). Works without a GBP category. 'Marine veteran owned' doesn't count as boat.
     4d. dental specialties (2026-12-30, Cornifer): Google's own category can overclaim (2 'Periodontist' listings with no gum care on
     their site). If the name, homepage and services page never mention the pitched specialty, drop as 'dental focus'. Unreadable,
     near-empty or cut-off (60,000 chars) pages = keep, no evidence. General dentists who do offer the service stay in.

     4e. attorney niches (2026-12-31, Cornifer): were skipped by rule 4, and rule 3 only looks at leads whose category IS legal, so
     'personal injury attorney Marathon' let in a dessert shop, a plumber and an urgent care. Now in FAMILY; rule 3 still runs after it.

     4f. med spa (2026-12-31, Cornifer): any 'spa' matched the family, so massage spas, day spas, hammams and a post-op care home
     got in. When Google's category isn't a med spa / skin / laser / cosmetic one (MEDSPA_CAT), the name or homepage must say med spa or show 2 med spa treatments, else drop. An
     unreadable homepage fails too: the category itself already says it's something else.

  5. any niche (2026-12-29, Cornifer, found 12-12): the lead's own website is already on a top-3 Maps card (a second office, or the
     doctor's personal listing next to the practice's). The email would tell them they're below themselves, so not pickable.

check(L) -> (ok, why). ok=None means the rule doesn't apply to this niche.
An unreadable / empty homepage FAILS the men's-health rule (head: 'else drop'); for senior living it passes
(the rule only drops on a positive placement/referral match).
Homepage title/H1 are cached in seo/niche_title_cache.json (per domain), so the send-time gate only fetches once.
"""
import html as H, json, os, re, ssl, threading, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "niche_title_cache.json")

MENS_NICHE = r"^men'?s health"
MENS_OK = (r"\bmen'?s (health|clinic|wellness|vitality|medical|center|hormone)|\bmale (health|clinic|wellness|vitality|hormone|performance)"
           r"|\btrt\b|testosterone|\blow[- ]?t\b|\bed (treatment|clinic|therapy)|erectile|\bfor men\b")
SENIOR_NICHE = r"assisted living|senior (living|care|home)|memory care|independent living|retirement (home|community)|nursing home|\balf\b"
SENIOR_BAD = r"placement|referral|advisor"

# attorney niche -> (GBP category regex, 'mentions the specialty' regex for the homepage / practice-areas page)
ATTY = {
    "employment attorney": (r"employment|labou?r", r"employment (law|attorney|lawyer|litigation|discrimination|claims?|rights|disputes?|practice|matters|issues|cases?|retaliation)|labou?r (and|&) employment|employment (and|&) labou?r|labou?r law|wrongful (termination|discharge)|workplace (discrimination|harassment|retaliation)|unpaid (wages|overtime)|overtime (pay|wages|claims?)|wage (theft|claims?)|employment[- ]related (matters|claims?|disputes?|issues)|\bFLSA\b|derecho laboral"),  # 12-08: bare 'employment' hit lampert's 'after their employment ends' (non-compete text)
    "business attorney": (r"business|corporate|commercial", r"business (law|attorney|lawyer|litigation|formation|transactions?|disputes?|planning|entit\w+|contracts?|organi[sz]ations?)|general counsel|corporate (growth|governance|matters)|corporate (law|attorney|lawyer|formation|transactions?|counsel|governance)|commercial (law|litigation|transactions?|disputes?)"),
    "probate attorney": (r"probate|estate planning|trusts? (and|&) estates?|wills", r"\bprobate\b|estate (planning|administration)|wills?,? (and|&) trusts?|trusts? (and|&) estates?|trust administration|guardianship"),
    "divorce attorney": (r"divorce|family", r"\bdivorce|family law|child custody|divorcio"),
    "dui attorney": (r"\bdui\b|\bdwi\b|criminal|traffic", r"\bdui\b|\bdwi\b|drunk driving|criminal defen[cs]e"),
    "family law attorney": (r"family|divorce|custody", r"family law|\bdivorce|child custody|alimony|paternity|child support|derecho (de )?famili|divorcio|custodia"),
    "immigration attorney": (r"immigra", r"immigra|green cards?|citizenship|deportation|asylum|naturali[sz]|\bvisas?\b|inmigra|migratori|ciudadan[ií]a|\basilo\b"),
    "personal injury attorney": (r"personal injury|accident|injury", r"personal injury|(car|auto|truck|motorcycle|boating) accidents?|wrongful death|slip (and|&) fall|accident (attorney|lawyer)s?|injury (attorney|lawyer|law)s?|lesiones personales|accidentes?"),
    "estate planning attorney": (r"estate planning|probate|elder law|trusts? (and|&) estates?|wills", r"estate planning|\bprobate\b|wills?,? (and|&) trusts?|living trusts?|elder law|trust administration|guardianship"),
    "real estate attorney": (r"real estate|title", r"real estate|real property|\bclosings?\b|title (insurance|company|services)|landlord|condominium|\bhoa\b|bienes ra[ií]ces"),
    "criminal defense attorney": (r"criminal|\bdui\b|\bdwi\b", r"criminal|\bdui\b|\bdwi\b|felon(y|ies)|misdemeanor|drug (charges|crimes?)|defensa (criminal|penal)"),
    "workers compensation attorney": (r"workers.? ?comp", r"workers.? ?comp|work(place|ers)? injur|injured (at work|on the job)|compensaci[oó]n"),
    "bankruptcy attorney": (r"bankruptcy", r"bankruptcy|chapter (7|11|13)\b|bancarrota"),
}
LEGAL = r"attorney|lawyer|law firm|\blaw\b|legal"
# Hermes read these by hand 12-08 (real specialty content; cristallawgroup is behind Cloudflare). Never drop on this rule.
ATTY_KEEP = {"patinolaw.com", "aa-lawgroup.com", "cristallawgroup.com"}
PRACTICE_LINK = r"practice|areas?-of-law|what-we-do|our-services|legal-services|/services"
ACACHE = os.path.join(HERE, "atty_mention_cache.json")
_acache = None

_cache = None
_lock = threading.Lock()


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.load(open(CACHE))
        except Exception:
            _cache = {}
    return _cache


def readonly():
    """12-09 (head 1209-032200-ee3e): SEO_CACHE_READONLY=1 (dry runs / sims) = caches stay in memory, never written."""
    return os.environ.get("SEO_CACHE_READONLY") == "1"


def _save():
    if readonly(): return
    with _lock:
        tmp = "%s.%d.tmp" % (CACHE, threading.get_ident())
        with open(tmp, "w") as f:
            json.dump(_cache, f, indent=1)
        os.replace(tmp, CACHE)


def _clean(x):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def fetch(domain, url=None, refresh=False):
    """{'title': str, 'h1': [str], 'ok': bool, 'err': str} for the homepage (cached)."""
    c = _load()
    if domain in c and not refresh:
        return c[domain]
    r = {"title": "", "h1": [], "ok": False, "err": ""}
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    for u in ([url] if url else []) + ["https://" + domain, "https://www." + domain, "http://" + domain]:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"})
            page = urllib.request.urlopen(req, timeout=20, context=ctx).read(800000).decode("utf-8", "ignore")
            t = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
            r = {"title": _clean(t.group(1))[:200] if t else "",
                 "h1": [_clean(m.group(1))[:200] for m in re.finditer(r"<h1\b[^>]*>(.*?)</h1>", page, re.I | re.S)][:6],
                 "ok": True, "err": ""}
            break
        except Exception as e:
            r["err"] = str(e)[:120]
    with _lock:
        c[domain] = r
    _save()
    return r


def _get(u):
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"})
    r = urllib.request.urlopen(req, timeout=20, context=ctx)
    return r.read(1500000).decode("utf-8", "ignore"), r.geturl()


def _text(page):
    t = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    body = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", page, flags=re.I | re.S)
    return ((_clean(t.group(1)) + " | ") if t else "") + _clean(body)


def site_text(domain, url=None, refresh=False):
    """{'home': text, 'pa_url': str, 'pa': text, 'err': str} = homepage + its practice-areas page (cached, max 2 GETs)."""
    global _acache
    with _lock:
        if _acache is None:
            try:
                _acache = json.load(open(ACACHE))
            except Exception:
                _acache = {}
        if domain in _acache and not refresh:
            return _acache[domain]
    r = {"home": "", "pa_url": "", "pa": "", "err": ""}
    page = final = None
    for u in ([url] if url else []) + ["https://" + domain, "https://www." + domain, "http://" + domain]:
        try:
            page, final = _get(u); break
        except Exception as e:
            r["err"] = str(e)[:120]
    if page:
        r["err"] = ""; r["home"] = _text(page)[:60000]
        host = urllib.parse.urlparse(final).netloc.removeprefix("www.")
        for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', page, re.I | re.S):
            pu = urllib.parse.urlparse(urllib.parse.urljoin(final, m.group(1)))
            if pu.netloc.removeprefix("www.") != host or pu.path.rstrip("/") in ("", "/"): continue
            if re.search(PRACTICE_LINK, pu.path, re.I) or re.search(r"practice areas?|areas of (practice|law)|our practice|legal services", _clean(m.group(2)), re.I):
                try:
                    pp, pf = _get(pu.geturl()); r["pa_url"], r["pa"] = pf, _text(pp)[:60000]
                except Exception as e:
                    r["pa_url"] = pu.geturl() + " (error %s)" % str(e)[:40]
                break
        if not r["pa_url"]:      # 12-08: menus built by JS hide the link (jimersonfirm /services/), so try the usual paths
            for path in ("/practice-areas/", "/services/", "/areas-of-practice/", "/practices/"):
                try:
                    pp, pf = _get(urllib.parse.urljoin(final, path))
                    if urllib.parse.urlparse(pf).path.rstrip("/") in ("", "/"): continue      # redirected home = no such page
                    r["pa_url"], r["pa"] = pf, _text(pp)[:60000]; break
                except Exception:
                    pass
    with _lock:
        _acache[domain] = r
        if not readonly() and not r["err"]:      # 12-30: never save a failed read (a country block or a dead Wi-Fi would stick forever)
            tmp = "%s.%d.tmp" % (ACACHE, threading.get_ident())
            with open(tmp, "w") as f:
                json.dump(_acache, f)
            os.replace(tmp, ACACHE)
    return r


def atty_check(L, refresh=False):
    """Rule 3. (ok, why); ok=None = rule doesn't apply (not an attorney niche, or category doesn't name the specialty)."""
    niche = (L.get("niche") or "").lower(); d = (L.get("domain") or "").lower()
    if niche not in ATTY: return None, ""
    cat = (L.get("gbp_category") or "").split("\n")[0].lower()
    crx, mrx = ATTY[niche]
    if not (cat and re.search(crx, cat) and re.search(LEGAL, cat)): return None, ""
    if d in ATTY_KEEP: return True, "attorney rule: hand-checked keep (Hermes 12-08)"
    nm = L.get("maps_name") or L.get("name") or ""
    m = re.search(mrx, nm, re.I)
    if m: return True, "attorney rule: business name says '%s'" % m.group(0)
    st = site_text(d, L.get("website"), refresh)
    for where, t in (("homepage", st["home"]), ("practice-areas page", st["pa"])):
        m = re.search(mrx, t or "", re.I)
        if m: return True, "attorney rule: %s mentions '%s'" % (where, m.group(0))
    if st["err"] or max(len(st["home"]), len(st["pa"])) < 800:   # JS shell (nothing but the name): too little text to judge.
        # A short practice-areas LIST is readable (knott-law, beckerlawyers list every area and just don't include it).
        return None, "attorney rule: homepage/practice page unreadable or near-empty (%s), kept on no evidence" % (
            st["err"] or "home %d chars, practice page %d chars" % (len(st["home"]), len(st["pa"])))
    return False, "attorney focus: GBP '%s' is the only match; homepage%s never mention %s" % (
        cat, (" and practice-areas page " + st["pa_url"]) if st["pa_url"] else " (no practice-areas page found)", niche.replace(" attorney", ""))


# rule 4: niche regex -> words that show the business really is in that trade (GBP category, name, title or h1). First match wins.
_FIN = r"\btax|account|\bcpas?\b|bookkeep|payroll|enrolled agent|\birs\b|financ|wealth|invest|contador|impuesto|contab"
_BUILD = r"contractor|construct|remodel|renovat|\bbuild|kitchen|\bbath|cabinet|counter ?top|carpent|restor|handyman|home improvement|interior|\btile|\bdesign|closet|millwork|woodwork"
_DENT = r"dent(al|ist)|orthodon|endodon|periodon|prosthodon|oral|maxillofacial|root canal|implant|smile|\bdds\b|\bdmd\b|tooth|teeth"
_LAW = r"attorney|lawyer|\blaws?\b|\blaw ?(office|firm|group)|legal|abogad|litigat|\besq"   # 12-31: was \blaw, which also matched 'lawn care'
FAMILY = [
    (r"attorney|lawyer", _LAW),   # 12-31: attorney niches had no wrong-trade rule at all (a dessert shop, a plumber and an urgent care came in as injury lawyers)
    (r"tax prep|cpa firm|accountant|bookkeep", _FIN),
    (r"financial advisor", _FIN + r"|insur|retire"),
    (r"insurance", r"insur|seguro|assurance|underwrit|medicare|obamacare|" + _FIN),
    (r"mortgage", r"mortgage|\bloans?\b|lend|\bbank|credit|financ|home equity|hipotec"),
    (r"title company", r"\btitle|escrow|closing|real estate|" + _LAW),
    (r"property management", r"propert|real estate|realt|rental|\bhoa\b|condo|apartment|vacation|association|manage"),
    (r"orthodon|endodon|periodon|oral surgeon|dentist|dental", _DENT),
    (r"veterinar", r"\bvet|animal|\bpets?\b|equine|\bcats?\b|\bdogs?\b"),
    (r"optometr", r"optom|ophthal|\beyes?\b|eye ?care|vision|optic|lasik|retina"),
    (r"podiatr", r"podiat|\bfoot|\bfeet|ankle"),
    (r"hearing aid", r"hearing|audiolog|\bear\b"),
    (r"chiropract", r"chiro|spin(e|al)|physical therap|wellness|pain|rehab|massage|quiropr|injury|medic"),
    (r"physical therap", r"therap|rehab|physio|sport|wellness|chiro|orthop|medic|pain"),
    (r"dermatolog|plastic surgeon|med spa|weight loss|family practice", r"dermat|\bskin|plastic|surg|\bspa|medic|weight|wellness|aesthet|esthet|cosmet|clinic|doctor|physician|health|practice|laser|beauty|nutrition|\bdiet|bariatr|hospital"),
    (r"home care", r"\bcare\b|nurs|health|senior|elder|aging|caregiv|medic"),
    (r"assisted living|senior living|memory care|nursing home", r"assisted|senior|elder|memory|retire|nurs|\bcare\b|\bliving|\balf\b|aging|health"),   # 12-31
    (r"pool", r"\bpools?\b|hot tub|\bspas?\b|swim|resurfac|marcite|plaster|" + _BUILD),
    (r"solar|electric|generator", r"solar|electr|energy|power|generator|lighting|roof|contractor"),
    (r"hvac|air condition", r"hvac|heating|cooling|\bair\b|a/c|\bac\b|refrigerat|mechanical|plumb|electric|contractor"),
    (r"plumb", r"plumb|drain|sewer|septic|\bpipe|leak|rooter|water|contractor|hvac"),
    (r"roof", r"roof|gutter|siding|sheet metal|" + _BUILD),
    (r"window tint", r"tint|window|\bfilm|wrap|detail|\bauto|\bcar\b"),
    (r"auto glass|glass shop", r"glass|windshield|mirror|window|glaz|shower|\bauto"),
    (r"impact window|hurricane shutter|screen enclosure", r"window|shutter|screen|\bdoor|glass|patio|enclosure|awning|hurricane|storm|aluminum|" + _BUILD),
    (r"auto repair|auto body|towing", r"\bauto|\bcars?\b|mechanic|vehicle|truck|\btow|tire|brake|transmission|collision|body shop|\bpaint|motor|diesel|garage|roadside|wrecker|\boil\b|muffler"),
    (r"boat repair", r"\bboat|marin[ae]|yacht|outboard|\bship"),
    (r"marine construction|seawall", r"marin[ae]|seawall|\bdock|\bboat|shoreline|\bpil(e|ing)|bulkhead|\bdredg|engineer|" + _BUILD),
    (r"security system", r"secur|alarm|camera|surveil|cctv|monitoring|access control|smart home|home automation|low voltage|fire protection"),
    (r"locksmith", r"lock|\bkeys?\b|secur|\bsafe"),
    (r"garage door", r"garage|\bdoors?\b|overhead|\bgates?\b"),
    (r"fence", r"fenc|\bgates?\b|railing|" + _BUILD),
    (r"pest", r"pest|termite|exterminat|wildlife|mosquito|\bbugs?\b|lawn|animal"),
    (r"tree|landscap|artificial turf", r"\btree|landscap|lawn|\bturf|garden|arbor|stump|\bgrass|nurser|\bsod\b|yard|irrigat|hardscap|paver|contractor"),
    (r"moving", r"\bmov(e|er|ers|ing)\b|relocat|storage|haul|transport|freight|logistic|mudan"),
    (r"pressure wash", r"wash|clean|soft ?wash|janitor|" + _BUILD),
    (r"water damage|mold", r"water|mold|damage|restor|remediat|flood|fire|dry(ing| out)|clean|environment|inspect|air quality|" + _BUILD),
    (r"water treatment", r"water|filter|filtration|soften|plumb|\bwell"),
    (r"applian", r"applian|refrigerat|washer|repair"),
    (r"home inspect", r"inspect"),
    (r"interior design|custom closet|cabinet|kitchen|bathroom|general contractor|home builder|flooring|concrete|paving|paint|foundation|stucco|epoxy",
     r"floor|carpet|\btile|hardwood|concrete|\bpav|asphalt|mason|paint|stucco|plaster|dry ?wall|epoxy|coating|foundation|engineer|waterproof|furnitur|decor|granite|marble|stone|seal ?coat|architect|excavat|home|" + _BUILD),
]
# a category too vague to say anything on its own (kept when the homepage can't be read)
VAGUE = r"^(store|shop|corporate office|company|business|contractor|general contractor|service|services|establishment|office|consultant|supplier|repair service|local business)$"

WATER_BAD = r"\bwater[- ]?makers?\b|\bdesalinat"
WATER_HOME = r"soften|whole[- ](house|home)|well water|drinking water|home water"


BOAT_NICHE = r"plumb|electric|solar|generator|hvac|air condition|water treatment|cabinet|window tint|glass shop|auto glass|towing"
BOAT_BAD = r"boats?\b|\bboating\b|\byachts?\b|\bvessels?\b|\bmarine\b(?![- ]*(corps?|veterans?|vets?|owned)\b)"
BOAT_LAND = r"residential|commercial|\bhomes?\b|\bhouse|\bdocks?\b|seawall|boat ?lift|marine (construction|contractor)|outdoor|\bauto\b|\bcars?\b|\b(former|retired|ex)[- ]marine\b"
DENTAL = [      # niche -> words on the site that show the specialty is really offered
    (r"endodon", r"endodon|root canal|endodoncia"),
    (r"oral surg", r"oral (and |& )?(maxillofacial |facial )*surg|maxillofacial|wisdom t(oo|ee)th|extraction|cirug[ií]a (oral|maxilofacial)|extracci"),
    (r"periodon", r"periodon|gum (disease|graft|surger|treat|care|recession)|gingiv|scaling and root|enc[ií]as"),
    (r"orthodon", r"orthodon|\bbraces\b|invisalign|aligner|ortodon|frenillos"),
]


def boat_check(L, refresh=False):
    """Rule 4c. '' or the reason: a boat business filed under a home trade."""
    if not re.search(BOAT_NICHE, (L.get("niche") or "").lower()): return ""
    p = fetch((L.get("domain") or "").lower(), L.get("website"), refresh)
    title = re.sub(r"^\s*home(page)?\s*[-|:\u2013\u2014]|[-|:\u2013\u2014]\s*home(page)?\s*$", " ", p["title"], flags=re.I)   # 'Home - Marine Plumbing Co.' is a menu word
    s = " | ".join([L.get("maps_name") or L.get("name") or "", title] + [h for h in p["h1"] if h.strip().lower() != "home"])
    m = re.search(BOAT_BAD, s, re.I)
    if not m or re.search(BOAT_LAND, s, re.I): return ""
    return "wrong trade: name, homepage title or h1 says '%s' (boat work, not a home '%s')" % (m.group(0), L.get("niche"))


def dental_check(L, refresh=False):
    """Rule 4d. '' or the reason: a dental specialty the lead's own site never mentions."""
    niche = (L.get("niche") or "").lower()
    rx = next((w for k, w in DENTAL if re.search(k, niche)), None)
    if not rx or re.search(rx, L.get("maps_name") or L.get("name") or "", re.I): return ""
    st = site_text((L.get("domain") or "").lower(), L.get("website"), refresh)
    if st["err"] or max(len(st["home"]), len(st["pa"])) < 800 or max(len(st["home"]), len(st["pa"])) >= 60000: return ""
    if re.search(rx, st["home"] + " | " + st["pa"], re.I): return ""
    return "dental focus: homepage%s never mention '%s'" % (" and services page " + st["pa_url"] if st["pa"] else "", niche)


MEDSPA_CAT = r"medical spa|skin care|laser|dermatolog|plastic surg|cosmetic surg|aesthet|esthetic|botox|facial"
MEDSPA = r"\bmed(ical|i)?[- ]?spas?\b"
MEDSPA_WORK = r"botox|dysport|xeomin|dermal filler|\bfillers?\b|injectable|\blaser|micro-?needling|semaglutide|\bprp\b|hydrafacial|morpheus|coolsculpt|chemical peel"
# 01-01: peels, microneedling and hydrafacials alone = a facial / massage spa (zenkospa.com), so at least one of these must show too
MEDSPA_MED = r"botox|dysport|xeomin|\bfillers?\b|injectable|\blaser|semaglutide|\bprp\b|morpheus|coolsculpt|\bglp-?1"


def medspa_check(L, refresh=False):
    """Rule 4f. '' or the reason: a massage / day spa (or other business) pitched on 'med spa'."""
    if not re.search(r"med spa", (L.get("niche") or "").lower()): return ""
    cat = (L.get("gbp_category") or "").split("\n")[0].strip()
    name = L.get("maps_name") or L.get("name") or ""
    if not cat or re.search(MEDSPA_CAT, cat, re.I) or re.search(MEDSPA, name, re.I): return ""
    st = site_text((L.get("domain") or "").lower(), L.get("website"), refresh)
    if re.search(MEDSPA, st["home"], re.I): return ""
    work = {re.sub(r"s$", "", m.group(0).lower()) for m in re.finditer(MEDSPA_WORK, st["home"] + " | " + st["pa"], re.I)}
    if len(work) >= 2 and re.search(MEDSPA_MED, st["home"] + " | " + st["pa"], re.I): return ""
    return "wrong trade: GBP '%s', and the name and homepage don't show med spa work%s" % (cat, " (only %s)" % ", ".join(sorted(work)) if work else "")


def trade_check(L, refresh=False):
    """Rule 4. (ok, why); ok=None = rule doesn't apply or no evidence either way."""
    why = boat_check(L, refresh) or dental_check(L, refresh) or medspa_check(L, refresh)
    if why: return False, why
    niche = (L.get("niche") or "").lower(); cat = (L.get("gbp_category") or "").split("\n")[0].strip()
    rx = next((w for k, w in FAMILY if re.search(k, niche)), None)
    if re.search(r"water treatment", niche):
        p = fetch((L.get("domain") or "").lower(), L.get("website"), refresh)
        s = " | ".join([L.get("maps_name") or L.get("name") or "", p["title"]] + p["h1"])
        m = re.search(WATER_BAD, s, re.I)
        if m and not re.search(WATER_HOME, s, re.I):
            return False, "wrong trade: name, homepage title or h1 says '%s' (watermaker / desalination machines, not home water treatment)" % m.group(0)
    if not (rx and cat): return None, ""
    for where, t in (("GBP category", cat), ("Maps name", L.get("maps_name") or L.get("name") or "")):
        if re.search(rx, t, re.I): return True, "trade rule: %s '%s'" % (where, t[:80])
    p = fetch((L.get("domain") or "").lower(), L.get("website"), refresh)
    for where, t in [("title", p["title"])] + [("h1", h) for h in p["h1"]]:
        if re.search(rx, t, re.I): return True, "trade rule: homepage %s '%s'" % (where, t[:80])
    if p["ok"] and not (p["title"] or any(p["h1"])):              # ronandsons.com: real security installer, blank <title>, no h1
        st = site_text((L.get("domain") or "").lower(), L.get("website"), refresh)
        if st["err"] or len(st["home"]) < 200: return None, "trade rule: no title or h1 and almost no text, kept on no evidence"
        m = re.search(rx, st["home"], re.I)
        if m: return True, "trade rule: no title or h1, page text says '%s'" % m.group(0)
    if not p["ok"] and re.search(VAGUE, cat, re.I): return None, "trade rule: vague category '%s', homepage unreadable, kept" % cat
    return False, "wrong trade: GBP '%s', and the name%s never show '%s'" % (cat, "" if not p["ok"] else ", homepage title and h1", niche)


def _dom(x):
    return re.sub(r"^(https?://)?(www\.)?", "", (x or "").strip().lower()).split("/")[0].split("?")[0]


def own_top3(L):
    """Rule 5. '' or the reason: one of the top-3 competitor cards links to the lead's own website."""
    d = _dom(L.get("domain") or L.get("website"))
    for c in L.get("competitors") or []:
        if isinstance(c, dict) and d and (c.get("pos") or 99) <= 3 and _dom(c.get("domain")) == d:
            return "own listing already top 3: '%s' is #%s for this search" % ((c.get("name") or "")[:80], c["pos"])
    return ""


def check(L, refresh=False):
    why = own_top3(L)
    if why: return False, why
    niche = (L.get("niche") or "").lower()
    d = (L.get("domain") or "").lower()
    if re.search(MENS_NICHE, niche):
        p = fetch(d, L.get("website"), refresh)
        if not p["ok"]:
            return False, "mens health rule: homepage unreadable (%s)" % p["err"]
        for kind, x in [("title", p["title"])] + [("h1", h) for h in p["h1"]]:
            m = re.search(MENS_OK, x, re.I)
            if m:
                return True, "mens health rule: homepage %s '%s'" % (kind, x[:90])
        return False, "mens health rule: title '%s' / h1 %s never show men's health" % (p["title"][:80], [h[:50] for h in p["h1"][:3]])
    if re.search(SENIOR_NICHE, niche):
        p = fetch(d, L.get("website"), refresh)
        for kind, x in [("title", p["title"]), ("Maps name", L.get("maps_name") or L.get("name") or "")]:
            m = re.search(SENIOR_BAD, x or "", re.I)
            if m:
                return False, "senior living rule: %s '%s' says '%s' (a placement/referral agency, not a facility)" % (kind, x[:90], m.group(0))
        t = trade_check(L, refresh)              # 12-31: rule 4 too, else a dessert shop passes
        if t[0] is False: return t
        return True, "senior living rule: no placement/referral/advisor in title or name"
    if niche in ATTY:
        t = trade_check(L, refresh)              # rule 4 first: is it a law office at all?
        return t if t[0] is False else atty_check(L, refresh)
    return trade_check(L, refresh)
