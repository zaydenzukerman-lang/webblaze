"""Submit every form on a preview the way a prospect would and report what happens.

Prospects poke their preview: they type into the contact/quote form and press Send. A preview form must
(a) not navigate to a 404 / blank page, (b) not throw a JS error, (c) show a visible, honest message
(it's a preview, nothing was sent; call/email them instead). This serves ~/webblaze/docs on localhost,
fills every visible field with test data, submits, and reports the visible message per form.

Usage: python3 ~/webblaze/scripts/formcheck.py <slug> [more...] | --unsent   [--all-pages]
  default: one page per distinct form signature (field names); --all-pages tests every page.
Handles step-by-step forms (walks Next until the last step) and pickers (onsubmit="return false" + a link that
prefills the contact page: follows the link). Several slugs = one browser process per slug, 240 s cap each.
A form that opens a map in a new tab (directions) is OK; a new tab to anywhere else is a FAIL to look at.
NOTHING LEAVES THIS MAC: any submit to another server is stopped and answered here, and reported as a FAIL
("really sends to ..."). Learned 2027-01-02: three test submits reached a client's real HubSpot form.
Exit 1 if any form navigates to an error, throws, or shows no message.
"""
import os, sys, re, glob, threading, http.server, socketserver, functools, hashlib
from playwright.sync_api import sync_playwright

ROOT = os.path.expanduser("~/webblaze")
PORT = 8765 + os.getpid() % 500
DIALOGS, TABS, SENT = [], [], []
MAPS = re.compile(r"https://(www\.google\.com/maps|maps\.google\.com|maps\.apple\.com)/")


