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
drops by > 0.005 and no page gets worse by >= 0.02. It tries every combination of the site's fonts
(often ONE font is the troublemaker: Inter hurt sflhandyman but helped ataxpro), re-measures the winner
once to confirm, and on SKIP only adds an HTML comment (font-fallback-skip) so perfcheck stops warning.

Usage: python3 ~/webblaze/scripts/fontfallback.py --auto <site dir> [more]   (RECOMMENDED; e.g. public/<slug>)
       python3 ~/webblaze/scripts/fontfallback.py <site dir> [more]          (apply without measuring)
       python3 ~/webblaze/scripts/fontfallback.py --redo --auto <site dir>    (re-tune on a copy, keep it only if it beats the CURRENT fix head to head)
       python3 ~/webblaze/scripts/fontfallback.py --h1 <site dir>             (AFTER a fix: per-page headline backup, kept per page only if it measures better;
                                                                                  --redo strips it, so re-run --h1 after a --redo NEW)
       python3 ~/webblaze/scripts/fontfallback.py --h1 --sel='.cta p' <site dir>   (same per-page backup for ANY selector, e.g. a body paragraph
                                                                                  that re-wraps; own face 'Fallback S<hash>' + own <style data-font-fallback-sel>)
       --dry = report only. Idempotent (re-running changes nothing). Edits .html and .css in place.

TUNED FACES (12-13 wb-6, what fixed cronininsurance 0.317 -> 0.018): Capsize sizes ONE regular lowercase face, but bold
text falls back to Arial BOLD (different width ratio) and UPPERCASE labels are ~10% off (DM Sans caps 92% of Arial vs
103% lowercase), so those lines still re-wrap. --auto now measures the real font vs Arial/Times on the site's own text per
weight, emits one face per weight (Arial Bold for 600+) plus '<Font> Fallback Caps' wired to every text-transform:uppercase
rule (same stack, only checked when phone + desktop agree), and keeps whichever of tuned/plain measures best.
"""
import json, os, re, sys, glob
from urllib.parse import unquote_plus

METRICS = os.path.expanduser("~/webblaze/node_modules/next/dist/server/capsize-font-metrics.json")
M = json.load(open(METRICS))
BACKUPS = {"serif": [("", "Times New Roman", "timesNewRoman"), (" A", "Noto Serif", "notoSerif")],
           "sans": [("", "Arial", "arial"), (" A", "Roboto", "roboto")]}
MARK = "data-font-fallback"
SKIPMARK = "<!-- font-fallback-skip: measured by fontfallback.py --auto, backup fonts did not cut the jump -->"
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
    dry = "--dry" in argv; dirs = [a for a in argv if a not in ("--dry", "--auto", "--redo", "--h1") and not a.startswith(("--only=", "--sel="))]
    only = [x.split("=", 1)[1].split(",") for x in argv if x.startswith("--only=")]
    only = only[0] if only else None
    sel = [x.split("=", 1)[1] for x in argv if x.startswith("--sel=")]
    if "--h1" in argv and not dry:
        for d in dirs: h1_auto(d, sel=sel[0] if sel else "h1")
        return 0
    if "--redo" in argv and "--auto" in argv and not dry:
        for d in dirs: redo(d)
        return 0
    if "--redo" in argv and not dry:
        for d in dirs: print(f"  stripped old backup fonts from {strip(os.path.abspath(os.path.expanduser(d)))} file(s)")
    if "--auto" in argv and not dry: return auto(dirs)
    if not dirs: print(__doc__); return 2
    for d in dirs:
        # plain mode ignores what --auto measured: a skip-marked site was tested and backup fonts made it worse (12-15)
        if "--redo" not in argv and any(SKIPMARK in open(f, encoding="utf-8", errors="ignore").read()
                                        for f in glob.glob(os.path.join(os.path.expanduser(d), "**", "*.html"), recursive=True)):
            print(f"  {d}: skip-marked (--auto measured it, backup fonts did not cut the jump); nothing done. Re-test with --redo --auto"); continue
        apply(d, only, None, dry)
    return 0


def apply(d, only=None, tuned=None, dry=False):
    """Insert the backup faces + stack entries. tuned = tune() output (per-weight + caps faces), else Capsize only."""
    d = os.path.abspath(os.path.expanduser(d))
    files = glob.glob(os.path.join(d, "**", "*.html"), recursive=True)
    sitefams = []
    for f in files:
        for fam in families(open(f, encoding="utf-8", errors="ignore").read()):
            if fam not in sitefams: sitefams.append(fam)
    good = [f for f in sitefams if M.get(key(f))]
    left_out = [f for f in good if only is not None and f not in only]
    good = [f for f in good if f not in left_out]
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
                block = f'<style {MARK}>' + "".join(sum(((faces_tuned(x, tuned[x]) if tuned and x in tuned else faces(x)) for x in pagefams), [])) + "</style>\n"
                mm = re.search(r"<link[^>]*fonts\.googleapis\.com/css", new)
                new = new[:mm.start()] + block + new[mm.start():] if mm else new.replace("</head>", block + "</head>", 1)
            if pagefams and MARK in new: new = new.replace(SKIPMARK + "\n", "")
        if new != src:
            changed += 1
            if not dry: open(f, "w", encoding="utf-8").write(new)
    print(f"{os.path.relpath(d, os.path.expanduser('~/webblaze'))}: fonts {good or '-'}{' (no metrics: ' + str(sorted(set(sitefams) - set(good) - set(left_out))) + ')' if set(sitefams) - set(good) - set(left_out) else ''}{' (left out: ' + str(left_out) + ')' if left_out else ''}{' [tuned]' if tuned else ''} -> {changed} file(s) {'would change' if dry else 'changed'}")
    return changed


def strip(d):
    """Undo a previous run (block, caps rules, stack entries, skip note) so --redo can re-tune a site."""
    n = 0
    for f in glob.glob(os.path.join(d, "**", "*.html"), recursive=True) + glob.glob(os.path.join(d, "**", "*.css"), recursive=True):
        src = open(f, encoding="utf-8", errors="ignore").read()
        new = re.sub(r"<style data-font-fallback(?:-caps|-h1|-sel=\"[0-9a-f]+\")?>.*?</style>\n?", "", src, flags=re.S).replace(SKIPMARK + "\n", "")
        new = re.sub(r",\s*([\"'])[^\"',;{}]+ Fallback(?: A| Caps| H1| S[0-9a-f]{6})?\1", "", new)
        if new != src: open(f, "w", encoding="utf-8").write(new); n += 1
    return n


SAMPLE = ("When the storm hit, our team was there within the hour. We repair, replace and inspect homes and businesses "
          "across the county, with honest quotes, licensed crews and a 5-year warranty on every job. Call (555) 123-4567 today.")
BOLD = {"Arial": 'local("Arial Bold"),local("Arial-BoldMT")', "Times New Roman": 'local("Times New Roman Bold"),local("TimesNewRomanPS-BoldMT")'}


def _face(fam, name, w, sa):
    """One @font-face: Arial/Times (Bold for 600+) scaled by size-adjust sa, vertical metrics = the real font's (Capsize)."""
    m = M[key(fam)]; local = "Times New Roman" if m["category"] == "serif" else "Arial"
    pct = lambda v: f"{abs(v / (m['unitsPerEm'] * sa)) * 100:.2f}%"
    src = BOLD[local] if w >= 600 else f'local("{local}")'
    return (f'@font-face{{font-family:"{name}";src:{src};font-weight:{w};size-adjust:{sa*100:.2f}%;ascent-override:{pct(m["ascent"])};'
            f'descent-override:{pct(m["descent"])};line-gap-override:{pct(m["lineGap"])};unicode-range:{LATIN}}}')


