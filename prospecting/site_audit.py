#!/usr/bin/env python3
"""
WebBlaze site audit — finds ONE true, specific, slightly embarrassing fact about a lead's website,
and turns it into a curiosity subject line + an opening line for the email.

Only claims what it actually measured:
  down      -> site wouldn't load at all over http and https: urllib (twice), curl AND a real browser all failed to connect
  outdated  -> footer copyright year is old (©2019 etc.)
  insecure  -> https doesn't work, site only loads over plain http ("Not secure" in Chrome)
  mobile    -> no mobile viewport tag (site isn't built for phones)
  slow      -> the page's HTML alone took 4+ seconds to arrive (real load is even longer)
  fallback  -> nothing found: a plain, personal question about their domain

Usage:
  python3 site_audit.py            # audits every domain in leads_maps_master.csv -> audit_cache.json
  from site_audit import audit, hook   # used by feed_campaign.py for new leads
"""
import csv, io, json, os, re, ssl, subprocess, threading, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

HERE  = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "audit_cache.json")
UA    = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
THIS_YEAR = int(time.strftime("%Y"))
YEAR_RE = re.compile(r'(?:©|&copy;|&#169;|copyright)\s*(?:©|&copy;)?\s*((?:19|20)\d{2})(?:(?:\s|&nbsp;|&#160;)*(?:-|–|—|&ndash;|&mdash;|&#8211;|&#8212;|&#x2013;|&#x2014;|to|through)(?:\s|&nbsp;|&#160;)*((?:19|20)\d{2}))?', re.I)
VIEWPORT_RE = re.compile(r'<meta\b[^>]*?\bname\s*=\s*\\?["\']?viewport\b', re.I)   # 12-08: any attribute order, unquoted (name=viewport) and JS-escaped (name=\"viewport\") count too
DYNAMIC_YEAR = re.compile(r'new Date\(\)\.getFullYear|date\(["\']Y["\']\)|{{\s*year|\[year\]|current_year', re.I)

def fetch(url, timeout=12):
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    r = urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())
    body = r.read(900_000).decode("utf-8", "ignore")
    return body, time.time() - t0, r.geturl()


# ---------- 'site down' needs proof (head 1208-121537-cb3e) ----------
# coolhomerepair.com + smcairconditioning.com (SiteGround / Google Cloud hosts) DROP any request whose User-Agent says
# "Chrome" but whose connection isn't Chrome: Python urllib, curl, and Playwright's Chromium 159 dressed as Chrome/131.
# The same sites load fine for Safari, curl's own UA, and an un-disguised headless Chromium. So one failed urllib fetch
# proves nothing. load_with_fallbacks() retries with a real browser UA + browser headers, then curl (its own network
# stack), then a real browser (Playwright, native UA). 'down' = curl AND the browser both failed to connect.
SAFARI_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
BROWSER_HDRS = {"User-Agent": SAFARI_UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9"}
CHALLENGE = re.compile(r"just a moment|attention required|access denied|verify you are human|checking your browser|cf-browser-verification|captcha", re.I)
CURL_CERT_EXIT = {35, 51, 58, 59, 60, 77, 83, 90, 91}    # TLS/cert problems: the server IS there (a cert claim, not 'down')
_PW_LOCK = threading.Lock()                               # one browser at a time, even from leadfinder's 16 audit threads


def _usable(html, status):
    """A real page, not an error page or a bot check."""
    if status and status >= 400: return False
    return bool(html) and not (len(html) < 6000 and CHALLENGE.search(html))


def _try_urllib(d, budget):
    out = []
    for u in ("https://" + d, "http://" + d):
        t0 = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers=BROWSER_HDRS), timeout=12, context=ssl.create_default_context())
            ttfb, chunks, size = time.time() - t0, [], 0
            while size < 900_000 and time.time() - t0 < budget:
                c = r.read(65536)
                if not c: break
                chunks.append(c); size += len(c)
            return dict(html=b"".join(chunks).decode("utf-8", "ignore"), secs=ttfb, final=r.geturl(), via="urllib+safari-ua"), out
        except urllib.error.HTTPError as e: out.append(("urllib", u, "answered", "HTTP %d" % e.code))
        except Exception as e: out.append(("urllib", u, "fail", "%s %s" % (type(e).__name__, str(e)[:80])))
    return None, out


