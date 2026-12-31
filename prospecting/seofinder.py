#!/usr/bin/env python3
"""
SEO track: businesses with a GOOD website that aren't getting found. Pitch = Google Maps / SEO ($500+/mo), not a new site.

  python3 seofinder.py run [--groups 12] [--owners]   pick niche+city groups -> one Google Maps search each -> where every business ranks
                                                       -> keep good-site businesses NOT in the top 3 -> top-3 competitor names + review counts
                                                       -> (optional) owner names/emails -> seo/leads.json + seo/desk.html
  python3 seofinder.py rematch [--dry-run] [--out f]  match pool businesses added after their group was searched against the saved
                                                       search (no new searches); rank is re-pulled live before sending
  python3 seofinder.py desk

Proof is exact and checkable: "when I searched '<niche> <city>' on Google Maps you came up #N, below A, B and C".
Maps rank depends on where the searcher is; we always quote the exact search we ran and the date.
"""
import argparse, collections, html, json, os, re, subprocess, sys, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import leadfinder as lf, site_audit
sys.path.insert(0, os.path.join(HERE, "seo")); import maps_rank, geo_gate, chain_rules
OUT = os.path.join(HERE, "seo"); os.makedirs(OUT, exist_ok=True)
MAPS = os.path.join(OUT, "maps_cache.json"); LEADS = os.path.join(OUT, "leads.json"); DESK = os.path.join(OUT, "desk.html")
DONE_GROUPS = os.path.join(OUT, "groups_done.json"); GEO_DROPPED = os.path.join(OUT, "geo_dropped.json")
MAX_POS = 20   # same bar as seo_instantly.ok_lead
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def good_site(a):
    return a.get("ok") and a.get("https") is True and a.get("mobile") is True and not (a.get("year") and a["year"] < lf.YEAR - 1) and (a.get("secs") or 9) < 4


# 2026-11-04: the original 84 cities x 26 niches were 99.7% searched -> expand (still South Florida, so the
# "helps South Florida businesses" email line stays true). High-ticket niches = bigger SEO budgets.
EXTRA_CITIES = ["West Palm Beach FL", "Lake Worth FL", "North Palm Beach FL", "Tequesta FL", "Stuart FL", "Port St. Lucie FL",
                "Fort Pierce FL", "Vero Beach FL", "Naples FL", "Marco Island FL", "Bonita Springs FL", "Estero FL",
                "Fort Myers FL", "Cape Coral FL", "Key West FL", "Key Largo FL"]
EXTRA_NICHES = ["personal injury attorney", "criminal defense attorney", "estate planning attorney", "real estate attorney",
                "med spa", "orthodontist", "cosmetic dentist", "veterinarian", "physical therapist", "dermatologist",
                "cpa firm", "mortgage broker", "impact window installer", "kitchen remodeling", "bathroom remodeling",
                "general contractor", "water damage restoration", "mold remediation", "solar installer", "pool builder",
                "landscaping company", "locksmith", "appliance repair", "painting contractor", "pressure washing"]
# 2026-11-16 (Cornifer): pool exhausted (51 niches x 100 cities ~all searched, a 24-group run yielded 3 leads).
# Wave 2: high-ticket, review-driven, SFL-fit niches NOT yet searched — each adds ~100 fresh groups.
EXTRA_NICHES += ["plastic surgeon", "generator installation", "hurricane shutters", "foundation repair",
                 "custom home builder", "property management company", "interior designer", "title company",
                 "marine construction", "artificial turf installer", "weight loss clinic", "bankruptcy attorney",
                 "workers compensation attorney", "hearing aid center", "outdoor kitchen contractor",
                 "pool resurfacing", "financial advisor", "home care agency"]

# 2026-11-07 (Hermes targeting): pool is draining faster than it refills + Maps is our best money engine,
# so FRONT-LOAD combos most likely to produce review-driven, $500/mo-capable Maps leads. This only
# reorders seofinder's search QUEUE (we find the good leads first); it does NOT touch leadfinder's
# global money-tier used for lead scoring.
MAPS_T1 = ("med spa", "medspa", "cosmetic", "aesthetic", "dentist", "dental", "orthodont",
           "pool", "roof", "immigration attorney", "family law", "personal injury",
           "hvac", "air conditioning", "kitchen", "bath remodel", "bathroom remodel", "remodel",
           "cpa", "accountant", "tax",
           "plastic surgeon", "hurricane shutter", "generator", "custom home", "foundation repair",
           "interior design")  # review-driven + high ticket (CPA/tax 11-07 per Hermes; wave-2 niches 11-16 Cornifer)
