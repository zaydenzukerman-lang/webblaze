"""Re-check a SITE lead before it can be emailed (head 1208-104945-5647).
A hand check of 35 READY SITE leads (12-08) failed 22: the pool 'city' is the Maps SEARCH town (wrong ~45% of the time),
'slow' was usually one cold first hit, and HEAD-request 'broken images' were fine in a real browser. So every SITE lead
now passes three automatic checks, from what the business's OWN site says, in one headless Chromium:
  1. location: area codes, ZIPs (with state), 'City, ST', schema.org address, Maps listing phone, South FL town names.
     Our emails say "South Florida businesses", so: out of state = drop, rest of Florida = hold, not found = hold.
  2. slow: re-timed 3 times (same time-to-first-byte measure as leadfinder.deep_audit); kept only if the MEDIAN is still slow.
  3. every other claim re-read in the browser: broken images (visible <img> that failed), copyright year actually
     shown, placeholder text shown, title, viewport tag on an iPhone, down.
verify() -> dict(verdict=pass|call|hold|drop, why, problems=<the claims that held up>, location=..., ...).
Results are cached in leadfinder/site_verify.json (sequence.queue() reads it; leadfinder.rank and the Cornifer refill write it).
CLI: python3 site_verify.py dom1 dom2 ...   (prints verdicts; --save writes the cache)"""
import json, os, re, ssl, statistics, sys, time, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "leadfinder", "site_verify.json")
MAX_AGE_DAYS = 14
YEAR = time.localtime().tm_year
SLOW_SECS = 4.0          # same bar as leadfinder.deep_audit's 'slow' claim

# ---------- 1. location ----------
SFL_AC = {"305", "786", "645", "954", "754", "561", "728"}          # Miami-Dade/Keys, Broward, Palm Beach (+ overlays)
NEAR_AC = {"772", "239", "863"}                                     # Treasure Coast, SW Florida, Okeechobee/Lake O: check service area
FL_AC = {"321", "324", "352", "386", "407", "448", "656", "689", "727", "813", "850", "904", "941"}
TOLL_FREE = {"800", "833", "844", "855", "866", "877", "888"}
STATES = set("AL AK AZ AR CA CO CT DE DC GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA "
             "RI SC SD TN TX UT VT VA WA WV WI WY PR".split())       # every state EXCEPT FL
STATE_NAMES = {"pennsylvania": "PA", "texas": "TX", "california": "CA", "arizona": "AZ", "new york": "NY", "new jersey": "NJ",
               "georgia": "GA", "alabama": "AL", "north carolina": "NC", "south carolina": "SC", "ohio": "OH", "illinois": "IL",
               "colorado": "CO", "nevada": "NV", "massachusetts": "MA", "virginia": "VA", "michigan": "MI", "tennessee": "TN",
               "louisiana": "LA", "maryland": "MD", "connecticut": "CT", "washington": "WA", "oregon": "OR", "utah": "UT"}
PHONE_RE = re.compile(r"(?<![\d/=.-])(?:\+?1[\s.-]?)?\(?([2-9]\d\d)\)?[\s.-]{0,2}([2-9]\d\d)[\s.-]([0-9]{4})(?!\d)")
TEL_RE = re.compile(r"""href=["']tel:([^"']+)""", re.I)
ST_ZIP_RE = re.compile(r"\b(FL|Fl|Fla\.?|Florida|[A-Z]{2}|" + "|".join(n.title() for n in STATE_NAMES) + r")[,.]?\s{1,3}(\d{5})(?:-\d{4})?\b")
# 'City, ST' without a ZIP: only codes that aren't also words/titles in FL pages ('Smith Law, PA' = P.A., 'Jane Doe, MD',
# 'Call Us, OR', 'Hours, IN'); those states are still caught by area code, ZIP or a spelled-out state name.
CITY_ST_CODES = sorted(STATES - set("OR IN ME OK HI OH DE AL MA PA CO ID MD MS DC LA PR".split()))
CITY_ST_RE = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){0,2}),\s?(" + "|".join(CITY_ST_CODES) + r")\b(?![a-z])")
CITY_STATENAME_RE = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){0,2}),\s?(" + "|".join(n.title() for n in STATE_NAMES) + r")\b")   # 'Bath, Pennsylvania'
LD_REGION = re.compile(r'"addressRegion"\s*:\s*"([^"]{2,20})"', re.I)
LD_ZIP = re.compile(r'"postalCode"\s*:\s*"(\d{5})', re.I)
SFL_PLACES = re.compile(r"\b(south florida|miami|broward|palm beach|fort lauderdale|ft\.? lauderdale|boca raton|hialeah|pembroke pines|"
                        r"miramar|coral springs|coral gables|delray beach|boynton beach|pompano beach|deerfield beach|davie|plantation|"
                        r"sunrise|weston|homestead|doral|kendall|aventura|wellington|lake worth|jupiter|coconut creek|margate|tamarac|"
                        r"lauderhill|lauderdale|hallandale|dania beach|cutler bay|palmetto bay|florida keys|key west|key largo|"
                        r"royal palm beach|greenacres|lantana|riviera beach|north palm beach|cooper city|parkland|southwest ranches|"
                        r"opa-?locka|sweetwater|tamiami|hollywood,? fl)\b", re.I)


