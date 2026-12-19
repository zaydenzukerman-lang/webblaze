"""Give previews a real link card when the prospect forwards/texts the link (iMessage, WhatsApp, Slack, Facebook).

Without og:* tags a shared preview link is a bare gray URL. This takes a 1200x630 screenshot of the preview's
OWN homepage first screen (their photos, our design: not AI, not stock) as /<slug>/og-image.jpg and adds
og:type/og:url/og:title/og:description/og:image + twitter:card to every page (title/description = that page's
own <title> and meta description). og-image.jpg is meta-only, never shown on the page (lawcheck's LOGO list
already exempts 'og-image').

Usage: python3 ~/webblaze/scripts/ogcard.py <slug> [more...]   (edits docs/<slug> AND public/<slug>)
       python3 ~/webblaze/scripts/ogcard.py --unsent           (every unsent preview)
       --check = report only (exit 1 if a page lacks the block or og-image.jpg is missing)
       --no-shot = keep the existing og-image.jpg (tags only)
Idempotent: an existing WB block is replaced. Skips redirect stubs (meta refresh) and files without </head>.
"""
import os, sys, re, glob, html, shutil, subprocess, time, socket

ROOT = os.path.expanduser("~/webblaze")
BASE = "https://webblaze.io"
MARK, END = "<!--wb-og-->", "<!--/wb-og-->"
BLOCK_RE = re.compile(re.escape(MARK) + r".*?" + re.escape(END), re.S)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
DESC_RE = re.compile(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', re.I)


def slugs_from_args(args):
    if "--unsent" in args:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from a11ycheck import unsent_slugs
        return unsent_slugs()
    return [a.strip("/").split("/")[-1] for a in args if not a.startswith("--")]


def pages(tree, slug):
    for p in sorted(glob.glob(f"{ROOT}/{tree}/{slug}/**/*.html", recursive=True)):
        t = open(p, encoding="utf-8", errors="ignore").read()
        if re.search(r'http-equiv=["\']refresh', t, re.I) or "</head>" not in t.lower():
            continue
        yield p, t


def url_for(p, tree, slug):
    rel = os.path.relpath(p, f"{ROOT}/{tree}/{slug}").replace(os.sep, "/")
    if rel == "index.html": return f"{BASE}/{slug}/"
    if rel.endswith("/index.html"): return f"{BASE}/{slug}/{rel[:-10]}"
    return f"{BASE}/{slug}/{rel}"


def block(t, url, slug):
    tm = TITLE_RE.search(t); dm = DESC_RE.search(t)
    title = html.unescape(re.sub(r"\s+", " ", tm.group(1)).strip()) if tm else ""
    desc = html.unescape(dm.group(1).strip()) if dm else ""
    e = lambda s: html.escape(s, quote=True)
    tags = ['<meta property="og:type" content="website">', f'<meta property="og:url" content="{e(url)}">']
    if title: tags.append(f'<meta property="og:title" content="{e(title)}">')
    if desc: tags.append(f'<meta property="og:description" content="{e(desc)}">')
    tags += [f'<meta property="og:image" content="{BASE}/{slug}/og-image.jpg">',
             '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
             '<meta name="twitter:card" content="summary_large_image">']
    return MARK + "".join(tags) + END


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def shoot(slugs):
    from playwright.sync_api import sync_playwright
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "-b", "127.0.0.1", "-d", f"{ROOT}/docs"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            ctx = b.new_context(viewport={"width": 1200, "height": 630}, device_scale_factor=1,
                                reduced_motion="reduce")
            for slug in slugs:
                pg = ctx.new_page()
                pg.goto(f"http://127.0.0.1:{port}/{slug}/", wait_until="networkidle", timeout=45000)
                # reveal-on-scroll content must be visible in a still image
                pg.add_style_tag(content=".reveal,[data-reveal],.fade-up,.fade-in{opacity:1!important;transform:none!important}")
                pg.wait_for_timeout(1500)
                out = f"{ROOT}/docs/{slug}/og-image.jpg"
                pg.screenshot(path=out, type="jpeg", quality=82)
                pg.close()
                shutil.copy(out, f"{ROOT}/public/{slug}/og-image.jpg")
                print(f"  shot {slug}: {os.path.getsize(out)//1024} KB")
            b.close()
    finally:
        srv.terminate()


def main(argv):
    check = "--check" in argv
    slugs = slugs_from_args(argv)
    if not slugs:
        print(__doc__); return 2
    if not check and "--no-shot" not in argv:
        shoot(slugs)
    bad = 0
    for slug in slugs:
        n = changed = missing = 0
        for tree in ("docs", "public"):
            if not os.path.isdir(f"{ROOT}/{tree}/{slug}"):
                continue
            if not os.path.isfile(f"{ROOT}/{tree}/{slug}/og-image.jpg"):
                missing += 1
            for p, t in pages(tree, slug):
                n += 1
                new_block = block(t, url_for(p, tree, slug), slug)
                if check:
                    if new_block not in t: changed += 1
                    continue
                if BLOCK_RE.search(t): nt = BLOCK_RE.sub(lambda m: new_block, t, count=1)
                else: nt = re.sub(r"</head>", lambda m: new_block + "</head>", t, count=1, flags=re.I)
                if nt != t:
                    open(p, "w", encoding="utf-8").write(nt); changed += 1
        state = ("MISSING " + str(changed) if changed else "ok") if check else f"updated {changed}"
        if check and (changed or missing): bad = 1
        print(f"{slug:22} pages(docs+public)={n:3} {state}{'  NO og-image.jpg' if missing else ''}")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