MAPS_T2 = ("insurance", "chiropract", "financial advisor", "wealth", "landscap", "hardscape",
           "fence", "fencing", "solar", "real estate", "realtor")
MAPS_DEPRIORITIZE = ("florist", "flower", "catering", "caterer", "auto repair", "auto body",
                     "collision", "detailing", "towing")  # thin margin / low ticket — can't sustain $500/mo
AFFLUENT = ("naples", "bonita springs", "marco island", "boca raton", "aventura", "coral gables",
            "weston", "pinecrest", "palm beach", "delray")


def maps_priority(niche):
    n = (niche or "").lower()
    if any(k in n for k in MAPS_DEPRIORITIZE): return -1
    if any(k in n for k in MAPS_T1): return 2
    if any(k in n for k in MAPS_T2): return 1
    return 0


def city_affluence(city):
    return 1 if any(a in (city or "").lower() for a in AFFLUENT) else 0


def candidates():
    P = lf.pool(); cache = site_audit.load_cache(); sent, desk, previews, bl = lf.exclusions(); out = collections.defaultdict(list)
    for d, r in P.items():
        if d in sent or d in bl or d in desk or any(c in d for c in lf.CHAINS): continue
        if lf.tier(r.get("niche")) < 4 or not good_site(cache.get(d, {})): continue
        if not (r.get("niche") and r.get("city")): continue
        out[(r["niche"], r["city"])].append(r)
    # 2026-10-29: most leads come from the OTHER businesses on each Maps search, so search every niche x city we know,
    # even when no pool business there has a good site (empty group = search still runs, new businesses get checked).
    niches = {r.get("niche") for r in P.values() if r.get("niche") and lf.tier(r.get("niche")) >= 4} | set(EXTRA_NICHES)
    cities = {r.get("city") for r in P.values() if r.get("city")} | set(EXTRA_CITIES)
    for n in niches:
        for c in cities: out.setdefault((n, c), [])
    return out


def maps_search(query, max_scrolls=2, centre=None):   # 2026-10-29: we only pitch #4-#20, so the first ~20 results are enough
    """Google Maps results in order: [{pos, name, domain, rating, maps, gbp_category, place_id}]. None if Google blocks us.
    2026-12-07 (head 1207-012133): parsing moved to seo/maps_rank.py. Sponsored cards never get a position, each listing
    is counted ONCE by Google listing ID (the feed repeats cards; Alfonso Glass was #16 AND #22), and centre=(lat, lng)
    centres the map on the town. centre=None = the old no-coordinates search."""
    r = maps_rank.search(query, *(centre or (None, None)), max_scrolls=max_scrolls)
    if r["blocked"]:
        return None
    return [dict(pos=x["pos"], name=x["name"], domain=x["domain"], rating=float(x["rating"]) if x["rating"] else None,
                 maps=x["maps"], gbp_category=x["category"], place_id=x["place_id"]) for x in r["rows"]]