def zip_zone(z):
    """FL ZIP -> 'sfl' (Miami-Dade, Broward, Palm Beach, Keys), 'near' (Treasure Coast), 'fl' (rest of Florida), None if not FL."""
    n = int(z)
    if 33001 <= n <= 33499: return "fl" if z in ("33440", "33471") else "sfl"     # Clewiston (Hendry), Moore Haven (Glades)
    if 34945 <= n <= 34997 or 32948 <= n <= 32971: return "near"                   # St Lucie/Martin, Indian River
    if 32004 <= n <= 34997: return "fl"
    return None


def location(text, html="", listing_phone=""):
    """Where the business is, from its own pages. -> dict(zone, why, evidence). zone: sfl | near_serves_sfl | near | fl | out | unknown."""
    ev = {"sfl": set(), "near": set(), "fl": set(), "out": set()}
    t = text or ""
    nums = {"".join(m.groups()) for m in PHONE_RE.finditer(t)}
    for raw in TEL_RE.findall(html or ""):
        dg = re.sub(r"\D", "", raw)[-10:]
        if len(dg) == 10: nums.add(dg)
    lp = re.sub(r"\D", "", listing_phone or "")[-10:]
    if len(lp) == 10: nums.add(lp)
    for n in nums:
        ac = n[:3]
        if ac in TOLL_FREE or n[3:6] == "555": continue
        z = "sfl" if ac in SFL_AC else "near" if ac in NEAR_AC else "fl" if ac in FL_AC else "out"
        ev[z].add("(%s) %s-%s" % (ac, n[3:6], n[6:]))
    for st, z in ST_ZIP_RE.findall(t):
        st0 = st.rstrip(".").lower()
        if st0 in ("fl", "fla", "florida"):
            zz = zip_zone(z)
            if zz: ev[zz].add("FL " + z)
        elif st.upper() in STATES or st0 in STATE_NAMES:
            if zip_zone(z) is None: ev["out"].add("%s %s" % (STATE_NAMES.get(st0, st.upper()), z))
    for city, st in CITY_ST_RE.findall(t):
        if city.lower() not in ("suite", "ste", "unit", "inc", "llc", "corp"): ev["out"].add("%s, %s" % (city, st))
    for city, st in CITY_STATENAME_RE.findall(t):
        if not (st.lower() == "washington" and city.lower() in ("george", "booker")): ev["out"].add("%s, %s" % (city, STATE_NAMES[st.lower()]))
    for reg in LD_REGION.findall(html or ""):
        r = reg.strip().upper()
        if r in STATES or reg.strip().lower() in STATE_NAMES: ev["out"].add("schema addressRegion " + reg.strip())
    for z in LD_ZIP.findall(html or ""):
        zz = zip_zone(z)
        if zz: ev[zz].add("schema postalCode " + z)
    places = sorted({m.group(1).lower() for m in SFL_PLACES.finditer(t)})
    s, nr, fl, out = (len(ev[k]) for k in ("sfl", "near", "fl", "out"))
    evidence = {k: sorted(v) for k, v in ev.items() if v}
    if places: evidence["sfl_places"] = places[:8]
    if s and s >= fl + out: zone, why = "sfl", "South FL: " + ", ".join(sorted(ev["sfl"])[:3])
    elif s: zone, why = "mixed", "mixed: South FL %s vs elsewhere %s" % (sorted(ev["sfl"])[:2], sorted(ev["fl"] | ev["out"])[:3])
    elif nr and places: zone, why = "near_serves_sfl", "Treasure Coast/SW FL (%s) but site names %s" % (", ".join(sorted(ev["near"])[:2]), ", ".join(places[:3]))
    elif nr and not out: zone, why = "near", "outside South FL: " + ", ".join(sorted(ev["near"] | ev["fl"])[:3])
    elif out and out >= fl + nr: zone, why = "out", "out of state: " + ", ".join(sorted(ev["out"])[:3])
    elif fl or nr: zone, why = "fl", "outside South FL: " + ", ".join(sorted(ev["fl"] | ev["near"])[:3])
    elif places and not out: zone, why = "sfl_soft", "only South FL town names on site (%s), no phone/ZIP" % ", ".join(places[:3])
    else: zone, why = "unknown", "no area code, ZIP or town found on the site"
    return dict(zone=zone, why=why, evidence=evidence)