def guard(rt):
    """Stop everything that would hand form data to another server: any non-GET, and any page change off this site."""
    q = rt.request
    if q.url.startswith((f"http://127.0.0.1:{PORT}/", "data:", "blob:", "about:")):
        return rt.continue_()
    main_nav = False
    if q.is_navigation_request():
        try: main_nav = q.frame.parent_frame is None
        except Exception: main_nav = True      # a page still opening: treat as the main page
    try: body = q.post_data or ""
    except Exception: body = ""                # binary
    leak = any(x in q.url + body for x in ("test@example.com", "test%40example.com", "3055550123"))   # our test data
    if not q.is_navigation_request() and not leak:
        f = q.frame                            # an embedded map or calendar talking to its own server: not our form
        if f.parent_frame and f.url.startswith("http") and not f.url.startswith(f"http://127.0.0.1:{PORT}/"):
            return rt.continue_()
    if q.method in ("GET", "HEAD") and not main_nav and not leak:
        return rt.continue_()                  # fonts, maps, photos, embedded calendars loading
    if q.method != "OPTIONS":
        SENT.append(f"{q.method} {q.url.split('?')[0][:110]}")
    rt.fulfill(status=200, content_type="application/json", body="{}",
               headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    h = functools.partial(Quiet, directory=f"{ROOT}/docs")
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def form_pages(slug, all_pages):
    seen, out = set(), []
    for p in sorted(glob.glob(f"{ROOT}/docs/{slug}/**/*.html", recursive=True)):
        t = open(p, encoding="utf-8", errors="ignore").read()
        forms = re.findall(r"<form\b.*?</form>", t, re.S | re.I)
        forms = [f for f in forms if 'role="search"' not in f[:200]]
        if not forms:
            continue
        lang = (re.search(r'<html[^>]*\blang="?([a-z]{2})', t, re.I) or ["", "en"])[1].lower()   # a Spanish copy of a form is its own form
        sig = hashlib.md5("|".join([lang] + sorted(set(re.findall(r'name="([^"]+)"', "".join(forms))))).encode()).hexdigest()
        if all_pages or sig not in seen:
            seen.add(sig)
            out.append("/" + os.path.relpath(p, f"{ROOT}/docs").replace("index.html", ""))
    return out


FILL = """(form) => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  for (const el of form.querySelectorAll('input, textarea, select')) {
    if (!vis(el) || el.disabled || el.readOnly) continue;
    if (el.tabIndex < 0 && (el.getAttribute('aria-hidden') === 'true' || el.closest('[aria-hidden=true]'))) continue;   // spam trap: a person can't reach it
    const t = (el.type || '').toLowerCase(), n = (el.name + ' ' + el.id + ' ' + (el.placeholder||'')).toLowerCase();
    if (['hidden','submit','button','reset','file','image'].includes(t)) continue;
    if (t === 'radio') { if (!form.querySelector(`input[type=radio][name="${el.name}"]:checked`)) el.click(); continue; }
    if (t === 'checkbox') { if (el.required && !el.checked) el.click(); continue; }
    if (el.tagName === 'SELECT') { const o = [...el.options].find(o => o.value); if (o) el.value = o.value; continue; }
    let v = 'Test Person';
    if (t === 'email' || /mail/.test(n)) v = 'test@example.com';
    else if (t === 'tel' || /phone|tel/.test(n)) v = '3055550123';
    else if (t === 'date') v = '2027-01-15';
    else if (t === 'time') v = '10:00';
    else if (t === 'number') v = '2';
    else if (/zip/.test(n)) v = '33101';
    else if (el.tagName === 'TEXTAREA') v = 'Testing the form, please ignore.';
    el.value = v; el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true}));
  }
}"""


def test(page, base, path):
    res, nav = [], []
    # the page's own status code: a form that POSTs to a static page gets 405/501, whose title never says "404"
    page.on("response", lambda r: nav.append(r.status) if r.request.is_navigation_request() and r.frame == page.main_frame else None)
    page.goto(base + path, wait_until="domcontentloaded", timeout=20000)
    n = page.locator("form:not([role=search])").count()
    for i in range(n):
        page.goto(base + path, wait_until="domcontentloaded", timeout=20000)
        form = page.locator("form:not([role=search])").nth(i)
        if not form.is_visible():
            # hidden forms (modals) count only if something opens them; skip
            res.append((path, i, "SKIP", "form not visible on load")); continue
        before = page.inner_text("body"); DIALOGS.clear(); TABS.clear(); SENT.clear()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)[:120]))
        url0 = page.url
        # PICKER: form that never submits (onsubmit="return false") and hands off through a link -> follow the link
        link = form.locator("a[href]:not([href^='tel:']):not([href^='mailto:'])")
        if (form.get_attribute("onsubmit") or "").replace(" ", "").startswith("returnfalse") and link.count():
            try:
                link.last.click(force=True, timeout=4000)
            except Exception as e:
                res.append((path, i, "FAIL", f"picker link click failed: {str(e)[:80]}")); continue
        else:
            try:
                # MULTI-STEP: walk visible fieldsets (fill, pick first radio, press the forward button) until the last step
                for _ in range(6):
                    form.evaluate(FILL)
                    for fs in form.locator("fieldset:visible").all():
                        r = fs.locator("input[type=radio]")
                        if r.count() and not fs.locator("input[type=radio]:checked").count():
                            r.first.check(force=True)
                    sub = form.locator("button[type=submit]:visible, input[type=submit]:visible, button:not([type]):visible")
                    fwd = [x for x in form.locator("button:visible").all()
                           if x.inner_text().strip().lower() not in ("back", "previous", "prev")]
                    if sub.count() or not fwd:
                        break
                    fwd[-1].click(force=True); page.wait_for_timeout(400)
                form.evaluate(FILL)
                btn = form.locator("button[type=submit]:visible, input[type=submit]:visible, button:not([type]):visible").first
                if btn.count():
                    btn.click(force=True, timeout=4000)
                else:
                    form.evaluate("f => f.requestSubmit()")
            except Exception as e:
                res.append((path, i, "FAIL", f"submit click failed: {str(e)[:80]}")); continue
        page.wait_for_timeout(1200)
        if SENT:
            res.append((path, i, "FAIL", f"really sends to {SENT[0]} (stopped here, nothing was sent)")); continue
        invalid = form.evaluate("f => [...f.elements].filter(e => e.willValidate && !e.checkValidity()).map(e => e.name || e.id || e.type)") if page.url == url0 else []
        if page.url.split("#")[0] != url0.split("#")[0]:
            st = page.evaluate("() => document.title")
            resp_ok = (nav or [0])[-1] < 400 and "404" not in st.lower() and "not found" not in page.inner_text("body")[:500].lower()
            res.append((path, i, "OK" if resp_ok else "FAIL", f"navigated to {page.url.replace(base,'')} [{st[:50]}] http {(nav or ['?'])[-1]}")); continue
        if TABS:   # e.g. "Get directions" opens the map in a new tab: the visitor does see something
            tab = TABS[0]
            try: tab.wait_for_url(re.compile("^https?:"), wait_until="commit", timeout=8000)
            except Exception: pass
            u = tab.url; tab.close()
            good = MAPS.match(u) and not errs
            res.append((path, i, "OK" if good else "FAIL", ("JS error: " + errs[0]) if errs else "opens a new tab: " + u[:110])); continue
        after = page.inner_text("body")
        new = [l.strip() for l in after.splitlines() if l.strip() and l.strip() not in before]
        if DIALOGS:
            new = ["[alert] " + DIALOGS[0]] + new
        hit = [l for l in new if re.search(r"preview|not sent|nothing was sent|wasn.t sent|demo|vista previa|no se envi", l, re.I)]
        msg = (hit[0] if hit else " / ".join(new))[:160]
        if errs:
            res.append((path, i, "FAIL", "JS error: " + errs[0]))
        elif not new and invalid:
            res.append((path, i, "FAIL", "browser validation blocked (fill missed): " + ",".join(invalid)))
        elif not new:
            res.append((path, i, "FAIL", "no visible message after submit"))
        elif not hit:
            res.append((path, i, "WARN", "message doesn't say it's a preview: " + msg))
        else:
            res.append((path, i, "OK", msg))
    return res


