"""Right-size single big images (no srcset) that phones download at full size.
thumbs.py is for GRIDS (one container, one sizes value). This is for the rest: a lone 1400-1760px JPG shown
at ~340px on a phone, a 750px PNG logo shown at 46px. It MEASURES each <img> in a real browser (390px phone,
700px tablet, 1440px desktop, every page that uses it), then adds -NNNw webp files (160/320/480/800/1200, only useful ones) + srcset + a measured sizes.

Usage: python3 ~/webblaze/scripts/fitimg.py <docs|public>/<slug> [--dry]
  - Skips: images that already have srcset, fetchpriority="high" (the hero/LCP), any image named in a
    <link rel=preload> (changing it would double-download), files <= 30 KB, svg/gif.
  - Only acts when the file is > 1.3x wider than a 390px phone needs at DPR 2. The original stays the top
    srcset candidate, so tablets/desktops (sizes measured at 700 + 1440) still get full sharpness.
  - Writes <stem>-NNNw.webp next to the source (only widths below the file's own width and not far below
    the smallest slot; cwebp -q 78, alpha kept). lawcheck folds -NNNw variants into one image (no-reuse rule safe).
  - Run on docs/, then rsync docs/<slug>/ -> public/<slug>/. Re-check: perfcheck --pages --scroll, lawcheck, linkcheck.
"""
import os, re, sys, glob, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a11ycheck
from a11ycheck import serve
from playwright.sync_api import sync_playwright

WIDTHS = [160, 320, 480, 800, 1200]
MEAS = """() => [...document.images].map(i => ({src: i.getAttribute('src'), w: Math.round(i.getBoundingClientRect().width)}))"""


def width(fp):
    return int(subprocess.check_output(["magick", "identify", "-format", "%w", fp + "[0]"]).decode())


def main(argv):
    dry = "--dry" in argv; argv = [a for a in argv if a != "--dry"]
    if len(argv) != 1: print(__doc__); return 2
    site = os.path.abspath(argv[0]); root = os.path.dirname(site); slug = os.path.basename(site)
    a11ycheck.ROOT = root
    pages = sorted(f for f in glob.glob(os.path.join(site, "**", "*.html"), recursive=True) if "email-preview" not in f)
    # 1) measure: per page, per src attribute -> widest rendered px at phone / desktop
    need = {}   # (page, src) -> (phone_px, desk_px)
    srv = serve(); port = srv.server_address[1]
    with sync_playwright() as p:
        b = p.chromium.launch()
        for vw, key in ((390, 0), (1440, 1), (700, 2)):
            for pg in pages:
                rel = os.path.relpath(pg, root)
                page = b.new_page(viewport={"width": vw, "height": 900})
                page.goto(f"http://127.0.0.1:{port}/{rel}", wait_until="load")
                # lazy images with no width/height measure 0 until loaded: force-load them first
                page.evaluate("() => document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading = 'eager')")
                try: page.wait_for_function("() => [...document.images].every(i => i.complete)", timeout=15000)
                except Exception: pass
                for m in page.evaluate(MEAS):
                    if not m["src"]: continue
                    cur = list(need.get((pg, m["src"]), (0, 0, 0))); cur[key] = max(cur[key], m["w"]); need[(pg, m["src"])] = tuple(cur)
                page.close()
        b.close()
    srv.shutdown()
    made = changed = 0
    for pg in pages:
        s = open(pg).read()
        preloaded = set(re.findall(r'<link[^>]*rel="preload"[^>]*href="([^"]+)"', s)) | set(re.findall(r'<link[^>]*href="([^"]+)"[^>]*rel="preload"', s))
        absp = lambda u: os.path.normpath(os.path.join(root, u.lstrip("/")) if u.startswith("/") else os.path.join(os.path.dirname(pg), u))

        def fix(t):
            nonlocal made
            tag = t.group(0)
            if re.search(r'\ssrcset=|fetchpriority="high"', tag): return tag
            sm = re.search(r'\ssrc="([^"]+)"', tag)
            if not sm or not re.search(r"\.(jpe?g|png|webp)$", sm.group(1), re.I): return tag
            src = sm.group(1)
            if src in preloaded or not os.path.exists(absp(src)) or os.path.getsize(absp(src)) <= 30 * 1024: return tag
            ph, dk, tb = need.get((pg, src), (0, 0, 0))
            if not ph and not dk and not tb: return tag            # hidden everywhere (lightbox etc.)
            fw = width(absp(src))
            if fw <= max(ph, 1) * 2 * 1.3: return tag   # phones are the point; tablet/desktop still get the original via srcset
            stem = re.sub(r"\.(jpe?g|png|webp)$", "", src, flags=re.I)
            cands = []
            for w in WIDTHS:
                if w >= fw * 0.85: break
                if w < min(x for x in (ph, tb, dk) if x) * 0.75: continue   # too small to ever be picked
                u = f"{stem}-{w}w.webp"
                if not os.path.exists(absp(u)):
                    if not dry: subprocess.check_call(["cwebp", "-quiet", "-resize", str(w), "0", "-q", "78", "-m", "6", "-alpha_q", "100", absp(src), "-o", absp(u)])
                    made += 1
                cands.append((u, w))
            if not cands: return tag
            cands.append((src, fw))
            # phone slot in vw (rounded up), desktop slot in px
            pvw = min(100, max(-(-ph * 100 // 390), -(-tb * 100 // 700))) if (ph or tb) else 100
            # fixed-size things (logos, avatars) are the same px on phone + tablet: say px, not vw
            sizes = f"(max-width:900px) {max(ph, tb)}px, {dk or ph}px" if ph and ph == tb else f"(max-width:900px) {pvw}vw, {dk or ph}px"
            ss = ", ".join(f"{u} {w}w" for u, w in cands)
            return tag.replace(sm.group(0), f'{sm.group(0)} srcset="{ss}" sizes="{sizes}"', 1)

        s2 = re.sub(r"<img\b[^>]*>", fix, s)
        if s2 != s:
            changed += 1
            if not dry: open(pg, "w").write(s2)
            print(("updated " if not dry else "would update ") + os.path.relpath(pg, root))
    print(f"{'would make' if dry else 'made'} {made} files, {changed} page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