LOC_VERDICT = {"sfl": "pass", "near_serves_sfl": "pass", "sfl_soft": "pass", "mixed": "hold", "near": "hold", "fl": "hold",
               "out": "drop", "unknown": "hold"}


# ---------- 2. slow ----------
def ttfb(url, connect=20):
    """Seconds to the first byte (connect + TLS + server think time), the same thing deep_audit's 'slow' claim measures."""
    t0 = time.time()
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept": "text/html"}),
                               timeout=connect, context=ssl._create_unverified_context())
    r.read(1); dt = time.time() - t0; r.close()
    return dt


def slow_retest(url, n=3, gap=2.0, timer=None):
    """Re-time n times. Keep the claim only if the MEDIAN is >= SLOW_SECS. A failed try counts as slow (it timed out)."""
    timer = timer or ttfb; ts = []
    for i in range(n):
        if i: time.sleep(gap)
        try: ts.append(round(timer(url), 2))
        except Exception: ts.append(99.0)
    med = statistics.median(ts)
    return dict(times=ts, median=med, slow=med >= SLOW_SECS)


# ---------- 3. browser re-read ----------
# scroll the whole page first: lazy images load and scroll-triggered widgets (Elementor 'elementor-invisible') become visible text
SCROLL_JS = """async () => {
  for (let y = 0; document.body && y < document.body.scrollHeight && y < 30000; y += 700) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); }
  window.scrollTo(0, 0); await new Promise(r => setTimeout(r, 1500));
}"""
BROKEN_JS = """() => {
  const vis = el => (el.checkVisibility ? el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) : el.getClientRects().length > 0);
  return Array.from(document.images).filter(i => {
      const s = i.currentSrc || i.src || '', r = i.getBoundingClientRect();
      // src="" placeholders (wowlaser: <img src="">, 0x0) are not a broken image a visitor sees
      return s && (i.getAttribute('src') || i.getAttribute('srcset')) && !s.startsWith('data:') && i.complete && i.naturalWidth === 0 && vis(i) && r.width >= 2 && r.height >= 2;
  }).map(i => i.currentSrc || i.src).slice(0, 20);
}"""
# placeholder text a visitor can see: visible now, or inside a slider/tab/hover box (psp-lawoffice: Lorem shows on hover).
# Not: text inside a display:none section nobody opens (hoffendenlaw 'badges hidden') or in a script/template (Elementor popups).
PLACEHOLDER_JS = r"""(pattern) => {
  const re = new RegExp(pattern, 'i'), out = [], SOFT = /hover|swiper|slick|owl-|carousel|slide|tab-pane|e-n-tab|tabs-content|accordion|elementor-invisible/i;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) {
    const el = n.parentElement; if (!el || /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|TEXTAREA)$/.test(el.tagName)) continue;
    const m = n.nodeValue.match(re); if (!m) continue;
    let how = '';
    if (el.checkVisibility ? el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) : el.getClientRects().length) how = 'visible';
    else {
      let e = el, dead = false, soft = false;
      while (e && e !== document.body) {
        const c = (e.className || '').toString();
        if (SOFT.test(c)) soft = true;
        else if (getComputedStyle(e).display === 'none') { dead = true; break; }
        e = e.parentElement;
      }
      if (!dead && soft) how = 'in a slider/tab/hover box';
    }
    if (how) out.push({text: m[0], how});
  }
  return out.slice(0, 5);
}"""
CHALLENGE = re.compile(r"just a moment|attention required|access denied|verify you are human|checking your browser|cf-browser-verification|captcha", re.I)


