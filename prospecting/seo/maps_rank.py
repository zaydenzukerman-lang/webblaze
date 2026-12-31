#!/usr/bin/env python3
"""
maps_rank.py: ONE shared Google Maps rank parser, so every rank we quote is counted the same way.
Used by rank_check.py (re-checks, rank_gap, rank_tracker) and seofinder.py (lead-gen ranks).

Why (2026-12-07, head task 1207-012133): exact ranks went into emails that weren't safe to quote.
  1. Sponsored cards: a paid card must never count as a position.
  2. Double counts: Google's feed repeats cards after ~20 results (cache for "glass shop Coral Terrace"
     had Alfonso at #16 AND #22, the SAME listing). Positions are now counted once per listing ID.
  3. Method: seofinder searched with NO map position (Google picks the view, often your own location's
     metro). The default is now the map CENTRED on the town, and both numbers are kept.

  search(query, lat=None, lng=None)   -> {"url","method","rows","ads","dupes","blocked"}
       rows: [{pos, name, place_id, cid, pin, rating, reviews, category, website, domain, maps}]
       method = "centre" when lat/lng given, else "nocoord" (old seofinder way)
  rank_both(query, city=None, lat=None, lng=None, target=None)  -> {"centre": {...}, "nocoord": {...}}
  search_agreed(query, lat, lng, [place_id, domain]) -> search() pulled until two runs agree (use before quoting a rank)
  city_centre("Coral Terrace FL") -> (lat, lng) or None     (Nominatim, cached in seo/city_centers.json)
  find(rows, target)  target = listing ID (0x..:0x..), CID, domain, or a name substring

CLI:  python3 maps_rank.py "glass shop Coral Terrace, FL" [--city "Coral Terrace FL"] [--target alfonso]
"""
import json, os, re, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
GEO_CACHE = os.path.join(HERE, "city_centers.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
ZOOM = 13

_CARDS_JS = r"""() => [...document.querySelectorAll('div[role="feed"] > div')].map(c => {
    const a = c.querySelector('a.hfpxzc') || c.querySelector('a[href*="/maps/place/"]');
    if (!a) return null;
    const txt = c.innerText || '';
    const lines = txt.split('\n').map(s => s.trim()).filter(Boolean);
    // Sponsored = an exact "Sponsored" label line (not a review snippet that happens to contain the word),
    // or an ad click-through link inside the card.
    const ad = lines.some(l => /^sponsored\b/i.test(l)) || !!c.querySelector('a[href*="/aclk"], a[href*="googleadservices"]');
    const r = c.querySelector('span[role="img"][aria-label*="star" i]');
    const w = c.querySelector('a[data-value="Website"]');
    let cat = '';
    for (const el of c.querySelectorAll('.W4Efsd')) {
        const t = (el.innerText || '').split('·')[0].trim();
        if (t && !/^\$|\bstar|^[\d.,]+$|reviews?/i.test(t) && t.length < 45 && /[a-z]/i.test(t)) { cat = t; break; }
    }
    return {name: a.getAttribute('aria-label') || '', href: a.href || '', stars: r ? r.getAttribute('aria-label') : '',
            website: w ? w.href : '', ad, cat, text: txt.slice(0, 300)};
}).filter(Boolean)"""


def _norm_city(city):
    return re.sub(r"\s+", " ", (city or "").replace(",", " ")).strip().lower()


FL_BOUNDS = (24.3, 31.1, -87.7, -79.8)   # lat min/max, lon min/max: Key West .. Panhandle, Pensacola .. Atlantic coast


def _in_fl(lat, lon):
    """True if the point is inside Florida's bounding box. Stops a same-named town in another state being cached for good."""
    return FL_BOUNDS[0] <= lat <= FL_BOUNDS[1] and FL_BOUNDS[2] <= lon <= FL_BOUNDS[3]


_GEO_MEM = {}     # SEO_CACHE_READONLY=1 lookups live here only
def city_centre(city):
    """(lat, lng) of a town's centre via Nominatim (cached). Only accepts place-type results (city/town/CDP...)."""
    key = _norm_city(city)
    if not key:
        return None
    try:
        cache = json.load(open(GEO_CACHE)) if os.path.exists(GEO_CACHE) else {}
    except Exception:
        cache = {}
    if key not in cache and key in _GEO_MEM: cache[key] = _GEO_MEM[key]
    if key in cache:
        return tuple(cache[key]) if cache[key] else None
    base = re.sub(r"\s+(fl|florida)$", "", key)
    # 12-12 Hermes: Nominatim doesn't read 'fl' as Florida ('homestead fl' = a lake 'Homestead Flat', 'tampa fl' = the
    # airport), so 6 real towns were cached as null and their leads could never be re-pulled. Try 'Town, Florida' too.
    pt = None
    ok = {"city", "town", "village", "hamlet", "suburb", "neighbourhood", "quarter", "municipality",
          "administrative", "census", "locality", "borough"}
    try:
        for q in (base + " fl", base.title() + ", Florida"):
            req = urllib.request.Request(
                "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=us&q=" + urllib.parse.quote(q),
                headers={"User-Agent": "WebBlaze-localseo/1.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=15).read())
            time.sleep(1)  # Nominatim policy: max 1 req/s
            for d in data:
                if d.get("addresstype") in ok or d.get("type") in ok or d.get("category") in ("place", "boundary"):
                    if _in_fl(float(d["lat"]), float(d["lon"])):     # out-of-state same-name town: skip, try the next result
                        pt = [float(d["lat"]), float(d["lon"])]
                        break
            if pt: break
    except Exception:
        return None     # network error: don't cache a miss
    if not pt:
        # geo_gate's table has hand fills Nominatim can't place (Fontainebleau CDP, Lake Worth = Lake Worth Beach)
        try:
            import geo_gate
            g = geo_gate.centre(base)
            if g and _in_fl(float(g[0]), float(g[1])):
                pt = [float(g[0]), float(g[1])]
        except Exception:
            pass
    cache[key] = pt
    if os.environ.get("SEO_CACHE_READONLY") == "1":     # dry runs / checks: remember in memory, never write the live cache
        _GEO_MEM[key] = pt
        return tuple(pt) if pt else None
    try:
        json.dump(cache, open(GEO_CACHE, "w"))
    except Exception:
        pass
    return tuple(pt) if pt else None


def city_from_query(query):
    """'glass shop Coral Terrace, FL' -> 'Coral Terrace FL' (tries the last 3..1 words before ', FL')."""
    m = re.match(r"^(.*?),?\s+(FL|Florida)\s*$", query.strip(), re.I)
    if not m:
        return None
    words = m.group(1).split()
    for n in (3, 2, 1):
        if len(words) > n:
            cand = " ".join(words[-n:]) + " FL"
            if city_centre(cand):          # cached hits are free; cached misses (null) are skipped
                return cand
    return None


def listing_id(href):
    m = re.search(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)", href or "")
    return m.group(1) if m else None


PLACE_SITES = os.path.join(HERE, "place_sites.json")   # listing id -> website read off the listing's own page (seofinder writes it)
_PS = (None, {})
def _place_sites():
    global _PS
    try:
        t = os.path.getmtime(PLACE_SITES)
        if t != _PS[0]: _PS = (t, json.load(open(PLACE_SITES)))
    except Exception:
        pass
    return _PS[1]


def search(query, lat=None, lng=None, max_scrolls=14, page=None):
    """One signed-out headless Maps search. Positions skip Sponsored cards and count each listing ID once."""
    q = urllib.parse.quote(query)
    method = "centre" if lat is not None and lng is not None else "nocoord"
    url = (f"https://www.google.com/maps/search/{q}/@{lat},{lng},{ZOOM}z?hl=en" if method == "centre"
           else f"https://www.google.com/maps/search/{q}?hl=en")
    out = {"query": query, "url": url, "method": method, "lat": lat, "lng": lng, "rows": [], "ads": [],
           "dupes": 0, "blocked": False, "when": time.strftime("%Y-%m-%dT%H:%M")}

    def run(pg):
        pg.goto(url, timeout=60000, wait_until="domcontentloaded")
        try:
            pg.click('button[aria-label*="Accept"], form[action*="consent"] button', timeout=2500)
        except Exception:
            pass
        try:
            pg.wait_for_selector('div[role="feed"]', timeout=20000)
        except Exception:
            t = (pg.inner_text("body") or "").lower()
            out["blocked"] = any(s in t for s in ("unusual traffic", "captcha", "not a robot"))
            return []
        last, t0, stall, n = 0, time.time(), 0, 0
        while n < max_scrolls:     # 12-07: Google loads the next 10 slower now; one 1.5s no-growth check stopped every search at 20
            if time.time() - t0 > 60:
                break
            try:
                pg.eval_on_selector('div[role="feed"]', "el => el.scrollBy(0, el.scrollHeight)")
            except Exception:
                break
            pg.wait_for_timeout(1500)
            h = pg.eval_on_selector('div[role="feed"]', "el => el.scrollHeight")
            if h == last:
                stall += 1          # no growth yet: wait again (4 strikes, ~12s = real end of the list); a stall does not use up a scroll
                if stall >= 4:
                    break
                pg.wait_for_timeout(1500)
                continue
            stall, last, n = 0, h, n + 1
        return pg.evaluate(_CARDS_JS)

    if page is not None:
        cards = run(page)
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            try:
                cards = run(b.new_page(locale="en-US", user_agent=UA, viewport={"width": 1400, "height": 900}))
            finally:
                b.close()

    seen, pos = set(), 0
    for c in cards:
        name = (c.get("name") or "").strip()
        if not name:
            continue
        lid = listing_id(c.get("href"))
        pin = re.search(r"!3d(-?[\d.]+)!4d(-?[\d.]+)", c.get("href") or "")
        key = lid or (name.lower(), pin.groups() if pin else None)
        sm = re.search(r"([0-9]\.[0-9])\s*star", c.get("stars") or "", re.I)
        rm = re.search(r"([0-9][0-9,]*)\s*review", c.get("stars") or "", re.I)
        rating = sm.group(1) if sm else None
        reviews = int(rm.group(1).replace(",", "")) if rm else None
        if rating is None:
            m = re.search(r"\b([1-5]\.[0-9])\s*\(([0-9][0-9,]*)\)", c.get("text") or "")
            if m:
                rating, reviews = m.group(1), int(m.group(2).replace(",", ""))
        web = c.get("website") or ""
        row = {"name": name, "place_id": lid, "cid": str(int(lid.split(":")[1], 16)) if lid else None,
               "pin": [float(pin.group(1)), float(pin.group(2))] if pin else None,
               "rating": rating, "reviews": reviews, "category": (c.get("cat") or "").strip() or None,
               "website": web, "domain": urllib.parse.urlparse(web).netloc.lower().removeprefix("www.") if web else "",
               "maps": c.get("href") or ""}
        if not web and lid:                 # 12-31: some trades' cards have no Website button; use the site we read off the listing page before
            row["domain"] = (_place_sites().get(lid) or {}).get("domain") or ""
        if c.get("ad"):
            out["ads"].append(row)          # kept for the record, never given a position
            continue
        if key in seen:
            out["dupes"] += 1               # Google repeated a card: count each listing once
            continue
        seen.add(key)
        pos += 1
        out["rows"].append(dict(row, pos=pos))
    return out


def find(rows, target):
    """First row matching a listing ID, CID, domain, or name substring (case-insensitive)."""
    if not target:
        return None
    t = str(target).strip().lower()
    for r in rows:
        if t in ((r.get("place_id") or "").lower(), r.get("cid") or "", (r.get("domain") or "")):
            return r
        if r.get("domain") and (t == r["domain"] or r["domain"].endswith("." + t)):
            return r
    for r in rows:
        if t in r["name"].lower():
            return r
    return None


def search_agreed(query, lat, lng, targets, tol=2, gap=5, _search=None, split=None):
    """search() until two pulls agree on the target's position (2 pulls, a 3rd only if they differ by more than `tol`).
    Why (2026-12-30, 49 night pulls of 7 searches): Google sometimes serves another version of the same list. 4 of 49 pulls
    put the target 7+ spots off (Accumar 5,4,5,4,19,5...). targets = [listing ID, domain, ...], first hit wins.
    Returns the pull holding the middle position, same shape as search(), plus:
      pulls = every position seen (None = not in the list), agreed = True if two pulls are within `tol` (or both miss).
    split = 3: two pulls on different sides of the top 3 (#3 and #5) don't count as agreeing, so a 3rd is pulled.
    A crash or an empty list is never counted as a pull. Captcha = stop at once and return what we have.
    No good pull at all: raises the last error, or returns the blocked/empty result like search() does."""
    fn = _search or search
    good, bad, err = [], None, None
    for n in range(4):                       # up to 3 good pulls + 1 spare for a dead browser
        if n:
            time.sleep(gap)
        try:
            r = fn(query, lat, lng)
        except Exception as e:
            err = e
            continue
        if r.get("blocked"):
            bad = r
            break
        if not r.get("rows"):
            bad = r
            continue
        hit = next((h for h in (find(r["rows"], t) for t in targets if t) if h), None)
        good.append((hit["pos"] if hit else None, r))
        v = [9999 if p is None else p for p, _ in good]
        same_side = split is None or len({x <= split for x in v}) == 1
        if len(good) == 3 or (len(good) == 2 and abs(v[0] - v[1]) <= tol and same_side):
            break
    if not good:
        if bad is None:
            raise err
        return bad
    v = sorted(((9999 if p is None else p), i) for i, (p, _) in enumerate(good))
    res = good[v[len(v) // 2][1]][1]         # middle of 3; of 2, the worse one (never oversells)
    res["pulls"] = [p for p, _ in good]
    res["agreed"] = any(b[0] - a[0] <= tol for a, b in zip(v, v[1:]))
    return res


def rank_both(query, city=None, lat=None, lng=None, target=None, max_scrolls=14, gap=6):
    """Town-centred search (primary) + the old no-coordinates search, both kept. Returns {"centre", "nocoord"}."""
    if lat is None or lng is None:
        city = city or city_from_query(query)
        pt = city_centre(city) if city else None
        lat, lng = pt if pt else (None, None)
    res = {}
    if lat is not None:
        res["centre"] = search(query, lat, lng, max_scrolls)
        time.sleep(gap)
    else:
        res["centre"] = None                # couldn't place the town: say so, never silently use another city
    res["nocoord"] = search(query, None, None, max_scrolls)
    for k, v in res.items():
        if v is not None:
            hit = find(v["rows"], target)
            v["target"] = {"pos": hit["pos"] if hit else None, "name": hit["name"] if hit else None,
                           "place_id": hit["place_id"] if hit else None, "loaded": len(v["rows"])} if target else None
    return res


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = {}
    for flag in ("--city", "--target", "--top"):
        if flag in a:
            i = a.index(flag); opt[flag] = a[i + 1]; del a[i:i + 2]
    r = rank_both(a[0], city=opt.get("--city"), target=opt.get("--target"))
    top = int(opt.get("--top", 5))
    for k in ("centre", "nocoord"):
        v = r[k]
        if v is None:
            print(f"[{k}] town not found, pass --city"); continue
        print(f"[{k}] {v['url']}  loaded={len(v['rows'])} ads_skipped={len(v['ads'])} dupes_dropped={v['dupes']} blocked={v['blocked']}")
        for row in v["rows"][:top]:
            print(f"   #{row['pos']:>3} {row['name'][:44]:44} {row['rating'] or '-'} ({row['reviews'] if row['reviews'] is not None else '-'})")
        if v.get("target"):
            print(f"   TARGET: {v['target']}")
    print("JSON " + json.dumps(r))
