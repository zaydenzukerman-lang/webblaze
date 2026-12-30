"""Accessibility self-check for a built preview: the six failures WebAIM Million 2026 finds on most home pages
(low-contrast text, image alt, form labels, empty links, empty buttons, <html lang>), run with axe-core
(the engine inside Lighthouse) on EVERY page, in a real browser, at desktop width.

Usage: python3 ~/webblaze/scripts/a11ycheck.py ~/webblaze/docs/<slug> [more...]   (exit 1 = a violation; public/<slug> works too)
       python3 ~/webblaze/scripts/a11ycheck.py --unsent      (every preview in previews.json not emailed yet)
Options: -v = list every failing element (default: first 3 per rule per page)
         --mobile = 390x844 phone width (sticky call bars, mobile-only layouts) + opens the menu on each homepage and checks it too,
                    + 'edge-text': visible text closer than 8px to the left/right screen edge (or running off it) on every page
                    + 'cramped-text': a 6+ word paragraph squeezed under 130px wide (< 3 words a line, <br> breaks not counted), e.g. a 2-col grid
                      whose inline style beats the phone media rule; names the grid/flex parent that causes it
Big runs: one slug per process with a time cap (perl -e 'alarm 600; exec @ARGV' python3 ...) so one stuck page can't stall the rest.
Automated checks find only part of the problems: never call a site 'ADA compliant' because this passes.
"""
import os, sys, json, glob, threading, functools, http.server, socketserver
from playwright.sync_api import sync_playwright

ROOT = os.path.expanduser("~/webblaze/docs")
AXE = os.path.expanduser("~/webblaze/node_modules/axe-core/axe.min.js")
RULES = ["color-contrast", "image-alt", "label", "link-name", "button-name", "html-has-lang"]
# Reveal-on-scroll sites start text at opacity 0; axe would score that faded text. Show everything first.
SHOW = "*,*::before,*::after{animation:none!important;transition:none!important}" \
       ".reveal,.fade,.fade-up,.fadeup,[data-reveal],[data-aos]{opacity:1!important;transform:none!important}"


def unsent_slugs():
    sys.path.insert(0, os.path.expanduser("~/webblaze/prospecting"))
    import sequence as s
    db = {x["domain"]: x for x in s.jload(s.DB, [])}
    sent = set(s.jload(s.LF_SENT, [])); pv = s.jload(s.PREVIEWS, {})
    on_call = {c.get("domain") for c in s.jload(s.CALL_LIST, [])}
    out = []
    for d, slug in pv.items():
        r = db.get(d)
        if (not r or r["status"] == "approved") and d not in sent and d not in on_call:
            out.append(slug)
    return out