def new_page(b):
    ctx = b.new_context(viewport={"width": 1366, "height": 900}, service_workers="block")
    ctx.on("dialog", lambda d: (DIALOGS.append(d.message), d.dismiss()))
    ctx.route("**/*", guard)     # first = lowest priority: the maps rule below wins
    # maps answered here: from Europe Google shows a cookie page first, and the address is all we need to see
    ctx.route(MAPS, lambda rt: rt.fulfill(status=200, content_type="text/html", body="map"))
    page = ctx.new_page(); ctx.on("page", lambda t: TABS.append(t)); page.set_default_timeout(8000)
    return page


def main():
    a = sys.argv[1:]
    if "--unsent" in a:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from a11ycheck import unsent_slugs
        slugs = unsent_slugs()
    else:
        slugs = [x.strip("/") for x in a if not x.startswith("--")]
    if len(slugs) > 1:
        # one browser per slug: a long single session stalled for minutes on this (busy) Mac
        import subprocess
        bad = 0
        extra = [x for x in a if x == "--all-pages"]
        for slug in slugs:
            try:
                r = subprocess.run([sys.executable, "-u", os.path.abspath(__file__), slug] + extra,
                                   capture_output=True, text=True, timeout=240)
                sys.stdout.write(r.stdout); sys.stdout.flush(); bad += r.returncode != 0
            except subprocess.TimeoutExpired as e:
                out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
                sys.stdout.write(out); print(f"FAIL {slug}: check stalled > 240s (re-run alone)", flush=True); bad += 1
        sys.exit(1 if bad else 0)
    srv = serve(); base = f"http://127.0.0.1:{PORT}"
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = new_page(b)
        for slug in slugs:
            if not slug or not os.path.isdir(f"{ROOT}/docs/{slug}"):
                print(f"FAIL {slug!r}: no such preview in docs/", flush=True); bad += 1; continue
            for path in form_pages(slug, "--all-pages" in a):
                for (pth, i, st, msg) in test(page, base, path):
                    bad += st == "FAIL"
                    print(f"{st:4} {pth} form{i}: {msg}", flush=True)
        b.close()
    srv.shutdown()
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
