# usage: python3 ~/webblaze/scripts/indexcheck.py ~/webblaze/docs  -> per-folder page count, indexable count, canonical hosts
import os,re,glob,sys,collections
os.chdir(sys.argv[1]); skip={'_next','_not-found','fonts','privacy','terms','aditi-img','portfolio'}
for d in sorted(x.rstrip('/') for x in glob.glob('*/')):
    if d in skip: continue
    pages=glob.glob(f'{d}/**/*.html',recursive=True); idx=0; canon=collections.Counter()
    for p in pages:
        head=open(p,errors='ignore').read().split('</head>')[0]
        m=re.search(r'<meta[^>]+name=["\']robots["\'][^>]*>',head,re.I)
        if not (m and 'noindex' in m.group(0).lower()): idx+=1
        c=re.search(r'rel=["\']canonical["\'][^>]*href=["\']([^"\']+)',head)
        if c: canon[re.sub(r'^(https?://[^/]+).*',r'\1',c.group(1))]+=1
    flag='  <-- CHECK' if idx and not any(k.startswith('http') and 'webblaze' not in k for k in canon) else ''
    print(f"{d:22s} pages={len(pages):3d} indexable={idx:3d} canon={dict(canon)}{flag}")
