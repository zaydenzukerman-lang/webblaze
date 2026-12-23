# Visual pass helper: python3 scripts/visualpass.py <urls.txt> <shot_dir>
# Full-page screenshots at 1366 desktop + 390 phone (2x) and flags HSCROLL, BROKENIMG, OVERFLOW and
# ROWHOLE (a wrap/grid whose last row is shorter). ROWHOLE is a hint only: wrapped chip/button rows are fine,
# look at the screenshot for photo galleries and card grids (leftover should be centered, not left-aligned).
# RAGGED = photo cards in one wrapping flex row set differ >1.15x in width or >1.25x in height (random card sizes,
# the 12-22 caseandkeg bug). Also a hint: a deliberate big+small photo pair is fine, a product grid is not.
import sys, os, re
from playwright.sync_api import sync_playwright
JS = r"""() => {
 const out=[]; const W=innerWidth;
 if (document.documentElement.scrollWidth>W+1) out.push('HSCROLL '+document.documentElement.scrollWidth);
 for (const i of document.images){ if(i.complete && i.naturalWidth===0) out.push('BROKENIMG '+i.getAttribute('src')); }
 for (const el of document.querySelectorAll('body *')){
   const cs=getComputedStyle(el);
   if ((cs.display==='grid'||cs.display==='flex' && cs.flexWrap==='wrap')){
     const kids=[...el.children].filter(k=>getComputedStyle(k).display!=='none' && k.getBoundingClientRect().height>0 && getComputedStyle(k).position!=='absolute');
     if (kids.length<3) continue;
     const rows={}; kids.forEach(k=>{const t=Math.round(k.getBoundingClientRect().top); rows[t]=(rows[t]||0)+1});
     const counts=Object.values(rows); const max=Math.max(...counts);
     const last=counts[counts.length-1];
     if (max>=2 && counts.length>1 && last<max && kids[0].getBoundingClientRect().width < el.getBoundingClientRect().width*0.9){
       // hole: last row narrower
       const cls=(el.className&&el.className.baseVal===undefined?el.className:'')+'';
       out.push(`ROWHOLE <${el.tagName.toLowerCase()} class="${cls.slice(0,40)}"> rows=${counts.join('/')}`);
     }
   }
   if (cs.display==='flex' && cs.flexWrap==='wrap'){
     const b=[...el.children].filter(k=>(k.tagName==='IMG'||k.querySelector('img')) && getComputedStyle(k).position!=='absolute').map(k=>k.getBoundingClientRect()).filter(q=>q.width>60&&q.height>60);
     if (b.length>1){
       const w=b.map(q=>q.width), h=b.map(q=>q.height), rw=Math.max(...w)/Math.min(...w), rh=Math.max(...h)/Math.min(...h);
       if (rw>1.15||rh>1.25) out.push(`RAGGED <${el.tagName.toLowerCase()} class="${(el.getAttribute('class')||'').slice(0,40)}"> ${b.length} photo cards, width x${rw.toFixed(2)} height x${rh.toFixed(2)}`);
     }
   }
   const r=el.getBoundingClientRect();
   if (r.width>0 && r.right>W+2 && cs.position!=='fixed' && el.closest('[aria-hidden=true],nav,.nav,header')===null) { out.push('OVERFLOW '+el.tagName+'.'+(el.className+'').slice(0,30)+' right='+Math.round(r.right)); }
 }
 return [...new Set(out)].slice(0,12);
}"""
urls=[l.strip() for l in open(sys.argv[1]) if l.strip()]
od=sys.argv[2]; os.makedirs(od,exist_ok=True)
with sync_playwright() as p:
  b=p.chromium.launch()
  for name,vp,dpr in [('desk',{'width':1366,'height':900},1),('phone',{'width':390,'height':844},2)]:
    ctx=b.new_context(viewport=vp,device_scale_factor=dpr); pg=ctx.new_page()
    for u in urls:
      pg.goto(u,wait_until='networkidle',timeout=60000)
      pg.evaluate("window.scrollTo(0,document.body.scrollHeight)"); pg.wait_for_timeout(600); pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(300)
      issues=pg.evaluate(JS)
      slug=re.sub(r'[^a-z0-9]+','-',u.split('/',3)[3]).strip('-')
      pg.screenshot(path=f"{od}/{slug}-{name}.png",full_page=True)
      print(name, u.split('/',3)[3], '|', '; '.join(issues) if issues else 'clean', flush=True)
    ctx.close()
  b.close()