def review_counts(places):
    """Open place pages for a few listings to read '(123)' review counts."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", user_agent=UA)
        for pl in places:
            try:
                pg.goto(pl["maps"], timeout=15000, wait_until="domcontentloaded"); pg.wait_for_timeout(1200)
                t = pg.inner_text("body"); m = re.search(r"\d\.\d\s*\(([\d,]+)\)", t) or re.search(r"([\d,]+) reviews?", t)
                if m: pl["reviews"] = int(m.group(1).replace(",", ""))
            except Exception: pass
            time.sleep(2)
        b.close()


def far(maps_url, city):
    """Cheap pre-filter before any site check: the pin alone says 16 km+ from the town centre."""
    d = geo_gate.decide(city, maps_url)
    return d["geo_ok"] is False and d["geo_dist_km"] is not None


def geo_check(recs, save=True):
    """City-match gate (Cornifer 12-07, MAPS-WINNING-EMAIL-SPEC.md s7): open each lead's own place page (one headless
    browser), read the address (+ its review count), store the geo_* fields. Leads that fail are NOT saved to
    leads.json (so a later search of their real town can find them properly); they're logged to seo/geo_dropped.json."""
    from playwright.sync_api import sync_playwright
    keep, drop = [], []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", user_agent=UA)
        try:
            for rec in recs:
                pre = geo_gate.decide(rec["city"], rec.get("my_maps"))
                if pre["geo_ok"] is False or not rec.get("my_maps"):
                    rec.update(pre if rec.get("my_maps") else dict(pre, geo_ok=False, geo_reason="no listing URL"))
                else:
                    try:
                        addr, revs = geo_gate.read_place(pg, rec["my_maps"])
                        rec.update(geo_gate.decide(rec["city"], rec["my_maps"], address=addr, address_read=True))
                        if revs is not None: rec["my_reviews"] = revs
                    except Exception as e:
                        # fail closed (not kept), but relaunch so one browser crash doesn't fail every lead after it
                        rec.update(pre, geo_ok=False, geo_reason="page failed: %s" % str(e).split("\n")[0][:60])
                        try: b.close()
                        except Exception: pass
                        time.sleep(5); b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", user_agent=UA)
                    time.sleep(2)
                (keep if rec.get("geo_ok") is True else drop).append(rec)
        finally:
            try: b.close()
            except Exception: pass
    if drop and save:
        old = lf.jload(GEO_DROPPED, []); lf.jsave(GEO_DROPPED, old + [dict(domain=r["domain"], name=r.get("name"), query=r["query"], city=r["city"],
                 email=r.get("email"), searched=r.get("searched"), **{k: v for k, v in r.items() if k.startswith("geo_")}) for r in drop])
    lf.log("city-match gate: %d of %d new leads pass, %d dropped (wrong town) -> %s" % (len(keep), len(recs), len(drop), GEO_DROPPED))
    for r in drop[:15]: lf.log("  drop %-30s %s" % (r["domain"][:30], r.get("geo_reason")))
    return keep


PLACE_START = re.compile(r"south(ern)?(west|east)?(florida|fl)?|(palm|vero|delray|boynton|pompano|miami|deerfield)beach|west(palm(beach)?|on)|north|miami|florida|fla|naples|broward|dade|coral(springs|gables)?|"
                         r"fort(lauderdale|myers)|ft(lauderdale|myers)|boca(raton)?|stuart|jupiter|treasurecoast|gulf(coast)?|sunshine|tropical|american?|best|first|premier|elite|united|national|doral|hialeah|marco(island)?|capecoral|swfl|sofla")


# head 1230-092937-f32f: inboxes nobody who buys marketing reads. Only for printed_email(); seo_instantly.ROLE_BAD is unchanged.
PRINTED_BAD = re.compile(r"(human[._-]?resources?|recruit(ing|ment|er|ers)?|careers?|jobs?|employment|hiring|talent|payroll|billing|invoic(e|es|ing)|accounts?[._-]?(payable|receivable)|"
                         r"invest(or|ors|ment|ments)?|(investor|shareholder)[._-]?relations|(bond|share|stock)holders?|franchis(e|es|ing|ee|info|einfo|einformation|esales)|"
                         r"(medical[._-]?)?records|privacy[._-]?(office|officer)?|social[._-]?media|(hr|ir|ap|ar)(?=\d*@))\d*(?![a-z0-9])", re.I)
_MAIL = {}


def takes_mail(dom):
    """False = no such domain, or it has no mail server (larkin@ikbmarco.comm). A DNS failure counts as True: the send gate asks again."""
    if dom in lf.FREEMAIL: return True
    if dom not in _MAIL:
        import dns.resolver, dns.exception
        try: _MAIL[dom] = any(str(r.exchange).strip(".") for r in dns.resolver.resolve(dom, "MX", lifetime=8))
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer): _MAIL[dom] = False
        except dns.exception.DNSException: return True
    return _MAIL[dom]


