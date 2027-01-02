"""Find flex-wrap rows (pills, tags, chips, button rows) that change their ROW COUNT when the web font swaps in.

fontfallback.py matches lines INSIDE one element; it can't see a wrap BETWEEN elements: a pill row that ends
within ~2px of its container flips 'Bonds FAQ' onto row 2 once the real font arrives, and everything below jumps
(frenchandturdo financial-guide CLS 0.147, 12-15). This loads every page twice on a phone (fonts blocked = what a
slow phone paints first, incl. the site's size-matched backup faces; fonts loaded = final), measures every
flex-wrap container at 360/390/412px, and prints the ones whose rows differ. No throttling, so it's fast.
Fix that worked: on phones make the row one sideways-scrolling line
  @media (max-width:700px){.row{flex-wrap:nowrap;overflow-x:auto}.row>*{flex:none;white-space:nowrap}}
or give the row slack (smaller gap/padding) and re-run. Confirm a fix with clswhy.py on slow 4G.

Usage: python3 ~/webblaze/scripts/wrapflip.py <slug> [more]      (pages of docs/<slug>; public/<slug> paths test public/)
       python3 ~/webblaze/scripts/wrapflip.py --all               (every noindex preview in docs/)
Exit 1 if any flip is found, 2 = NOT CHECKED (no such preview, or a page did not load)."""
import sys, os, glob, asyncio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a11ycheck
from playwright.async_api import async_playwright

WIDTHS = (360, 390, 412)
MEASURE = r"""() => {
  const out = {};
  const path = el => { const p = []; for (let x = el; x && x.nodeType == 1 && x !== document.body; x = x.parentElement) {
      let i = 1; for (let s = x.previousElementSibling; s; s = s.previousElementSibling) i++;
      p.unshift(x.tagName.toLowerCase() + ':' + i); } return p.join('>'); };
  const label = el => el.tagName.toLowerCase() + (typeof el.className == 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '');
  for (const el of document.body.querySelectorAll('*')) {
    const cs = getComputedStyle(el);
    if (!/flex/.test(cs.display) || cs.flexWrap == 'nowrap' || !/^row/.test(cs.flexDirection)) continue;
    if (!el.offsetWidth || !el.getClientRects().length) continue;
    const kids = [...el.children].filter(k => { const s = getComputedStyle(k); return s.position != 'absolute' && s.position != 'fixed' && k.offsetWidth > 0; });
    if (kids.length < 2) continue;
    let rows = 1, prev = null; const sig = [];
    for (const k of kids) {
      const left = k.offsetLeft;                       // offsetLeft ignores reveal-animation transforms
      if (prev !== null && left <= prev) rows++; prev = left; sig.push(rows); }
    const bb = el.getBoundingClientRect();
    out[path(el)] = {rows, sig: sig.join(''), h: Math.round(bb.height), top: Math.round(bb.top + scrollY), label: label(el),
                     text: kids.map(k => (k.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 18)).join(' | ').slice(0, 90)};
  }
  return out;
}"""


def pages_of(slug):
    files = sorted(glob.glob(os.path.join(a11ycheck.ROOT, slug, "**", "*.html"), recursive=True))
    return [os.path.relpath(f, a11ycheck.ROOT).replace("index.html", "") for f in files]


async def measure(browser, port, rel, block):
    ctx = await browser.new_context(viewport={"width": WIDTHS[0], "height": 844}, device_scale_factor=2)
    pg = await ctx.new_page()
    if block: await pg.route("**/*", lambda r: r.abort() if r.request.resource_type == "font" else r.continue_())
    res = {}
    try:
        await pg.goto(f"http://127.0.0.1:{port}/{rel}", wait_until="load", timeout=45000)
        await pg.evaluate("document.fonts.ready.then(() => 1)"); await pg.wait_for_timeout(300)
        for w in WIDTHS:
            await pg.set_viewport_size({"width": w, "height": 844}); await pg.wait_for_timeout(150)
            res[w] = await pg.evaluate(MEASURE)
    finally:
        await ctx.close()
    return res


async def check_page(browser, port, rel, sem):
    async with sem:
        try:
            a, b = await asyncio.gather(measure(browser, port, rel, True), measure(browser, port, rel, False))
        except Exception as e:
            return rel, [f"NOT CHECKED, did not load: {(str(e) or type(e).__name__).splitlines()[0][:100]}"], None
    hits = {}
    for w in WIDTHS:
        for k, fb in a[w].items():
            fin = b[w].get(k)
            if fin and fin["sig"] != fb["sig"]:
                h = hits.setdefault(k, {"label": fin["label"], "text": fin["text"], "ws": [], "fold": False})
                h["ws"].append(f"{w}px {fb['rows']}->{fin['rows']} rows ({fin['h'] - fb['h']:+d}px)")
                h["fold"] |= fb["top"] < 844          # starts in the first phone screen = counts toward CLS on load
    lines = {}
    for h in hits.values():                           # same row repeated on cards -> one line with a count
        key = f"FLIP {'FIRST-SCREEN ' if h['fold'] else ''}{h['label']}  [{h['text']}]  " + ", ".join(h["ws"])
        lines[key] = lines.get(key, 0) + 1
    return rel, [k + (f"  x{n}" if n > 1 else "") for k, n in lines.items()], len(hits)


async def run(slugs):
    srv = a11ycheck.serve(); port = srv.server_address[1]; flips = lost = 0; sem = asyncio.Semaphore(6)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        tasks = {slug: [asyncio.ensure_future(check_page(browser, port, rel, sem)) for rel in pages_of(slug)] for slug in slugs}
        for slug in slugs:                            # all pages run in parallel; print site by site in order
            res = await asyncio.gather(*tasks[slug])
            n = sum(c or 0 for _, _, c in res); flips += n; lost += sum(c is None for _, _, c in res)
            print(f"{slug}: {len(res)} pages, {n} flipping rows")
            for rel, ls, _ in res:
                for l in ls: print(f"   /{rel}  {l}")
        await browser.close()
    srv.shutdown()
    return flips, lost


def main(argv):
    sys.stdout.reconfigure(line_buffering=True)
    pub = os.path.expanduser("~/webblaze/public")
    if any(os.path.abspath(a).startswith(pub + os.sep) for a in argv): a11ycheck.ROOT = pub
    if "--all" in argv:
        slugs = sorted(os.path.dirname(os.path.relpath(f, a11ycheck.ROOT)) for f in glob.glob(os.path.join(a11ycheck.ROOT, "*", "index.html"))
                       if 'noindex' in open(f, errors="ignore").read())
    else:
        slugs = [os.path.basename(os.path.abspath(a)) for a in argv if not a.startswith("--")]
    if not slugs: print(__doc__); return 2
    gone = [s for s in slugs if not pages_of(s)]
    if gone: print("NOT CHECKED: no pages in " + ", ".join(gone)); return 2
    flips, lost = asyncio.run(run(slugs))
    print(f"TOTAL flipping rows: {flips}" + (f", {lost} pages NOT CHECKED" if lost else ""))
    return 1 if flips else 2 if lost else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
