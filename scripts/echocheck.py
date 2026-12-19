#!/usr/bin/env python3
"""Echo check: finds labels/subtitles that just repeat the heading next to them
('Additions' eyebrow over ADDITIONS, card 'Circuitry / Circuitry').
Usage: python3 ~/webblaze/scripts/echocheck.py <slug|docs/slug> ...   or   --unsent
Exit 1 if any echo found. Fix = the client's own tagline if they have one, else drop the line (never invent copy)."""
import re, glob, html, sys, os
ROOT = os.path.expanduser('~/webblaze/docs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def n(s):
    s = html.unescape(re.sub('<[^>]+>', '', s)).lower().replace('services', '').replace('service', '')
    return re.sub(r'[^a-z]', '', s).rstrip('s')

TXT = r'((?:(?!</?(?:div|p|h\d|section)\b).){1,80}?)'
BEFORE = re.compile(r'<(p|span|div|small|em|strong|h[2-6])\b[^>]*>' + TXT + r'</\1>\s*<(h[1-4])\b[^>]*>(.{1,160}?)</\3>', re.S)
AFTER = re.compile(r'<(h[1-4])\b[^>]*>(.{1,120}?)</\1>\s*<(p|span|small|div)\b[^>]*>' + TXT + r'</\3>', re.S)

def check(slug):
    hits = set()
    for f in sorted(glob.glob(f'{ROOT}/{slug}/**/*.html', recursive=True)):
        h = open(f, errors='ignore').read(); rel = f[len(f'{ROOT}/{slug}'):]
        for m in BEFORE.finditer(h):
            if n(m.group(2)) and n(m.group(2)) == n(m.group(4)):
                hits.add((rel, 'label over heading', ' '.join(m.group(2).split())[:50]))
        for m in AFTER.finditer(h):
            if n(m.group(2)) and n(m.group(2)) == n(m.group(4)):
                hits.add((rel, 'subtitle under heading', ' '.join(re.sub('<[^>]+>', '', m.group(2)).split())[:50]))
    return sorted(hits)

if __name__ == '__main__':
    args = sys.argv[1:]
    if not args: print(__doc__); sys.exit(2)
    if '--unsent' in args:
        import a11ycheck; slugs = a11ycheck.unsent_slugs()
    else:
        slugs = [os.path.basename(os.path.normpath(a)) for a in args]
    bad = 0
    for s in slugs:
        hits = check(s); bad += len(hits)
        print(f"{'FAIL' if hits else 'OK  '} {s}: {len(hits)} echo{'es' if len(hits)!=1 else ''}")
        for h in hits: print('   ', *h)
    sys.exit(1 if bad else 0)
