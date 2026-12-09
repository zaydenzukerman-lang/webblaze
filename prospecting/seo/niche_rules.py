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
        if not readonly():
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


def check(L, refresh=False):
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
        return True, "senior living rule: no placement/referral/advisor in title or name"
    if niche in ATTY:
        return atty_check(L, refresh)
    return None, ""
