"""WHY does a page jump? Prints every layout shift on slow 4G (390px phone or WIDTH=, DPR 2, cache off) with its time and the
moved elements' rect before -> after. Use it before fixing: 12-15 the 'paragraph re-wraps' guess was wrong, the box
kept 3 lines and ONE word flipped between line 1 and 2 (rect y 608 -> 580), which pointed at fontfallback --sel.
Usage: python3 ~/webblaze/scripts/clswhy.py <root e.g. public> <slug> <page path> [more pages]   ('' = home; 'about' and 'about/' both work. Before 12-15 'about/' loaded about// = relative CSS 404 = fake huge jumps)
       BLOCK=fonts.gstatic python3 ... = same with Google font files blocked (0 jump then = it IS the font swap)."""
import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a11ycheck
from playwright.async_api import async_playwright
root, slug, pages = sys.argv[1], sys.argv[2], sys.argv[3:]
BLOCK = os.environ.get('BLOCK')
W = int(os.environ.get('WIDTH', 390))   # WIDTH=412 python3 ... = test another phone width (wrapflip.py finds flips at 360/390/412)
OBS = """window.__s=[];new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.__s.push([e.value,(e.sources||[]).map(s=>{const n=s.node;if(!n)return '?';const el=n.nodeType==1?n:n.parentElement;let p=[];let x=el;for(let i=0;i<3&&x;i++){p.unshift(x.tagName.toLowerCase()+(x.className&&typeof x.className=='string'?'.'+x.className.trim().split(/\\s+/).join('.'):''));x=x.parentElement}const R=q=>[q.x,q.y,q.width,q.height].map(Math.round).join(',');return p.join(' > ')+' ['+(el.textContent||'').trim().slice(0,30)+'] '+R(s.previousRect)+' -> '+R(s.currentRect)})])}).observe({type:'layout-shift',buffered:true});"""
a11ycheck.ROOT = root; srv = a11ycheck.serve()
async def run():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for pg_ in pages:
            ctx = await b.new_context(viewport={"width":W,"height":844}, device_scale_factor=2)
            pg = await ctx.new_page(); await pg.add_init_script(OBS.replace('e.value,', 'e.value,Math.round(e.startTime),'))
            if BLOCK: await pg.route('**/*' + BLOCK + '*/**', lambda r: r.abort())
            cdp = await ctx.new_cdp_session(pg); await cdp.send("Network.enable")
            await cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
            await cdp.send("Network.emulateNetworkConditions", {"offline":False,"latency":150,"downloadThroughput":1.6e6/8,"uploadThroughput":750e3/8})
            await pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/{slug}/{pg_.strip("/") + "/" if pg_.strip("/") else ""}", wait_until="load", timeout=90000)
            await pg.wait_for_timeout(8000); await pg.wait_for_timeout(600)
            s = await pg.evaluate("window.__s"); print(pg_, round(sum(x[0] for x in s),3))
            for v, t, src in s: print('   ', round(v,4), t, src)
            await ctx.close()
        await b.close()
asyncio.run(run()); srv.shutdown()