def faces_tuned(fam, t):
    """t = {"w": {weight: ratio}, "caps": {weight: ratio}}: ratio = width(real font) / width(Arial or Times at that weight)
    on the site's own text. One face per weight (Arial Bold for 600+, like the browser's own pick), a '<Font> Fallback Caps'
    family for text-transform:uppercase text (caps are a different width ratio than lowercase: DM Sans 92% vs 103%),
    and the Android (Roboto/Noto) face stays on Capsize numbers (no Roboto on this Mac to measure against)."""
    face = lambda name, w, sa: _face(fam, name, w, sa)
    out = [face(f"{fam} Fallback", w, r) for w, r in sorted(t["w"].items())]
    out += [face(f"{fam} Fallback Caps", w, r) for w, r in sorted(t.get("caps", {}).items())]
    return out + [x for x in faces(fam) if "Fallback A" in x]


TEXT_JS = """(fams) => { const norm = s => s.split(',')[0].trim().replace(/^["']|["']$/g, ''); const g = {};
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = tw.nextNode())) { const t = n.nodeValue.replace(/\\s+/g, ' ').trim(); const el = n.parentElement;
    if (!t || !el || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'OPTION'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el); const f = norm(cs.fontFamily); if (!fams.includes(f) || cs.fontStyle !== 'normal') continue;
    const caps = cs.textTransform === 'uppercase'; const k = f + '|' + (Math.round(parseInt(cs.fontWeight) / 100) * 100) + '|' + (caps ? 1 : 0)
      + '|' + Math.round(parseFloat(cs.fontSize));
    if ((g[k] || '').length < 6000) g[k] = (g[k] || '') + ' ' + (caps ? t.toUpperCase() : t); }
  return g; }"""
REG_JS = """(fams) => fams.every(f => [...document.fonts].some(x => x.family.replace(/["']/g, '') === f))"""
RATIO_JS = """async ([fam, loc, w, text, px]) => { const got = await document.fonts.load(`${w} ${px}px "${fam}"`, text);
  if (!got.length) return null;
  const c = document.createElement('canvas').getContext('2d'); const m = f => { c.font = `${w} ${px}px ${f}`; return c.measureText(text).width; };
  return m(`"${fam}"`) / m(`"${loc}"`); }"""
CAPS_JS = """(fams) => { const norm = s => s.split(',')[0].trim().replace(/^["']|["']$/g, ''); const out = [];
  const walk = (rules, media) => { for (const r of rules) {
    if (r.media && r.cssRules) { if (matchMedia(r.media.mediaText).matches) walk(r.cssRules, r.media.mediaText); continue; }
    if (!r.selectorText || !r.style || r.style.textTransform !== 'uppercase') continue;
    let els; try { els = [...document.querySelectorAll(r.selectorText)]; } catch (e) { continue; }
    if (!els.length) continue; const st = new Set(els.map(e => getComputedStyle(e).fontFamily)); if (st.size !== 1) continue;
    const stack = [...st][0]; const f = norm(stack);
    if (!fams.includes(f) || !stack.includes(f + ' Fallback"') || els.some(e => getComputedStyle(e).textTransform !== 'uppercase')) continue;
    out.push([media, r.selectorText, stack]); } };
  for (const s of document.styleSheets) { try { walk(s.cssRules, ''); } catch (e) {} }
  return out; }"""
