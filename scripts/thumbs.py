"""Gallery/grid thumbnails: give every <img> inside a grid container a 400w -thumb.webp + 560w -sm.webp
in its srcset, so phones (2-col tiles ~170px: 2x phone -> 400, 3x phone -> 560) and 1x desktops stop
downloading 900-1600px photos.
The big file stays in srcset for 2x desktops; lightbox data-full / href are NOT touched.

Usage: python3 ~/webblaze/scripts/thumbs.py <docs|public>/<slug> '<container open-tag regex>' '<sizes>' [--dry]
  e.g. thumbs.py docs/neatwithknight '<div class="photos[^"]*">' '(max-width:560px) calc(50vw - 27px), 360px'
  - container regex matches the grid's OPENING tag; the block runs to its matching close tag.
  - sizes = the tile's real CSS width per breakpoint (read the grid CSS: columns, gap, .wrap padding).
  - Skips images whose biggest file is <= 660px wide. Re-running is safe (adds only missing sizes).
  - Writes -thumb.webp / -sm.webp next to the source (cwebp -q 74 -m 6; ~2s/image on a busy Mac). Run on docs/,
    then rsync docs/<slug>/ -> public/<slug>/. Re-check: lawcheck, perfcheck --pages --scroll, linkcheck.
lawcheck folds -sm/-md variants into one image, so this never trips the no-reuse rule.
"""
import re, os, sys, glob, subprocess

SIZES = [(400, "-thumb"), (560, "-sm")]


def width(fp):
    return int(subprocess.check_output(["magick", "identify", "-format", "%w", fp + "[0]"]).decode())


def block_end(s, start, tagname):
    """index just past the close tag matching the container opened at s[start]"""
    depth, i = 0, start
    pat = re.compile(rf"<(/?){tagname}\b[^>]*>", re.I)
    for m in pat.finditer(s, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.end()
    return len(s)


def main(argv):
    dry = "--dry" in argv; argv = [a for a in argv if a != "--dry"]
    if len(argv) != 3: print(__doc__); return 2
    site, cont, sizes = os.path.abspath(argv[0]), re.compile(argv[1]), argv[2]
    root = os.path.dirname(site)                      # .../docs  (img src paths are /<slug>/...)
    made = changed = 0
    for pg in sorted(glob.glob(os.path.join(site, "**", "*.html"), recursive=True)):
        s = open(pg).read(); out = []; pos = 0
        for m in cont.finditer(s):
            if m.start() < pos: continue
            tag = re.match(r"<(\w+)", m.group(0)).group(1)
            end = block_end(s, m.start(), tag)
            blk = s[m.start():end]

            def fix(t):
                nonlocal made
                tag = t.group(0)
                srcm = re.search(r'\ssrc="([^"]+)"', tag)
                if not srcm: return tag
                src = srcm.group(1)
                absp = lambda u: os.path.normpath(os.path.join(root, u.lstrip("/")) if u.startswith("/") else os.path.join(os.path.dirname(pg), u))
                ss = re.search(r'srcset="([^"]+)"', tag)
                cands = [(c.split()[0], int(c.split()[1][:-1])) for c in ss.group(1).split(",")] if ss else [(src, width(absp(src)))]
                cands = [c for c in cands if not re.search(r"-(sm|thumb)\.webp$", c[0])]
                big = max(cands, key=lambda c: c[1])
                if big[1] <= 660: return tag
                stem = re.sub(r"(-md)?\.(webp|jpe?g|png)$", "", re.sub(r"-(sm|thumb)\.webp$", ".webp", src))
                for w, suf in SIZES:
                    u = stem + suf + ".webp"
                    if not os.path.exists(absp(u)):
                        if not dry:
                            subprocess.check_call(["cwebp", "-quiet", "-resize", str(w), "0", "-q", "74", "-m", "6", absp(big[0]), "-o", absp(u)])
                        made += 1
                    cands.append((u, w))
                sm = stem + "-sm.webp"
                new = ", ".join(f"{u} {w}w" for u, w in sorted(set(cands), key=lambda c: c[1]))
                tag = tag.replace(srcm.group(0), f' src="{sm}"', 1)
                tag = re.sub(r'\s(srcset|sizes)="[^"]*"', "", tag)
                return tag.replace(f' src="{sm}"', f' src="{sm}" srcset="{new}" sizes="{sizes}"', 1)

            out.append(s[pos:m.start()]); out.append(re.sub(r"<img\b[^>]*>", fix, blk)); pos = end
        out.append(s[pos:]); s2 = "".join(out)
        if s2 != s:
            changed += 1
            if not dry: open(pg, "w").write(s2)
            print("updated" if not dry else "would update", os.path.relpath(pg, root))
    print(f"{'would make' if dry else 'made'} {made} thumbs, {changed} page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
