"""Cut the font-swap jump on a static site that loads Google Fonts with display=swap.

On a slow phone the page first paints in the backup font (Arial/Times), then the real font arrives
and lines re-wrap, so the page jumps (CLS). For each Google font the site loads this adds a
size-matched backup face (Next.js's method: size-adjust + ascent/descent/line-gap overrides from the
Capsize metrics Next ships in node_modules) right after the real font in every CSS font stack.
Once the real font is loaded the backup is unused (unicode-range = Google's latin subset, so glyphs
the font lacks still fall through to the old system font). Only known side effect in the finished
page: text inside <select> boxes can sit up to 1px lower in Chrome (seen 12-13; invisible).

Two backup faces per font: '<Font> Fallback' = Arial / Times New Roman (iPhone, Mac, Windows) and
'<Font> Fallback A' = Roboto / Noto Serif (Android has no Arial). A missing local() font is skipped.

IT DOES NOT ALWAYS HELP. Fleet test 12-13 (66 previews, 248 pages, slow-4G): total jump 4.73 -> 1.73,
45 sites better, ~12 slightly worse (fonts like Inter/Raleway whose old system-font backup already
wrapped the same). So use --auto: it copies the site, measures homepage + 3 pages before/after on
throttled slow 4G (all fonts loaded, needs playwright), and only edits the real folder if the sum
drops by > 0.005 and no page gets worse by >= 0.02.

Usage: python3 ~/webblaze/scripts/fontfallback.py --auto <site dir> [more]   (RECOMMENDED; e.g. public/<slug>)
       python3 ~/webblaze/scripts/fontfallback.py <site dir> [more]          (apply without measuring)
       --dry = report only. Idempotent (re-running changes nothing). Edits .html and .css in place.
"""
import json, os, re, sys, glob
from urllib.parse import unquote_plus

METRICS = os.path.expanduser("~/webblaze/node_modules/next/dist/server/capsize-font-metrics.json")
M = json.load(open(METRICS))
BACKUPS = {"serif": [("", "Times New Roman", "timesNewRoman"), (" A", "Noto Serif", "notoSerif")],
           "sans": [("", "Arial", "arial"), (" A", "Roboto", "roboto")]}
MARK = "data-font-fallback"
# Google Fonts' own 'latin' subset range: the backup face only stands in for characters the real
# font file covers, so a glyph the font lacks (e.g. the -> arrow) still falls through to the same
# system font as before = pixel-identical once the font has loaded.
LATIN = ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
         "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD")


def key(name):   # Next's formatName: 'Source Sans 3' -> 'sourceSans3'
    return re.sub(r"\s+", "", re.sub(r"(?:^\w|[A-Z]|\b\w)", lambda m: m.group(0).lower() if m.start() == 0 else m.group(0).upper(), name))


def faces(fam):
    m = M.get(key(fam))
    if not m: return None
    kind = "serif" if m["category"] == "serif" else "sans"
    out = []
    for suf, local, bk in BACKUPS[kind]:
        b = M[bk]
        sa = (m["xWidthAvg"] / m["unitsPerEm"]) / (b["xWidthAvg"] / b["unitsPerEm"]) if m.get("xWidthAvg") else 1
        pct = lambda v: f"{abs(v / (m['unitsPerEm'] * sa)) * 100:.2f}%"
        ov = f'ascent-override:{pct(m["ascent"])};descent-override:{pct(m["descent"])};line-gap-override:{pct(m["lineGap"])};'
        out.append(f'@font-face{{font-family:"{fam} Fallback{suf}";src:local("{local}");size-adjust:{sa*100:.2f}%;{ov}unicode-range:{LATIN}}}')
    return out


def families(html):
    fams = []
    for url in re.findall(r"fonts\.googleapis\.com/css2?\?[^\"'>\s)]*", html):
        for f in re.findall(r"family=([^&:;]+)", url.replace("&amp;", "&")):
            f = unquote_plus(f).split("|")[0].strip()
            if f and f not in fams: fams.append(f)
    return fams


DECL = re.compile(r"((?:font-family|font|--[\w-]+)\s*:\s*)([^;{}<>\"]*(?:\"[^\"]*\"[^;{}<>\"]*)*)", re.I)


def patch_css(css, fams):
    def fix(m):
        toks = m.group(2).split(",")
        out = []
        for i, t in enumerate(toks):
            out.append(t)
            for f in fams:
                if re.search(r"(?:^|[\s/])([\"']?)%s\1\s*$" % re.escape(f), t, re.I):
                    nxt = toks[i + 1].strip().strip("\"'") if i + 1 < len(toks) else ""
                    if nxt.lower() != f"{f} fallback".lower():
                        out.append(f' "{f} Fallback"')
                        out.append(f' "{f} Fallback A"')
        return m.group(1) + ",".join(out)
    return DECL.sub(fix, css)


def patch_style_attrs(html, fams):   # style="font-family:'X',serif" (quotes inside are the other kind)
    return re.sub(r'(style=")([^"]*)(")', lambda m: m.group(1) + patch_css(m.group(2).replace('"', "'"), fams).replace('"', "'") + m.group(3), html)


