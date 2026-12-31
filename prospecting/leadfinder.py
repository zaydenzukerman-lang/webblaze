#!/usr/bin/env python3
"""
LeadFinder — WebBlaze's own lead engine. Finds businesses worth a personal email + preview.

A GOOD lead = real local business + a site problem we can prove + money signals + the OWNER's own email.

  python3 leadfinder.py rank  [--limit 30] [--niche attorney] [--city "Fort Lauderdale"] [--owners] [--deep 300]
        score the 24k Google-Maps pool (cached audits) -> deep-audit the top --deep -> rank -> (optionally) find owners
  python3 leadfinder.py find "chiropractor" "Hollywood FL" [--owners]
        scrape Google Maps NOW for that niche/city WITH ratings + review counts, add to the pool, then rank them
  python3 leadfinder.py desk            open leadfinder/lead-desk.html (ranked leads, evidence, owner email, actions)
  python3 leadfinder.py sent <domain>   mark a business as personally emailed (never shown again)

Outputs: leadfinder/leads.json + leadfinder/lead-desk.html. Every "problem" carries exact evidence; nothing is invented.
"""
import argparse, csv, html, json, os, re, socket, ssl, subprocess, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "leadfinder"); os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "ownerfinder"))
import site_audit                                   # fetch(), audit(), cache
import lead_facts                                   # niche/city from evidence, not the Maps search words (head 1208-120531-1480)
MASTER = os.path.join(HERE, "leads_maps_master.csv")
EXTRA = os.path.join(OUT, "pool_extra.json")        # leads from `find` (have rating/reviews/address)
DEEP = os.path.join(OUT, "deep_cache.json")
SENT = os.path.join(OUT, "sent_personal.json")
LEADS = os.path.join(OUT, "leads.json")
OWNER_FIX = os.path.join(OUT, "owner_overrides.json")   # hand-confirmed owner/niche facts beat the auto-match (head 1208-115712-a395)
DESK = os.path.join(OUT, "lead-desk.html")
YEAR = datetime.now().year
DRY = False                                         # --dry-run: rank + print, write nothing
SITE_EMAILS = True                                  # 5bb0: no Maps email -> use the address printed on their site (--no-site-emails = off)
CONTACT_DAYS = 90                                   # head 12-07: cold-emailed within this many days = off the desk
FREEMAIL = ("gmail.com", "yahoo.com", "hotmail.com", "aol.com", "outlook.com", "icloud.com", "bellsouth.net", "msn.com", "live.com", "comcast.net", "att.net")
CHAINS = ("setmore.com", "square.site", "wixsite.com", "linktr.ee", "yellowpages", "mapquest", "servpro", "rotorooter", "mrhandyman", "homeadvisor", "angi.com", "yelp.com", "facebook.com", "wix.com", "godaddysites", "squarespace.com", "weebly.com", "business.site", "mrrooter", "aireserv", "molly maid", "merrymaids", "terminix", "orkin", "statefarm", "allstate", "remax", "kw.com", "coldwellbanker", "century21", "hrblock", "jacksonhewitt")
TIERS = [  # money signal by trade. (points, keywords)
    (6, ("attorney", "law", "lawyer", "dentist", "dental", "doctor", "medical", "clinic", "dermatolog", "orthodont", "chiropract", "physical therapy", "real estate", "property management", "realtor", "insurance", "accountant", "cpa", "tax", "marina", "yacht", "med spa", "plastic surg", "veterinar", "mortgage", "title company", "architect")),
    (4, ("hvac", "air conditioning", "plumb", "electric", "roof", "pool", "solar", "general contractor", "kitchen", "cabinet", "flooring", "fence", "glass", "garage door", "pest", "mover", "moving", "auto body", "auto repair", "collision", "detailing", "towing", "tree service", "paving", "concrete", "impact window", "remodel")),
    (2, ("landscap", "lawn", "cleaning", "handyman", "painting", "restaurant", "catering", "bakery", "salon", "barber", "gym", "tutor", "photograph", "printing", "upholster", "locksmith", "machine shop", "welding", "boat", "sign")),
]
# Head 1208-125136-595b: niches that already got replies/positives (LEAD-STATUS, sequencer, BEST-NICHES) get audited first.
WORKED = ("pool", "roof", "insurance", "tax", "cpa", "accountant", "accounting", "bookkeep", "dentist", "dental", "chiropract",
          "moving", "mover", "pest", "auto repair", "auto body", "hvac", "air conditioning")
# Only matched against VISIBLE text (tags/scripts/attributes stripped), so contact-form fields like "Your Name" don't count.
PLACEHOLDER = re.compile(r"lorem ipsum|yourdomain\.com|yourname@|copyright[^.]{0,40}by your name|home \| mysite|just another wordpress site|(?:web\s*)?site is (?:currently )?under construction|site is being built|this is a sample (?:page|text)|replace this (?:text|with your)|insert your text here", re.I)
STRIP = re.compile(r"<(script|style|noscript|svg|template)[^>]*>.*?</\1>|<!--.*?-->|<[^>]+>", re.I | re.S)
FILE_SRC = re.compile(r"""src=["'](file:///|[A-Za-z]:[\\/])[^"']*""", re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
GENERIC_TITLE = re.compile(r"^\s*(home|index|untitled|welcome|my site|new page|website|home page|default)\s*$|mysite|just another|index of|wix\.com|weebly", re.I)
OLD_BUILDER = re.compile(r"FrontPage\.Editor|Microsoft FrontPage|homestead\.com|yola\.com|sitebuilder\.com|GoDaddy Website Builder|Adobe GoLive|Netscape Composer|Dreamweaver MX|<frameset", re.I)
SPAM_HREF = re.compile(r"""href=["'](https?://[^"'/]*(?:oakley|jersey|pandora|viagra|(?<!spe)cialis|casino|replica|rolex|louboutin|(?<![a-z])ugg|nfljerseys|cheapjerseys|payday|poker|betting|slot|essay|porn|xxx)[^"'/]*)""", re.I)

# 12-15 wb-0 (Garbo): the email says "hidden spam links ... Visitors can't see them", but SPAM_HREF only matched spam WORDS in
# a link's domain (handymanspecialistinc.com was 'hacked' for linking its own sister site: spe-CIALIS-t). A spam link now
# counts only when it sits under a hidden element (inline style, a <style> class/id rule, hidden attr, 0-width marquee).
# Tricks seen live: display:none, 0-width marquee (yapest), clip-path inset(50%) + 1px (appletonchiro), left:10445px fixed.
# Hiding done in an external .css file is not seen -> no claim (safe direction). Checked on all 10 cached 'hacked' leads: 9 kept.
_HIDE_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden"
    r"|(?<![-\w])(?:width|height|max-height|max-width)\s*:\s*0(?:px|em|rem|%)?\s*(?:;|$|!)"
    r"|font-size\s*:\s*0(?:px)?\s*(?:;|$|!)|opacity\s*:\s*0(?:\.0+)?\s*(?:;|$|!)"
    r"|(?:left|top|right|text-indent|margin-left)\s*:\s*-\d{3,}|(?:left|top|right|margin-left)\s*:\s*\d{4,}"
    r"|clip-path\s*:\s*inset\(\s*50%|clip\s*:\s*rect\(\s*0", re.I)
def _style_hidden(st):
    return bool(_HIDE_STYLE.search(st or "")) or (re.search(r"(?:width|height)\s*:\s*1px", st or "", re.I) is not None
                                                 and re.search(r"overflow\s*:\s*hidden", st or "", re.I) is not None)
def hidden_link_hosts(h):
    """{host: True if at least one link to it sits under a hidden element} for every <a href> on the page."""
    from html.parser import HTMLParser
    cls, ids = set(), set()
    for css in re.findall(r"(?is)<style\b[^>]*>(.*?)</style>", h or ""):
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if _style_hidden(body):
                for one in sel.split(","):
                    m = re.fullmatch(r"\s*(?:[a-z0-9]+)?([.#])([\w-]+)\s*", one, re.I)
                    if m: (cls if m.group(1) == "." else ids).add(m.group(2).lower())
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    class P(HTMLParser):
        def __init__(s): super().__init__(convert_charrefs=True); s.stack, s.links = [], []
        def handle_starttag(s, t, a):
            a = {k: (v or "") for k, v in a}; st = a.get("style", "")
            hid = (_style_hidden(st) or "hidden" in a or bool(set(a.get("class", "").lower().split()) & cls)
                   or a.get("id", "").lower() in ids or (t == "marquee" and re.search(r"(?:width|height)\s*:\s*0", st, re.I) is not None))
            if t == "a": s.links.append((a.get("href", ""), hid or any(x for _, x in s.stack)))
            if t not in VOID: s.stack.append((t, hid))
        def handle_endtag(s, t):
            for i in range(len(s.stack) - 1, -1, -1):
                if s.stack[i][0] == t: del s.stack[i:]; break
    p = P()
    try: p.feed(h or ""); p.close()
    except Exception: pass
    out = {}
    for href, hid in p.links:
        host = urllib.parse.urlparse(href.strip()).netloc.removeprefix("www.").lower()
        if host: out[host] = out.get(host, False) or hid
    return out
