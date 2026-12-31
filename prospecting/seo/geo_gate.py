#!/usr/bin/env python3
"""
City-match gate for Maps/SEO leads (Cornifer 2026-12-07, Hermes task 1207-030605-9692, spec: MAPS-WINNING-EMAIL-SPEC.md s7).

Problem: seofinder saved "extras" (other businesses Google showed) with city = the QUERY town, wherever the business
really is -> ~925 of 6,615 sendable leads had a pin 16 km+ from the town the email quotes.

Gate (a lead may only be loaded/queued when geo_ok is True):
  1. Pin distance from the town centre (pin = !3d<lat>!4d<lng> in the listing URL).
       >= 16 km            -> drop
       8-16 km             -> keep only if the address check (2) passes
       < 8 km              -> keep, unless the address check (2) runs and fails
  2. Address city (read from the place page) must match the query town. Aliases (Lake Worth = Lake Worth Beach,
     St. = Saint ...) count. A "postal parent" (e.g. a Kendall business whose address says Miami) is accepted ONLY
     for neighbourhoods / unincorporated places / tiny villages that have no address name of their own, and only
     with a pin under 8 km. A real city is never matched by its neighbour: Coral Gables query + Miami address = drop
     (the True LIO case, 3.6 km away).
  3. Placeholder pin 46.4237,-129.9427 = hidden address -> no distance; rely on (2). If neither check can be done -> drop.
  The lead's real town (from the address) is kept in geo_real_town so it can be re-ranked under that town later.

  python3 seo/geo_gate.py test            offline distance bands over all sendable leads (no browser)
  python3 seo/geo_gate.py backfill [--limit N] [--all]
                                          read addresses for unloaded sendable leads (headless, one browser) and write
                                          the verdicts to seo/geo_ok.json (sidecar; seo/leads.json is not rewritten)
"""
import json, math, os, re, sys, time, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__)); PROS = os.path.dirname(HERE)
SIDECAR = os.path.join(HERE, "geo_ok.json")
PLACEHOLDER = (46.4237, -129.9427)
DROP_KM, NEAR_KM = 16.0, 8.0


