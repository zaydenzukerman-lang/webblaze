"""Live re-check of a site lead's stored problem claims (head 1210-120352-b022, Garbo proposal 1d92).

Problems drift: a re-audit on 12-10 found 3 desk leads whose headline problem was gone (a site that 'won't load' loaded,
a 'slow' site was fast, a 2023 footer was updated). One shared rule set, used by:
  - sequence.send(): step 0, site track only, on the day's new sends, right before drafting
  - leadfinder.rank(): the 06:00 run re-audits ~30 cached desk leads a day, oldest-audited first

check(domain, problems) -> dict(verdict, problems, dropped, headline, why, fresh)
  verdict 'ok'         : headline claim still true. problems = the stored claims that still hold, with TODAY's evidence.
                         Stored claims that are gone are dropped. New problems are never added here (those need site_verify).
  verdict 'gone'       : headline claim gone, or no real problem line left after dropping -> do not send it.
  verdict 'unverified' : the audit could not run (our network down, exception, server answered but page unreadable).
                         One retry after 30 s is done here. Never send a claim we could not check that day.
  verdict 'none'       : the lead cites no real problem (a 'Quick question about ...' opener): nothing to check.
Exception (head): a stored 'site won't load' headline counts as confirmed when today's fetch fails the same way.
Writes nothing. Needs network.
"""
import re, time, urllib.request, ssl
from datetime import datetime

# Same order sequence.problem_lines() picks the subject line from. Kinds outside this list (oldbuilder) never make a line.
ORDER = ("hacked", "cert", "insecure", "down", "placeholder", "localfile", "mobile", "outdated", "brokenimg", "title", "slow")
RETRY_SECS = 30
BROWSER_KINDS = ("brokenimg", "placeholder")   # claims site_verify confirmed in a real browser at queue time


def _year(ev):
    m = re.search(r"(\d{4})", ev or ""); return int(m.group(1)) if m else None


def old_year(y, now=None):
    """THE footer rule, shared with sequence.old_footer(): name a footer year only when it is really about 3 years old. With plain
    'this year - 3', 2024 became '3 years old' overnight on 01-01-2027, and "still says 2024" annoyed owners in late 2026. Counted from July 1."""
    n = now or datetime.now(); return bool(y) and y <= n.year - (3 if n.month >= 7 else 4)


def real_kinds(problems, now=None):
    """Kinds that produce a real problem sentence in the email (outdated only when old_year() says so)."""
    out = []
    for k, _, e in problems or []:
        if k not in ORDER: continue
        if k == "outdated" and not old_year(_year(e), now): continue
        if k not in out: out.append(k)
    return sorted(out, key=ORDER.index)


def headline(problems, now=None):
    r = real_kinds(problems, now); return r[0] if r else ""


def net_ok():
    """Is OUR connection up? A failed lead fetch only means 'their site' if a control fetch works."""
    for u in ("https://www.google.com/generate_204", "https://1.1.1.1/"):
        try: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=8, context=ssl.create_default_context()); return True
        except Exception: continue
    return False


def _audit(domain):
    """-> (fresh dict or None, why-unverified or '')"""
    import leadfinder as lf
    try: fresh = lf.deep_audit(domain)
    except Exception as e: return None, "audit error: %s" % (str(e).splitlines() or [type(e).__name__])[0][:100]
    kinds = {k for k, _, _ in fresh.get("problems", [])}
    if fresh.get("load_unconfirmed"):
        return fresh, "page could not be read (%s)" % ("HTTP %s" % fresh["http_error"] if fresh.get("http_error") else "empty body" if fresh.get("empty_body") is not None else "no proof either way")
    if "down" in kinds and not fresh.get("parked") and not net_ok():
        return fresh, "our network is down (control fetch failed too)"
    return fresh, ""


def _browser_read(domain):
    """One headless Chromium look (own playwright per call: check() runs in worker threads). -> (br dict or None, error or '')"""
    try:
        from playwright.sync_api import sync_playwright
        import site_verify
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            try: br = site_verify.browser_read(b, domain, want_images=True, want_placeholder=True)
            finally: b.close()
    except Exception as e: return None, "browser error: %s" % (str(e).splitlines() or [type(e).__name__])[0][:100]
    if not br.get("loaded"): return br, "page did not load in the browser (%s)" % (br.get("error") or "no response")[:80]
    return br, ""