VIEWPORT = re.compile(r'<meta\b[^>]*?\bname\s*=\s*\\?["\']?viewport\b', re.I)   # 12-08: any attribute order, unquoted (name=viewport) and JS-escaped (name=\"viewport\") count too


def jload(p, d):
    try: return json.load(open(p))
    except Exception: return d
def jsave(p, o): json.dump(o, open(p, "w"), indent=1)
def log(m): print(time.strftime("%H:%M:%S"), m, flush=True)


# ---------- pool ----------
def pool():
    rows = {}
    with open(MASTER, encoding="utf-8", errors="ignore") as f:
        for r in csv.DictReader(f):
            d = (r.get("domain") or "").lower().strip().removeprefix("www.")
            if d and "." in d: rows[d] = dict(r, domain=d)
    for r in jload(EXTRA, []):
        rows[r["domain"]] = {**rows.get(r["domain"], {}), **r}
    for r in rows.values():   # master/pool_extra niche+city = the Maps SEARCH words, not facts; resolve() decides the real ones
        r["maps_niche"], r["maps_city"] = r.get("niche", ""), r.get("city", "")
    for d, fx in owner_fixes().items():
        if d in rows: rows[d].update({k: v for k, v in fx.items() if k != "owner" and not k.startswith("_")})
    return rows


def resolve(r, dp, o=None):
    """Niche + city from the site/registry/Maps evidence (lead_facts). A hand-confirmed value in owner_overrides.json still wins."""
    fx = owner_fixes().get(r["domain"], {}); f = (dp or {}).get("facts")
    o = o or {}
    n, nb = (fx["niche"], "manual") if fx.get("niche") else lead_facts.resolve_niche(r, f, o.get("sunbiz_name", ""))
    c, cb = (fx["city"], "manual") if fx.get("city") else lead_facts.resolve_city(r, f, lead_facts.registry_city(o.get("sunbiz_address", "")), r.get("address", ""))
    return dict(r, niche=n, niche_basis=nb, city=c, city_basis=cb)


def ensure_facts(top, deep_cache):
    """Old cache rows (and sites that drop Python's urllib) have no page facts yet: read the homepage once (curl fallback)."""
    need = [r["domain"] for r in top if "vendor" not in (deep_cache.get(r["domain"], {}).get("facts") or {})]   # 7d3f: old facts lack vendor signals
    if not need: return
    log("reading title/meta/h1/address for %d sites (niche + city evidence)" % len(need))
    def go(d): return d, lead_facts.site_facts(lead_facts.fetch_html(d, lambda u: fetch_bounded(u)[0]) or lead_facts.fetch_html(d))
    with ThreadPoolExecutor(16) as ex:
        for d, f in ex.map(go, need): deep_cache.setdefault(d, {"domain": d, "problems": [], "modern": False})["facts"] = f


def owner_fixes():
    return {d: v for d, v in jload(OWNER_FIX, {}).items() if not d.startswith("_") and isinstance(v, dict)}


def owner_fix(domain, o):
    """A hand-confirmed owner wins over the sunbiz/site guess (neatwithknight: auto-match said Angel, then Michael; real owner Tatiana)."""
    fx = owner_fixes().get(domain, {}).get("owner")
    return {**(o or {}), "domain": domain, **fx} if fx else o


def with_timeout(fn, secs, what):
    """Run a slow network call in a thread; give up after `secs` so the ranker never hangs on Instantly."""
    import threading
    res = {}
    def go():
        try: res["v"] = fn()
        except Exception as e: res["e"] = str(e)[:80]
    t = threading.Thread(target=go, daemon=True); t.start(); t.join(secs)
    if "v" in res: return res["v"]
    log("%s unavailable (%s)" % (what, res.get("e", "timed out after %ds" % secs))); return None


BLC = os.path.join(OUT, "blocklist_cache.json")
def blocklist_cached():
    c = jload(BLC, {})
    if c and time.time() - c.get("t", 0) < 12 * 3600: return set(c["v"])
    def go():
        import feed_campaign; return feed_campaign.blocklist()
    v = with_timeout(go, 60, "Instantly blocklist")
    if v is not None:
        if not DRY: jsave(BLC, {"t": time.time(), "v": sorted(v)})
        return set(v)
    return set(c.get("v", []))


def exclusions():
    sent = set(jload(SENT, []))
    desk = {x.get("to", "").split("@")[-1].lower() for x in jload(os.path.join(HERE, "reply_desk.json"), [])}
    previews = {d for d in os.listdir(os.path.join(HERE, "..", "public")) if os.path.isdir(os.path.join(HERE, "..", "public", d))}
    return sent, desk, previews, blocklist_cached()


PREVIEWS_OK = os.path.join(HERE, "sequence", "previews.json")   # {domain: slug} = previews Zayden OK'd; this is the send switch
def approved_previews():
    """Domains in sequence/previews.json. Sindri 12-08 (1208-060314-bae6): the public/ folder exclusion was for the old manual
    desk; now the Gmail sequencer sends previews, so an OK'd preview must stay in leads.json (pinned past --limit) or
    sequence.queue() can never pick it. Unapproved previews (folder only) stay excluded: no plain email while Zayden decides."""
    v = jload(PREVIEWS_OK, {})
    if not isinstance(v, dict): raise SystemExit("previews.json is not a {domain: slug} dict; refusing to rank blind")
    return {d.lower().strip().removeprefix("www.") for d in v}


# ---------- deep audit (exact evidence only) ----------
def cert_info(d):
    try:
        with socket.create_connection((d, 443), timeout=8) as s, ssl.create_default_context().wrap_socket(s, server_hostname=d):
            return {"valid": True}
    except ssl.SSLCertVerificationError as e:
        info = {"valid": False, "reason": getattr(e, "verify_message", str(e))[:70]}
        try:
            with socket.create_connection((d, 443), timeout=8) as s, ssl._create_unverified_context().wrap_socket(s, server_hostname=d) as ss:
                pem = ssl.DER_cert_to_PEM_cert(ss.getpeercert(True))
            o = subprocess.run(["openssl", "x509", "-noout", "-enddate", "-subject"], input=pem.encode(), capture_output=True, timeout=10).stdout.decode()
            m = re.search(r"notAfter=(.+)", o); info["expired"] = m.group(1).strip() if m else ""
            info["self_signed"] = "CN=" + d in o and "issuer" not in o
        except Exception: pass
        return info
    except Exception as e:
        return {"valid": None, "reason": str(e)[:60]}


PHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
def phone_has_viewport(url):
    """12-08: some sites serve phones a separate mobile page (fieldchiropractic.com: desktop HTML has no viewport tag,
    the iPhone HTML does). True/False, or None if the phone fetch failed or was cut off (then deep_audit makes NO mobile claim)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": PHONE_UA, "Accept": "text/html"})
        r = urllib.request.urlopen(req, timeout=12, context=ssl.create_default_context())
        h = r.read(8_000_000).decode("utf-8", "ignore")   # 12-08: deerfieldautoservice.com is a 6 MB JS bundle with the viewport tag at byte ~6.0M
        return True if VIEWPORT.search(h) else (None if len(h) >= 7_900_000 else False)
    except Exception: return None
def placeholder_quote(vis, m):
    """12-08: whole words from the match on ('Lorem ipsum dolor sit amet'), never a mid-word cut ('edic Injuries? ... Arth')."""
    q = m.group(0)
    if q.lower() == "lorem ipsum" and re.match(r"\s+dolor sit amet", vis[m.end():], re.I):   # the classic line, nothing after it
        q += vis[m.end():m.end() + 15]
    return q.strip(" ,.;:-|")


def fetch_bounded(url, connect=12, budget=20):
    """Like site_audit.fetch but with a hard wall-clock budget: some servers trickle bytes forever
    (lightchiropracticcare.com took 34 minutes) and a per-read timeout never fires."""
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": site_audit.UA, "Accept": "text/html"})
    r = urllib.request.urlopen(req, timeout=connect, context=ssl.create_default_context())
    ttfb = time.time() - t0
    chunks, size = [], 0
    while size < 900_000 and time.time() - t0 < budget:
        c = r.read(65536)
        if not c: break
        chunks.append(c); size += len(c)
    return b"".join(chunks).decode("utf-8", "ignore"), ttfb, r.geturl()


def deep_audit(d):
    """-> dict(problems=[(kind, points, evidence)], modern=bool, title, year, ...) — HTML fetched once."""
    res = {"domain": d, "problems": [], "modern": False}
    html_, secs, final = None, None, ""
    for u in ("https://" + d, "http://" + d):
        try: html_, secs, final = fetch_bounded(u); break
        except urllib.error.HTTPError as e: res["http_error"] = e.code; break
        except Exception: continue
    if html_ is None:
        # 12-08 (head 1208-121537-cb3e): one failed urllib fetch is NOT proof. coolhomerepair/smcairconditioning hang up on
        # urllib's fake-Chrome UA but load for every real visitor. Retry: browser UA + headers, curl, a real browser.
        fb = site_audit.load_with_fallbacks(d)
        res["load_tries"] = [list(t) for t in fb["tries"]]
        if fb.get("html") is not None:
            html_, secs, final = fb["html"], fb["secs"], fb["final"]; res["fetched_via"] = fb["via"]; res.pop("http_error", None)
        elif fb.get("down") and "http_error" not in res:     # curl AND a real browser both failed to connect (2 independent failures)
            res["problems"].append(("down", 10, "site did not load on https or http (python, curl and a real browser all failed)")); return res
        else:
            if fb.get("offline"): res["offline"] = True       # 12-23: this Mac had no network; rank() must not cache it
            res["load_unconfirmed"] = True; return res        # server answered (error / bot check / cert) or unproven: no claim
    # 12-08 wb-7: catch hosting-default / parked pages at scrape time (same patterns sequence.site_parked uses at send time),
    # so the desk stops listing them as email leads. No real site = same as 'did not load' -> call list via sequence.site_stale.
    import sequence as SQ
    pk = SQ.PARKED_RE.search(html_[:20000]) or SQ.PARKED_RE.search(final or "")     # body or a redirect to defaultwebpage.cgi
    if not pk and SQ.FRAMESET_RE.search(html_) and len(html_.encode("utf-8")) < SQ.FRAMESET_MAX: pk = SQ.FRAMESET_RE.search(html_)
    if pk:
        res.update(parked=pk.group(0)[:40], final=final)
        res["problems"].append(("down", 10, "no real website: the homepage is a hosting placeholder page (%s)" % pk.group(0)[:40])); return res
    # 12-08 wb-6 (drbradkern.net): a near-empty 200 body (parked/dying host, JS stub) gave 'no viewport' + 'no <title>'
    # claims for a page that wasn't really there. An empty page proves nothing: no claim.
    if len(re.sub(r"\s+", "", html_ or "")) < 300:
        res.update(load_unconfirmed=True, empty_body=len(html_ or "")); return res
    # designer/agency credit emails on the page ('Website by X ... x@agency.com') are never the business's own address
    txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html_)))).lower()
    ce = sorted({m.group(0) for m in re.finditer(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", txt)
                 if SQ.CREDIT_RE.search(txt[max(0, m.start() - 250):m.start()])
                 and not (m.group(0).split("@")[1] == SQ._host(d) or (m.group(0).split("@")[1] not in SQ._FREE_ALL
                                                                    and SQ._lab(m.group(0).split("@")[1]) == SQ._lab(SQ._host(d))))})
    if ce: res["credit_emails"] = ce[:5]
    res.update(secs=round(secs, 1) if secs is not None else None, final=final)
    P = res["problems"]
    if not final.startswith("https://"):
        c = cert_info(d)
        if c.get("valid") is False:
            ev = "certificate invalid (%s)" % c["reason"]
            try: past = c.get("expired") and ssl.cert_time_to_seconds(c["expired"]) < time.time()
            except Exception: past = False
            if past: ev += ", expired %s" % c["expired"]
            P.append(("cert", 8, ev))
        else:
            # 12-31 (Sindri 1231-155147-d53b): landing on http is not proof of 'no security certificate' (the email's words).
            # seawallcontractor.com forwards to http://www.atlanticseawallanddock.com, whose https works fine. Test the host
            # visitors LAND on: valid certificate there = no claim. No answer = one retry, then the claim stands as before.
            h = (urllib.parse.urlparse(final).hostname or d).lower(); cf = c if h == d else cert_info(h)
            if cf.get("valid") is None: time.sleep(2); cf = cert_info(h)
            if cf.get("valid"): res["https_works_on"] = h
            else: P.append(("insecure", 7, "no https; browsers show \"Not secure\""))
    if not VIEWPORT.search(html_):   # 12-08: check the phone version too (read up to 8 MB; a cut-off page is never proof of 'no viewport')
        ph = phone_has_viewport(final or "https://" + d)
        if ph is None: time.sleep(2); ph = phone_has_viewport(final or "https://" + d)   # allsecurityinsurance.com: phone fetch flaky, sends phones to m.<domain>
        if ph is False:   # claim only when BOTH versions were read and neither has the tag; phone fetch failed twice = unknown = no claim
            P.append(("mobile", 6, "no viewport meta tag; not built for phones"))
    body = html_
    for tag in ("script", "style"):    # 12-07: unclosed block at the cut-off = code, not visible text (vigoglobal 'Lorem' in JSON)
        lo = body.lower(); i = lo.rfind("<" + tag)
        if i > lo.rfind("</" + tag): body = body[:i]
    vis = re.sub(r"\s+", " ", html.unescape(STRIP.sub(" ", body)))
    m = PLACEHOLDER.search(vis)
    if m: P.append(("placeholder", 8, 'placeholder text visible on page: "%s"' % placeholder_quote(vis, m)[:70]))
    base = d.removeprefix("www.")    # 12-07: own subdomains are not spam (centralnewjersey.closetsbydesign.com hit 'jersey')
    spam = sorted(h for h in {urllib.parse.urlparse(u).netloc.removeprefix("www.").lower() for u in SPAM_HREF.findall(html_)}
                  if h != base and not h.endswith("." + base))
    if spam:
        hid = hidden_link_hosts(html_)
        if any(not hid.get(h) for h in spam): res["visible_spam_links"] = [h for h in spam if not hid.get(h)][:5]   # no claim for these
        spam = [h for h in spam if hid.get(h)]
    if spam: P.append(("hacked", 12, "hidden spam links to %s" % ", ".join(spam[:3])))
    m = FILE_SRC.search(html_)
    if m: P.append(("localfile", 7, "image loads from the owner's own computer: %s" % m.group(0)[5:70]))
    res["facts"] = lead_facts.site_facts(html_)
    t = TITLE_RE.search(html_); title = re.sub(r"\s+", " ", html.unescape(t.group(1))).strip() if t else ""
    res["title"] = title[:90]
    if not title: P.append(("title", 3, "page has no <title>"))
    elif GENERIC_TITLE.search(title): P.append(("title", 4, 'page title is "%s"' % title[:60]))
    tail = html_[-60000:]
    if not site_audit.DYNAMIC_YEAR.search(tail):
        ys = [max(int(y) for y in mm.groups() if y) for mm in site_audit.YEAR_RE.finditer(tail)]
        y = max(ys) if ys else None; res["year"] = y
        if y and 1995 <= y <= YEAR - 5: P.append(("outdated", 6, "footer copyright says %d" % y))
        elif y and y <= YEAR - 2: P.append(("outdated", 3, "footer copyright says %d" % y))
    m = OLD_BUILDER.search(html_)
    if m: P.append(("oldbuilder", 3, "built with %s" % m.group(0)[:40]))
    if secs and secs >= 4: P.append(("slow", 3, "took %.0f seconds to start loading" % secs))
    # broken images: sample up to 6 absolute/relative img srcs with HEAD
    srcs = re.findall(r"""<img[^>]+src=["']([^"']+)""", html_, re.I)[:12]
    bad, t_img = [], time.time()
    for s in [s for s in srcs if not s.startswith(("data:", "file:")) and not any(t in s for t in ("${", "{{", "<%", "+"))][:6]:
        if time.time() - t_img > 15: break                      # image checks get 15s total per site
        u = urllib.parse.urljoin(final or "https://" + d, s)
        try:
            rq = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
            urllib.request.urlopen(rq, timeout=5, context=ssl._create_unverified_context())
        except urllib.error.HTTPError as e:
            if e.code in (404, 410): bad.append((u.split("/")[-1][:40], e.code))
        except Exception: pass
    if bad: P.append(("brokenimg", 4, "%d broken image%s (e.g. %s -> %d)" % (len(bad), "s" if len(bad) > 1 else "", bad[0][0], bad[0][1])))
    res["modern"] = not P and final.startswith("https://") and bool(VIEWPORT.search(html_)) and (res.get("year") in (None, YEAR, YEAR - 1))
    return res


def problem_points(probs):
    kinds = {}
    for k, p, _ in probs: kinds[k] = max(kinds.get(k, 0), p)
    return min(sum(kinds.values()), 22)


def tier(niche):
    n = (niche or "").lower()
    for pts, kws in TIERS:
        if any(k in n for k in kws): return pts
    return 0


# ---------- scoring ----------
def prelim(r, cache):
    """Cheap score from the cached basic audit, used to pick who gets a deep audit."""
    a = cache.get(r["domain"], {})
    s = tier(r.get("niche"))
    if a.get("down"): s += 8
    if a.get("ok"):
        if a.get("https") is False: s += 7
        if a.get("mobile") is False: s += 6
        y = a.get("year")
        if y and y <= YEAR - 5: s += 6
        elif y and y <= YEAR - 2: s += 3
        if (a.get("secs") or 0) >= 4: s += 3
    if r.get("reviews"): s += 6 if int(r["reviews"]) >= 50 else 3 if int(r["reviews"]) >= 20 else 0
    if any(w in (r.get("niche") or "").lower() for w in WORKED): s += 3   # 595b: worked niches reach the deep audit first
    if any(c in r["domain"] for c in CHAINS): s -= 20
    return s


def score(r, deep, owner, contacted):
    parts = {}
    parts["site problems"] = problem_points(deep.get("problems", []))
    parts["trade value"] = tier(r.get("niche"))
    rv = int(r.get("reviews") or 0)
    if rv: parts["reviews"] = 6 if rv >= 50 else 3 if rv >= 20 else 1
    if r.get("rating") and float(r["rating"]) >= 4.5: parts["rating"] = 2
    if r.get("years") and r["years"] >= 10: parts["years in business"] = 3
    if r.get("phone"): parts["phone"] = 1
    if owner:
        if owner.get("owner_first"): parts["owner named"] = 5
        st, basis = owner.get("email_status", ""), owner.get("email_basis", "")
        if basis.startswith("found-on-site") or st == "valid": parts["owner email verified"] = 8
        elif owner.get("best_email") and st in ("catchall", "unknown"): parts["owner email (guess)"] = 4
    if (r.get("email") or "").split("@")[-1].lower() in FREEMAIL: parts["freemail"] = -1
    if contacted: parts["already got a cold email"] = -3
    if any(c in r["domain"] for c in CHAINS): parts["chain/franchise"] = -20
    if deep.get("modern"): parts["site already modern"] = -100
    if deep.get("http_error") and not deep.get("problems"): parts["bot-blocked (unverified)"] = -15
    return sum(parts.values()), parts


# ---------- owners (reuse ownerfinder) ----------
def find_owners(rows):
    import run as of_run, website, verify, sqlite3
    from match import Matcher
    # SMTP verification is OFF: our home IP is on Spamhaus PBL (every residential IP is), so mail servers refuse the check.
    # Owner emails are "found on site" (certain) or "pattern guess" (first@ / first.last@). Verify later with a paid API if needed.
    of_run.ensure_db(); matcher = Matcher(); verifier = verify.Verifier(enabled=False)
    def crawl(L):
        try: return website.extract(website.crawl(L["domain"], L.get("website"), False), matcher.firstnames, L["domain"])
        except Exception as ex: return {"names": [], "legal": [], "zips": [], "streets": [], "people": [], "emails": [], "other_emails": [], "pages": [], "error": str(ex)[:80]}
    leads = [dict(domain=r["domain"], website=r.get("website") or "https://" + r["domain"], lead_email=r.get("email") or "", niche=r.get("niche", ""), city=r.get("city", "")) for r in rows]
    with ThreadPoolExecutor(12) as ex: sites = list(ex.map(crawl, leads))
    db = sqlite3.connect(os.path.join(HERE, "ownerfinder", "data", "sunbiz.db"))
    out = {}
    for L, s in zip(leads, sites):
        try:
            row = of_run.process(L, s, matcher, verifier)
            if row.get("sunbiz_doc"):
                fd = db.execute("select file_date from ent where doc=?", (row["sunbiz_doc"],)).fetchone()
                if fd and fd[0] and len(fd[0]) == 8: row["years"] = YEAR - int(fd[0][-4:])
            row["streets"] = s.get("streets", [])[:1]
            row["site_emails"] = list(s.get("emails") or []) + list(s.get("other_emails") or [])   # head 1208-145054-5bb0: printed on their pages
            out[L["domain"]] = row
        except Exception as ex: log("owner error %s: %s" % (L["domain"], ex))
    if not DRY: verifier.save()
    return out


# ---------- Google Maps scrape WITH ratings ----------
def scrape_rich(niche, city, max_scrolls=10):
    from playwright.sync_api import sync_playwright
    q = "%s %s" % (niche, city); url = "https://www.google.com/maps/search/" + urllib.parse.quote(q)
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", viewport={"width": 1400, "height": 900}); pg.goto(url, timeout=45000)
        try: pg.click('button[aria-label*="Accept"], form[action*="consent"] button', timeout=3000)
        except Exception: pass
        try: pg.wait_for_selector('div[role="feed"]', timeout=15000)
        except Exception:
            body = (pg.inner_text("body") or "")[:400].lower()
            if "unusual traffic" in body or "captcha" in body or "sorry" in body:
                b.close(); log("Google Maps is blocking automated searches right now (captcha). Try again later or use `rank`."); return []
        last, t_start = 0, time.time()
        for _ in range(max_scrolls):
            if time.time() - t_start > 60: break
            try: pg.eval_on_selector('div[role="feed"]', "el => el.scrollBy(0, el.scrollHeight)")
            except Exception: break
            time.sleep(1.4)
            h = pg.eval_on_selector('div[role="feed"]', "el => el.scrollHeight")
            if h == last: break
            last = h
        cards = pg.evaluate("""() => [...document.querySelectorAll('div[role="feed"] > div')].map(c => {
            const a = c.querySelector('a[href*="/maps/place/"]'); if (!a) return null;
            const r = c.querySelector('span[role="img"][aria-label*="star"]');
            const w = c.querySelector('a[data-value="Website"]');
            const t = c.innerText || '';
            const ph = (t.match(/\\(?\\d{3}\\)?[ .-]\\d{3}[ .-]\\d{4}/) || [''])[0];
            return {name: a.getAttribute('aria-label'), maps: a.href, stars: r ? r.getAttribute('aria-label') : '', website: w ? w.href : '', phone: ph, text: t.slice(0, 300)};
        }).filter(Boolean)""")
        out = []
        for c in cards:
            if not c["website"]: continue
            d = urllib.parse.urlparse(c["website"]).netloc.lower().removeprefix("www.")
            if not d or any(s in d for s in CHAINS): continue
            m = re.search(r"([\d.]+) stars?(?: ([\d,]+) review)?", c["stars"] or "")
            lines = [x.strip() for x in (c["text"] or "").split("\n") if x.strip()]
            addr = next((x.split("·")[-1].strip() for x in lines if "·" in x and re.search(r"\d", x.split("·")[-1])), "")
            out.append(dict(name=c["name"], website=c["website"], domain=d, phone=c["phone"], city=city, niche=niche, source="maps-rich", address=addr,
                            rating=float(m.group(1)) if m else None, reviews=int(m.group(2).replace(",", "")) if m and m.group(2) else None, maps=c["maps"], email=""))
        b.close()
    return out


def enrich_reviews(leads, max_pages=12):
    """The results list hides review COUNTS; a place page shows "(161 reviews)". Only for the final top leads."""
    todo = [L for L in leads if L.get("maps") and not L.get("reviews")][:max_pages]
    if not todo: return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US")
        for L in todo:
            try:
                pg.goto(L["maps"], timeout=12000, wait_until="domcontentloaded"); pg.wait_for_timeout(1000)
                t = pg.inner_text("body")
                m = re.search(r"(\d\.\d)\s*\(([\d,]+)\)", t) or re.search(r"([\d,]+) reviews?", t)
                if m:
                    g = m.groups()
                    L["reviews"] = int(g[-1].replace(",", ""))
                    if len(g) == 2 and not L.get("rating"): L["rating"] = float(g[0])
            except Exception: pass
        b.close()
    log("review counts fetched for %d leads" % sum(1 for L in todo if L.get("reviews")))


# ---------- desk ----------
def build_desk(leads):
    def esc(x): return html.escape(str(x or ""))
    rows = ""
    for L in leads:
        probs = "".join("<li><b>%s</b> %s</li>" % (esc(k), esc(e)) for k, _, e in L["problems"]) or "<li>none proven</li>"
        o = L.get("owner") or {}
        who = ("%s %s" % (o.get("owner_first", ""), o.get("owner_last", ""))).strip()
        em = o.get("best_email") or L.get("email") or ""
        basis = o.get("email_basis", "")
        st = "found on their site" if basis.startswith("found-on-site") else "pattern guess, may bounce" if o.get("best_email") else "business inbox"
        fb = L.get("email") if (o.get("best_email") and L.get("email") and L["email"] != o.get("best_email")) else ""
        st += (" · fallback: %s" % fb) if fb else ""
        parts = ", ".join("%s %+d" % (k, v) for k, v in L["parts"].items())
        prompt = ("Build a preview for %s (slug: %s; %s, %s%s). Verified problems: %s. Do the work yourself, no subagents."
                  % (L["domain"], re.sub(r"[^a-z0-9]", "", L["domain"].split(".")[0]), L.get("niche", ""), L.get("city", ""),
                     "; owner %s <%s>" % (who, em) if who else "", "; ".join(e for _, _, e in L["problems"])))
        rows += f"""<tr><td class=sc title="{esc(parts)}">{L['score']}</td>
<td>{('<span style="background:#1f8a4c;color:#fff;border-radius:6px;padding:2px 7px;font-size:11px;font-weight:800">REPLIED before (last cold email %s): personal touch only, check with Garbo first (no double-touch)</span><br>' % esc(L.get('last_touch'))) if L.get('replied') else ''}<b>{esc(L.get('name') or L['domain'])}</b><br><a href="https://{esc(L['domain'])}" target=_blank>{esc(L['domain'])}</a><br><small>{esc(L.get('niche',''))} · {esc(L.get('city',''))}{(' · %s★ %s reviews' % (L['rating'], L['reviews'])) if L.get('reviews') else ''}{(' · %d yrs' % L['years']) if L.get('years') else ''}</small></td>
<td>{esc(who) or '<i>no name</i>'}<br><small>{esc(em)}<br>{esc(st)}</small><br><small>{esc(L.get('phone',''))}</small></td>
<td><ul>{probs}</ul></td>
<td><button onclick="cp(this,{json.dumps(prompt)})">Copy build prompt</button><br><button onclick="cp(this,'python3 ~/webblaze/prospecting/leadfinder.py sent {esc(L['domain'])}')">Copy 'mark sent'</button></td></tr>"""
    open(DESK, "w").write(f"""<!doctype html><html><head><meta charset=utf-8><title>Lead desk</title><style>
body{{font-family:-apple-system,system-ui,sans-serif;background:#f4f6f8;margin:0;padding:24px;color:#1d2733}}h1{{margin:0 0 4px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.06);margin-top:16px}}
th,td{{padding:10px 12px;text-align:left;vertical-align:top;border-bottom:1px solid #eef1f4;font-size:14px}}th{{background:#16130F;color:#fff;font-size:12px;letter-spacing:.04em}}
td.sc{{font-size:22px;font-weight:800;color:#F7551F;cursor:help}}ul{{margin:0;padding-left:16px}}li{{margin:2px 0}}small{{color:#5b6670}}
button{{background:#F7551F;color:#fff;border:0;border-radius:8px;padding:7px 10px;font-weight:700;font-size:12px;cursor:pointer;margin:2px 0}}button.ok{{background:#1f8a4c}}
</style></head><body><h1>Lead desk</h1><small>{len(leads)} ranked leads · built {time.strftime('%b %d %H:%M')} · hover a score for the breakdown · every problem is verified on their live site</small>
<table><tr><th>Score</th><th>Business</th><th>Owner / email</th><th>Proven problems</th><th>Actions</th></tr>{rows}</table>
<script>function cp(b,t){{navigator.clipboard.writeText(t);b.textContent='Copied';b.classList.add('ok')}}</script></body></html>""")


# ---------- contact history (head 12-07, task 1207-182339) ----------
def contact_history():
    """Who got a cold email in the last CONTACT_DAYS days, and who replied. Offline only (Instantly API is 402 since 12-03):
    - Instantly: the 11-30 final export (last-contact date) + seo/instantly_loaded.json leads that were deleted before the
      export, and the 4,000 finished leads deleted 11-27 (suppression_deleted.txt). No dates kept for those; all
      Instantly sending ran 09-07..11-30, so they count as inside the window.
    - Gmail sequencer: sequence/leads.json step dates.
    - Replied: Instantly human-reply threads (not 'negative'; opt-outs are on the blocklist anyway), sequencer status
      replied/booked, and every address in LEAD-STATUS.md (warm leads are always 'replied').
    Returns {"em": {email: date}, "dom": {domain: date}, "rem": set, "rdom": set}. Raises if a source is missing."""
    import sequence as SQ
    csv.field_size_limit(10**9)
    cutoff = datetime.fromtimestamp(time.time() - CONTACT_DAYS * 86400).strftime("%Y-%m-%d")
    em, dom, rem, rdom, dead = {}, {}, set(), set(), set()
    def dkey(e, d=""):
        e = (e or "").strip().lower(); out = []
        if "@" in e: out.append(e.split("@")[-1])
        if d: out.append(SQ._host(d))
        return e if "@" in e else "", [x for x in out if x and "." in x and x not in SQ._FREE_ALL]
    def add(e, d, when):
        e, ds = dkey(e, d)
        if e: em[e] = max(em.get(e, ""), when)
        for x in ds: dom[x] = max(dom.get(x, ""), when)
    def addr(e, d=""):
        e, ds = dkey(e, d)
        if e: rem.add(e)
        rdom.update(ds)
    with open(SQ.INSTANTLY_CSV, encoding="utf-8", errors="ignore") as f:
        rows = list(csv.DictReader(f))
    in_csv = {(r.get("email") or "").strip().lower() for r in rows}
    for r in rows:
        t = (r.get("timestamp_last_contact") or "")[:10]
        if t >= cutoff: add(r.get("email"), r.get("company_domain") or r.get("website"), t)
    for e in json.load(open(SQ.INSTANTLY_LOADED)):
        if e.strip().lower() not in in_csv: add(e, "", "2026-11-30")
    sup = os.path.join(os.path.dirname(SQ.INSTANTLY_CSV), "suppression_deleted.txt")   # 4,000 finished leads deleted 11-27
    for e in open(sup).read().split():
        if "@" in e and not e.endswith(".invalid"): add(e, "", "2026-11-27")
    db = SQ.jload(SQ.DB, None)
    if db is None: raise RuntimeError("sequencer DB missing: %s" % SQ.DB)
    for x in db:
        t = max((s.get("sent_at") or "")[:10] for s in x.get("steps") or [{}])
        if t and t >= cutoff:
            for e in (x.get("to"), x.get("fallback")): add(e, x.get("domain"), t)
            add("", x.get("domain"), t)
        if x.get("status") in ("replied", "booked"):
            addr(x.get("to"), x.get("domain")); addr(x.get("fallback"))
        if x.get("status") in ("bounced", "optout"): dead.add(SQ._host(x.get("domain")))   # never flag these as 'replied'
    thr = os.path.join(os.path.dirname(SQ.INSTANTLY_CSV), "threads_with_human_replies.jsonl")
    for line in open(thr):
        t = json.loads(line)
        if t.get("classified") == "negative": continue
        for m in t.get("messages", []): addr(m.get("lead"))
    for e in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", open(os.path.join(HERE, "LEAD-STATUS.md")).read()):
        if not e.lower().endswith(("webblaze.io", "appwebblaze.com")): addr(e)
    if len(em) < 1000: raise RuntimeError("contact history looks empty (%d emails)" % len(em))
    return {"em": em, "dom": dom, "rem": rem, "rdom": rdom - dead, "dead": dead}


def touched(ch, domain, *emails):
    """(last_contact_date, replied) if this business was cold-emailed in the window, else None.
    Warm leads (replied anywhere) also return a hit, so they always carry the REPLIED flag."""
    import sequence as SQ
    es = [p.strip().lower() for v in emails for p in re.split(r"[\s,;]+", v or "") if "@" in p]
    ds = [SQ._host(domain)] + [e.split("@")[-1] for e in es]
    ds = [d for d in ds if d and d not in SQ._FREE_ALL]
    when = max([ch["em"].get(e, "") for e in es] + [ch["dom"].get(d, "") for d in ds] + [""])
    site = SQ._host(domain)   # replied = THIS business answered: its own domain, or an address on its own domain / a freemail.
    # A shared platform inbox (support@webador.com sits on dozens of sites) must not flag every site as replied.
    replied = site in ch["rdom"] or any(e in ch["rem"] and e.split("@")[-1] in (site, *SQ._FREE_ALL) for e in es)
    if site in ch["dead"]: replied = False
    return (when or "?", replied) if (when or replied) else None


# Head 1222-200153-4117 (Hermes): the desk held leads the sender will never email (12-22: 33 of 80 Instantly-contacted,
# 9 failing the email gate), so Sindri found 2 buildable of 80. These two checks now run BEFORE the --limit cut, with the
# sender's OWN functions (sequence.instantly_hit / pick_to / bad_email / email_gate, same order as scripts/nextq.py), so no
# gate is changed or loosened. Pinned previews and REPLIED leads are exempt (unchanged behaviour). A DNS answer ending
# 'retry next run' never drops a lead (12-11 lesson). The sender's mx_gate_skips.json log is not written from here.
def desk_gate_why(L):
    """'' = the sender could email this lead (or the check can't tell yet); else why it can't."""
    import sequence as sq
    o = L.get("owner") or {}; to, fb = sq.pick_to(o, L)
    hit = sq.instantly_hit(L["domain"], to, fb, L.get("email"), o.get("best_email"))
    if hit: return "instantly: " + hit
    if not to: return ""                          # no usable address: not part of this rule, unchanged
    keep_log, sq.mx_skip_log = sq.mx_skip_log, (lambda *a, **k: None)
    try:
        if fb and (sq.bad_email(L, fb) or sq.email_gate(fb, L)): fb = ""
        why = sq.bad_email(L, to) or sq.email_gate(to, L)
    finally: sq.mx_skip_log = keep_log
    if why and not fb and not why.endswith("retry next run"): return "email gate: " + why
    return ""


def pick_to_safe(o, L):
    import sequence as sq
    return sq.pick_to(o or {}, L)


def verify_site_leads(final, limit, pinned, save=True):
    """Head 12-08 (1208-104945-5647): a hand check failed 22 of 35 SITE leads (wrong state/region, 'slow' = one cold hit,
    'broken images' fine in a browser). Walk the ranked list best-first through site_verify (one headless Chromium,
    verdicts cached in leadfinder/site_verify.json, which sequence.queue() also reads) until `limit` leads pass.
    Keeps pass/call leads with only the claims that held up; hold/drop leads leave the list."""
    import site_verify
    kept, out = [], {}
    with site_verify.Verifier(save=save) as v:   # save=False: dry run --verify reads the cache but writes no verdicts
        for L in final:
            if len(kept) >= limit and L["domain"] not in pinned: continue
            if L.get("replied"): kept.append(L); continue     # warm lead: on the desk for Zayden's personal touch, never cold-emailed
            r = v.check(L)
            if r["verdict"] in ("pass", "call"):
                K = dict(L, problems=r["problems"], verify=r["verdict"])
                why = "" if L["domain"] in pinned else desk_gate_why(K)   # 4117: email gate on the claims that held up
                if why:
                    out["desk gate"] = out.get("desk gate", 0) + 1; log("  desk gate %s: %s" % (L["domain"], why[:110])); continue
                kept.append(K)
            else:
                out[r["verdict"]] = out.get(r["verdict"], 0) + 1
                log("  site_verify %s %s: %s" % (r["verdict"], L["domain"], r["why"][:110]))
    log("site_verify: %d checked -> %d kept, %s" % (len(kept) + sum(out.values()), len(kept), ", ".join("%s %d" % kv for kv in sorted(out.items())) or "none out"))
    return kept


# Head 1208-145054-5bb0: 37 of the 1,498 audited leads were dropped as "no email" though 20 of them PRINT an address on
# their own pages (contact/about), which the owner crawl already reads. The Maps sheet just had no email column for them.
# Use that printed address. Order: personal-looking on their own domain > role inbox on their own domain > a freemail whose
# name spells the business (taxprotech7@gmail.com on taxprotechcorp.com). sequence.email_gate still applies in full
# (role inbox on a neglected site -> call list, MX, bounce history), and bad_email() still rejects designer/font/shared ones.
JUNK_LOCAL = re.compile(r"(press|example|test|user|name|email|your(name|email)?|wordpress|wp|no-?reply|donotreply|privacy|legal|"
                        r"abuse|postmaster|webmaster|hostmaster|jobs|careers|hr|resume|recruit\w*|unsubscribe|filler|sample|demo)\d*")
ROLE_LOCAL_LF = re.compile(r"(info|contact|contactus|office|admin|hello|sales|support|team|mail|frontdesk|front|service|services|"
                           r"quotes?|reception|appointments?|billing|help|inquir(y|ies)|enquir(y|ies)|marketing|accounting|"
                           r"orders|customerservice|general|booking|bookings)\d*")
def clean_email(e):
    e = html.unescape(urllib.parse.unquote(e or "")).lower()
    e = re.sub(r"[\u200b-\u200f\ufeff\u2060\\\\]|&quot;|^mailto:", "", e).strip(" .,;:'\"<>()[]")
    if re.match(r"(moc|ten|gro|ude|vog)\.[a-z0-9.-]+@[a-z0-9._%+-]+$", e): e = e[::-1]   # be31: anti-spam reversed text (CSS rtl) 'moc.x@ofni'
    m = re.match(r"[a-z0-9][a-z0-9._%+-]{0,62}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", e)
    if not m or not m.group(0).isascii(): return ""
    e = m.group(0)
    if e.split(".")[-1] in ("png", "jpg", "jpeg", "gif", "webp", "svg", "css", "js"): return ""
    return e
def email_is_theirs(domain, e):
    """be31: same rule as sequence.pick_to's ours(): a freemail, or the address domain starts like the business domain.
    Pool rows often carry a template/placeholder address (team@keen.io on 180 domains, usuario@dominio.com)."""
    e = (e or "").strip().lower()
    if "@" not in e: return False
    d = e.split("@")[-1]; lab = re.sub(r"[^a-z0-9]", "", domain.lower().removeprefix("www.").split(".")[0]); dl = re.sub(r"[^a-z0-9]", "", d.split(".")[0])
    return d in FREEMAIL or dl[:5] == lab[:5]
def site_contact_email(domain, site_emails):
    """(best, all_ok): the business's own address printed on its pages, or ('', [])."""
    me = domain.lower().removeprefix("www."); lab = re.sub(r"[^a-z0-9]", "", me.split(".")[0])
    if me.count(".") >= 2 and not re.search(r"\.(co|com|net|org)\.[a-z]{2}$", me): return "", []   # subdomain lead (aribooking.utilitymobileapps.com = an app vendor page): no fallback
    own, role, free = [], [], []
    for raw in site_emails or []:
        e = clean_email(raw)
        if not e: continue
        loc, dom = e.split("@", 1)
        if JUNK_LOCAL.fullmatch(loc): continue
        dl = re.sub(r"[^a-z0-9]", "", dom.split(".")[0])
        if dom == me or me.endswith("." + dom) or dom.endswith("." + me) or (dom not in FREEMAIL and len(lab) >= 5 and dl[:5] == lab[:5]):
            (role if ROLE_LOCAL_LF.fullmatch(loc) else own).append(e)
        elif dom in FREEMAIL:
            ll = re.sub(r"[^a-z0-9]", "", loc)
            if len(lab) >= 5 and len(ll) >= 5 and (ll[:6] == lab[:6] or lab in ll or ll in lab): free.append(e)
    ok = list(dict.fromkeys(own + role + free))
    return (ok[0] if ok else ""), ok


# ---------- main flows ----------
DESK_RECHECK = 30   # head 1210-120352-b022: cached desk leads re-audited per run (~81 on the desk -> whole desk every ~3 days, < a week)
def refresh_desk_claims(deep_cache, n=DESK_RECHECK):
    """Head 1210-120352-b022 (DESK STALE CLAIMS): desk audits were cached forever, so a fixed site kept its old claim (12-10:
    southfloridaautorecovery 'won't load' loaded, lightchiropracticcare 'slow' was fast, captbrianpoolandspa's 2023 footer was
    updated). Each run re-audits the n oldest-audited desk leads with claim_check (same rules as the send-time step-0 check):
      ok / gone / none -> today's full audit replaces the cache entry (stamped 'audited'); this same rank run then re-scores it
                          and site_verify re-checks any changed claim set in a browser. A gone headline usually drops the lead off
                          the desk (no real problem left); a never-emailed desk lead is NOT put on the call list.
      unverified       -> old entry kept, the failed date is noted, it stays oldest so it is first in line next run.
    Warm repliers (replied) are skipped. Writes only into deep_cache (saved by rank, not in --dry-run)."""
    import claim_check
    desk = [L for L in jload(LEADS, []) if L["domain"] in deep_cache and not L.get("replied")]
    desk.sort(key=lambda L: deep_cache[L["domain"]].get("audited", ""))     # never stamped = oldest
    todo = desk[:n]
    if not todo: return
    log("desk claim re-check: %d of %d cached desk leads (oldest-audited first)" % (len(todo), len(desk)))
    stamp = datetime.now().isoformat(timespec="seconds"); tally = {}
    with ThreadPoolExecutor(8) as ex:
        for L, r in zip(todo, ex.map(lambda L: claim_check.check(L["domain"], L.get("problems") or [], audit_none=True), todo)):
            d, v = L["domain"], r["verdict"]; tally[v] = tally.get(v, 0) + 1
            if v == "unverified":
                e = deep_cache[d]; e["claim_unverified"] = sorted(set(e.get("claim_unverified", []) + [stamp[:10]]))
                log("  CLAIM UNVERIFIED %s: %s (cache kept, first in line next run)" % (d, r["why"][:90])); continue
            fresh = dict(r["fresh"], audited=stamp)
            if "facts" not in fresh and "facts" in deep_cache[d]: fresh["facts"] = deep_cache[d]["facts"]
            deep_cache[d] = fresh
            if v == "gone": log("  CLAIM GONE %s: %s (fresh audit: %s)" % (d, r["why"][:90], ",".join(k for k, _, _ in fresh.get("problems", [])) or "no problems"))
            elif r["dropped"]: log("  CLAIM DROPPED %s: %s still true, %s gone" % (d, r["headline"], ",".join(r["dropped"])))
    log("desk claim re-check: %s" % ", ".join("%s %d" % kv for kv in sorted(tally.items())))


def rank(args, only=None):
    P = pool(); sent, desk, previews, bl = exclusions(); pinned = approved_previews()
    cache = site_audit.load_cache(); deep_cache = jload(DEEP, {})
    if only is None: refresh_desk_claims(deep_cache)
    rows = []
    for d, r in P.items():
        if only is not None and d not in only: continue
        label = re.sub(r"[^a-z0-9]", "", d.split(".")[0])
        if d in sent or d in bl or d in desk: continue
        if d not in pinned and (label in previews or any(len(pv) >= 6 and label.startswith(pv) for pv in previews)): continue
        if (r.get("email") or "").lower() in bl: continue
        if args.niche and args.niche.lower() not in (r.get("niche") or "").lower(): continue
        if args.city and args.city.lower() not in (r.get("city") or "").lower(): continue
        rows.append(r)
    log("pool %d -> eligible %d" % (len(P), len(rows)))
    # Head 12-07 (task 1207-182339): leads that got a cold email in the last 90 days (Instantly or Gmail sequencer) are OFF
    # the desk. Exception: anyone who replied stays, flagged "REPLIED", so Zayden can do a personal touch.
    ch = contact_history()   # raises if the data is missing: never build the desk blind
    keep, n_out, n_rep = [], 0, 0
    for r in rows:
        hit = touched(ch, r["domain"], r.get("email"))
        if hit and not hit[1]: n_out += 1; continue
        if hit: r = dict(r, replied=hit[1], last_touch=hit[0]); n_rep += 1
        keep.append(r)
    rows = keep; live_pins = pinned & {r["domain"] for r in rows}   # OK'd previews still eligible after every gate so far
    log("contacted in last %d days (Instantly + sequencer): %d dropped, %d kept as REPLIED -> eligible %d" % (CONTACT_DAYS, n_out, n_rep, len(rows)))
    rows.sort(key=lambda r: -prelim(r, cache))
    top = rows[: args.deep] if only is None else rows
    top += [r for r in rows[args.deep:] if r["domain"] in pinned] if only is None else []   # OK'd previews always get audited
    if only is None and getattr(args, "deep_extra", 0):
        # Head 1208-145054-5bb0: only the top --deep (1500) of ~6,600 eligible sites were ever audited, so a broken site ranked
        # #1,501 by the cheap pre-score was never seen. Now: every eligible site already in the audit cache is ranked (free),
        # and each run audits up to --deep-extra MORE uncached ones (pre-score order, chains/junk with pre-score <= 0 skipped).
        # Same audit, same gates, same verify; the desk still takes the best scores first. Whole pool covered in ~6 runs.
        seen = {r["domain"] for r in top}; rest = [r for r in rows[args.deep:] if r["domain"] not in seen and prelim(r, cache) > 0]
        cached = [r for r in rest if r["domain"] in deep_cache and not args.refresh]
        fresh = [r for r in rest if r["domain"] not in deep_cache][: args.deep_extra]
        top += cached + fresh
        log("beyond the top %d: %d already audited + %d new audits this run (%d left for later runs)" % (
            args.deep, len(cached), len(fresh), sum(1 for r in rest if r["domain"] not in deep_cache) - len(fresh)))
    todo = [r["domain"] for r in top if r["domain"] not in deep_cache or args.refresh]
    log("deep-auditing %d sites (%d cached)" % (len(todo), len(top) - len(todo)))
    def timed(d):
        t = time.time(); r = deep_audit(d); dt = time.time() - t; r["audited"] = datetime.now().isoformat(timespec="seconds")
        if dt > 20: log("  slow audit %.0fs %s" % (dt, d))
        return r
    offline = set()   # 12-23: audited while the Mac was asleep/offline (1,195 sites got cached as 'down' for good on 12-21 + 12-23)
    with ThreadPoolExecutor(16) as ex:
        for i, (d, res) in enumerate(zip(todo, ex.map(timed, todo)), 1):
            if res.get("offline"): offline.add(d); continue      # not cached = audited again next run
            deep_cache[d] = res
            if i % 25 == 0: log("  audited %d/%d" % (i, len(todo)))
    if offline:
        log("OFFLINE: %d of %d audits had no network on this Mac: not cached, retried next run" % (len(offline), len(todo)))
        top = [r for r in top if r["domain"] not in offline]     # before ensure_facts, which would cache an empty 'no problems' row
    ensure_facts(top, deep_cache)
    if not DRY: jsave(DEEP, deep_cache)
    top = [resolve(r, deep_cache.get(r["domain"])) for r in top]
    keep = []
    for r in top:   # head 1208-123509-7d3f: software/SaaS vendors (betterpt.com = healthcare software labeled 'chiropractor') never reach the desk
        why = lead_facts.software_vendor((deep_cache.get(r["domain"]) or {}).get("facts"))
        if why: log("  dropped %s (%s): %s" % (r["domain"], r.get("niche") or "-", why)); continue
        keep.append(r)
    log("software-vendor guard: %d dropped -> %d left" % (len(top) - len(keep), len(keep))); top = keep
    from sequence import law_hold   # head 1208-125136-595b: law leads stay on hold, so they never take a desk/--limit slot
    keep = [r for r in top if not law_hold(dict(r, title=(deep_cache.get(r["domain"]) or {}).get("title", "")))]
    log("law hold: %d dropped -> %d left" % (len(top) - len(keep), len(keep))); top = keep
    scored = []
    for r in top:
        dp = deep_cache.get(r["domain"], {})
        s, parts = score(r, dp, None, False)
        scored.append((s, r, dp, parts))
    scored.sort(key=lambda x: -x[0])
    from sequence import instantly_hit   # 4117: Instantly-contacted leads (any date) never take a desk or owner-crawl slot
    ih_out = {x[1]["domain"] for x in scored if x[0] > 0 and x[1]["domain"] not in pinned and not x[1].get("replied") and instantly_hit(x[1]["domain"], x[1].get("email"))}
    scored = [x for x in scored if x[1]["domain"] not in ih_out]
    log("desk gate: %d Instantly-contacted leads dropped before the cut" % len(ih_out))
    pick = [x for x in scored if x[0] > 0][: args.limit * (2 if args.owners else 1)]
    pick += [x for x in scored if x[0] > 0 and x[1]["domain"] in pinned and x not in pick]   # OK'd previews ride past the cut
    owners = find_owners([x[1] for x in pick]) if args.owners and pick else {}
    final = []
    for s, r, dp, parts in pick:
        o = owner_fix(r["domain"], owners.get(r["domain"]))
        if o and SITE_EMAILS and not email_is_theirs(r["domain"], r.get("email")):   # be31: also when the Maps email is someone else's (placeholder)   # 5bb0: no email in the Maps data -> the one printed on their site
            best, ok = site_contact_email(r["domain"], o.get("site_emails"))
            if best: r = dict(r, email=best, other_emails=ok[1:4], email_source="printed on their site (owner crawl)")
        if o: r = resolve(r, dp, o)   # registry name/address join the evidence
        ce = set(dp.get("credit_emails") or [])   # 12-08 wb-7: an address in a 'website by' credit is the designer's, never the lead's
        if ce and (r.get("email") or "").strip().lower() in ce:
            log("  %s: dropped designer-credit email %s" % (r["domain"], r["email"])); r = dict(r, email="", email_source="designer credit dropped")
        if ce and o and (o.get("best_email") or "").strip().lower() in ce:
            log("  %s: dropped designer-credit owner email %s" % (r["domain"], o["best_email"])); o = dict(o, best_email="")
        if o:
            hit = touched(ch, r["domain"], r.get("email"), o.get("best_email"))   # owner address can be a freemail we already emailed
            if hit and not hit[1]: log("  dropped %s: owner email already cold-emailed %s" % (r["domain"], hit[0])); continue
            if hit: r = dict(r, replied=True, last_touch=hit[0])
            r = {**r, "years": o.get("years") or r.get("years")}
            s, parts = score(r, dp, o, False)
        F = dict(r, score=s, parts=parts, problems=dp.get("problems", []), title=dp.get("title", ""), owner=o)
        if r["domain"] not in pinned and not r.get("replied"):   # 4117: owner address already in Instantly -> off before the cut
            ih = instantly_hit(r["domain"], *pick_to_safe(o, F), r.get("email"), (o or {}).get("best_email"))
            if ih: log("  desk gate %s: instantly: %s" % (r["domain"], ih)); continue
        final.append(F)
    final.sort(key=lambda x: -x["score"])
    if not DRY or getattr(args, "verify", False): final = verify_site_leads(final, args.limit, pinned, save=not DRY)   # head 12-08 (1208-104945-5647)
    else: final = [L for L in final if L["domain"] in pinned or L.get("replied") or not desk_gate_why(L)]   # 4117 (unverified dry run)
    final = final[: args.limit] + [L for L in final[args.limit:] if L["domain"] in pinned]   # pinned previews survive the --limit cut
    for L in final:
        if L["domain"] in pinned: L["preview_ok"] = True
    miss = live_pins - {L["domain"] for L in final}
    if miss: log("approved previews NOT in leads (a gate dropped them): %s" % ", ".join(sorted(miss)))
    try:
        if args.reviews: enrich_reviews(final)
        for L in final: L["score"], L["parts"] = score(L, deep_cache.get(L["domain"], {}), L.get("owner"), False)
        final.sort(key=lambda x: -x["score"])
    except Exception as e: log("review enrichment skipped (%s)" % str(e)[:60])
    if DRY: log("DRY RUN: nothing written (leads.json, desk, caches untouched)")
    else: jsave(LEADS, final); build_desk(final)
    for L in final:
        o = L.get("owner") or {}
        print("%3d %s %-34s %-26s %s %s | %s" % (L["score"], "REPLIED" if L.get("replied") else "       ", L["domain"][:34], (L.get("niche") or "")[:26], (o.get("owner_first") or "-"), o.get("best_email") or L.get("email") or "", "; ".join(e for _, _, e in L["problems"])[:90]))
    log("%s %s (%d leads)" % ("would write" if DRY else "wrote", DESK, len(final)))
    return final


def need_internet(tries=4, wait=15):
    """Gate before a rank/find: nothing is read or written until it returns. A stale desk beats one built offline.
    By hand: ~45s of tries, then exit (head 1223-221546-2bf6). Scheduled (launchd puts the job's label in XPC_SERVICE_NAME): keeps
    trying hourly until 20:00 ET. No real run starts 09:00-10:45 ET (sends) or while another one runs (head 1231-155224-4e44)."""
    import claim_check, fcntl
    from zoneinfo import ZoneInfo
    sched, told = os.environ.get("XPC_SERVICE_NAME") == "com.webblaze.leadfinder", set()
    et = lambda: datetime.fromtimestamp(time.time(), ZoneInfo("America/New_York"))   # the Mac's own clock may be in Europe
    def tell(m):
        if m not in told: told.add(m); log(m)
    def nap(secs):   # wall clock: a plain sleep stands still while the Mac is asleep
        end = time.time() + secs
        while time.time() < end: time.sleep(max(0.05, min(60, end - time.time())))
    day0 = et().date()
    while True:
        for i in range(tries):
            online = claim_check.net_ok()
            if online: break
            if i < tries - 1: time.sleep(wait)
        t = et(); mins = t.hour * 60 + t.minute
        if sched and (mins >= 20 * 60 or (t.date() != day0 and mins < 6 * 60)):   # past midnight: the next 06:00 run takes over
            log("%s by 20:00 ET: run skipped, desk + caches left as they were" % ("NO INTERNET" if not online else "could not start")); sys.exit(0)
        if not online:
            if not sched: log("NO INTERNET at start: run skipped, desk + caches left as they were"); sys.exit(0)
            tell("NO INTERNET at start: nothing touched, trying again every hour until 20:00 ET"); nap(min(3600, (20 * 60 - mins) * 60)); continue
        if DRY: return   # writes nothing
        if 9 * 60 <= mins < 10 * 60 + 45:
            if not sched: log("sends run 09:00-10:45 ET: not started, run it again after 10:45 ET"); sys.exit(0)
            tell("sends run 09:00-10:45 ET: waiting until 10:45 ET"); nap((10 * 60 + 45 - mins) * 60 - t.second); continue
        f = open("/tmp/leadfinder-rank.lock", "a")
        try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            if not sched: log("another rank/find is running: not started"); sys.exit(0)
            tell("another rank/find is running: waiting for it to finish"); nap(300); continue
        need_internet.lock = f   # held until this process ends
        if told: log("starting now")
        return


def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    for name in ("rank", "find"):
        s = sub.add_parser(name)
        if name == "find": s.add_argument("niche"); s.add_argument("city")
        s.add_argument("--limit", type=int, default=30); s.add_argument("--deep", type=int, default=300)
        s.add_argument("--niche", default="" if name == "rank" else None, dest="niche" if name == "rank" else "niche_filter")
        s.add_argument("--city", default="" if name == "rank" else None, dest="city" if name == "rank" else "city_filter")
        s.add_argument("--owners", action="store_true"); s.add_argument("--refresh", action="store_true")
        s.add_argument("--deep-extra", type=int, default=800, dest="deep_extra", help="audit up to N more uncached sites beyond --deep each run (5bb0)")
        s.add_argument("--no-site-emails", action="store_true", help="don't fall back to addresses printed on the site (5bb0)")
        s.add_argument("--reviews", action="store_true", help="open Google Maps place pages for review counts (slow, can be throttled)")
        s.add_argument("--dry-run", action="store_true", help="rank and print, but write nothing (no leads.json, desk or cache saves)")
        s.add_argument("--verify", action="store_true", help="with --dry-run: also browser-verify the picks (verdicts not saved)")
    sub.add_parser("desk"); sub.add_parser("sent").add_argument("domain")
    a = ap.parse_args()
    global DRY, SITE_EMAILS; DRY = bool(getattr(a, "dry_run", False)); SITE_EMAILS = not getattr(a, "no_site_emails", False)
    if a.cmd == "desk":
        build_desk(jload(LEADS, [])); subprocess.run(["open", "-a", "Google Chrome", DESK]); return
    if a.cmd == "sent":
        s = set(jload(SENT, [])); s.add(a.domain.lower()); jsave(SENT, sorted(s)); print("marked sent:", a.domain); return
    need_internet()   # rank + find only
    if a.cmd == "find":
        log("scraping Google Maps: %s %s" % (a.niche, a.city))
        found = scrape_rich(a.niche, a.city)
        extra = {r["domain"]: r for r in jload(EXTRA, [])}
        for r in found: extra[r["domain"]] = {**extra.get(r["domain"], {}), **r}
        if not DRY: jsave(EXTRA, list(extra.values()))
        log("found %d businesses with websites (%d with review counts)" % (len(found), sum(1 for r in found if r.get("reviews"))))
        a.niche, a.city = "", ""
        rank(a, only={r["domain"] for r in found})
        return
    rank(a)  # no auto-open tab (runs from launchd)


if __name__ == "__main__":
    main()
