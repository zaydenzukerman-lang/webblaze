#!/usr/bin/env python3
"""AI-photo check: scan a client's LIVE site for images whose file metadata says they are AI-made.
Usage: python3 scripts/aitag.py domain.com [more...] | --unsent
Our webps (and WordPress -scaled/-300x200 copies) lose the tag, so originals on the live site are what count.
A hit = proof of AI, never use it. No hit is NOT proof a photo is real: still look by eye. Exit 1 on hits."""
import re,sys,json,os,ssl,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor
R=os.path.expanduser('~/webblaze'); C=ssl._create_unverified_context()
MARKS=[b'trainedAlgorithmicMedia',b'TrainedAlgorithmicMedia',b'Made with Google AI',b'Midjourney',b'DALL-E',b'DALL\xc2\xb7E',b'Adobe Firefly',b'Stable Diffusion',b'OpenAI']
def get(u,n=12_000_000):
    try:
        p=urllib.parse.quote(u,safe=":/?&=%#+,;@~!$'()*[]")
        with urllib.request.urlopen(urllib.request.Request(p,headers={'User-Agent':'Mozilla/5.0 (Macintosh) Chrome/126 Safari/537.36'}),timeout=25,context=C) as r: return r.geturl(),r.read(n)
    except Exception: return u,None
def scan(dom):
    base=None
    for s in ('https://','http://','https://www.','http://www.'):
        u,b=get(s+dom)
        if b: base=u; break
    if not base: return dom,None,0,0,[]
    host=urllib.parse.urlparse(base).netloc.replace('www.',''); seen={base}; html=[(base,b)]
    links=[]
    for h in re.findall(rb'href=["\']([^"\'#]+)',b):
        x=urllib.parse.urljoin(base,h.decode('utf8','ignore')).split('#')[0]
        if urllib.parse.urlparse(x).netloc.replace('www.','')==host and not re.search(r'\.(css|js|pdf|png|jpe?g|gif|svg|ico|xml|webp|zip)(\?|$)|/feed|wp-json',x,re.I) and x not in seen: seen.add(x); links.append(x)
    with ThreadPoolExecutor(5) as ex: html+=[(u,d) for u,d in ex.map(get,links[:30]) if d]
    im=set()
    for u,d in html:
        t=d.decode('utf8','ignore').replace('\\/','/')
        for m in re.findall(r'''[^\s"'(),<>]+\.(?:jpe?g|png|webp|avif)''',t,re.I):
            x=urllib.parse.urljoin(u,m.replace('&amp;','&'))
            if x.startswith('http'):
                im.add(x); im.add(re.sub(r'(-\d+x\d+|-scaled)(?=\.\w+$)','',x))
                w=re.search(r'(https?://static\.wixstatic\.com/media/[^/]+)',x); w and im.add(w[1])
    def chk(x):
        d=get(x)[1]
        return x,(None if d is None else [k.decode('utf8','ignore') for k in MARKS if k in d])
    with ThreadPoolExecutor(8) as ex: r=list(ex.map(chk,sorted(im)[:400]))
    return dom,base,len(html),sum(v is not None for _,v in r),[(x,v) for x,v in r if v]
if __name__=='__main__':
    a=sys.argv[1:]
    if a==['--unsent']:
        sys.path.insert(0,R+'/scripts'); import a11ycheck
        s=set(a11ycheck.unsent_slugs()); pv=json.load(open(R+'/prospecting/sequence/previews.json'))
        a=[d for d,v in pv.items() if (v if isinstance(v,str) else v.get('slug')) in s]
    bad=0
    for d in a:
        d,base,p,n,h=scan(d)
        if base is None: print('????',d,'site not reachable, nothing checked',flush=True); continue
        print('HIT ' if h else ('ok  ' if n else '????'),d,f'{p} pages, {n} images read, {len(h)} AI-tagged',flush=True)
        for x,v in h[:40]: print('     ',x,v,flush=True)
        bad|=bool(h)
    sys.exit(bad)
