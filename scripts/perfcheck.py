"""Phone speed self-check for a built preview: loads each page the way a prospect opens the email link
(390x844 phone, DPR 2, no cache, NO scrolling = first-load cost) and flags the things that make a phone slow.

Usage: python3 ~/webblaze/scripts/perfcheck.py ~/webblaze/docs/<slug> [more...]   (exit 1 = a FAIL)
       python3 ~/webblaze/scripts/perfcheck.py --unsent   (every preview in previews.json not emailed yet)
       python3 ~/webblaze/scripts/perfcheck.py --all      (every slug in previews.json)
Options: --pages = every page (default: homepage only)   -v = list the 5 biggest files per page

FAIL  first-load weight > 3 MB | LCP image has loading=lazy (delays the biggest paint) | LCP image > 500 KB | CLS > 0.1
WARN  first-load weight > 1.5 MB | any single image > 300 KB | LCP image > 250 KB | image > 30 KB shipped at > 2.5x the pixels it is shown at
Timing is NOT measured (local server, busy Mac). For real numbers use Lighthouse on the live URL (see PLAYBOOK 12-07).
"""
import os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from a11ycheck import serve, unsent_slugs
import a11ycheck
from playwright.sync_api import sync_playwright

MB = 1024 * 1024; KB = 1024
OBS = """() => { window.__lcp = null; window.__cls = 0;
  new PerformanceObserver(l => { for (const e of l.getEntries()) window.__lcp = e; }).observe({type:'largest-contentful-paint', buffered:true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; }).observe({type:'layout-shift', buffered:true}); }"""
READ = """() => { const e = window.__lcp, el = e && e.element; let info = null;
  if (el) { const img = el.tagName === 'IMG' ? el : null;
    info = {tag: el.tagName, url: e.url || '', lazy: img ? img.loading === 'lazy' : false,
            fp: img ? (img.getAttribute('fetchpriority') || '') : '', cls: (typeof el.className === 'string' ? el.className : '').slice(0, 40)}; }
  const big = [...document.images].filter(i => i.complete && i.naturalWidth && i.getBoundingClientRect().width > 0).map(i => {
      const r = i.getBoundingClientRect(); const shown = r.width * r.height * devicePixelRatio * devicePixelRatio;
      return {src: i.currentSrc, ratio: (i.naturalWidth * i.naturalHeight) / Math.max(shown, 1), nw: i.naturalWidth, rw: Math.round(r.width)}; })
    .filter(x => x.ratio > 2.5);
  return {lcp: info, cls: window.__cls, oversized: big}; }"""


def main(argv):
    verbose = "-v" in argv; allpages = "--pages" in argv
    argv = [a for a in argv if a not in ("-v", "--pages")]
    if "--unsent" in argv: slugs = unsent_slugs()
    elif "--all" in argv:
        sys.path.insert(0, os.path.expanduser("~/webblaze/prospecting")); import sequence as s
        slugs = list(s.jload(s.PREVIEWS, {}).values())
    else: slugs = [os.path.basename(os.path.abspath(a)) for a in argv]
    if not slugs: print(__doc__); return 2
    pub = os.path.expanduser("~/webblaze/public")
    if any(os.path.abspath(a).startswith(pub + os.sep) for a in argv): a11ycheck.ROOT = pub   # builders test in public/ before deploy
    root = a11ycheck.ROOT; srv = serve(); port = srv.server_address[1]; fails = 0   # serve() reads a11ycheck.ROOT
    with sync_playwright() as p:
        b = p.chromium.launch()
        for slug in slugs:
            pages = [os.path.join(root, slug, "index.html")]
            if allpages:
                pages = sorted(f for f in glob.glob(os.path.join(root, slug, "**", "*.html"), recursive=True) if "email-preview" not in f)
            worst = 0; sf = sw = 0
            for fp in pages:
                rel = os.path.relpath(fp, root).replace("index.html", "")
                ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
                pg = ctx.new_page(); sizes = []
                pg.on("requestfinished", lambda r: sizes.append((r.sizes()["responseBodySize"] + r.sizes()["responseHeadersSize"], r.resource_type, r.url)))
                try:
                    pg.add_init_script(f"({OBS})()")
                    pg.goto(f"http://127.0.0.1:{port}/{rel}", wait_until="load", timeout=45000)
                    try: pg.wait_for_load_state("networkidle", timeout=8000)
                    except Exception: pass
                    pg.wait_for_timeout(600); res = pg.evaluate(READ)
                except Exception as e:
                    print(f"  ERR {rel}: {str(e).splitlines()[0]}"); fails += 1; ctx.close(); continue
                ctx.close()
                total = sum(s[0] for s in sizes); bytype = {}
                for sz, t, u in sizes: bytype[t] = bytype.get(t, 0) + sz
                byurl = {u: sz for sz, t, u in sizes}
                F, W = [], []
                if total > 3 * MB: F.append(f"first load {total/MB:.1f} MB")
                elif total > 1.5 * MB: W.append(f"first load {total/MB:.1f} MB")
                lcp = res["lcp"]
                if lcp:
                    lsz = byurl.get(lcp["url"], 0)
                    if lcp["lazy"]: F.append(f"LCP image is loading=lazy ({lcp['url'].rsplit('/',1)[-1]})")
                    if lsz > 500 * KB: F.append(f"LCP image {lsz//KB} KB ({lcp['url'].rsplit('/',1)[-1]})")
                    elif lsz > 250 * KB: W.append(f"LCP image {lsz//KB} KB ({lcp['url'].rsplit('/',1)[-1]})")
                if res["cls"] > 0.1: F.append(f"CLS {res['cls']:.2f}")
                for sz, t, u in sizes:
                    if t == "image" and sz > 300 * KB and not (lcp and u == lcp["url"]): W.append(f"image {sz//KB} KB {u.rsplit('/',1)[-1]}")
                # small files (logos, press marks) don't matter even if oversized: only flag real byte waste
                for o in [o for o in res["oversized"] if byurl.get(o["src"], 0) > 30 * KB][:3]:
                    W.append(f"oversized {o['src'].rsplit('/',1)[-1]} ({o['nw']}px wide shown at {o['rw']}px, {o['ratio']:.0f}x pixels)")
                lcpdesc = (f"LCP {lcp['tag']} {lcp['url'].rsplit('/',1)[-1] or '.'+lcp['cls']}" + (f" fp={lcp['fp']}" if lcp['fp'] else "")) if lcp else "LCP none"
                if F or W or verbose or not allpages:
                    print(f"  {'FAIL' if F else 'WARN' if W else 'ok  '} {rel or slug}: {total/KB:,.0f} KB "
                          f"(img {bytype.get('image',0)//KB} / font {bytype.get('font',0)//KB} / css {bytype.get('stylesheet',0)//KB} / js {bytype.get('script',0)//KB}), "
                          f"{len(sizes)} req, {lcpdesc}, CLS {res['cls']:.3f}")
                    for m in F: print(f"      FAIL {m}")
                    for m in W: print(f"      warn {m}")
                if verbose:
                    for sz, t, u in sorted(sizes, reverse=True)[:5]: print(f"      {sz//KB:>5} KB {t:10} {u[:110]}")
                worst = max(worst, total); sf += bool(F); sw += bool(W)
            fails += sf
            print(f"{'FAIL' if sf else 'WARN' if sw else 'OK  '} {slug}: {len(pages)} page(s), heaviest {worst/KB:,.0f} KB, {sf} fail / {sw} warn")
        b.close()
    srv.shutdown()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