def main(argv):
    dry = "--dry" in argv; dirs = [a for a in argv if a not in ("--dry", "--auto")]
    if "--auto" in argv and not dry: return auto(dirs)
    if not dirs: print(__doc__); return 2
    tot = 0; missing = set()
    for d in dirs:
        d = os.path.abspath(os.path.expanduser(d))
        files = glob.glob(os.path.join(d, "**", "*.html"), recursive=True)
        sitefams = []
        for f in files:
            for fam in families(open(f, encoding="utf-8", errors="ignore").read()):
                if fam not in sitefams: sitefams.append(fam)
        good = [f for f in sitefams if M.get(key(f))]
        missing |= set(sitefams) - set(good)
        changed = 0
        for f in files + glob.glob(os.path.join(d, "**", "*.css"), recursive=True):
            src = open(f, encoding="utf-8", errors="ignore").read(); new = src
            if f.endswith(".css"):
                new = patch_css(src, good)
            else:
                new = re.sub(r"(<style[^>]*>)(.*?)(</style>)", lambda m: m.group(1) + patch_css(m.group(2), good) + m.group(3) if MARK not in m.group(1) else m.group(0), new, flags=re.S)
                new = patch_style_attrs(new, good)
                pagefams = [x for x in families(src) if x in good]
                if pagefams and MARK not in new:
                    block = f'<style {MARK}>' + "".join(sum((faces(x) for x in pagefams), [])) + "</style>\n"
                    mm = re.search(r"<link[^>]*fonts\.googleapis\.com/css", new)
                    new = new[:mm.start()] + block + new[mm.start():] if mm else new.replace("</head>", block + "</head>", 1)
            if new != src:
                changed += 1
                if not dry: open(f, "w", encoding="utf-8").write(new)
        tot += changed
        print(f"{os.path.relpath(d, os.path.expanduser('~/webblaze'))}: fonts {good or '-'}{' (no metrics: ' + str(sorted(set(sitefams) - set(good))) + ')' if set(sitefams) - set(good) else ''} -> {changed} file(s) {'would change' if dry else 'changed'}")
    return 0


def site_pages(d):
    inner = sorted(os.path.dirname(os.path.relpath(f, d)) for f in glob.glob(os.path.join(d, "*", "index.html")))
    return [""] + inner[:3]


def measure(root, slug, pages):
    """CLS per page: 390px phone, DPR 2, Lighthouse slow-4G (150ms RTT, 1.6 Mbps), read after every font loaded."""
    import asyncio
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import a11ycheck
    from playwright.async_api import async_playwright
    OBS = ("window.__cls=0;new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.__cls+=e.value})"
           ".observe({type:'layout-shift',buffered:true});")
    old = a11ycheck.ROOT; a11ycheck.ROOT = root; srv = a11ycheck.serve(); a11ycheck.ROOT = old
    async def run():
        out = []
        async with async_playwright() as p:
            b = await p.chromium.launch()
            for pg_ in pages:
                ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
                pg = await ctx.new_page(); await pg.add_init_script(OBS)
                cdp = await ctx.new_cdp_session(pg); await cdp.send("Network.enable")
                await cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
                await cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 1.6e6 / 8, "uploadThroughput": 750e3 / 8})
                try:
                    await pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/{slug}/{pg_ + '/' if pg_ else ''}", wait_until="load", timeout=90000)
                    try: await pg.wait_for_function("document.fonts.status === 'loaded'", timeout=40000)
                    except Exception: pass
                    await pg.wait_for_timeout(600); out.append(await pg.evaluate("window.__cls"))
                except Exception: out.append(None)
                await ctx.close()
            await b.close()
        return out
    try: return asyncio.run(run())
    finally: srv.shutdown()


def auto(dirs):
    import shutil, tempfile
    for d in dirs:
        d = os.path.abspath(os.path.expanduser(d)).rstrip("/"); slug = os.path.basename(d)
        tmp = tempfile.mkdtemp(prefix="fontfb-")
        try:
            shutil.copytree(d, os.path.join(tmp, "a", slug)); shutil.copytree(d, os.path.join(tmp, "b", slug))
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()): main([os.path.join(tmp, "b", slug)])
            pages = site_pages(d)
            before = measure(os.path.join(tmp, "a"), slug, pages); after = measure(os.path.join(tmp, "b"), slug, pages)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        pairs = [(p, x, y) for p, x, y in zip(pages, before, after) if x is not None and y is not None]
        sb = sum(x for _, x, _ in pairs); sa = sum(y for _, _, y in pairs)
        worst = max([y - x for _, x, y in pairs] or [0])
        detail = ", ".join(f"{p or 'home'} {x:.3f}->{y:.3f}" for p, x, y in pairs)
        if pairs and sa < sb - 0.005 and worst < 0.02:
            main([d]); print(f"  KEEP {slug}: jump {sb:.3f} -> {sa:.3f} ({detail})")
        else:
            print(f"  SKIP {slug}: no gain, left unchanged (jump {sb:.3f} -> {sa:.3f}; {detail})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
