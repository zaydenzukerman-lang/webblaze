"""Add cross-page view transitions to previews: clicking between pages cross-fades instead of a white flash.

One tiny CSS rule in each page's <head>, no JS:
    @media (prefers-reduced-motion: no-preference){ @view-transition { navigation: auto; } }
Both pages of a same-origin navigation must carry it. Works in Chrome/Edge 126+, Safari 18.2+, Firefox 162+;
older browsers ignore the at-rule and navigate normally. Visitors with 'reduce motion' on get no animation.
The browser skips the effect when the next page takes over ~4 s, so it never delays a slow load.
Pairs with specrules.py (prefetch): the next page is usually already downloaded, so the fade is smooth.

Usage: python3 ~/webblaze/scripts/viewtrans.py <slug> [more...]   (edits docs/<slug> AND public/<slug>)
       python3 ~/webblaze/scripts/viewtrans.py --unsent           (every unsent preview)
       --check = report only (exit 1 if any page is missing the block)
Idempotent: a page that already has the exact block is left alone; an older WB block is replaced.
Skips redirect stubs (meta refresh), files without </head>, and pages with a <video> (head's rule).
"""
import os, sys, re, glob

ROOT = os.path.expanduser("~/webblaze")
MARK = "<!--wb-vt-->"
BLOCK = (MARK + "<style>@media (prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}</style>")
BLOCK_RE = re.compile(re.escape(MARK) + r"<style>.*?</style>", re.S)


def slugs_from_args(args):
    if "--unsent" in args:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from a11ycheck import unsent_slugs
        return unsent_slugs()
    return [a.strip("/") for a in args if not a.startswith("--")]


def main(argv):
    check = "--check" in argv
    slugs = slugs_from_args(argv)
    if not slugs:
        print(__doc__); return 2
    missing = changed = skipped = ok = 0
    for slug in slugs:
        if not any(os.path.isdir(os.path.join(ROOT, t, slug)) for t in ("docs", "public")):
            print(f"{slug}: no docs/ or public/ folder"); missing += 1; continue
        for tree in ("docs", "public"):
            d = os.path.join(ROOT, tree, slug)
            if not os.path.isdir(d):
                continue
            for f in sorted(glob.glob(os.path.join(d, "**", "*.html"), recursive=True)):
                s = open(f, encoding="utf-8").read()
                low = s.lower()
                if 'http-equiv="refresh"' in low or "</head>" not in low or "<video" in low:
                    skipped += 1; continue
                if BLOCK in s:
                    ok += 1; continue
                if check:
                    missing += 1; print(f"MISSING {os.path.relpath(f, ROOT)}"); continue
                if MARK in s:
                    s2 = BLOCK_RE.sub(BLOCK, s, count=1)
                else:
                    i = low.find("</head>")
                    s2 = s[:i] + BLOCK + "\n" + s[i:]
                assert s2.count(MARK) == 1 and s2.lower().count("</head>") == low.count("</head>")
                open(f, "w", encoding="utf-8").write(s2)
                changed += 1
    print(f"{len(slugs)} preview(s): {ok} already ok, {changed} updated, {skipped} skipped (stub/no head/video), {missing} missing")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
