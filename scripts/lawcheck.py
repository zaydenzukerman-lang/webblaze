"""Client-work LAW self-check for a built preview/site folder.
Usage: python3 ~/webblaze/scripts/lawcheck.py ~/webblaze/docs/<slug> [more slugs...]   (exit 1 = a FAIL)
Checks: every non-logo image used in exactly ONE slot site-wide (by name AND by pixels),
AI-looking filenames, noindex on every page, title/description present + unique titles,
img alt/width/height, leftover placeholders, old footer copyright year, unused image files.
"""
import os,re,sys,html,hashlib,collections
try:
    from PIL import Image
except ImportError:
    # Homebrew python has no Pillow; macOS /usr/bin/python3 does. Re-run there so the look-alike check works.
    # Once only: /usr/bin/python3 calls itself .../Xcode.app/.../python3, so comparing paths looped forever without Pillow.
    if not os.environ.get('LAWCHECK_RERUN') and os.path.exists('/usr/bin/python3'):
        os.environ['LAWCHECK_RERUN']='1'
        os.execv('/usr/bin/python3',['/usr/bin/python3',os.path.abspath(__file__)]+sys.argv[1:])
    Image=None; print('warn: Pillow missing, look-alike check OFF')
IMGEXT=('.webp','.jpg','.jpeg','.png','.avif','.gif')
LOGO=re.compile(r'(logo|brand-|society|association|favicon|icon|badge|seal|bbb|accredit|member|partner|carrier|sprite|email-preview|og-image|award|cert)',re.I)
AI=re.compile(r'(stockcake|ai-generated|aigenerated|nano-?banana|gemini|dall-?e|midjourney|higgsfield|firefly|generated)',re.I)
import datetime
THISYEAR=datetime.date.today().year
CY=re.compile(r'(?i:copyright|\u00a9)[^\d.\n]{0,40}?\b((?:19|20)\d\d)\b(?:\s*[-\u2013]\s*((?:19|20)\d\d))?')
PH=re.compile(r'(?:\b(?:TODO|TBD|XXX|FIXME)\b)|(?i:lorem ipsum|\{\{|\[(?:name|phone|address|city|insert)[^\]]*\]|example\.com|555-01\d\d)')
def base(p):
    if re.match(r'(https?:)?//',p) and not re.search(r'webblaze\.io',p): return p.split('?')[0]   # external (e.g. YouTube hqdefault.jpg per video)
    n=os.path.basename(p.split('?')[0]); n=os.path.splitext(n)[0]
    return re.sub(r'(-(md|sm|lg|xl|thumb|\d{3,4}w)|@\dx)$','',n)
def ahash(fp):
    if not Image: return None
    try:
        im=Image.open(fp).convert('L').resize((16,16)); px=list(im.getdata()); m=sum(px)/len(px)
        return int(''.join('1' if p>m else '0' for p in px),2)
    except Exception: return None