def printed_email(pages, ex, domain):
    """Route 1 (Hermes 12-30): no address on the site's own domain -> use one PRINTED on its pages that is clearly theirs:
    their other domain (first 5 letters match) or a free mail named like the business (leadfinder.site_contact_email rules),
    including addresses Cloudflare hides (data-cfemail). Returns '' when unsure. Send-time gates still decide."""
    import seo_instantly
    got = list(ex.get("other_emails") or [])
    for h in pages.values():
        for x in re.findall(r'(?:data-cfemail="|/cdn-cgi/l/email-protection#)([0-9a-f]{12,})', h):
            try: b = bytes.fromhex(x)
            except ValueError: continue
            got.append("".join(chr(c ^ b[0]) for c in b[1:]).split("?")[0].lower())
    raw = " ".join(pages.values()).lower(); me = domain.lower().removeprefix("www.")
    got += re.findall(r"[a-z0-9][a-z0-9._%+-]*@" + re.escape(me) + r"(?![a-z0-9.-]*[a-z0-9])", raw)   # their own domain, but only in page code (JSON / scripts)
    lab = re.sub(r"[^a-z0-9]", "", me.split(".")[0])
    def place_only(e):                                            # miamibankruptcy.net vs info@miamibkc.net: the shared start is only a place name
        dl = re.sub(r"[^a-z0-9]", "", e.split("@")[-1].split(".")[0]); m = PLACE_START.match(lab)
        if e.split("@")[-1] in lf.FREEMAIL or e.endswith(("@" + me, "." + me)): return False
        n = (m.end() + 4) if m else 6                             # 6 shared letters (fibrofiberglass.com vs info@fibro.ca), or 4 past the place name
        return dl[:n] != lab[:n]
    got = [e for e in map(lf.clean_email, got) if e and not place_only(e) and not re.search(r"noreply|no-reply|example|wix|sentry|godaddy|wordpress", e) and not seo_instantly.ROLE_BAD.match(e) and not PRINTED_BAD.match(e)]
    return next((e for e in lf.site_contact_email(domain, got)[1] if takes_mail(e.split("@")[-1])), "")


def pool_order(x):
    """Queue order for seo/leads.json: best score first, but listings with under 5 Google reviews go last
    (head 2026-12-07; the sequence queue reads this file top-down)."""
    rv = x.get("my_reviews", x.get("reviews"))
    try: few = rv is not None and int(rv) < 5
    except (TypeError, ValueError): few = False
    return (few, -(x.get("score") or 0))


