"""Add Speculation Rules prefetch to previews so tapping between pages feels instant.

Chrome/Edge read one inline <script type="speculationrules"> block and quietly fetch a page's HTML when the
visitor hovers a link (desktop, ~200ms) or starts a tap (phone), so the next page is already downloaded when
the click lands. Safari/Firefox ignore the block (zero effect, zero risk). Prefetch = HTML only, no
subresources, no scripts run (unlike prerender), so third-party embeds/booking iframes are never touched.
Rule is scoped to the preview's own folder (/<slug>/*): never prefetches other previews, tel:, mailto:, or
off-site links.

Usage: python3 ~/webblaze/scripts/specrules.py <slug> [more...]   (edits docs/<slug> AND public/<slug>)
       python3 ~/webblaze/scripts/specrules.py --unsent           (every unsent preview)
       --check = report only (exit 1 if any page is missing the block)
Idempotent: a page that already has the exact block is left alone; an older WB block is replaced.
Skips redirect stubs (meta refresh) and files without </body>.
"""
import os, sys, re, glob

ROOT = os.path.expanduser("~/webblaze")
MARK = "<!--wb-specrules-->"
BLOCK_RE = re.compile(re.escape(MARK) + r".*?</script>", re.S)


def block(slug):
    return (MARK + '<script type="speculationrules">{"prefetch":[{"where":{"and":['
            '{"href_matches":"/' + slug + '/*"},{"not":{"selector_matches":"[rel~=nofollow],[target=_blank]"}}'
            ']},"eagerness":"moderate"}]}</script>')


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
        want = block(slug)
        if not any(os.path.isdir(os.path.join(ROOT, t, slug)) for t in ("docs", "public")):
            print(f"{slug}: no docs/ or public/ folder"); missing += 1; continue
        for tree in ("docs", "public"):
            d = os.path.join(ROOT, tree, slug)
            if not os.path.isdir(d):
                continue  # builders work in public/ first; docs/ gets the block when public/ is copied
            for f in sorted(glob.glob(os.path.join(d, "**", "*.html"), recursive=True)):
                s = open(f, encoding="utf-8").read()
                if 'http-equiv="refresh"' in s.lower() or "</body>" not in s:
                    skipped += 1; continue
                if want in s:
                    ok += 1; continue
                if check:
                    missing += 1; print(f"MISSING {os.path.relpath(f, ROOT)}"); continue
                if MARK in s:
                    s2 = BLOCK_RE.sub(want, s, count=1)
                else:
                    i = s.rfind("</body>")
                    s2 = s[:i] + want + "\n" + s[i:]
                assert s2.count(MARK) == 1 and s2.count("</body>") == s.count("</body>")
                open(f, "w", encoding="utf-8").write(s2)
                changed += 1
    print(f"{len(slugs)} preview(s): {ok} already ok, {changed} updated, {skipped} skipped (stub/no body), {missing} missing")
    return 1 if missing else 0  # non-check: missing = a slug with no folder (typo)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