# Find the visible hamburger/menu toggle at phone width (buttons, labels for checkbox hacks, links).
FIND_TOGGLE = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && r.top < innerHeight; };
  const els = [...document.querySelectorAll('button, [role=button], label, a, div, span')].filter(vis);
  const hit = e => /menu|navigation/i.test(e.getAttribute('aria-label') || '') ||
    /(^|[\\s_-])(burger|hamburger|menu-?btn|menu-?toggle|nav-?toggle|navbtn|menu|toggle|mbtn|hamb)([\\s_-]|$)/i.test(e.className && e.className.baseVal === undefined ? e.className : '') ||
    (e.hasAttribute('aria-controls') && e.hasAttribute('aria-expanded'));
  const t = els.find(e => e.tagName === 'BUTTON' && hit(e)) || els.find(hit);
  if (!t) return null; t.setAttribute('data-a11y-toggle', '1');
  return (t.tagName + '.' + (typeof t.className === 'string' ? t.className : '') + ' ' + (t.getAttribute('aria-label') || '')).trim();
}"""


# Phone width: text whose glyphs sit < 8px from the left/right screen edge (or run off it). Caught by eye only before
# (cronininsurance hero had 0 side margin on every phone). Measures the TEXT itself (Range rects), so full-width bars
# with centered text pass. Skips: hidden/aria-hidden/sr-only text, text fully off-screen (closed off-canvas menus),
# and text inside sideways scrollers (carousels, wide tables: the swipe is the intent).
EDGE = """(m) => {
  const W = innerWidth, out = [], seen = new Set();
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const desc = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
    (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\\s+/).slice(0, 2).join('.') : '');
  for (let t; (t = tw.nextNode());) {
    const txt = t.data.trim(); if (txt.length < 2 || !/[A-Za-z0-9]/.test(txt)) continue;
    const el = t.parentElement; if (!el || seen.has(el)) continue;
    if (el.closest('[aria-hidden=true],script,style,noscript,template,svg')) continue;
    if (el.checkVisibility && !el.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    const er = el.getBoundingClientRect(); if (er.width <= 2 || er.height <= 2) continue;
    const r = document.createRange(); r.selectNodeContents(t);
    let L = Infinity, R = -Infinity;
    for (const q of r.getClientRects()) if (q.width > 0 && q.height > 0) { L = Math.min(L, q.left); R = Math.max(R, q.right); }
    if (L === Infinity || R <= 0 || L >= W) continue;               // nothing drawn, or fully off-screen
    if (L >= m && R <= W - m) continue;
    let a = el.parentElement, scroller = false;
    for (; a && a !== document.body; a = a.parentElement) {
      const ox = getComputedStyle(a).overflowX; if ((ox === 'auto' || ox === 'scroll') && a.scrollWidth > a.clientWidth + 1) { scroller = true; break; }
    }
    if (scroller) continue;
    seen.add(el);
    const left = L < m, px = Math.round(left ? L : W - R);
    out.push({side: left ? 'left' : 'right', px, sel: desc(el), html: el.outerHTML.slice(0, 120), text: txt.slice(0, 40)});
  }
  return out;
}"""


# Phone width: body paragraphs squeezed into a too-narrow column (an inline grid-template-columns / flex row beating
# the phone media rule left alvarezmendoza + bfagroup/advisory cards at ~4 words a line; caught only by eye 12-17).
# Flags a text block with 6+ words on 3+ lines, <= 20px font, under 130px wide, averaging < 3 words per line
# (deliberate <br> breaks don't count as wrapping), and names the
# nearest multi-column grid/flex parent (the usual cause). Skips big headings, short captions/stats/labels and data
# tables (a 4-col tax-bracket table is narrow by design; a phone table redesign is a different fix).
CRAMP = """() => {
  const out = [], seen = new Set();
  const desc = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
    (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\\s+/).slice(0, 2).join('.') : '');
  for (const el of document.querySelectorAll('p, li, dd, blockquote, div, span')) {
    if (seen.has(el) || el.closest('[aria-hidden=true],nav,header,footer,svg,table')) continue;
    if (el.checkVisibility && !el.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    // only the block's own direct text (so a wrapper div doesn't re-count its children)
    let txt = ''; const own = [];
    for (const n of el.childNodes) if (n.nodeType === 3 || (n.nodeType === 1 && getComputedStyle(n).display.startsWith('inline'))) { txt += ' ' + n.textContent; own.push(n); }
    const words = txt.trim().split(/\\s+/).filter(w => /[A-Za-z0-9]/.test(w)).length; if (words < 6) continue;
    const cs = getComputedStyle(el); if (parseFloat(cs.fontSize) > 20) continue;
    const w = el.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    if (w <= 0 || w >= 130) continue;
    const tops = new Set();
    for (const n of own) { const r = document.createRange(); r.selectNode(n);
      for (const q of r.getClientRects()) if (q.width > 1 && q.height > 1) tops.add(Math.round(q.top)); }
    const lines = tops.size; if (lines < 3) continue;
    const brs = el.querySelectorAll(':scope > br').length;   // tuned on 21 hits 12-17: real = 75-120px at 1-2 words/line; 140-195px tables/stat tiles/media rows read fine
    const wpl = words / Math.max(1, lines - brs); if (wpl >= 3) continue;
    let a = el.parentElement, cause = '';
    for (; a && a !== document.body; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.display.includes('grid') && s.gridTemplateColumns.trim().split(/\\s+/).length > 1) { cause = 'grid ' + desc(a) + ' cols=' + s.gridTemplateColumns + (a.style.gridTemplateColumns ? ' (INLINE style)' : ''); break; }
      if (s.display.includes('flex') && !s.flexDirection.startsWith('column') && [...a.children].filter(c => c.getBoundingClientRect().width > 0).length > 1) { cause = 'flex row ' + desc(a); break; }
    }
    seen.add(el);
    out.push({sel: desc(el), w: Math.round(w), wpl: Math.round(wpl * 10) / 10, cause: cause || 'narrow box', html: el.outerHTML.slice(0, 120), text: txt.trim().slice(0, 40)});
  }
  return out;
}"""


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        def handle_error(self, request, client_address):   # browser dropped a request mid-send: harmless, don't bury real errors in sweep logs
            if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)): return
            super().handle_error(request, client_address)
    h = functools.partial(Quiet, directory=ROOT)
    srv = Server(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv):
    sys.stdout.reconfigure(line_buffering=True)   # long fleet runs redirected to a file still show progress per site
    verbose = "-v" in argv; mobile = "--mobile" in argv; argv = [a for a in argv if a not in ("-v", "--mobile")]
    global ROOT
    pub = os.path.expanduser("~/webblaze/public")
    if any(os.path.abspath(a).startswith(pub + os.sep) for a in argv): ROOT = pub   # builders test in public/ before deploy
    slugs = unsent_slugs() if "--unsent" in argv else [os.path.relpath(os.path.abspath(a), ROOT) if os.path.abspath(a).startswith(ROOT + os.sep) else os.path.basename(os.path.abspath(a)) for a in argv]
    if not slugs: print(__doc__); return 2
    axe = open(AXE).read(); srv = serve(); port = srv.server_address[1]; bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 390, "height": 844} if mobile else {"width": 1440, "height": 900},
                                          is_mobile=mobile, has_touch=mobile)
        for slug in slugs:
            pages = sorted(glob.glob(os.path.join(ROOT, slug, "**", "*.html"), recursive=True))
            pages = [f for f in pages if "email-preview" not in f]
            if not pages: print(f"FAIL {slug}: no such preview folder (or no .html pages) at {os.path.join(ROOT, slug)} - check the slug"); bad += 1; continue
            n = 0; groups = {}
            for fp in pages:
                rel = os.path.relpath(fp, ROOT).replace("index.html", "")
                try:
                    pg.goto(f"http://127.0.0.1:{port}/{rel}", wait_until="load", timeout=30000)
                    pg.add_style_tag(content=SHOW)
                    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)"); pg.wait_for_timeout(250)
                    pg.evaluate("window.scrollTo(0, 0)")
                    pg.add_script_tag(content=axe)
                    res = pg.evaluate("r => axe.run(document, {runOnly:{type:'rule', values:r}, resultTypes:['violations']})", RULES)
                    if mobile:   # measure with the real web fonts (the backup font is often narrower)
                        pg.evaluate("Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 5000))]).then(() => 1)")
                        edge = pg.evaluate(EDGE, 8)
                        if edge:
                            res["violations"].append({"id": "edge-text", "nodes": [
                                {"html": e["html"], "target": [e["sel"]], "edge": e} for e in edge]})
                        cramp = pg.evaluate(CRAMP)
                        if cramp:
                            res["violations"].append({"id": "cramped-text", "nodes": [
                                {"html": c["html"], "target": [c["sel"]], "cramp": c} for c in cramp]})
                    if mobile and rel.rstrip("/") == slug:   # homepage: open the menu and check it as well
                        tog = pg.evaluate(FIND_TOGGLE)
                        if not tog: print(f"  NOTE {slug}: no mobile menu toggle found (check by hand)")
                        else:
                            try:   # 12-30: 3 s was too short under load and the slug still said OK with the open menu never checked
                                try: pg.click("[data-a11y-toggle]", timeout=5000)
                                except Exception: pg.click("[data-a11y-toggle]", timeout=20000)
                                pg.wait_for_timeout(500); r2 = pg.evaluate(
                                "r => axe.run(document, {runOnly:{type:'rule', values:r}, resultTypes:['violations']})", RULES)
                            except Exception as e:   # keep this page's other results; an unchecked menu is a FAIL, not a pass
                                print(f"  FAIL {slug}: could not open the menu, so it was NOT checked ({tog}): {str(e).splitlines()[0][:80]}"); n += 1; r2 = {"violations": []}
                            seen = {(v["id"], nd["html"]) for v in res["violations"] for nd in v["nodes"]}
                            for v in r2["violations"]:
                                new = [nd for nd in v["nodes"] if (v["id"], nd["html"]) not in seen]
                                if new:
                                    v["nodes"] = new; v["menu"] = True; res["violations"].append(v)
                            if verbose: print(f"  menu toggle: {tog}")
                except Exception as e:
                    print(f"  ERR {rel}: {e}".splitlines()[0]); bad += 1; continue
                for v in res["violations"]:
                    n += len(v["nodes"])
                    for nd in v["nodes"]:
                        d = (nd.get("any") or nd.get("all") or nd.get("none") or [{}])[0].get("data") or {}
                        # group repeats (same rule + same colors, or same element html) across pages
                        e = nd.get("edge"); c = nd.get("cramp")
                        key = (v["id"], f"{d.get('fgColor')} on {d.get('bgColor')} = {d.get('contrastRatio')}:1 (need {d.get('expectedContrastRatio')})"
                               if v["id"] == "color-contrast" else
                               f"text under 8px from the {e['side']} screen edge: {e['sel']} '{e['text'][:28]}'" if e else
                               f"paragraph squeezed to {c['w']}px (~{c['wpl']} words a line) by {c['cause']}: '{c['text'][:28]}'" if c else nd["html"][:120])
                        g = groups.setdefault(key, {"pages": set(), "ex": nd["html"][:120], "sel": " ".join(nd["target"])[:80]})
                        g["pages"].add(rel + (" [menu open]" if v.get("menu") else ""))
                        if verbose:
                            print(f"  FAIL {rel} {v['id']}: {' '.join(nd['target'])[:90]} | {nd['html'][:110]}")
            for (rule, what), g in sorted(groups.items(), key=lambda kv: -len(kv[1]["pages"])):
                print(f"  FAIL {rule}: {what} | {len(g['pages'])} page(s) e.g. {sorted(g['pages'])[0]} | {g['sel']} | {g['ex']}")
            bad += n
            print(f"{'OK  ' if not n else 'FAIL'} {slug}: {len(pages)} pages, {n} failing elements")
        b.close()
    srv.shutdown()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