def run(a):
    groups = candidates(); done = set(tuple(x) for x in lf.jload(DONE_GROUPS, []))
    # Front-load review-driven high-ticket niches in affluent cities (Hermes 2026-11-07), then fall
    # back to the global money-tier + group size. Queue order only — does not change lead scoring.
    order = sorted((k for k in groups if k not in done),
                   key=lambda k: (-maps_priority(k[0]), -city_affluence(k[1]), -lf.tier(k[0]), -len(groups[k])))
    lf.log("good-site candidates: %d businesses in %d groups (%d groups already searched)" % (sum(len(v) for v in groups.values()), len(groups), len(done)))
    cache = lf.jload(MAPS, {}); found = lf.jload(LEADS, []); have = {x["domain"] for x in found}; new = []; extra = []
    have |= {x["lead"]["domain"] for x in lf.jload(os.path.join(OUT, "niche_dropped.json"), []) if x.get("lead", {}).get("domain")}   # 12-07 (head 72fa): wrong-niche drops never come back
    sent, desk_, previews, bl = lf.exclusions(); excl = set(sent) | set(bl) | set(desk_)
    for k in order[: a.groups]:
        niche, city = k; q = "%s %s" % (niche, city.replace(" FL", ", FL"))
        # 2026-12-07: PRIMARY rank = map centred on the town (safe to quote with "in <town>"); the old
        # no-coordinates rank is kept too (pos_nocoord). No town centre -> old method only, labelled as such.
        centre = maps_rank.city_centre(city) or geo_gate.centre(city); method = "centre" if centre else "nocoord"
        try:
            res = maps_search(q, centre=centre); net_fails = 0
        except Exception as e:                                   # one slow/broken page must not kill the whole run (Oct 29 timeout)
            lf.log("  %-45s skipped (%s)" % (q[:45], str(e).split("\n")[0][:60]))
            net_fails = locals().get("net_fails", 0) + 1
            if net_fails >= 3: lf.log("no internet (Mac asleep?). Stopping this run; the next hourly run picks up here."); break
            time.sleep(10); continue
        if res is None:
            lf.log("Google Maps is showing a captcha. Stopping here; try again later."); break
        res_old = None                                            # second number (old method); a failure here never loses the primary
        if centre:
            time.sleep(8)
            try: res_old = maps_search(q)
            except Exception: res_old = None
        old_pos = {r["place_id"] or r["name"]: r["pos"] for r in (res_old or [])}
        for r in res: r["pos_nocoord"] = old_pos.get(r["place_id"] or r["name"]) if res_old is not None else (None if centre else r["pos"])
        cache[q] = dict(when=time.strftime("%Y-%m-%d"), rank_method=method, centre=centre, results=res,
                        results_nocoord=res_old); done.add(k)
        top3 = [r for r in res if r["pos"] <= 3]
        for biz in groups[k]:
            if biz["domain"] in have: continue
            hit = next((r for r in res if r["domain"] and (r["domain"] == biz["domain"] or r["domain"].endswith("." + biz["domain"]))), None)
            if not hit: continue                                  # not shown for this search at all: our "city" may not be theirs, so no claim
            if hit["pos"] <= 3 or hit["pos"] > MAX_POS: continue    # top 3: nothing to sell; past #20: weak/irrelevant result
            comps = [r for r in top3 if r["domain"] != biz["domain"]][:3]
            if len(comps) < 2: continue
            if far(hit.get("maps"), city): continue                # 12-07 city-match gate: pin 16 km+ from the town = wrong market
            rec = dict(biz, query=q, searched=time.strftime("%Y-%m-%d"), pos=(hit["pos"] if hit else None), shown=len(res),
                       rank_method=method, pos_nocoord=hit.get("pos_nocoord"), place_id=hit.get("place_id"),
                       my_maps=(hit or {}).get("maps", ""), maps_name=(hit or {}).get("name", ""),
                       gbp_category=(hit or {}).get("gbp_category"), competitors=comps)
            new.append(rec); have.add(biz["domain"])
        pool_domains = {b["domain"] for b in groups[k]}
        for r in res:                                             # everyone else Google showed: new businesses, email found later
            d = r["domain"]
            if not d or r["pos"] <= 3 or r["pos"] > MAX_POS or d in have or d in pool_domains or d in excl or any(c in d for c in lf.CHAINS): continue
            if chain_rules.check(dict(domain=d), site=False)[0] is False: continue   # 12-08 head a87e: chain/franchise (known brand or 5+ Maps listings)
            comps = [c for c in top3 if c["domain"] != d][:3]
            if len(comps) < 2: continue
            if far(r["maps"], city): continue                      # 12-07 root-cause fix: extras were saved with city=query town wherever they were
            extra.append(dict(domain=d, website="https://" + d, name=r["name"], maps_name=r["name"], niche=niche, city=city, email="", source="maps-seo",
                              query=q, searched=time.strftime("%Y-%m-%d"), pos=r["pos"], shown=len(res), my_maps=r["maps"],
                              rank_method=method, pos_nocoord=r.get("pos_nocoord"), place_id=r.get("place_id"),
                              gbp_category=r.get("gbp_category"), competitors=comps))
            have.add(d)
        lf.log("  %-45s %3d results, %d pool leads, %d new businesses so far" % (q[:45], len(res), sum(1 for x in new if x["query"] == q), len(extra)))
        lf.jsave(MAPS, cache); lf.jsave(DONE_GROUPS, sorted(list(x) for x in done))
        time.sleep(25)                                            # gentle: Google throttles automated Maps searches
    lf.jsave(MAPS, cache); lf.jsave(DONE_GROUPS, sorted(list(x) for x in done))
    if extra:
        lf.log("checking %d new businesses: good website? email on site?" % len(extra))
        sys.path.insert(0, os.path.join(HERE, "ownerfinder")); import website
        from concurrent.futures import ThreadPoolExecutor
        acache = site_audit.load_cache()
        def check(rec):
            d = rec["domain"]
            try:
                a = acache.get(d) or site_audit.audit(d); acache[d] = a
                if not good_site(a): return None
                pages = website.crawl(d, rec["website"]); ex = website.extract(pages, set(), d)
                ems = [e for e in ex.get("emails", []) if not re.search(r"noreply|no-reply|example|wix|sentry|godaddy|wordpress", e)]
                if not ems:
                    e = printed_email(pages, ex, d)
                    if not e: return None
                    rec.update(email=e, email_source="printed on their site (finder)"); return rec
                rec["email"] = sorted(ems, key=lambda e: (not re.match(r"(info|office|contact|hello|admin)@", e), len(e)))[0]
                return rec
            except Exception: return None
        with ThreadPoolExecutor(12) as ex_: kept = [r for r in ex_.map(check, extra) if r]
        try: json.dump(acache, open(site_audit.CACHE, "w"))
        except Exception: pass
        lf.log("  %d of %d new businesses have a good site + an email on it" % (len(kept), len(extra)))
        new += kept
    if new:                                                       # 12-07 city-match gate (spec s7): read each listing's address, keep only geo_ok=True
        new = geo_check(new)
    if new and a.reviews:
        lf.log("reading review counts for %d leads + their top competitors" % len(new))
        for rec in new:
            review_counts(list(rec["competitors"]))               # the lead's own count was read by geo_check()
    if new and a.owners:
        owners = lf.find_owners(new)
        for rec in new: rec["owner"] = owners.get(rec["domain"])
    for rec in new:
        o = rec.get("owner") or {}
        s = lf.tier(rec.get("niche")) * 2 + (6 if rec["pos"] is None else 4 if rec["pos"] > 10 else 2) + (5 if o.get("owner_first") else 0) + (4 if (o.get("email_basis") or "").startswith("found-on-site") else 0)
        rec["score"] = s
    found = sorted(found + new, key=pool_order); lf.jsave(LEADS, found); build_desk(found)
    lf.log("new SEO leads: %d (total %d) -> %s" % (len(new), len(found), DESK))