def _try_curl(d):
    """curl = a different HTTP/TLS stack from Python. Safari UA + browser headers first, then curl's own UA."""
    out = []
    for ua in (SAFARI_UA, None):
        for u in ("https://" + d, "http://" + d):
            cmd = ["curl", "-sL", "--compressed", "--connect-timeout", "10", "-m", "20", "--max-filesize", "3000000",
                   "-H", "Accept: " + BROWSER_HDRS["Accept"], "-H", "Accept-Language: en-US,en;q=0.9",
                   "-w", "\n__WB__%{http_code} %{time_starttransfer} %{url_effective}"] + (["-A", ua] if ua else []) + [u]
            try: r = subprocess.run(cmd, capture_output=True, timeout=30)
            except Exception as e: out.append(("curl", u, "fail", str(e)[:80])); continue
            body, _, meta = r.stdout.decode("utf-8", "ignore").rpartition("\n__WB__")
            code, ttfb, final = (meta.split(" ", 2) + ["", "", ""])[:3]
            code = int(code) if code.isdigit() else 0
            who = "curl" + ("+safari-ua" if ua else "")
            if r.returncode == 0 and code and _usable(body, code):
                return dict(html=body[:900_000], secs=float(ttfb or 0), final=final or u, via=who), out
            if code: out.append((who, u, "answered", "HTTP %d%s" % (code, " (bot check)" if CHALLENGE.search(body[:6000]) else "")))
            elif r.returncode in CURL_CERT_EXIT: out.append((who, u, "answered", "TLS/cert error (curl exit %d)" % r.returncode))
            else: out.append((who, u, "fail", "curl exit %d" % r.returncode))
            if r.returncode == 6: return None, out          # host doesn't resolve: the other tries can't do better
    return None, out


def _try_browser(d):
    """Headless Chromium whose UA names its real version (a mismatched 'Chrome/131' is exactly what gets these sites to hang up)."""
    out = []
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return None, [("browser", d, "unavailable", "playwright import: %s" % str(e)[:60])]
    with _PW_LOCK:
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(headless=True)
                try:
                    ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s.0.0.0 Safari/537.36" % b.version.split(".")[0]
                    ctx = b.new_context(user_agent=ua)   # REAL version (a faked one gets hung up on); certs validated like urllib/curl
                    pg = ctx.new_page()
                    for u in ("https://" + d, "http://" + d):
                        try:
                            resp = pg.goto(u, timeout=20000, wait_until="domcontentloaded")
                            try: pg.wait_for_load_state("load", timeout=8000)
                            except Exception: pass
                            html, st = pg.content(), (resp.status if resp else None)
                            if _usable(html, st): return dict(html=html[:900_000], secs=None, final=pg.url, via="browser"), out
                            out.append(("browser", u, "answered", "HTTP %s%s" % (st, " (bot check)" if CHALLENGE.search(html[:6000]) else "")))
                        except Exception as e:
                            msg = str(e).splitlines()[0][:120]
                            out.append(("browser", u, "answered" if "ERR_CERT" in msg or "ERR_SSL" in msg else "fail", msg))
                finally: b.close()
        except Exception as e:
            out.append(("browser", d, "unavailable", "launch: %s" % str(e).splitlines()[0][:80]))
    return None, out


# 12-23: Chrome's own words for "THIS Mac has no network" (lid-closed dark wake). Proof about us, never about the site.
OFFLINE_RE = re.compile(r"ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|ERR_NETWORK_IO_SUSPENDED")
def load_with_fallbacks(d, budget=20):
    """Called after the normal fetch failed. -> dict with ONE of:
         html/secs/final/via : some method got the real page (audit it; secs None = no timing claim)
         answered=[...]      : the server answered (HTTP error, bot check, cert error) -> site is up, no 'down' claim
         down=True           : curl AND a real browser BOTH failed to connect, on https and http (2 independent failures)
         unknown=True        : not proven either way (e.g. browser couldn't start) -> no claim
       plus tries=[(method, url, result, detail), ...] as evidence."""
    d = d.lower().strip().removeprefix("www.")
    tries = []
    for step in (lambda: _try_urllib(d, budget), lambda: _try_curl(d), lambda: _try_browser(d)):
        got, t = step(); tries += t
        if got: got["tries"] = tries; return got
    if any(t[2] == "answered" for t in tries): return dict(answered=[t for t in tries if t[2] == "answered"], tries=tries)
    curl_failed = any(t[0].startswith("curl") for t in tries) and all(t[2] == "fail" for t in tries if t[0].startswith("curl"))
    browser_failed = any(t[0] == "browser" for t in tries) and all(t[2] == "fail" for t in tries if t[0] == "browser")
    if any(OFFLINE_RE.search(str(t[3])) for t in tries): return dict(unknown=True, offline=True, tries=tries)   # 12-23: we were offline, no claim
    if curl_failed and browser_failed: return dict(down=True, tries=tries)
    return dict(unknown=True, tries=tries)