# ---------- town centres: Nominatim cache + Hermes's 100-town file + hand fills for the None ones ----------
def _norm(s):
    s = (s or "").lower().replace(",", " ").replace(".", " ").replace("-", " ")
    s = re.sub(r"\bft\b", "fort", s); s = re.sub(r"\bst\b", "saint", s); s = re.sub(r"\bn\b", "north", s)
    s = re.sub(r"\bfl(orida)?\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _load_centres():
    c = {}
    for path in (os.path.join(HERE, "city_centers.json"), os.path.join(PROS, "city-centres-hermes-2026-12-07.json")):
        try:
            for k, v in json.load(open(path)).items():
                if v: c.setdefault(_norm(k), tuple(v))
        except Exception:
            pass
    # Nominatim returned nothing / was cached as None for these (12-07). Coordinates = town centre.
    for k, v in {"Boca Raton": (26.3586885, -80.0830984), "Weston": (26.1004, -80.3998),
                 "Lake Worth": (26.6159698, -80.0569927),          # = Lake Worth Beach (renamed 2019)
                 "Fontainebleau": (25.7729, -80.3478)}.items():     # Miami-Dade CDP around W Flagler / NW 97 Ave
        c.setdefault(_norm(k), v)
    return c


CENTRES = _load_centres()


def centre(town):
    return CENTRES.get(_norm(town))


# ---------- pins ----------
def pin_of(url):
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", url or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def is_placeholder(pin):
    return bool(pin) and abs(pin[0] - PLACEHOLDER[0]) < 0.01 and abs(pin[1] - PLACEHOLDER[1]) < 0.01


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


# ---------- address -> town ----------
ADDR_RE = re.compile(r",\s*([A-Za-z][A-Za-z .'\-]+?),\s*(?:FL|Florida)\b\.?\s*(\d{5})?", re.I)


def parse_address(text):
    """'Address: 2525 SW 3rd Ave #205, Miami, FL 33129' -> ('Miami', '33129'). Last 'City, FL' wins."""
    t = re.sub(r"^\s*address:\s*", "", text or "", flags=re.I)
    ms = ADDR_RE.findall(t)
    if not ms: return None, None
    city, z = ms[-1]
    return city.strip(), (z or None)


# Same place, different spelling.
ALIASES = {"lake worth": "lake worth beach", "port saint lucie": "port saint lucie", "opa locka": "opa locka",
           "dania": "dania beach", "hallandale": "hallandale beach", "sunny isles": "sunny isles beach",
           "lauderdale by the sea": "lauderdale by the sea", "palm beach gardens": "palm beach gardens",
           "miami gardens": "miami gardens", "village of palmetto bay": "palmetto bay", "village of pinecrest": "pinecrest",
           "town of cutler bay": "cutler bay", "doral city": "doral"}

# Places with no address name of their own (CDPs, neighbourhoods) or tiny villages whose businesses use the
# neighbour's postal city. Accepted only with a pin under 8 km. Real cities are deliberately NOT here
# (Coral Gables, Doral, Pinecrest, Plantation ...): a Miami / Fort Lauderdale address there = different town.
POSTAL_PARENT = {
    "coconut grove": {"miami"}, "coral terrace": {"miami"}, "country club": {"miami", "hialeah", "miami gardens"},
    "fontainebleau": {"miami"}, "kendall": {"miami"}, "tamiami": {"miami"}, "the hammocks": {"miami"},
    "westchester": {"miami"}, "sweetwater": {"miami"}, "virginia gardens": {"miami"},
    "el portal": {"miami"}, "biscayne park": {"miami", "north miami"}, "medley": {"miami", "hialeah"},
    "hialeah gardens": {"hialeah"}, "north bay village": {"miami", "miami beach"},
    "bal harbour": {"miami beach", "miami"}, "bay harbor islands": {"miami beach", "miami"}, "surfside": {"miami beach", "miami"},
    "golden beach": {"north miami beach", "miami"}, "florida city": {"homestead"},
    "sea ranch lakes": {"fort lauderdale", "lauderdale by the sea"}, "hillsboro beach": {"pompano beach"},
    "pembroke park": {"hollywood"}, "west park": {"hollywood", "miramar"},
    "southwest ranches": {"davie", "fort lauderdale"},
}


# Real towns whose businesses often use a "Miami" postal address (Hermes spot-check 2026-12-07: 3 false drops, e.g.
# 9719 S Dixie Hwy, Miami 33156 is inside Pinecrest). A "Miami" address counts for these towns ONLY when the ZIP is
# one of the town's ZIPs AND the pin is under 8 km. ZIPs shared with another town or unincorporated Miami-Dade need a
# pin under 4 km. No ZIP in the address = treated as shared.
MIAMI_ZIP_TOWNS = {
    "pinecrest": {"33156", "33157"}, "palmetto bay": {"33157", "33158"}, "cutler bay": {"33157", "33189", "33190"},
    "doral": {"33122", "33166", "33172", "33178"}, "west miami": {"33144", "33155"},
    "miami gardens": {"33054", "33055", "33056", "33169"},
}
SHARED_ZIPS = {z for t, zs in MIAMI_ZIP_TOWNS.items() for z in zs
               if sum(z in o for o in MIAMI_ZIP_TOWNS.values()) > 1} | {
    "33156",            # Pinecrest + unincorporated Kendall / south Coral Gables
    "33166", "33172",   # Doral + Medley / Miami Springs / Sweetwater / unincorporated
    "33144", "33155",   # West Miami + City of Miami / Westchester
    "33054", "33169",   # Miami Gardens + Opa-locka / North Miami Beach / unincorporated
}
SHARE_KM = 4.0


def _town_key(town):
    t = _norm(town)
    return ALIASES.get(t, t)


def town_match(addr_city, query_town, dist, zip5=None):
    """-> (ok, how). how = 'same' | 'zip' | 'postal-parent' | 'mismatch'."""
    a, q = _town_key(addr_city), _town_key(query_town)
    if a == q: return True, "same"
    if a == "miami" and q in MIAMI_ZIP_TOWNS:                            # decided by ZIP + pin; no postal-parent fallback
        if dist is None or (zip5 and zip5 not in MIAMI_ZIP_TOWNS[q]): return False, "mismatch"
        lim = SHARE_KM if (not zip5 or zip5 in SHARED_ZIPS) else NEAR_KM
        return (True, "zip %s" % (zip5 or "missing")) if dist < lim else (False, "mismatch")
    if a in POSTAL_PARENT.get(q, ()) and dist is not None and dist < NEAR_KM: return True, "postal-parent"
    return False, "mismatch"


# ---------- the decision ----------
def decide(town, maps_url=None, pin=None, address=None, address_read=False):
    """town = query town ('Coral Gables FL'); address = place-page address text or None; address_read = True when
    the place page was actually opened (so 'no address' means hidden, not 'not looked at').
    Returns the geo_* fields to store on the lead."""
    pin = pin or pin_of(maps_url)
    c = centre(town)
    ph = is_placeholder(pin)
    dist = round(km(pin, c), 1) if (pin and c and not ph) else None
    city, z = parse_address(address) if address else (None, None)
    out = dict(geo_checked=time.strftime("%Y-%m-%d"), geo_pin=list(pin) if pin else None, geo_dist_km=dist,
               geo_addr=(address or None) if address_read else None, geo_addr_city=city, geo_real_town=None)
    if city: out["geo_real_town"] = city.strip() + " FL"

    def done(ok, reason):
        out.update(geo_ok=ok, geo_reason=reason); return out

    if dist is not None and dist >= DROP_KM:
        return done(False, "pin %.1f km from %s (16 km+)" % (dist, town))
    if city:
        ok, how = town_match(city, town, dist, z)
        if not ok: return done(False, "address says %s%s, not %s" % (city, " " + z if z else "", town))
        if dist is None: return done(True, "address in %s (%s; pin hidden)" % (city, how))
        return done(True, "address in %s (%s), pin %.1f km" % (city, how, dist))
    # no address city
    if not address_read:                                                  # pending: NOT ok until the page is read
        return done(None, "pin %s, address not read yet" % ("hidden" if ph else "missing" if dist is None else "%.1f km" % dist))
    if dist is None:
        return done(False, "hidden address (placeholder pin) and no address shown" if ph else "no usable pin and no address")
    if dist >= NEAR_KM:
        return done(False, "pin %.1f km (8-16 km) and no address shown" % dist)
    return done(True, "pin %.1f km, no street address shown" % dist)


# ---------- place page ----------
class PageNotRead(RuntimeError):
    """The listing itself was never on screen (cookie page, captcha, nothing loaded). Callers treat it as a failed read:
    no verdict, NEVER 'no address shown'."""


def _on_consent(page):
    return bool(re.match(r"https?://consent\.", page.url or ""))


def pass_consent(page, timeout=20000):
    """2026-12-30 (Hermes 1230-050227-12a2): from an EU IP every fresh browser gets Google's cookie page instead of the
    listing. Click it away and wait for the redirect to the listing; raise PageNotRead if we're still on it at the end.
    The cookie page reloads itself once, so a click can die mid-reload: keep trying until the timeout."""
    if not _on_consent(page): return
    sels = ('button[aria-label*="Reject"]', 'button[aria-label*="Accept"]', 'form[action*="consent"] button')
    end = time.monotonic() + timeout / 1000.0; n = 0; err = ""
    while _on_consent(page) and time.monotonic() < end:
        try:
            page.locator(sels[n % len(sels)]).first.click(timeout=2500)
            page.wait_for_url(lambda u: not re.match(r"https?://consent\.", u), timeout=5000, wait_until="domcontentloaded")
        except Exception as e:
            err = str(e).split("\n")[0][:60]
            if page.is_closed(): raise
            page.wait_for_timeout(400)
        n += 1
    if _on_consent(page): raise PageNotRead("still on Google's cookie page (%s)" % (err or "no button found"))


def own_site(href):
    """Domain behind a listing's website link, '' for Google / social pages (not the business's own site)."""
    u = urllib.parse.urlparse(href or "")
    if re.search(r"(^|\.)google\.[a-z.]+$", u.netloc.lower()) and u.path == "/url":
        u = urllib.parse.urlparse((urllib.parse.parse_qs(u.query).get("q") or [""])[0])
    d = u.netloc.lower().split(":")[0].removeprefix("www.")
    return "" if re.search(r"(^|\.)(google\.[a-z.]+|facebook\.com|instagram\.com|youtube\.com|tiktok\.com|linkedin\.com|twitter\.com|x\.com)$", d) else d


def read_listing(page, url, timeout=15000):
    """Open a listing page -> dict(address, reviews, domain, category, closed, complete). 12-31 (Garbo 1231-211424-ed4b): for some
    trades Google's search cards have no Website button, but the listing page always has the link (a[data-item-id="authority"]).
    complete=False = the page never finished loading, so 'no website' / 'not closed' prove nothing. Not loaded = PageNotRead."""
    page.goto(url, timeout=timeout, wait_until="domcontentloaded")
    pass_consent(page)
    out = dict(address=None, reviews=None, domain="", category="", closed="", complete=False)
    try:
        page.wait_for_selector('button[data-item-id="address"], h1', timeout=6000)
    except Exception:
        raise PageNotRead("listing did not load")
    if _on_consent(page) or "/sorry/" in page.url:
        raise PageNotRead("cookie page or captcha instead of the listing")
    try:
        page.wait_for_function("() => document.body.innerText.includes('Suggest an edit')", timeout=6000); out["complete"] = True
    except Exception:
        pass
    page.wait_for_timeout(1200)
    try:
        el = page.query_selector('button[data-item-id="address"]')
        if el:
            out["address"] = (el.get_attribute("aria-label") or el.inner_text() or "").strip() or None
    except Exception:
        pass
    try:
        el = page.query_selector('a[data-item-id="authority"]'); out["domain"] = own_site(el.get_attribute("href")) if el else ""
        el = page.query_selector("button.DkEaL"); out["category"] = (el.inner_text() or "").strip() if el else ""
    except Exception:
        out["complete"] = False
    try:
        t = page.inner_text("body")
        m = re.search(r"\d\.\d\s*\(([\d,]+)\)", t) or re.search(r"([\d,]+) reviews?", t)
        if m: out["reviews"] = int(m.group(1).replace(",", ""))
        el = page.query_selector("h1.DUwDvf"); name = (el.inner_text() or "").strip() if el else ""
        own = t[max(t.find(name), 0):].split("Suggest an edit")[0][:2500]        # this listing's own block, not 'people also search for'
        m = re.search(r"(?im)^\W*(temporarily|permanently) closed\W*$", own)
        if m: out["closed"] = m.group(1).lower() + " closed"
    except Exception:
        pass
    return out


def read_place(page, url, timeout=15000):
    """Open a listing page in an existing Playwright page -> (address_text or None, review_count or None).
    address None = the listing loaded and shows no address. Listing not loaded = PageNotRead."""
    d = read_listing(page, url, timeout)
    return d["address"], d["reviews"]


# ---------- sidecar (verdicts for leads saved before the gate existed) ----------
def key(L):
    return "%s|%s" % ((L.get("domain") or "").lower(), L.get("query") or "")


_SC = None


def sidecar():
    global _SC
    if _SC is None:
        try: _SC = json.load(open(SIDECAR))
        except Exception: _SC = {}
    return _SC


def geo_ok(L):
    """True only when the lead carries geo_ok=True or the sidecar has a True verdict for it."""
    if L.get("geo_ok") is True: return True
    if "geo_ok" in L: return False                     # the record's own verdict (False/None) wins over old sidecar data
    v = sidecar().get(key(L))
    return bool(v and v.get("geo_ok") is True)


# ---------- CLI ----------
def _sendable():
    L = json.load(open(os.path.join(HERE, "leads.json")))
    return [x for x in L if (x.get("email") or (x.get("owner") or {}).get("best_email")) and 4 <= (x.get("pos") or 0) <= 20]


def _loaded():
    try: return {e.lower() for e in json.load(open(os.path.join(HERE, "instantly_loaded.json")))}
    except Exception: return set()


def cmd_test():
    import collections
    rows = _sendable(); bands = collections.Counter(); reasons = collections.Counter(); nocentre = collections.Counter()
    for x in rows:
        d = decide(x.get("city") or "", x.get("my_maps"))
        if not centre(x.get("city") or ""): nocentre[x.get("city")] += 1
        g = d["geo_dist_km"]
        b = ("placeholder" if is_placeholder(pin_of(x.get("my_maps"))) else "no pin" if not pin_of(x.get("my_maps")) else
             "no centre" if g is None else "<8" if g < 8 else "8-16" if g < 16 else "16-40" if g < 40 else "40+")
        bands[b] += 1
        reasons["drop now (pin 16 km+)" if d["geo_ok"] is False else "needs address read (8-16 km)" if (g or 0) >= NEAR_KM
                else "needs address read (<8 km)" if g is not None else "needs address read (hidden/no pin)"] += 1
    print("sendable leads:", len(rows))
    for k in ("<8", "8-16", "16-40", "40+", "placeholder", "no pin", "no centre"): print("  %-12s %d" % (k, bands[k]))
    print("offline verdicts:", dict(reasons))
    if nocentre: print("towns with no centre:", dict(nocentre))


def cmd_backfill(limit=None, include_loaded=False):
    from playwright.sync_api import sync_playwright
    loaded = _loaded(); sc = sidecar()
    rows = [x for x in _sendable() if include_loaded or (x.get("email") or "").lower() not in loaded]
    todo = [x for x in rows if key(x) not in sc]
    print("backfill: %d sendable%s, %d already in sidecar, %d to do" % (len(rows), "" if include_loaded else " unloaded", len(rows) - len(todo), len(todo)), flush=True)
    UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    n = 0
    fails = skipped = 0
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", user_agent=UA)
        try:
            for x in todo:
                if limit and n >= limit: break
                town = x.get("city") or ""
                pre = decide(town, x.get("my_maps"))
                if pre["geo_ok"] is False and pre["geo_dist_km"] is not None:      # 16 km+: no page needed
                    sc[key(x)] = pre
                else:
                    try:
                        addr, _ = read_place(pg, x["my_maps"])
                        sc[key(x)] = decide(town, x.get("my_maps"), address=addr, address_read=True)
                        fails = 0
                    except Exception as e:
                        # A failed page is NOT a verdict: leave it out of the sidecar (stays pending = blocked by
                        # ok_lead) so the next run retries it. Relaunch the browser; stop after 3 failures in a row.
                        fails += 1; skipped += 1
                        print("  SKIP %-32s %-22s page failed (retry next run): %s" % (x["domain"][:32], town[:22], str(e).split("\n")[0][:60]), flush=True)
                        try: b.close()
                        except Exception: pass
                        if fails >= 3: print("  3 page failures in a row - stopping this run", flush=True); break
                        time.sleep(5); b = p.chromium.launch(headless=True); pg = b.new_page(locale="en-US", user_agent=UA)
                        continue
                    time.sleep(2)
                n += 1
                v = sc[key(x)]
                print("  %-4s %-32s %-22s %s" % ("OK" if v["geo_ok"] else "DROP", x["domain"][:32], town[:22], v["geo_reason"]), flush=True)
                if n % 10 == 0: json.dump(sc, open(SIDECAR, "w"), indent=0)
        finally:
            json.dump(sc, open(SIDECAR, "w"), indent=0)
            try: b.close()
            except Exception: pass
    print("done: %d checked this run, %d page failures left pending; sidecar has %d verdicts" % (n, skipped, len(sc)))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["test"]: cmd_test()
    elif a[:1] == ["backfill"]:
        lim = int(a[a.index("--limit") + 1]) if "--limit" in a else None
        cmd_backfill(lim, "--all" in a)
    else: print(__doc__)
