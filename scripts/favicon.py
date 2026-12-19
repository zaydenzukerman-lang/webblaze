"""Give a preview the CLIENT'S OWN tab icon.

A preview page with no <link rel=icon> makes the browser fetch webblaze.io/favicon.ico, so the prospect's
preview tab shows the WebBlaze flame instead of their brand. This takes THEIR icon (the favicon/site icon from
their live site, or their own logo file) and writes /<slug>/img/favicon-32.png + apple-touch-icon.png (180,
opaque on white), then adds a <!--wb-fav--> block to every page (docs/<slug> AND public/<slug>).

Never use a platform default as "their" icon (WordPress W, Wix, GoDaddy, eMochila emoAssets/favicon.ico ...).
No real icon = leave it.

Usage: python3 ~/webblaze/scripts/favicon.py <slug> <their-icon-file-or-url>
       python3 ~/webblaze/scripts/favicon.py --check <slug> [more...] | --unsent
         (--check: exit 1 if a page has no icon link, or a wb-fav link points at a missing file)
Idempotent: an existing wb-fav block is replaced. Pages that already have their own rel=icon are left alone.
Skips redirect stubs (meta refresh) and files without </head>.
"""
import os, sys, re, glob, subprocess, tempfile, urllib.request

ROOT = os.path.expanduser("~/webblaze")
MARK, END = "<!--wb-fav-->", "<!--/wb-fav-->"
BLOCK_RE = re.compile(re.escape(MARK) + r".*?" + re.escape(END), re.S)
ICON_RE = re.compile(r'<link[^>]+rel=["\'](?:shortcut )?icon["\']', re.I)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def pages(tree, slug):
    for p in sorted(glob.glob(f"{ROOT}/{tree}/{slug}/**/*.html", recursive=True)):
        t = open(p, encoding="utf-8", errors="ignore").read()
        if re.search(r'http-equiv=["\']refresh', t, re.I) or "</head>" not in t.lower():
            continue
        yield p, t


def fetch(src, tmp):
    if not re.match(r"https?://", src):
        return src
    out = os.path.join(tmp, "src" + (os.path.splitext(src.split("?")[0])[1] or ".img"))
    req = urllib.request.Request(src, headers={"User-Agent": UA})
    import ssl
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    open(out, "wb").write(urllib.request.urlopen(req, timeout=30, context=ctx).read())
    return out


def make(slug, src):
    with tempfile.TemporaryDirectory() as tmp:
        f = fetch(src, tmp)
        # largest frame of an .ico; pad to a square on transparent (32) / white (180, iOS wants opaque)
        frame = f + "[0]" if not f.lower().endswith(".ico") else f
        if f.lower().endswith(".ico"):
            sizes = subprocess.run(["magick", "identify", "-format", "%w\n", f], capture_output=True, text=True).stdout.split()
            frame = f"{f}[{max(range(len(sizes)), key=lambda i: int(sizes[i]))}]"
        for tree in ("docs", "public"):
            d = f"{ROOT}/{tree}/{slug}/img"
            os.makedirs(d, exist_ok=True)
            subprocess.run(["magick", frame, "-background", "none", "-gravity", "center", "-resize", "32x32",
                            "-extent", "32x32", "-strip", f"{d}/favicon-32.png"], check=True)
            subprocess.run(["magick", frame, "-background", "white", "-gravity", "center", "-resize", "160x160",
                            "-extent", "180x180", "-flatten", "-strip", f"{d}/apple-touch-icon.png"], check=True)
    block = (f'{MARK}<link rel="icon" href="/{slug}/img/favicon-32.png" sizes="32x32" type="image/png">'
             f'<link rel="apple-touch-icon" href="/{slug}/img/apple-touch-icon.png">{END}')
    n = 0
    for tree in ("docs", "public"):
        for p, t in pages(tree, slug):
            if MARK in t:
                new = BLOCK_RE.sub(block, t)
            elif ICON_RE.search(t):
                continue
            else:
                i = t.lower().index("</title>") + len("</title>") if "</title>" in t.lower() else t.lower().index("</head>")
                new = t[:i] + block + t[i:]
            if new != t:
                open(p, "w", encoding="utf-8").write(new); n += 1
    print(f"{slug}: icon block on {n} files")


def check(slugs):
    bad = 0
    for slug in slugs:
        miss, broken, total = [], [], 0
        for tree in ("docs", "public"):
            for p, t in pages(tree, slug):
                total += 1
                if not ICON_RE.search(t):
                    miss.append(p)
                for href in re.findall(r'<link[^>]+rel=["\'](?:shortcut icon|icon|apple-touch-icon)["\'][^>]+href=["\']([^"\']+)', t, re.I):
                    if href.startswith("/") and not os.path.exists(f"{ROOT}/{tree}{href}"):
                        broken.append(f"{p} -> {href}")
        st = "ok" if not miss and not broken else "NO-ICON" if miss else "BROKEN"
        print(f"{slug}: {st} ({total} pages, {len(miss)} without icon, {len(broken)} broken)")
        for b in broken[:5]:
            print("   ", b)
        bad += bool(miss or broken)
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(2)
    if "--check" in a or "--unsent" in a:
        if "--unsent" in a:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from a11ycheck import unsent_slugs
            slugs = unsent_slugs()
        else:
            slugs = [x.strip("/") for x in a if not x.startswith("--")]
        sys.exit(check(slugs))
    make(a[0].strip("/"), a[1])