def audit(domain):
    d = domain.lower().strip().removeprefix("www.")
    res = {"domain": d, "ok": False}
    html, secs, https_ok = None, None, False
    try:
        html, secs, final = fetch("https://" + d); https_ok = final.startswith("https://")
    except Exception:
        try:
            html, secs, final = fetch("http://" + d); https_ok = final.startswith("https://")
        except urllib.error.HTTPError:
            return res                      # server answered (bot block etc.): make no claim
        except Exception:
            time.sleep(4)                   # connection-level failure: re-check once before calling it down
            for u in ("https://" + d, "http://" + d):
                try: fetch(u, timeout=15); return res
                except urllib.error.HTTPError: return res
                except Exception: pass
            fb = load_with_fallbacks(d)     # 12-08 (cb3e): urllib twice is ONE method; 'down' needs curl + a real browser to fail too
            if fb.get("down"): res["down"] = True; res["down_tries"] = fb["tries"]; return res
            if fb.get("html") is None: return res      # server answered / unproven: make no claim
            html, secs, final = fb["html"], fb["secs"], fb["final"]; https_ok = final.startswith("https://"); res["fetched_via"] = fb["via"]
    res.update(ok=True, https=https_ok, secs=round(secs, 1) if secs is not None else None)
    res["mobile"] = bool(VIEWPORT_RE.search(html))
    years = []
    if not DYNAMIC_YEAR.search(html[-60000:]):     # skip sites that print the year with JS/templating
        for m in YEAR_RE.finditer(html[-60000:]):    # footer lives near the end of the page
            ys = [int(y) for y in m.groups() if y]
            years.append(max(ys))
    res["year"] = max(years) if years else None
    return res

def hook(a):
    """-> (kind, subject, opening line). Never claims anything we didn't measure."""
    d = a.get("domain", "your site")
    if a.get("down"):
        return ("down", "%s won't load" % d,
                "I tried to visit %s a couple of times and it wouldn't load at all, so anyone searching for you right now is hitting a dead end." % d)
    if a.get("ok"):
        y = a.get("year")
        if y and 1995 <= y <= THIS_YEAR - 3:   # 10-21: "still says 2024" in late 2026 annoyed owners; 3+ years only
            return ("outdated", "your website still says %d" % y,
                    "I was on %s and noticed the bottom of your site still says %d. When customers see an old year, a lot of them assume the business might be closed." % (d, y))
        if a.get("https") is False:
            return ("insecure", "%s shows \"not secure\"" % d,
                    "I pulled up %s and Chrome labels it \"Not secure\" because the site doesn't have a working SSL certificate. That warning scares a lot of customers away before they ever call." % d)
        if a.get("mobile") is False:
            return ("mobile", "%s on a phone" % d,
                    "I pulled up %s on my phone and it isn't built for mobile, so everything is tiny and hard to tap. Most of your customers are probably finding you from their phones." % d)
        if (a.get("secs") or 0) >= 4:
            s = int(round(a["secs"]))
            return ("slow", "%s took %d seconds to load" % (d, s),
                    "I pulled up %s and it took about %d seconds just to start loading. Most people give up on a site after about 3." % (d, s))
    return ("fallback", "quick question about %s" % d,
            "I was looking at %s and had a few ideas for making it bring in more customers." % d)

def load_cache():
    try: return json.load(open(CACHE))
    except Exception: return {}

def main():
    cache = load_cache()
    doms = []
    for r in csv.DictReader(io.open(os.path.join(HERE, "leads_maps_master.csv"), encoding="utf-8")):
        d = (r.get("domain") or "").lower().strip()
        if d and d not in cache and d not in doms: doms.append(d)
    print("auditing %d domains (%d cached)" % (len(doms), len(cache)), flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=24) as ex:
        for a in ex.map(audit, doms):
            cache[a["domain"]] = a; done += 1
            if done % 250 == 0:
                json.dump(cache, open(CACHE, "w")); print("  %d/%d" % (done, len(doms)), flush=True)
    json.dump(cache, open(CACHE, "w"))
    kinds = {}
    for a in cache.values():
        k = hook(a)[0]; kinds[k] = kinds.get(k, 0) + 1
    print("DONE", kinds, flush=True)

if __name__ == "__main__":
    main()
