#!/usr/bin/env python3
"""New Year sweep: move a preview's OWN footer copyright year to this year (docs/ + public/ together).
Usage: python3 scripts/footeryear.py [--check] <slug> [slug...]
Only text from the last <footer> on is touched, so article copyrights ('(c) 2026' under a newsletter story) keep their date.
--check writes nothing; exit 1 = an old footer year is there."""
import re, sys, glob, os, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); Y = str(datetime.date.today().year)
LINE = re.compile(r'(?:©|&copy;|&#169;|\(c\)|copyright)[^<>{};]{0,80}?(?:&[a-z]+;[^<>{};]{0,80}?)*\b(20\d\d)\b(?!\s*[-–]\s*20)', re.I)
check = "--check" in sys.argv; slugs = [a for a in sys.argv[1:] if not a.startswith("--")]
if not slugs: sys.exit(__doc__)
old = 0
for s in slugs:
    files = sorted(glob.glob(f"{ROOT}/docs/{s}/**/*.html", recursive=True))
    if not files: print(f"FAIL {s}: no pages in docs/{s}"); old += 1; continue
    n = nofoot = 0
    for f in files:
        t = open(f, encoding="utf-8", newline="").read(); i = t.rfind("<footer")
        if i < 0: nofoot += 1; continue
        tail = LINE.sub(lambda m: m.group(0)[:-4] + Y if m.group(1) < Y else m.group(0), t[i:])
        if tail == t[i:]: continue
        n += 1; pub = f.replace(f"{ROOT}/docs/", f"{ROOT}/public/")
        if check: continue
        if not os.path.exists(pub) or open(pub, encoding="utf-8", newline="").read() != t: sys.exit(f"STOP {f}: public/ copy differs, sync first")
        for p in (f, pub): open(p, "w", encoding="utf-8", newline="").write(t[:i] + tail)
    old += n
    print(f"{s}: {n} of {len(files)} pages {'have an old footer year' if check else 'updated to ' + Y}" + (f", {nofoot} without <footer>" if nofoot else ""))
sys.exit(1 if check and old else 0)
