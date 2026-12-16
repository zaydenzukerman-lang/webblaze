"""Back/forward cache check: does 'Back' restore the page instantly (from memory) on a preview?

When a visitor opens a service page and taps Back, Chrome/Safari/Firefox can restore the previous page from
memory with zero load time, unless something on the page blocks it (an `unload` listener, often from a
third-party script; `Cache-Control: no-store` on the HTML; an open WebSocket/BroadcastChannel; ...).
This runs the same test as Chrome DevTools > Application > Back/forward cache, headless:
  home -> first inner page -> Back   (is home restored?)
  inner page -> home -> Back         (is the inner page restored?)
and prints Chrome's exact blocker reasons when it isn't.

Usage: python3 ~/webblaze/scripts/bfcheck.py <slug> [more...]   (tests the LIVE https://webblaze.io/<slug>/)
       python3 ~/webblaze/scripts/bfcheck.py --unsent | --all   (unsent previews / every previews.json preview)
       --pages = test every page of the preview (default: home + 1 inner page + every page with a third-party script/iframe)
Exit 1 = a page was NOT restored from the cache.
Live on purpose: GitHub Pages' real headers + the real third-party embeds (booking iframes, chat, forms) are what count.
GOTCHA: Playwright launches Chromium with --disable-back-forward-cache by default; this removes it
(ignore_default_args), otherwise every page 'fails'.
"""
import os, sys, re, glob, json
from playwright.sync_api import sync_playwright

ROOT = os.path.expanduser("~/webblaze/docs")
BASE = "https://webblaze.io"


def preview_slugs(unsent_only):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if unsent_only:
        from a11ycheck import unsent_slugs
        return unsent_slugs()
    pv = json.load(open(os.path.expanduser("~/webblaze/prospecting/sequence/previews.json")))
    return list(dict.fromkeys(pv.values()))


def pages_of(slug):
    d = os.path.join(ROOT, slug)
    out = []
    for f in sorted(glob.glob(os.path.join(d, "**", "*.html"), recursive=True)):
        rel = os.path.relpath(f, d)
        if rel.startswith(("_", ".")) or "/_" in rel:
            continue
        html = open(f, errors="ignore").read(4000)
        if re.search(r'http-equiv=["\']refresh', html, re.I):
            continue  # redirect stub
        p = rel[:-len("index.html")] if rel.endswith("index.html") else rel
        out.append(p)
    return out


UNLOAD = re.compile(r"""addEventListener\(\s*['"](unload|beforeunload)|onunload\s*=|onbeforeunload""")


EMBED = re.compile(r"""<(script|iframe)[^>]+src=["']https?://""", re.I)


def embed_pages(slug, pages):
    """Pages that load a third-party script/iframe (booking, maps, forms): the usual Back-cache blockers live there."""
    d = os.path.join(ROOT, slug)
    return [p for p in pages if EMBED.search(open(os.path.join(d, p, "index.html") if p == "" or p.endswith("/") else os.path.join(d, p), errors="ignore").read())]


def unload_files(slug):
    """Our own files with an unload/beforeunload handler: current Chrome ignores them, Firefox still refuses the cache."""
    d = os.path.join(ROOT, slug)
    return [os.path.relpath(f, d) for ext in ("html", "js") for f in glob.glob(os.path.join(d, "**", "*." + ext), recursive=True)
            if UNLOAD.search(open(f, errors="ignore").read())]


def check_pair(page, cdp, a_url, b_url):
    """Load A, go to B, go Back. Returns (restored, reasons)."""
    events = []
    cdp.on("Page.backForwardCacheNotUsed", lambda e: events.append(e))
    page.add_init_script("addEventListener('pageshow', e => { window.__bfps = (window.__bfps || '') + (e.persisted ? 'P' : 'f') })")
    page.goto(a_url, wait_until="load", timeout=45000)
    page.wait_for_timeout(1500)  # let third-party scripts attach their listeners
    page.evaluate("window.__bfmark = 1")
    page.goto(b_url, wait_until="load", timeout=45000)
    page.wait_for_timeout(800)
    page.go_back(wait_until="commit", timeout=45000)  # a cache restore fires pageshow, never "load"
    page.wait_for_timeout(800)
    # both signals: the page kept its JS state AND the browser fired pageshow with persisted=true
    restored = page.evaluate("window.__bfmark === 1 && (window.__bfps || '').endsWith('P')")
    reasons = []
    for e in events:
        for x in e.get("notRestoredExplanations", []):
            r = x.get("reason", "?") + (" (" + x.get("context", "") + ")" if x.get("context") else "")
            reasons.append(f"{x.get('type', '')}:{r}")
    return restored, sorted(set(reasons))


def main(argv):
    all_pages = "--pages" in argv
    if "--unsent" in argv or "--all" in argv:
        slugs = preview_slugs("--unsent" in argv)
    else:
        slugs = [os.path.basename(os.path.abspath(a)) if os.sep in a else a for a in argv if not a.startswith("--")]
    bad = 0
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chromium", ignore_default_args=["--disable-back-forward-cache"])
        for slug in slugs:
            pages = pages_of(slug)
            if not pages:
                print(f"{slug}: no pages in docs/{slug}"); bad += 1; continue
            inner = [x for x in pages if x]
            home = ""
            targets = pages if all_pages else list(dict.fromkeys([home] + inner[:1] + embed_pages(slug, pages)))
            fails = []
            for t in targets:
                other = (inner[0] if t == home else home) if inner else None
                if other is None:
                    continue
                ctx = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
                page = ctx.new_page(); cdp = ctx.new_cdp_session(page); cdp.send("Page.enable")
                try:
                    ok, why = check_pair(page, cdp, f"{BASE}/{slug}/{t}", f"{BASE}/{slug}/{other}")
                except Exception as e:
                    ok, why = False, [f"error: {str(e).splitlines()[0][:120]}"]
                ctx.close()
                if not ok:
                    fails.append((t or "(home)", why))
            ul = unload_files(slug)
            if ul:
                print(f"{slug}: WARN unload handler (blocks Back-cache in Firefox): {', '.join(ul[:5])}")
            if fails:
                bad += 1
                print(f"{slug}: FAIL {len(fails)}/{len(targets)} page(s) not restored")
                for t, why in fails:
                    print(f"   {t}: {'; '.join(why) or 'no reason reported'}")
            else:
                print(f"{slug}: OK ({len(targets)} page(s) restored instantly on Back)")
        br.close()
    print(f"\n{len(slugs) - bad}/{len(slugs)} previews OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