def check(domain, problems, now=None, sleep=None, audit_none=False, browser=True):
    """audit_none=True (desk refresh): still run the audit for a lead with no claim, so the cache gets today's audit.
    browser=False skips the real-browser re-confirm of brokenimg/placeholder (tests only)."""
    now = now or datetime.now()
    hl = headline(problems, now)
    base = dict(verdict="", problems=list(problems or []), dropped=[], headline=hl, why="", fresh=None)
    if not hl:
        if not audit_none: return dict(base, verdict="none", why="no problem claim to check")
        fresh, why = _audit(domain)
        return dict(base, verdict="unverified" if why else "none", why=why or "no problem claim to check", fresh=fresh)
    fresh, why = _audit(domain)
    if why:
        (sleep or time.sleep)(RETRY_SECS); fresh, why = _audit(domain)   # head: retry once after 30 s
    base["fresh"] = fresh
    fk = {k: (k, p, e) for k, p, e in (fresh or {}).get("problems", [])}
    if why:
        # head exception: stored claim 'won't load' + today's fetch fails the same way (not because OUR network is down) = confirmed
        if hl == "down" and fresh is not None and fresh.get("load_unconfirmed") and not fresh.get("http_error") and net_ok():
            return dict(base, verdict="ok", why="site still does not load (%s)" % why)
        return dict(base, verdict="unverified", why=why)
    if "down" in fk and hl != "down":
        # 12-11 Hermes wb-1: the site did not load today (roofing-masters: python, curl and a real browser all failed), so a stored
        # placeholder/old-footer/etc. claim was NOT checked, not disproven. Treat it as 'unverified' (held, retried next send day,
        # call list after CLAIM_HOLD_DAYS) instead of 'gone' (skipped for good on a one-day outage).
        return dict(base, verdict="unverified", why="site did not load today, %s claim not checked (%s)" % (hl, fk["down"][2][:60]))
    if any(k == "slow" for k, _, _ in problems):
        # one timing flaps (lightchiropracticcare: fast, fast, then 6 s on 12-10). Same rule as site_verify at queue time:
        # re-time 3x and keep 'slow' only if the MEDIAN is >= SLOW_SECS, whatever the single audit fetch said.
        import site_verify
        st = site_verify.slow_retest(fresh.get("final") or "https://" + domain)
        if st["slow"]: fk["slow"] = ("slow", 3, "took %.0f seconds to start loading" % st["median"])
        else: fk.pop("slow", None)
    kept, dropped = [], []
    for k, p, e in problems:
        if k in fk: kept.append(list(fk[k]))      # today's evidence (a footer year or load time can change)
        else: dropped.append(k)
    bwhy = {}
    if browser and any(k in BROWSER_KINDS for k, _, _ in kept):
        # 12-10 wb-5: deep_audit's broken-image test is a plain HEAD on any <img>, and its placeholder test is a regex on raw HTML.
        # Both were confirmed in a real browser at queue time (site_verify), so re-confirm them the same way here.
        # condos305: the 12-08 browser-seen broken image loads now, but HEAD found a DIFFERENT 404 <img> nobody can see
        # (logo_bg.jpg) and the plain check said 'ok' -> the email would cite an image a visitor never sees.
        br, berr = _browser_read(domain)
        if berr:
            if any(k == hl for k, _, _ in kept if k in BROWSER_KINDS):
                return dict(base, verdict="unverified", why="browser check failed (%s)" % berr)
            dropped += [k for k, _, _ in kept if k in BROWSER_KINDS]; kept = [x for x in kept if x[0] not in BROWSER_KINDS]
        else:
            import site_verify
            bk, bd = site_verify.recheck_problems(dict(domain=domain, problems=[x for x in kept if x[0] in BROWSER_KINDS]), br)
            cant = [x for x in bd if "can't confirm" in x[3]]
            if any(x[0] == hl for x in cant): return dict(base, verdict="unverified", why="browser: %s" % cant[0][3])
            ev = {x[0]: x for x in bk}
            dropped += [x[0] for x in bd]
            for x in bd: fk.pop(x[0], None); bwhy[x[0]] = x[3]
            kept = [list(ev[x[0]]) if x[0] in ev else x for x in kept if x[0] not in BROWSER_KINDS or x[0] in ev]
    hl_new = headline(kept, now)
    if hl_new != hl:
        gone = "%s no longer true (%s)" % (hl, bwhy[hl]) if hl in bwhy else "%s no longer true" % hl if hl not in fk else "%s changed (%s)" % (hl, fk[hl][2][:60])
        return dict(base, verdict="gone", problems=kept, dropped=dropped, why=gone + ("; real lines left: %s" % ",".join(real_kinds(kept, now)) if real_kinds(kept, now) else ""))
    return dict(base, verdict="ok", problems=kept, dropped=dropped, why="dropped " + ",".join(dropped) if dropped else "all claims hold")