STACK_JS = """(sel) => { let els; try { els = [...document.querySelectorAll(sel)]; } catch (e) { return null; }
  return [...new Set(els.map(e => getComputedStyle(e).fontFamily))]; }"""


def _serve(root):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import a11ycheck
    old = a11ycheck.ROOT; a11ycheck.ROOT = root; srv = a11ycheck.serve(); a11ycheck.ROOT = old
    return srv


def tune(d, n_pages=8):
    """Measure real-font vs Arial/Times width per weight (and for UPPERCASE text) on the site's own words, home + up to
    n_pages inner pages, fonts fully loaded. Returns {fam: {"w": {wt: ratio}, "caps": {wt: ratio}}}."""
    from playwright.sync_api import sync_playwright
    d = d.rstrip("/"); slug = os.path.basename(d); fams = site_fams(d)
    inner = sorted(os.path.dirname(os.path.relpath(f, d)) for f in glob.glob(os.path.join(d, "*", "index.html")))
    pages = [""] + inner[:n_pages]; srv = _serve(os.path.dirname(d)); texts = {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(viewport={"width": 390, "height": 844})
            for pp in pages:
                try:
                    pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/{slug}/{pp + '/' if pp else ''}", wait_until="load", timeout=60000)
                    # the Google CSS can register its @font-face rules AFTER 'load' (async preload->stylesheet swap); until
                    # then fonts.status is already 'loaded' and canvas silently measures Times (bug seen 12-13: ratios 1.000/0.91)
                    pg.wait_for_function(REG_JS, arg=fams, timeout=20000); pg.evaluate("document.fonts.ready.then(() => 1)")
                except Exception: continue
                for k, t in pg.evaluate(TEXT_JS, fams).items():
                    if len(texts.get(k, "")) < 6000: texts[k] = texts.get(k, "") + " " + t
            out = {}
            for fam in fams:
                loc = "Times New Roman" if M[key(fam)]["category"] == "serif" else "Arial"
                # measured at each size the site really uses, then length-weighted: fonts with an optical-size axis
                # (Source Serif 4, Fraunces, Newsreader when the URL asks for opsz) get narrower as they grow, so one
                # measure at 100px made schwartzpa's heading backup ~10% too narrow at 20-32px (wb 12-14)
                todo = {}
                for k, text in texts.items():
                    f, w, c, px = k.split("|")
                    if f == fam and len(text.strip()) >= 12: todo.setdefault((int(w), c == "1"), []).append((int(px), text.strip()))
                for w in (400, 700): todo.setdefault((w, False), [(16, SAMPLE)])   # unstyled headings / body always covered
                t = {"w": {}, "caps": {}}
                for (w, caps), parts in todo.items():
                    num = den = 0
                    for px, text in parts:
                        r = pg.evaluate(RATIO_JS, [fam, loc, w, text, max(px, 8)])
                        if r: num += r * len(text); den += len(text)
                    if den: t["caps" if caps else "w"][w] = round(num / den, 4)
                if not t["caps"]: del t["caps"]
                if 400 in t["w"] and 700 in t["w"]: out[fam] = t   # font never loaded/measured -> that font keeps the plain Capsize faces
            b.close()
    finally:
        srv.shutdown()
    return out


def wire_caps(d, tuned, pages=None):
    """Per page: for each CSS rule with text-transform:uppercase whose elements (all of them, phone AND desktop width) render
    in a tuned font with our backup in the stack, add `<selector>{font-family:<same stack, Fallback -> Fallback Caps>}` in a
    <style data-font-fallback-caps> right before </head>. Same stack = no visual change once the real font is loaded."""
    from playwright.sync_api import sync_playwright
    d = d.rstrip("/"); slug = os.path.basename(d); capfams = [f for f, t in (tuned or {}).items() if t.get("caps")]
    if not capfams: return 0
    files = [os.path.join(d, p, "index.html") if p else os.path.join(d, "index.html") for p in pages] if pages is not None else \
        glob.glob(os.path.join(d, "**", "index.html"), recursive=True)
    srv = _serve(os.path.dirname(d)); n = 0
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); ph = b.new_page(viewport={"width": 390, "height": 844}); dk = b.new_page(viewport={"width": 1440, "height": 900})
            for f in files:
                if not os.path.exists(f): continue
                rel = os.path.relpath(os.path.dirname(f), d)
                url = f"http://127.0.0.1:{srv.server_address[1]}/{slug}/" + ("" if rel == "." else rel + "/")
                try:
                    ph.goto(url, wait_until="load", timeout=60000); dk.goto(url, wait_until="load", timeout=60000)
                except Exception: continue
                rules = []
                for media, sel, stack in ph.evaluate(CAPS_JS, capfams):
                    dks = dk.evaluate(STACK_JS, sel)
                    if dks is not None and dks and set(dks) != {stack}: continue   # desktop renders it in another font: leave it
                    fam = next(x for x in capfams if stack.split(",")[0].strip().strip('"\'') == x)
                    css = f'{sel}{{font-family:{stack.replace(chr(34) + fam + " Fallback" + chr(34), chr(34) + fam + " Fallback Caps" + chr(34))}}}'
                    rules.append(f"@media {media}{{{css}}}" if media else css)
                src = open(f, encoding="utf-8").read()
                new = re.sub(r"<style data-font-fallback-caps>.*?</style>\n?", "", src, flags=re.S)
                if rules and "</head>" in new:
                    new = new.replace("</head>", "<style data-font-fallback-caps>" + "".join(dict.fromkeys(rules)) + "</style>\n</head>", 1)
                if new != src: open(f, "w", encoding="utf-8").write(new); n += 1
            b.close()
    finally:
        srv.shutdown()
    return n