def rematch(a):
    """head 1208-151949-be31: pool businesses added AFTER their niche+city group was searched were never matched against
    that saved search (groups_done skips the group forever), so modern-site leads with a real Maps rank problem never
    reached the Maps pitch. This matches them against seo/maps_cache.json (no new searches), with run()'s exact rules:
    #4-#20 in their OWN '<niche> <city>' search, 2+ top-3 competitors, not 16 km+ away, city-match gate (geo_check),
    chain gate. Good site = seofinder's good_site OR leadfinder's deep audit says modern. The cached rank is old, so every
    lead is flagged rank_recheck: sequence.py re-pulls the rank live the same day before any number goes into an email.
    --dry-run: nothing written (geo/owner/site caches may still fill)."""
    P = lf.pool(); acache = site_audit.load_cache(); deep = lf.jload(lf.DEEP, {}); cache = lf.jload(MAPS, {})
    sent, desk_, previews, bl = lf.exclusions(); found = lf.jload(LEADS, []); have = {x["domain"] for x in found}
    have |= {x["lead"]["domain"] for x in lf.jload(os.path.join(OUT, "niche_dropped.json"), []) if x.get("lead", {}).get("domain")}
    have |= {x["domain"] for x in lf.jload(GEO_DROPPED, []) if x.get("domain")}          # failed the city check before: no retry
    stat = collections.Counter(); new = []
    for d, r in P.items():
        if d in have or d in sent or d in bl or d in desk_ or any(c in d for c in lf.CHAINS): continue
        if lf.tier(r.get("niche")) < 4 or not (r.get("niche") and r.get("city")): continue
        if not (good_site(acache.get(d, {})) or (deep.get(d) or {}).get("modern") is True): stat["site not checked good/modern"] += 1; continue
        q = "%s %s" % (r["niche"], r["city"].replace(" FL", ", FL")); c = cache.get(q)
        if not c: stat["own search never run"] += 1; continue
        res = c.get("results") or []
        hit = next((x for x in res if x["domain"] and (x["domain"] == d or x["domain"].endswith("." + d))), None)
        if not hit: stat["not shown in own search (no claim)"] += 1; continue
        if hit["pos"] <= 3: stat["already top 3"] += 1; continue
        if hit["pos"] > MAX_POS: stat["#21+ (no claim)"] += 1; continue
        comps = [x for x in res if x["pos"] <= 3 and x["domain"] != d][:3]
        if len(comps) < 2: stat["<2 competitors"] += 1; continue
        if far(hit.get("maps"), r["city"]): stat["pin 16 km+ from town"] += 1; continue
        if chain_rules.check(dict(r, domain=d), site=False)[0] is False: stat["chain"] += 1; continue
        new.append(dict(r, query=q, searched=c.get("when", ""), pos=hit["pos"], shown=len(res), rank_method=c.get("rank_method", "nocoord"),
                        pos_nocoord=hit.get("pos_nocoord"), place_id=hit.get("place_id"), my_maps=hit.get("maps", ""), maps_name=hit.get("name", ""),
                        gbp_category=hit.get("gbp_category"), competitors=comps, source_note="rematch be31",
                        rank_recheck="cached rank from %s (rematch); re-pull the Maps rank right before any number goes into an email" % c.get("when", "?")))
        have.add(d)
    for k, v in stat.most_common(): lf.log("  rematch skip: %4d %s" % (v, k))
    lf.log("rematch: %d pool businesses are #4-#%d in their own saved Maps search" % (len(new), MAX_POS))
    if new: new = geo_check(new, save=not a.dry_run)
    if new:
        owners = lf.find_owners(new)
        for rec in new:
            o = owners.get(rec["domain"]); rec["owner"] = o
            if o and not lf.email_is_theirs(rec["domain"], rec.get("email")):   # no usable Maps email: use the address printed on their own site (5bb0 rule)
                best, ok = lf.site_contact_email(rec["domain"], o.get("site_emails"))
                if best: rec.update(email=best, email_source="printed on their site (owner crawl)")
            o = o or {}
            rec["score"] = lf.tier(rec.get("niche")) * 2 + (4 if rec["pos"] > 10 else 2) + (5 if o.get("owner_first") else 0) + (4 if (o.get("email_basis") or "").startswith("found-on-site") else 0)
    if a.out: json.dump(new, open(a.out, "w"), indent=1)
    if a.dry_run:
        lf.log("DRY RUN: %d rematched leads NOT written to %s%s" % (len(new), LEADS, (" (saved to %s)" % a.out) if a.out else "")); return new
    found = sorted(found + new, key=pool_order); lf.jsave(LEADS, found); build_desk(found)
    lf.log("rematch: added %d leads (total %d) -> %s" % (len(new), len(found), LEADS)); return new