def check(root):
    root=os.path.abspath(root); slug=os.path.basename(root); fails=[]; warns=[]
    # A wrong slug (e.g. the domain instead of the folder name) used to print "0 pages, 0 FAIL" = looked like a pass.
    if not os.path.isdir(root) or not any(f.endswith('.html') for _,_,fs in os.walk(root) for f in fs):
        print(f'== {slug}: FAIL no such preview folder (or no .html pages) at {root} - check the slug in previews.json'); return False
    pages=[os.path.join(d,f) for d,_,fs in os.walk(root) for f in fs if f.endswith('.html')]
    slots=collections.defaultdict(list); titles=collections.defaultdict(list); descs=collections.defaultdict(list); used=set()
    for fp in sorted(pages):
        rel=os.path.relpath(fp,root); t=open(fp,errors='ignore').read()
        body=re.sub(r'<script[^>]*>.*?</script>','',t,flags=re.S)
        if not re.search(r'<meta[^>]+name=["\']robots["\'][^>]+noindex',t,re.I): fails.append(f'{rel}: NO noindex')
        m=re.search(r'<title>(.*?)</title>',t,re.S)
        if not m or not m.group(1).strip(): fails.append(f'{rel}: no <title>')
        else:
            tt=html.unescape(m.group(1).strip()); titles[tt].append(rel)
            # 12-19: Google cuts titles at ~60-65 chars; the HOME title must fit whole (name + service + city)
            if rel=='index.html' and len(tt)>65: warns.append(f'home <title> {len(tt)} chars (>65, Google cuts it): "{tt[:70]}"')
        # 12-20: scraped text decoded with the wrong charset shows 'Â ' / 'â€™' / 'Ã©' on the page (overseastax had 45). Fix: replace 'Â\xa0'->'\xa0', 'Â '->' ', or re-fetch as utf-8.
        mj=re.findall(r'Â|â€|Ã[©±¡³­¼¶§]|ï»¿',re.sub(r'<style[^>]*>.*?</style>','',body,flags=re.S))
        if mj: fails.append(f'{rel}: {len(mj)} garbled characters (mojibake, e.g. "{mj[0]}")')
        if (n:=len(re.findall(r'<main\b|role=["\']main\b',t,re.I)))!=1: warns.append(f'{rel}: {n} <main> (need 1: wrap everything between header and footer, screen readers jump to it)')
        if not re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'][^"\']{20,}',t,re.I): warns.append(f'{rel}: no/short meta description')
        dm=re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']{20,})',t,re.I)
        if dm: descs[html.unescape(dm.group(1).strip())].append(rel)
        for ph in set(x.group(0) for x in PH.finditer(re.sub(r'<[^>]+>',' ',body))): fails.append(f'{rel}: placeholder text "{ph}"')
        # 12-17: copying the client's old footer year onto OUR new site (taxnow kept '(c) 2021' = the exact problem its email named)
        # 2027-01-01: footer only. '(c) 2026' under a newsletter article is that article's real date (lrmcpa, kwalandoliva). Fix old footers: scripts/footeryear.py
        for cm in CY.finditer(html.unescape(re.sub(r'<[^>]+>',' ',body[max(body.rfind('<footer'),0):]))):
            y=int(cm.group(2) or cm.group(1))
            if y<THISYEAR: fails.append(f'{rel}: old footer year "{" ".join(cm.group(0).split())}" (use {THISYEAR})')
        # image slots: each <img>/<source>/inline url() = one slot; srcset variants collapse to one base
        for i,tag in enumerate(re.findall(r'<img\b[^>]*>',body,re.I)):
            srcs=re.findall(r'\b(?:src|data-src)=["\']([^"\']+)',tag)+[c.strip().split()[0] for s in re.findall(r'srcset=["\']([^"\']+)',tag) for c in s.split(',') if c.strip()]
            for s in srcs: used.add(os.path.basename(s.split('?')[0]))
            bs={base(s) for s in srcs if s.lower().split('?')[0].endswith(IMGEXT)}
            alt=(re.search(r'alt=["\']([^"\']*)',tag) or [None,''])[1]
            for b in bs:
                if not LOGO.search(b) and not LOGO.search(alt): slots[b].append(f'{rel}#img{i}')
            if 'alt=' not in tag: fails.append(f'{rel}: <img> without alt ({srcs[:1]})')
            if srcs and not ('width=' in tag and 'height=' in tag): warns.append(f'{rel}: <img> missing width/height ({srcs[:1]})')  # src-less <img> = JS lightbox target, can't shift layout
        for i,u in enumerate(re.findall(r'url\(\s*["\']?([^"\')]+)',body)):
            used.add(os.path.basename(u))
            if u.lower().endswith(IMGEXT) and not LOGO.search(base(u)): slots[base(u)].append(f'{rel}#css{i}')
        for i,u in enumerate(re.findall(r'<video\b[^>]*\bposter=["\']([^"\']+)',body,re.I)):   # video cover image = a visible slot
            if not LOGO.search(base(u)): slots[base(u)].append(f'{rel}#poster{i}')
        for m2 in re.finditer(r'(?:href|src|content|poster)=["\']([^"\']+)',t): used.add(os.path.basename(m2.group(1).split('?')[0]))
        # every srcset on ANY tag counts as used (<picture><source srcset="a-md 900w, a 1600w">, <link imagesrcset>): 12-15 the
        # <img>-only scan called dipasquale's 1600w desktop hero 'not referenced' = a delete-me hint that would break the hero
        for s2 in re.findall(r'(?:image)?srcset=["\']([^"\']+)',t,re.I):
            for c in s2.split(','):
                if c.strip(): used.add(os.path.basename(c.strip().split()[0].split('?')[0]))
    for css in [os.path.join(d,f) for d,_,fs in os.walk(root) for f in fs if f.endswith('.css')]:
        for u in re.findall(r'url\(\s*["\']?([^"\')]+)',open(css,errors='ignore').read()):
            used.add(os.path.basename(u))
            if u.lower().endswith(IMGEXT) and not LOGO.search(base(u)): slots[base(u)].append(os.path.relpath(css,root))
    PERSON=re.compile(r'(^|-)(team|staff|headshot|dr|doctor|attorney)(-|$)',re.I)
    for b,s in slots.items():
        if len(s)<2: continue
        nonmirror=[x for x in s if not re.match(r'(es|fr|pt|ht)/',x)]   # /es/ etc = translated copy of a page
        if PERSON.search(b): warns.append(f'person photo on {len(s)} slots (ok if same person): "{b}"')
        elif len(nonmirror)<2: warns.append(f'reused only on a language mirror: "{b}" {s[:3]}')
        elif len([x for x in nonmirror if not re.match(r'(.*/)?(blog|news|articles|posts|insights)/index\.html#',x)])<2:
            warns.append(f'blog-list thumbnail = its article photo (standard): "{b}"')
        else: fails.append(f'IMAGE REUSED "{b}" x{len(s)}: {s[:5]}')
    for tt,ps in titles.items():
        if len(ps)>1: warns.append(f'duplicate <title> "{tt[:60]}" on {ps[:4]}')
    for dd,ps in descs.items():
        if len(ps)>1: warns.append(f'duplicate meta description "{dd[:50]}" on {ps[:4]}')
    imgs=[os.path.join(d,f) for d,_,fs in os.walk(root) for f in fs if f.lower().endswith(IMGEXT)]
    for fp in imgs:
        if AI.search(os.path.basename(fp)): fails.append(f'AI-looking filename: {os.path.relpath(fp,root)}')
    # same pixels under two different names (only full-size, non-logo, actually used)
    full={}
    for fp in imgs:
        b=base(fp); n=os.path.basename(fp)
        if LOGO.search(b) or n not in used: continue
        full.setdefault(b,fp)
        if re.search(r'-(md|sm)\.',n)==None: full[b]=fp
    byhash=collections.defaultdict(list); hs={}
    for b,fp in full.items():
        byhash[hashlib.md5(open(fp,'rb').read()).hexdigest()].append(b); hs[b]=ahash(fp)
    for h,bs in byhash.items():
        if len(bs)>1: fails.append(f'SAME FILE under different names: {bs}')
    keys=[k for k in hs if hs[k] is not None]
    for i,a in enumerate(keys):
        for c in keys[i+1:]:
            if bin(hs[a]^hs[c]).count('1')<=12 and sorted([a,c]) not in [sorted(x) for x in byhash.values() if len(x)>1]:
                warns.append(f'LOOKS ALIKE (check by eye): {a} ~ {c} (dist {bin(hs[a]^hs[c]).count("1")})')
    unused=[os.path.relpath(fp,root) for fp in imgs if os.path.basename(fp) not in used and not os.path.basename(fp).startswith('email-preview')]
    if unused: warns.append(f'{len(unused)} image files not referenced: {unused[:6]}')
    print(f'== {slug}: {len(pages)} pages, {len(slots)} unique content images, {len(fails)} FAIL, {len(warns)} warn')
    for f in fails: print('  FAIL',f)
    warns.sort(key=lambda w:w.startswith('LOOKS ALIKE'))  # lookalikes last, so the cap never hides another kind
    for w in warns[:25]: print('  warn',w)
    if len(warns)>25: print(f'  ... +{len(warns)-25} more warns')
    return not fails
ok=all([check(a) for a in sys.argv[1:]])
sys.exit(0 if ok else 1)
