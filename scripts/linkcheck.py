"""Broken local link/image scan: every href/src/srcset/poster/url() in .html/.css under a folder must resolve to a file.
Usage: python3 ~/webblaze/scripts/linkcheck.py ~/webblaze/docs   (scan docs/, the live copy)
       python3 ~/webblaze/scripts/linkcheck.py ~/webblaze/docs/<slug>   (one preview; /<slug>/... paths resolve from docs/)"""
import os,re,sys,html,collections
from urllib.parse import urlsplit,unquote
ROOT=os.path.abspath(sys.argv[1])
# Site root for absolute paths (/slug/x): the nearest folder up from ROOT that holds CNAME (docs/, public/).
# Without this, scanning docs/<slug> resolved /<slug>/x as docs/<slug>/<slug>/x = hundreds of fake broken refs.
SITE=ROOT
_d=ROOT
while _d!=os.path.dirname(_d):
    if os.path.isfile(os.path.join(_d,'CNAME')): SITE=_d; break
    _d=os.path.dirname(_d)
attr=re.compile(r'''\b(?:href|src|poster|data-src|content)\s*=\s*["']([^"']+)["']''',re.I)
srcset=re.compile(r'''\b(?:srcset|data-srcset|imagesrcset)\s*=\s*["']([^"']+)["']''',re.I)
cssurl=re.compile(r'''url\(\s*["']?([^"')]+)["']?\s*\)''',re.I)
def exists(p):
    if os.path.isfile(p): return True
    if os.path.isdir(p) and os.path.isfile(os.path.join(p,'index.html')): return True
    if os.path.isfile(p+'.html'): return True
    return False
broken=collections.defaultdict(set); ids={}; frag=[]
files=[]
for d,_,fs in os.walk(ROOT):
    if '/_next' in d: continue
    for f in fs:
        if f.endswith(('.html','.css')): files.append(os.path.join(d,f))
def refs(txt,isCss):
    out=[]
    if not isCss:
        for m in attr.finditer(txt): out.append(m.group(1))
        for m in srcset.finditer(txt): out+= [c.strip().split()[0] for c in m.group(1).split(',') if c.strip()]
    out+= [m.group(1) for m in cssurl.finditer(txt)]
    return out
for fp in files:
    txt=open(fp,errors='ignore').read()
    isCss=fp.endswith('.css')
    if not isCss: txt=re.sub(r'<script(?![^>]*ld\+json)[^>]*>.*?</script>','',txt,flags=re.S)
    for r in refs(txt,isCss):
        r=html.unescape(r).strip()
        if not r or r.startswith(('#','mailto:','tel:','javascript:','data:','sms:','{','about:')): continue
        u=urlsplit(r)
        if u.scheme in('http','https') or r.startswith('//'):
            if u.netloc.replace('www.','')!='webblaze.io': continue
        elif u.scheme: continue
        path=unquote(u.path)
        if not path: continue
        # skip things that aren't URLs (content= of meta with text)
        if ' ' in path and not path.startswith('/'): continue
        if '/' not in path and '.' not in path: continue
        target=os.path.join(SITE,path.lstrip('/')) if path.startswith('/') else os.path.normpath(os.path.join(os.path.dirname(fp),path))
        if not exists(target): broken[os.path.relpath(fp,ROOT)].add(r)
n=sum(len(v) for v in broken.values())
print('files scanned',len(files),'broken refs',n,'in',len(broken),'files')
for f in sorted(broken): print(f,'->',sorted(broken[f])[:8])
sys.exit(1 if n or not files else 0)   # a folder with no pages is a typo, not a pass