def rank_text(rec):
    return ("#%d" % rec["pos"]) if rec.get("pos") else "not in the top %d" % rec.get("shown", 20)


def build_desk(rows):
    E = html.escape
    tr = "".join(f"""<tr><td class=sc>{r['score']}</td><td><b>{E(r.get('name') or r['domain'])}</b><br><a href="https://{E(r['domain'])}" target=_blank>{E(r['domain'])}</a><br><small>{E(r.get('niche',''))} · {E(r.get('city',''))}</small></td>
<td>{E(((r.get('owner') or {}).get('owner_first','') + ' ' + (r.get('owner') or {}).get('owner_last','')).strip()) or '<i>no name</i>'}<br><small>{E((r.get('owner') or {}).get('best_email') or r.get('email',''))}</small></td>
<td>Searched <b>"{E(r['query'])}"</b> on {E(r['searched'])}: <b>{rank_text(r)}</b>{(' (%s reviews)' % r['my_reviews']) if r.get('my_reviews') is not None else ''}<br><small>Top 3: {E(', '.join('%s%s' % (c['name'], (' (%s reviews)' % c['reviews']) if c.get('reviews') else '') for c in r['competitors']))}</small></td></tr>""" for r in rows)
    open(DESK, "w").write(f"""<!doctype html><meta charset=utf-8><title>SEO lead desk</title><style>body{{font-family:-apple-system,sans-serif;background:#f4f6f8;padding:24px;color:#1d2733}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}}td,th{{padding:10px;border-bottom:1px solid #eef1f4;vertical-align:top;font-size:14px;text-align:left}}th{{background:#16130F;color:#fff}}
.sc{{font-size:20px;font-weight:800;color:#F7551F}}small{{color:#6b7680}}</style><h1>SEO lead desk</h1><small>Good websites, not in Google Maps' top 3 · {len(rows)} leads</small>
<table><tr><th>Score</th><th>Business</th><th>Owner</th><th>Proof</th></tr>{tr}</table>""")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run"); r.add_argument("--groups", type=int, default=12); r.add_argument("--owners", action="store_true"); r.add_argument("--reviews", action="store_true")
    m = sub.add_parser("rematch"); m.add_argument("--dry-run", action="store_true", dest="dry_run"); m.add_argument("--out", default="")
    sub.add_parser("desk"); a = ap.parse_args()
    if a.cmd == "run": run(a)
    elif a.cmd == "rematch": rematch(a)   # head 1208-151949-be31  # hourly from launchd: no tab
    elif a.cmd == "desk": build_desk(lf.jload(LEADS, [])); subprocess.run(["open", "-a", "Google Chrome", DESK])
    else: print(__doc__)