def _goto(pg, d):
    last = None
    for u in ("https://" + d, "http://" + d):
        try:     # neatwithknight.com: HTML in 0.2 s but one hung resource never fires 'load' -> don't wait on it forever
            resp = pg.goto(u, timeout=35000, wait_until="commit")     # (it never reaches domcontentloaded either: a blocking script)
            for st, ms in (("domcontentloaded", 20000), ("load", 12000)):
                try: pg.wait_for_load_state(st, timeout=ms)
                except Exception: pass
            pg.wait_for_timeout(2500); return resp, None
        except Exception as e: last = _err1(e, 160)
    return None, last


def chrome_ua(browser):
    """Desktop Chrome UA with the browser's own major version (no 'HeadlessChrome', no version mismatch)."""
    v = (getattr(browser, "version", "") or "131").split(".")[0]
    return "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s.0.0.0 Safari/537.36" % v


def browser_read(browser, d, want_phone=False, want_images=False, want_contact=False, want_placeholder=False):
    """One look at the site in headless Chromium. -> dict(loaded, status, blocked, text, html, title, final, broken[], phone_viewport)."""
    out = dict(domain=d, loaded=False)
    # 12-08 (cb3e): the UA must name the REAL Chromium version. Chromium 159 claiming 'Chrome/131' got hung up on by
    # coolhomerepair/smcairconditioning (ERR_HTTP2_PROTOCOL_ERROR / 502), which 'confirmed' a false 'site down'.
    ctx = browser.new_context(ignore_https_errors=True, viewport={"width": 1366, "height": 900}, user_agent=chrome_ua(browser))
    try:
        pg = ctx.new_page(); bad_net = []
        pg.on("response", lambda r: bad_net.append(r.url) if r.request.resource_type == "image" and r.status in (404, 410) else None)
        resp, err = _goto(pg, d)
        if resp is None and err: out["error"] = err; return out
        out.update(loaded=True, status=resp.status if resp else None, final=pg.url, title=(pg.title() or "")[:150])
        try: pg.evaluate(SCROLL_JS)
        except Exception: pass
        out["text"] = pg.evaluate("document.body ? document.body.innerText : ''") or ""
        out["html"] = pg.content()
        out["blocked"] = bool((out["status"] or 200) >= 400 or (len(out["text"]) < 400 and CHALLENGE.search(out["text"] + out["title"])))
        if want_images and not out["blocked"]:
            try: out["broken"] = pg.evaluate(BROKEN_JS)
            except Exception as e: out["broken_error"] = str(e)[:120]
            out["broken_net"] = sorted(set(bad_net))[:20]
        if want_placeholder and not out["blocked"]:
            try: out["placeholder"] = pg.evaluate(PLACEHOLDER_JS, _lf().PLACEHOLDER.pattern)
            except Exception as e: out["placeholder_error"] = str(e)[:120]
        if want_contact and not out["blocked"]:      # homepage had no phone/ZIP: read up to 2 contact/about pages too
            host = urllib.parse.urlparse(pg.url).netloc
            links = pg.evaluate("Array.from(document.querySelectorAll('a[href]')).map(a => a.href)") or []
            pick = []
            for h in links:
                p = urllib.parse.urlparse(h)
                if p.netloc == host and re.search(r"contact|about|location|service-area|areas", p.path, re.I) and h.split("#")[0] not in pick:
                    pick.append(h.split("#")[0])
            for h in pick[:2]:
                try:
                    pg.goto(h, timeout=25000, wait_until="load"); pg.wait_for_timeout(1200)
                    out["text"] += "\n" + (pg.evaluate("document.body ? document.body.innerText : ''") or "")
                    out["html"] += pg.content(); out.setdefault("contact_pages", []).append(h)
                except Exception: pass
    finally:
        ctx.close()
    phone_ph = want_placeholder and out["loaded"] and not out.get("blocked") and not out.get("placeholder")   # mobile-only sections
    if (want_phone or phone_ph) and out["loaded"]:
        ctx = browser.new_context(ignore_https_errors=True, viewport={"width": 390, "height": 664}, device_scale_factor=3, is_mobile=True,
                                  has_touch=True, user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        try:
            pg = ctx.new_page(); resp, err = _goto(pg, d)
            if resp is not None:
                out["phone_viewport"] = bool(pg.evaluate("!!document.querySelector('meta[name=viewport i]')"))
                out["phone_scroll_w"] = pg.evaluate("document.documentElement.scrollWidth")
                if phone_ph:
                    pg.evaluate(SCROLL_JS)
                    out["placeholder"] = [dict(h, how=h["how"] + " on iPhone") for h in pg.evaluate(PLACEHOLDER_JS, _lf().PLACEHOLDER.pattern)]
        except Exception: pass
        finally: ctx.close()
    return out


MAPS_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
PLACE_JS = """() => {
  const h1 = document.querySelector('h1'), q = s => document.querySelector(s);
  const lab = e => e ? (e.getAttribute('aria-label') || e.innerText || '').replace(/^(Address|Phone):\\s*/i, '').trim() : '';
  return {name: h1 ? h1.innerText.trim() : '', address: lab(q('[data-item-id="address"]')), phone: lab(q('[data-item-id^="phone:tel:"]')),
          web: Array.from(document.querySelectorAll('a[data-item-id="authority"]')).map(a => a.href),
          cards: Array.from(document.querySelectorAll('div[role=feed] > div')).map(c => {
              const a = c.querySelector('a[href*="/maps/place/"]'), w = c.querySelector('a[data-value="Website"]');
              return a ? {href: a.href, web: w ? w.href : ''} : null; }).filter(Boolean)};
}"""


def _same_site(url, d):
    h = urllib.parse.urlparse(url or "").netloc.lower().removeprefix("www.")
    return bool(h) and (h == d or h.endswith("." + d) or d.endswith("." + h))


def gbp_lookup(browser, d, name="", city=""):
    """Head 12-08 (1208-113748-e8be): the site names no place (neatwithknight, roofing-masters) -> read the business's own
    Google Maps listing. Only a listing whose Website link is this domain counts. Returns {found, name, address, phone, url}."""
    ctx = browser.new_context(locale="en-US", user_agent=MAPS_UA, viewport={"width": 1400, "height": 900})
    try:
        pg = ctx.new_page()
        for q in [d] + (["%s %s" % (name, city)] if name else []):
            try:
                pg.goto("https://www.google.com/maps/search/" + urllib.parse.quote(q.strip()), wait_until="domcontentloaded", timeout=45000)
                try: pg.click('button[aria-label*="Accept"], form[action*="consent"] button', timeout=2000)
                except Exception: pass
                pg.wait_for_timeout(4500); r = pg.evaluate(PLACE_JS)
                if not any(_same_site(w, d) for w in r["web"]):          # results list: open the card that links to this domain
                    hit = next((c for c in r["cards"] if _same_site(c["web"], d)), None)
                    if not hit: continue
                    pg.goto(hit["href"], wait_until="domcontentloaded", timeout=45000); pg.wait_for_timeout(3500); r = pg.evaluate(PLACE_JS)
                    if not any(_same_site(w, d) for w in r["web"]): continue
                return dict(found=True, name=r["name"], address=r["address"], phone=r["phone"], url=pg.url.split("/data=")[0][:200], query=q)
            except Exception as e: last = _err1(e)
        return dict(found=False)
    finally: ctx.close()


def gbp_location(g):
    """Zone from a listing found by gbp_lookup: same reader as the site (address ZIP/'City, FL' + phone area code)."""
    g = g or {}
    if not g.get("found"): return dict(zone="unknown", why="no area code, ZIP or town on the site, and no Google listing links to it", evidence={})
    loc = location(g.get("address") or "", "", g.get("phone") or "")
    loc["via"] = "Google listing"; loc["gbp"] = {k: g.get(k) or "" for k in ("name", "address", "phone", "url")}
    loc["why"] = "Google listing '%s': %s" % (g.get("name") or "", loc["why"]) if loc["zone"] != "unknown" else \
                 "no place on the site, and the Google listing '%s' shows no address or phone" % (g.get("name") or "")
    return loc


def _lf():
    sys.path.insert(0, HERE); import leadfinder
    return leadfinder


def _err1(e, n=120):
    """First line of an exception's text; never IndexError on an empty message (de06)."""
    return ((str(e).strip().splitlines() or [type(e).__name__])[0])[:n]


def plain_read(d):
    """Head 12-08 (1208-141837-de06): the page over plain HTTP when the browser hit a bot check / 403. https first, then http:
    moversofmiami.com has the HOST's cert (hostname mismatch) on https and its real answer only on http. -> html str, or None
    if neither answered (None = unknown: never treat it as an empty page)."""
    lf = _lf()
    for u in ("https://" + d, "http://" + d):
        try: return lf.fetch_bounded(u)[0] or ""
        except Exception: continue
    return None


def parked(br):
    """sequence.PARKED_RE (cPanel default / parked / suspended / for sale) on the browser's page (or the plain-HTTP re-read
    of a blocked page), '' if a real site."""
    if not br.get("loaded"): return ""
    sys.path.insert(0, HERE); import sequence
    m = sequence.PARKED_RE.search("<!-- final-url: %s -->\n" % (br.get("final") or "") + (br.get("html") or "")[:20000] + (br.get("plain_html") or "")[:20000])
    return m.group(0)[:40] if m else ""


def recheck_problems(lead, br, timer=None):
    """-> (kept, dropped): the lead's problem claims that still hold up in the browser / on re-test, and the ones that don't."""
    lf = _lf(); import site_audit
    kept, dropped = [], []
    d = lead["domain"]; url = (br.get("final") if br.get("loaded") else None) or lead.get("website") or "https://" + d
    text, html_ = br.get("text") or "", br.get("html") or ""
    blocked = br.get("blocked")
    raw_title = None     # None = the page could not be read at all (stays None if the plain re-read fails too)
    if blocked:          # bot check (lamelec.com: headless gets 403, people get the page): re-read what plain HTTP sees
        html_, text = "", ""
        h = br["plain_html"] if "plain_html" in br else plain_read(d)
        if h is not None:
            br["plain_html"] = html_ = h      # parked() reads it too (moversofmiami: http = cPanel default page)
            text = re.sub(r"\s+", " ", lf.html.unescape(lf.STRIP.sub(" ", html_)))
            t = lf.TITLE_RE.search(html_); raw_title = re.sub(r"\s+", " ", lf.html.unescape(t.group(1) or "")).strip() if t else ""
    for p in lead.get("problems") or []:
        k, pts, ev = p[0], p[1], p[2]
        why = None
        if k == "down":
            pk = parked(br)
            if pk: ev = "site did not load (homepage is a hosting placeholder: %s)" % pk
            elif br.get("loaded") and not blocked: why = "site loads in a real browser"
            elif br.get("loaded") and ((br.get("status") or 200) < 500 or CHALLENGE.search((br.get("text") or "") + (br.get("title") or ""))):
                why = "server answered (HTTP %s%s), so the site is up" % (br.get("status"), ", bot check" if CHALLENGE.search((br.get("text") or "") + (br.get("title") or "")) else "")   # 12-08 cb3e
        elif not br.get("loaded"):
            why = None if k in ("cert", "insecure", "hacked", "localfile", "oldbuilder") else "site did not load in the browser, can't confirm"
        elif k == "slow":
            st = slow_retest(url, timer=timer)
            if st["slow"]: ev = "took %.0f seconds to start loading (3 tries: %s)" % (st["median"], ", ".join("%.1f" % x for x in st["times"]))
            else: why = "re-timed 3x, median %.1f s (%s)" % (st["median"], ", ".join("%.1f" % x for x in st["times"]))
        elif k == "brokenimg":
            if blocked: why = "browser got a bot check, can't confirm images"
            else:
                b = [u for u in br.get("broken") or [] if not u.startswith("data:")]
                if b: ev = "%d broken image%s (e.g. %s)" % (len(b), "s" if len(b) > 1 else "", (urllib.parse.unquote(b[0].split("?")[0].rstrip("/").split("/")[-1]) or b[0])[:40])
                else: why = "0 broken images in a real browser"
        elif k == "outdated":
            ys = [max(int(y) for y in m.groups() if y) for m in site_audit.YEAR_RE.finditer(text)]
            if blocked and not ys: why = "browser got a bot check, can't confirm the year"
            elif not ys: why = "no copyright year shown on the page in a real browser"
            elif max(ys) > YEAR - 2: why = "page shows copyright %d" % max(ys)
            else:
                y = max(ys); pts = 6 if y <= YEAR - 5 else 3; ev = "footer copyright says %d" % y
        elif k == "placeholder":
            if blocked:
                # 12-16 Hermes: roofing-masters' host firewall (xpguard 'Security check', HTTP 403) answered the browser AND the
                # plain re-read, so 'no Lorem ipsum' only meant 'page not read' -> claim_check said GONE (skipped for good).
                # Plain re-read failed or is itself a bot wall = unknown, like 'title' and 'outdated' above.
                if raw_title is None or (len(text) < 400 and (CHALLENGE.search(text + raw_title) or re.search(r"security check", raw_title, re.I))):
                    why = "bot check in the browser and the plain re-read is blocked too, can't confirm the placeholder"
                elif not lf.PLACEHOLDER.search(text): why = "placeholder text not on the page any more"
            elif "placeholder" in br:
                hits = br["placeholder"]
                if hits: ev = 'placeholder text visible on page: "%s"%s' % ((hits[0].get("text") or "")[:40], "" if hits[0].get("how") == "visible" else " (%s)" % hits[0].get("how"))
                else: why = "placeholder text not visible in a real browser (hidden section or page code only)"
            elif not lf.PLACEHOLDER.search(text): why = "placeholder text not visible in a real browser"
        elif k == "title":
            # de06: was `(raw_title if blocked else br.get("title") or "").strip()` -> None.strip() when blocked and the
            # plain re-read failed (moversofmiami.com). Unread page = unknown = no claim (a negative claim needs a positive read).
            if blocked and raw_title is None: why = "bot check in the browser and the plain re-read failed, can't confirm the title"
            else:
                t = ((raw_title if blocked else br.get("title")) or "").strip()
                if t and not lf.GENERIC_TITLE.search(t): why = 'browser shows title "%s"' % t[:50]
        elif k == "mobile":
            if blocked: pass   # deep_audit already read desktop + iPhone HTML over plain HTTP; the browser can't see past the bot check
            elif br.get("phone_viewport") is True: why = "iPhone page has a viewport tag (added by script)"
            elif br.get("phone_viewport") is None: why = "iPhone view not checked"
        if why: dropped.append([k, pts, ev, why])
        else: kept.append([k, pts, ev])
    return kept, dropped


def verify(lead, browser, timer=None, gbp="default"):
    """Full check of one SITE lead. verdict: pass (send), call (site down: call list), hold (keep out of sends), drop."""
    d = (lead.get("domain") or "").strip().lower().removeprefix("www.")
    if gbp == "default": gbp = gbp_lookup if browser is not None else None     # tests pass browser=None: no Maps
    kinds = {p[0] for p in lead.get("problems") or []}
    br = browser_read(browser, d, want_phone="mobile" in kinds, want_images="brokenimg" in kinds, want_placeholder="placeholder" in kinds)
    if not br.get("loaded") and "ERR_NAME_NOT_RESOLVED" in (br.get("error") or "") and "down" not in kinds:   # drbradkern.net: domain gone (NXDOMAIN) = site down
        import socket
        try: socket.getaddrinfo(d, 443); gone = False
        except socket.gaierror: gone = True
        if gone: lead = dict(lead, problems=[["down", 10, "site did not load (the domain no longer exists)"]]); kinds = {"down"}
    if not br.get("loaded") and "down" not in kinds:   # loaded for the audit, not now: prove nothing, re-check next run (not cached)
        return dict(domain=d, checked=time.strftime("%F %T"), verdict="hold", why="retry: site did not load in the browser just now (%s)" % (br.get("error") or "")[:80],
                    loaded=False, problems=lead.get("problems") or [], dropped_problems=[], location={}, nocache=True)
    loc = location(br.get("text") or "", br.get("html") or "", lead.get("phone") or "")
    if loc["zone"] == "unknown" and br.get("loaded") and not br.get("blocked"):
        br2 = browser_read(browser, d, want_contact=True)
        if br2.get("loaded"):
            loc = location(br2.get("text") or "", br2.get("html") or "", lead.get("phone") or ""); loc["pages"] = br2.get("contact_pages", [])
    if br.get("blocked") and loc["zone"] in ("unknown", "sfl_soft"):     # bot check: read the plain-HTTP page instead
        h = br["plain_html"] if "plain_html" in br else plain_read(d)
        if h is not None:
            br["plain_html"] = h
            loc = location(re.sub(r"\s+", " ", _lf().html.unescape(_lf().STRIP.sub(" ", h))), h, lead.get("phone") or ""); loc["via"] = "plain HTTP (browser bot check)"
    if loc["zone"] == "unknown" and gbp is not None:     # e8be: nothing on the site -> the business's own Google listing decides
        try: loc = gbp_location(gbp(browser, d, lead.get("name") or "", lead.get("city") or ""))
        except Exception as e: loc = dict(loc, why=loc["why"] + " (Google listing check failed: %s)" % str(e)[:80])
    kept, dropped = recheck_problems(lead, br, timer=timer)
    res = dict(domain=d, checked=time.strftime("%F %T"), loaded=br.get("loaded", False), blocked=br.get("blocked", False),
               status=br.get("status"), location=loc, problems=kept, dropped_problems=dropped)
    if br.get("error"): res["error"] = br["error"]
    pk = parked(br)
    if pk and not any(p[0] == "down" for p in kept):
        kept = [["down", 10, "site did not load (homepage is a hosting placeholder: %s)" % pk]]; res["problems"] = kept
    down = any(p[0] == "down" for p in kept)
    lv = LOC_VERDICT[loc["zone"]]
    if down:
        if loc["zone"] == "out": res.update(verdict="drop", why="site down and listing phone is out of state")
        else: res.update(verdict="call", why="site down in a real browser too (call list)")
    elif lv == "drop": res.update(verdict="drop", why=loc["why"])
    elif lv == "hold": res.update(verdict="hold", why=loc["why"])
    elif not kept: res.update(verdict="drop", why="problem not reproduced: " + "; ".join("%s (%s)" % (p[0], p[3]) for p in dropped))
    else: res.update(verdict="pass", why=loc["why"] + "; problems held up: " + ", ".join(p[0] for p in kept))
    return res


class Verifier:
    """One headless Chromium for a batch (closed on exit). v.check(lead) uses the cache when the lead's claims are unchanged."""
    def __init__(self, cache_path=CACHE, use_cache=True, save=True):
        self.cache_path, self.use_cache, self.save = cache_path, use_cache, save
        try: self.cache = json.load(open(cache_path))
        except Exception: self.cache = {}
        self._pw = self._b = None; self.n_new = 0

    def __enter__(self): return self

    def __exit__(self, *a):
        if self._b: self._b.close()
        if self._pw: self._pw.stop()
        if self.save and self.n_new: self.flush()

    def flush(self):
        tmp = self.cache_path + ".tmp"; json.dump(self.cache, open(tmp, "w"), indent=1); os.replace(tmp, self.cache_path)

    def browser(self):
        if self._b is None:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start(); self._b = self._pw.chromium.launch(headless=True)
        return self._b

    def cached(self, lead):
        c = self.cache.get(lead["domain"].lower().removeprefix("www."))
        if not c or not self.use_cache: return None
        try: age = (time.time() - time.mktime(time.strptime(c["checked"], "%Y-%m-%d %H:%M:%S"))) / 86400
        except Exception: return None
        claims = sorted(p[0] for p in lead.get("problems") or [])
        if age > MAX_AGE_DAYS or c.get("claims") != claims: return None
        return c

    def check(self, lead):
        c = self.cached(lead)
        if c: return c
        try: res = verify(lead, self.browser())
        except Exception as e:      # a crashed check proves nothing: hold, never pass
            res = dict(domain=lead["domain"], checked=time.strftime("%F %T"), verdict="hold", why="check failed: %s" % _err1(e),
                       problems=lead.get("problems") or [], dropped_problems=[], location={})
        res["claims"] = sorted(p[0] for p in lead.get("problems") or [])
        if not res["why"].startswith("check failed") and not res.get("nocache"):
            self.cache[res["domain"]] = res; self.n_new += 1
            if self.save and self.n_new % 5 == 0: self.flush()
        return res


def verdict_for(domain, cache_path=CACHE):
    """sequence.py's offline read: the cached verdict dict for a domain, or None."""
    try: return json.load(open(cache_path)).get(domain.lower().removeprefix("www."))
    except Exception: return None


if __name__ == "__main__":
    doms = [a for a in sys.argv[1:] if not a.startswith("--")]
    with Verifier(save="--save" in sys.argv, use_cache="--fresh" not in sys.argv) as v:
        for d in doms:
            r = v.check(dict(domain=d, problems=[]))     # CLI = location only (no claims to re-test)
            print("%-34s %-16s %s" % (d, (r.get("location") or {}).get("zone"), (r.get("location") or {}).get("why", r["why"])))
