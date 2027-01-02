#!/usr/bin/env python3
"""Slop score per page, read from slop-detect's JSON. Its plain text output prints hits as 'name -: ...',
which is easy to misread as 'not found' (01-01: a Mild homepage was reported as clean).
Usage: slopcheck.py <slug> ... | --unsent   [--all = every page, default homepage only] [--base=http://localhost:8743/]
Prints tier, score and scored hits ('review' notes weigh 0 and are counted only). Exit 1 if any page is not Clean,
ERR = the page does not exist or could not be judged (that is not a Clean score)."""
import subprocess, json, sys, glob, os
ROOT = os.path.expanduser('~/webblaze/docs/')
a = sys.argv[1:]; base = next((x[7:] for x in a if x.startswith('--base=')), 'https://webblaze.io/')
slugs = [x for x in a if not x.startswith('--')]
if '--unsent' in a:
    out = subprocess.run([sys.executable, os.path.expanduser('~/webblaze/scripts/nextq.py'), '60'], capture_output=True, text=True).stdout
    pv = json.load(open(os.path.expanduser('~/webblaze/prospecting/sequence/previews.json')))
    slugs += [s for d, s in pv.items() if any(d in l.split() and ('BUILT' in l or 'steps: None' in l) for l in out.splitlines())]
if not slugs: sys.exit('no slugs')
bad = 0
for s in dict.fromkeys(slugs):
    pages = sorted(glob.glob(ROOT + s + '/**/index.html', recursive=True)) if '--all' in a else [ROOT + s + '/index.html']
    if not pages or not os.path.isfile(pages[0]):   # else the 404 page would get the score
        bad += 1; print('ERR ', s, 'no docs/%s/index.html' % s); continue
    for f in pages:
        u = f[len(ROOT):-10]
        try:
            r = subprocess.run(['npx', '-y', 'slop-detect', base + u, '--json'], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120).stdout
            d = json.JSONDecoder().raw_decode(r[r.index('{'):])[0]
            if not d.get('tier'): bad += 1; print('ERR ', u, ' '.join((d.get('error') or 'no score').split())[:120]); continue
        except Exception as e:
            bad += 1; print('ERR ', u, type(e).__name__); continue
        hits = [e['id'] for e in d['evidence'] if e.get('status') != 'review']
        ok = d['tier'] == 'Clean'; bad += not ok
        print('OK  ' if ok else 'FAIL', u, d['tier'], d['score'], ', '.join(hits), f"({d.get('reviewCount', 0)} notes)")
sys.exit(1 if bad else 0)