def mark_skip(d):   # so perfcheck stops asking for a fix that was measured and did not help
    n = 0
    for f in glob.glob(os.path.join(d, "**", "*.html"), recursive=True):
        src = open(f, encoding="utf-8", errors="ignore").read()
        if "fonts.googleapis.com/css" in src and "font-fallback-skip" not in src and MARK not in src and "</head>" in src:
            open(f, "w", encoding="utf-8").write(src.replace("</head>", SKIPMARK + "\n</head>", 1)); n += 1
    return n


def site_fams(d):
    out = []
    for f in glob.glob(os.path.join(d, "**", "*.html"), recursive=True):
        for fam in families(open(f, encoding="utf-8", errors="ignore").read()):
            if fam not in out and M.get(key(fam)): out.append(fam)
    return out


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
    """Per site: measure the jump with no backups, then with backups for each combination of the site's
    Google fonts (a narrow/all-caps heading font like Oswald or Barlow Condensed often wraps WORSE with
    a scaled Arial, while the body font next to it is helped). Since 12-13 wb-6 every combination uses TUNED
    faces (per weight + caps, measured on the site's own text, see tune()); the old Capsize-only version
    of the all-fonts combo is tried too. Keep the best candidate that cuts the sum by > 0.005 with no page
    worse by >= 0.02 and repeats on a fresh run; otherwise leave the site unchanged (skip note only)."""
    import shutil, tempfile, itertools, contextlib, io
    def build(root, c, tuned, pages):
        with contextlib.redirect_stdout(io.StringIO()):
            apply(os.path.join(root, slug), c, {f: t for f, t in tuned.items() if f in c} if tuned else None)
            if tuned: wire_caps(os.path.join(root, slug), {f: t for f, t in tuned.items() if f in c}, pages)
    for d in dirs:
        d = os.path.abspath(os.path.expanduser(d)).rstrip("/"); slug = os.path.basename(d)
        if MARK in "".join(open(f, encoding="utf-8", errors="ignore").read() for f in glob.glob(os.path.join(d, "**", "*.html"), recursive=True)):
            print(f"  SKIP {slug}: already has backup fonts (use --redo to re-tune)"); continue
        fams = site_fams(d); pages = site_pages(d)
        if not fams: mark_skip(d); print(f"  SKIP {slug}: no Google fonts with metrics"); continue
        tuned = tune(d)
        print(f"    {slug} tuned: " + "; ".join(f"{f} " + " ".join(f"{w}:{r:.3f}" for w, r in sorted(t['w'].items())) + (" caps " + " ".join(f"{w}:{r:.3f}" for w, r in sorted(t['caps'].items())) if t.get('caps') else "") for f, t in tuned.items()))
        cands = [(list(c), tuned) for n in range(len(fams), 0, -1) for c in itertools.combinations(fams, n)][:7] + [(list(fams), None)]
        tmp = tempfile.mkdtemp(prefix="fontfb-"); res = []
        try:
            shutil.copytree(d, os.path.join(tmp, "base", slug))
            before = measure(os.path.join(tmp, "base"), slug, pages)
            for k, (c, tn) in enumerate(cands):
                root = os.path.join(tmp, f"v{k}"); shutil.copytree(d, os.path.join(root, slug))
                build(root, c, tn, pages); res.append((c, tn, measure(root, slug, pages)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        def score(after):
            pairs = [(p, x, y) for p, x, y in zip(pages, before, after) if x is not None and y is not None]
            return pairs, sum(x for _, x, _ in pairs), sum(y for _, _, y in pairs), max([y - x for _, x, y in pairs] or [0])
        ok = []
        for k, (c, tn, after) in enumerate(res):
            pairs, sb, sa, worst = score(after)
            print(f"    {slug} {'+'.join(c)}{'' if tn else ' (plain)'}: {sb:.3f} -> {sa:.3f} (worst page {worst:+.3f})")
            if pairs and sa < sb - 0.005 and worst < 0.02: ok.append((sa, -len(c), k, c, tn, pairs, sb))
        if ok:   # confirm the winner on a fresh pair of runs (a single slow-4G run can be off by ~0.01)
            sa, _, _, c, tn, pairs, sb = min(ok, key=lambda x: x[:3])
            tmp = tempfile.mkdtemp(prefix="fontfb-")
            try:
                shutil.copytree(d, os.path.join(tmp, "base", slug)); shutil.copytree(d, os.path.join(tmp, "win", slug))
                build(os.path.join(tmp, "win"), c, tn, pages)
                before = measure(os.path.join(tmp, "base"), slug, pages); after2 = measure(os.path.join(tmp, "win"), slug, pages)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            pairs2, sb2, sa2, worst2 = score(after2)
            print(f"    {slug} confirm {'+'.join(c)}{'' if tn else ' (plain)'}: {sb2:.3f} -> {sa2:.3f} (worst page {worst2:+.3f})")
            if not (pairs2 and sa2 < sb2 - 0.005 and worst2 < 0.02): ok = []
        if ok:
            sub = {f: t for f, t in tn.items() if f in c} if tn else None
            apply(d, c, sub)
            if sub: print(f"    caps rules on {wire_caps(d, sub)} page(s)")
            print(f"  KEEP {slug} [{'+'.join(c)}{'' if tn else ', plain'}]: jump {sb:.3f} -> {sa:.3f} (" + ", ".join(f"{p or 'home'} {x:.3f}->{y:.3f}" for p, x, y in pairs) + ")")
        else:
            mark_skip(d); print(f"  SKIP {slug}: no combination helps (or the win did not repeat); only a skip note added to <head>")
    return 0


RECTS_JS = """() => [...document.querySelectorAll('body *')].filter(e => e.tagName !== 'SELECT' && !e.closest('select'))
  .map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.x*2)/2, Math.round(r.y*2)/2, Math.round(r.width*2)/2, Math.round(r.height*2)/2]; })"""


def _diff_files(a, b):
    """Relative paths whose bytes differ between two copies of a site (None if the file lists differ)."""
    import filecmp
    fa = sorted(os.path.relpath(f, a) for f in glob.glob(os.path.join(a, "**", "*"), recursive=True) if os.path.isfile(f))
    fb = sorted(os.path.relpath(f, b) for f in glob.glob(os.path.join(b, "**", "*"), recursive=True) if os.path.isfile(f))
    if fa != fb: return None
    return [f for f in fa if not filecmp.cmp(os.path.join(a, f), os.path.join(b, f), shallow=False)]


def moved_boxes(root_a, root_b, slug, pages):
    """Elements whose box differs by > 0.5px between two copies once fonts are loaded (390 + 1440 wide, every page).
    The backup font must be invisible on the finished page, so anything but 0 means the new version changes the look."""
    from playwright.sync_api import sync_playwright
    sa, sb = _serve(root_a), _serve(root_b); moved = 0
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            def rects(s, pg_, vw):
                ctx = b.new_context(viewport={"width": vw, "height": 900}, reduced_motion="reduce"); pg = ctx.new_page()
                pg.goto(f"http://127.0.0.1:{s.server_address[1]}/{slug}/{pg_ + '/' if pg_ else ''}", wait_until="load", timeout=60000)
                pg.wait_for_function("document.fonts.status === 'loaded'", timeout=30000); pg.wait_for_timeout(800)
                r = pg.evaluate(RECTS_JS); ctx.close(); return r
            for pg_ in pages:
                for vw in (390, 1440):
                    x, y = rects(sa, pg_, vw), rects(sb, pg_, vw)
                    moved += 999 if len(x) != len(y) else sum(1 for u, v in zip(x, y) if any(abs(i - j) > 0.5 for i, j in zip(u, v)))
            b.close()
    finally:
        sa.shutdown(); sb.shutdown()
    return moved


H1_JS = """([fams, sel]) => { const norm = s => s.split(',')[0].trim().replace(/^["']|["']$/g, ''); const out = [];
  let hs_; try { hs_ = document.querySelectorAll(sel); } catch (e) { return null; }
  for (const h of hs_) { if (h.offsetParent === null) continue;
    const stack = getComputedStyle(h).fontFamily; const f = norm(stack);
    if (!fams.includes(f) || !(stack.includes(f + ' Fallback"') || stack.includes(f + ' Fallback Caps"'))) continue;
    const runs = {}; const tw = document.createTreeWalker(h, NodeFilter.SHOW_TEXT); let n;
    while ((n = tw.nextNode())) { const t = n.nodeValue.replace(/\\s+/g, ' ').trim(); const el = n.parentElement; if (!t) continue;
      const cs = getComputedStyle(el); if (cs.fontFamily !== stack || cs.fontStyle !== 'normal') continue;
      const caps = cs.textTransform === 'uppercase'; const k = (Math.round(parseInt(cs.fontWeight) / 100) * 100) + '|' + Math.round(parseFloat(cs.fontSize));
      runs[k] = (runs[k] || '') + ' ' + (caps ? t.toUpperCase() : t); }
    out.push([stack, f, runs]); }
  return out; }"""
# width of the h1's own text in the real font vs the backup face its stack uses NOW (first ' Fallback'/' Fallback Caps' entry)
CUR_JS = """async ([fam, cur, w, text, px]) => { await document.fonts.load(`${w} ${px}px "${fam}"`, text); await document.fonts.load(`${w} ${px}px "${cur}"`, text);
  const c = document.createElement('canvas').getContext('2d'); const m = f => { c.font = `${w} ${px}px ${f}`; return c.measureText(text).width; };
  return m(`"${fam}"`) / m(`"${cur}"`); }"""

# --sel line matching: which line every word sits on, real font vs a test copy of the CURRENT backup faces scaled by `mult`
LINES_JS = """async ([sel, stack, cur, mults]) => {
  const els = [...document.querySelectorAll(sel)].filter(e => e.offsetParent !== null && getComputedStyle(e).fontFamily === stack);
  if (!els.length) return null;
  const rules = []; const walk = rs => { for (const r of rs) { if (r.cssRules && !(r instanceof CSSFontFaceRule)) walk(r.cssRules);
    if (r instanceof CSSFontFaceRule && r.style.getPropertyValue('font-family').replace(/["']/g, '').trim() === cur) rules.push(r.style); } };
  for (const sh of document.styleSheets) { try { walk(sh.cssRules); } catch (e) {} }
  if (!rules.length) return null;
  const P = v => parseFloat(v) / 100;
  const base = rules.map(st => ({src: st.getPropertyValue('src'), w: st.getPropertyValue('font-weight') || 'normal',
    sa: P(st.getPropertyValue('size-adjust') || '100%'), a: st.getPropertyValue('ascent-override'), d: st.getPropertyValue('descent-override'),
    g: st.getPropertyValue('line-gap-override'), u: st.getPropertyValue('unicode-range')}));
  const lines = el => { const tops = []; const out = [];
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n;
    while ((n = tw.nextNode())) { if (getComputedStyle(n.parentElement).fontFamily !== el.style.fontFamily && n.parentElement !== el && n.parentElement.style.fontFamily) continue;
      const re = /\\S+/g; let m; while ((m = re.exec(n.nodeValue))) { const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
        const q = r.getClientRects()[0]; if (q) out.push(q.top); } }
    const uniq = []; for (const t of [...out].sort((a, b) => a - b)) if (!uniq.length || t - uniq[uniq.length - 1] > 3) uniq.push(t);
    return out.map(t => uniq.findIndex(u => Math.abs(u - t) <= 3)); };
  const real = els.map(lines); const scale = (v, m) => v ? (parseFloat(v) / m).toFixed(2) + '%' : undefined;
  const res = [];
  for (let i = 0; i < mults.length; i++) { const m = mults[i]; const fam = 'FBTEST' + i;
    for (const b of base) { const d = {weight: b.w, sizeAdjust: (b.sa * m * 100).toFixed(2) + '%'};
      if (b.a) d.ascentOverride = scale(b.a, m); if (b.d) d.descentOverride = scale(b.d, m); if (b.g) d.lineGapOverride = scale(b.g, m);
      if (b.u) d.unicodeRange = b.u; const ff = new FontFace(fam, b.src, d); document.fonts.add(ff); try { await ff.load(); } catch (e) {} }
    let same = 0, words = 0;
    els.forEach((el, k) => { const old = el.style.getPropertyValue('font-family'), pr = el.style.getPropertyPriority('font-family');
      el.style.setProperty('font-family', '"' + fam + '", sans-serif', 'important'); const t = lines(el);
      el.style.setProperty('font-family', old, pr); if (!old) el.style.removeProperty('font-family');
      words += real[k].length; same += real[k].filter((x, j) => x === t[j]).length + (t.length === real[k].length ? 0 : -1000); });
    res.push([m, same, words]); }
  return {res, base}; }"""


def sel_names(sel):
    """(face-name suffix, <style> tag) for a selector. 'h1' keeps the original names so existing blocks stay recognised."""
    if sel == "h1": return "H1", "<style data-font-fallback-h1>"
    import hashlib; h = hashlib.sha1(sel.encode()).hexdigest()[:6]
    return f"S{h}", f'<style data-font-fallback-sel="{h}">'


MULTS = [round(1 + k / 400, 4) for k in range(-16, 17)]   # current backup x 0.96 .. 1.04 in 0.25% steps


def _sel_block(fam, sfx, stack, cur, sel, ph):
    """--sel sizing: the per-selector backup = the page's CURRENT backup faces (same src/weights) scaled by the multiplier
    that puts the most words on the same line as the real font (ties -> closest to x1). Why not size on the text like h1:
    savetaxescpa's '.cta.mini p' is 0.2% off overall but its first line is 1.2% off (a phone number) and one word flips
    lines at 390px (0.6px over). None if x1 already matches every word or nothing beats it."""
    out = ph.evaluate(LINES_JS, [sel, stack, cur, MULTS])
    if not out: return None
    res = {m: same for m, same, _ in out["res"]}; words = out["res"][0][2]
    if res.get(1.0, -1) >= words: return None
    best = max(res, key=lambda m: (res[m], -abs(m - 1)))
    if res[best] <= res.get(1.0, -1): return None
    faces_ = []
    for b in out["base"]:
        sc = lambda v: f"{float(v.rstrip('%')) / best:.2f}%" if v else ""
        desc = "".join(f"{k}:{sc(v)};" for k, v in (("ascent-override", b["a"]), ("descent-override", b["d"]), ("line-gap-override", b["g"])) if v)
        faces_.append(f'@font-face{{font-family:"{fam} Fallback {sfx}";src:{b["src"]};font-weight:{b["w"]};size-adjust:{b["sa"] * best * 100:.2f}%;'
                      + desc + (f"unicode-range:{b['u']}" if b["u"] else "") + "}")
    return faces_, f"x{best} ({res[1.0]}->{res[best]} of {words} words on the right line)", round(abs(best - 1), 4)


def wire_h1(d, pages=None, tol=0.004, sel="h1"):
    """Per page: give the visible <h1> its own backup face '<Font> Fallback H1', sized on THAT headline's words (per weight,
    caps-aware, at its real px), in a <style data-font-fallback-h1> before </head>, plus `h1{font-family:<same stack, backup
    -> H1 backup>!important}`. Why: the site-wide backup is sized on all the site's text, so a short headline can still be
    3-5% off and wrap one line differently at exactly 390px (lionsinsurance/sflhandyman/flaaccountants 12-14), which moves
    the whole page. Only pages whose headline is off by > tol get a block, and only if the h1 stack is the same at 1440.
    sel = any CSS selector (--sel=): same thing for e.g. a body paragraph that re-wraps (savetaxescpa '.cta.mini p' 12-15);
    face '<Font> Fallback S<hash of sel>', tag <style data-font-fallback-sel="<hash>"> (one block per selector per page).
    Returns {page: n_faces} of pages changed."""
    from playwright.sync_api import sync_playwright
    d = d.rstrip("/"); slug = os.path.basename(d); fams = site_fams(d)
    # every depth (12-15 wb-0): deep pages (services/x, team/y) were never checked and 32 of 276 jumped >= 0.02
    pages = pages if pages is not None else sorted(os.path.dirname(os.path.relpath(f, d)) for f in glob.glob(os.path.join(d, "**", "index.html"), recursive=True))
    sfx, tag = sel_names(sel); srv = _serve(os.path.dirname(d)); done = {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); ph = b.new_page(viewport={"width": 390, "height": 844}); dk = b.new_page(viewport={"width": 1440, "height": 900})
            for pp in pages:
                f = os.path.join(d, pp, "index.html") if pp else os.path.join(d, "index.html")
                if not os.path.exists(f): continue
                url = f"http://127.0.0.1:{srv.server_address[1]}/{slug}/{pp + '/' if pp else ''}"
                try:
                    for pg in (ph, dk):
                        pg.goto(url, wait_until="load", timeout=60000); pg.wait_for_function(REG_JS, arg=fams, timeout=20000)
                        pg.evaluate("document.fonts.ready.then(() => 1)")
                except Exception: continue
                hs = ph.evaluate(H1_JS, [fams, sel])
                # desktop must use the same stack, OR show none of it (phone-only call bars: flaaccountants '.cb .btn' 12-15 —
                # a rule on a hidden element can't change the desktop page)
                dks = set(s for s, _, _ in (dk.evaluate(H1_JS, [fams, sel]) or []))
                if not hs or (dks and set(s for s, _, _ in hs) != dks) or len(set(s for s, _, _ in hs)) != 1: continue
                stack, fam = hs[0][0], hs[0][1]
                cur = next(x for x in (f"{fam} Fallback Caps", f"{fam} Fallback") if f'"{x}"' in stack)
                if sel != "h1":
                    got = _sel_block(fam, sfx, stack, cur, sel, ph)
                    if not got: continue
                    faces_, why, off = got
                else:
                    faces_ = None
                loc = "Times New Roman" if M[key(fam)]["category"] == "serif" else "Arial"
                runs = {} if faces_ is None else {"": ""}
                for _, _, r in (hs if faces_ is None else []):
                    for k, t in r.items(): runs[k] = runs.get(k, "") + t
                byw, off = {}, 0
                for k, text in (runs.items() if faces_ is None else []):
                    w, px = (int(x) for x in k.split("|")); text = text.strip()
                    if len(text) < 3: continue
                    sa = ph.evaluate(RATIO_JS, [fam, loc, w, text, px]); m = ph.evaluate(CUR_JS, [fam, cur, w, text, px])
                    if not sa or not m: continue
                    byw.setdefault(w, []).append((sa, len(text))); off = max(off, abs(m - 1))
                if faces_ is None and (not byw or off <= tol): continue
                if faces_ is None: why = None; faces_ = [_face(fam, f"{fam} Fallback {sfx}", w, sum(a * n for a, n in v) / sum(n for _, n in v)) for w, v in sorted(byw.items())]
                rule = sel + "{font-family:" + stack.replace(f'"{cur}"', f'"{fam} Fallback {sfx}"') + "!important}"
                src = open(f, encoding="utf-8").read()
                new = re.sub(re.escape(tag) + r".*?</style>\n?", "", src, flags=re.S)
                if "</head>" not in new: continue
                note = "" if sel == "h1" else "/* fontfallback --sel=" + sel.replace("*/", "") + " */"
                new = new.replace("</head>", tag + note + "".join(faces_) + rule + "</style>\n</head>", 1)
                if new != src: open(f, "w", encoding="utf-8").write(new); done[pp] = (len(faces_), round(off, 3), why)
            b.close()
    finally:
        srv.shutdown()
    return done


def h1_auto(d, runs=2, sel="h1"):
    """--h1. wire_h1() on a COPY, then per changed page measure current vs new on slow 4G (`runs` each, average) and write
    a page into <d> only if it drops by > 0.002, no run failed, and 0 elements move on the finished page (390 + 1440).
    Prints one line per page + RESULT."""
    import shutil, tempfile
    d = os.path.abspath(os.path.expanduser(d)).rstrip("/"); slug = os.path.basename(d)
    tmp = tempfile.mkdtemp(prefix="fontfb-h1-"); cur, new = os.path.join(tmp, "cur"), os.path.join(tmp, "new")
    try:
        shutil.copytree(d, os.path.join(cur, slug)); shutil.copytree(d, os.path.join(new, slug))
        ch = wire_h1(os.path.join(new, slug), sel=sel)
        if not ch: print(f"RESULT {slug} SAME (" + ("no headline off by > 0.4%" if sel == "h1" else f"no '{sel}' word on a different line in the backup font") + ")"); return 0
        pages = sorted(ch); rc, rn = [], []
        for _ in range(runs): rc.append(measure(cur, slug, pages)); rn.append(measure(new, slug, pages))
        keep = []
        for i, pp in enumerate(pages):
            a = [r[i] for r in rc]; b_ = [r[i] for r in rn]
            if None in a or None in b_: print(f"    {pp or 'home'}: run failed, skip"); continue
            ca, na = sum(a) / runs, sum(b_) / runs
            ok = na < ca - 0.002
            if ok and moved_boxes(cur, new, slug, [pp]): ok = False; print(f"    {pp or 'home'}: finished page moved, skip")
            print(f"    {pp or 'home'} ({ch[pp][2] or f'{sel} off {ch[pp][1]*100:.1f}%'}): {ca:.3f} -> {na:.3f} {'KEEP' if ok else 'no'}")
            if ok: keep.append((pp, ca, na))
        for pp, _, _ in keep:
            rel = os.path.join(pp, "index.html") if pp else "index.html"
            shutil.copy2(os.path.join(new, slug, rel), os.path.join(d, rel))
        print(f"RESULT {slug} {'NEW' if keep else 'KEEP-CURRENT'} {len(keep)}/{len(pages)} page(s) "
              f"{sum(c for _, c, _ in keep):.3f} -> {sum(n for _, _, n in keep):.3f}" + (f" (wrote into {d.replace(os.path.expanduser('~/webblaze') + '/', '')}; mirror docs/ <-> public/ yourself)" if keep else ""))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def redo(d):
    """--redo --auto. Re-tune on a COPY (strip the old fix, run auto()), then measure the result HEAD TO HEAD against what
    the site has now: 2 slow-4G runs each, home + 3 pages. auto() alone only compares against NO backup fonts, so it could
    swap a working fix for a worse one (surveillancellc 12-14: auto said KEEP, but vs its current fix 0.015 -> 0.054).
    The new version is written into <d> only if its total beats the current one by > 0.003, no page gets worse by >= 0.01,
    no run failed, and 0 elements move on the finished page. Prints one RESULT line: SAME / NEW / KEEP-CURRENT."""
    import shutil, tempfile, contextlib, io
    d = os.path.abspath(os.path.expanduser(d)).rstrip("/"); slug = os.path.basename(d)
    tmp = tempfile.mkdtemp(prefix="fontfb-redo-"); cur, new = os.path.join(tmp, "cur"), os.path.join(tmp, "new")
    try:
        shutil.copytree(d, os.path.join(cur, slug)); shutil.copytree(d, os.path.join(new, slug))
        if not strip(os.path.join(new, slug)):   # never had a fix or a skip note: plain --auto already compares vs no backups
            shutil.rmtree(tmp, ignore_errors=True); return auto([d])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): auto([os.path.join(new, slug)])
        log = buf.getvalue(); print(log, end="")
        verdict = ([l.strip().split(":")[0] for l in log.splitlines() if l.strip().startswith(("KEEP", "SKIP"))] or ["?"])[-1]
        diff = _diff_files(os.path.join(cur, slug), os.path.join(new, slug))
        if diff == []: print(f"RESULT {slug} SAME ({verdict})"); return 0
        if diff is None: print(f"RESULT {slug} KEEP-CURRENT (file list changed, not touching it)"); return 1
        pages = site_pages(d); rc, rn = [], []
        for _ in range(2): rc.append(measure(cur, slug, pages)); rn.append(measure(new, slug, pages))
        tot = lambda runs: sum(x for r in runs for x in r if x is not None)
        sc, sn = tot(rc) / 2, tot(rn) / 2
        per = lambda runs, i: sum(r[i] or 0 for r in runs) / 2
        worst = max(per(rn, i) - per(rc, i) for i in range(len(pages)))
        nones = sum(x is None for r in rc + rn for x in r)
        ok = sn < sc - 0.0015 and worst < 0.01 and not nones   # 0.0015 per run-average = one.py's 0.003 on the 2-run sum
        moved = moved_boxes(cur, new, slug, pages) if ok else 0
        win = ok and moved == 0
        print(f"RESULT {slug} {'NEW' if win else 'KEEP-CURRENT'} current {sc:.3f} new {sn:.3f} worst page {worst:+.3f} moved {moved} failed-runs {nones} ({verdict})")
        if win:
            for f in diff: shutil.copy2(os.path.join(new, slug, f), os.path.join(d, f))
            print(f"  wrote {len(diff)} file(s) into {d.replace(os.path.expanduser('~/webblaze') + '/', '')} (mirror to docs/ or public/ yourself)")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
