#!/usr/bin/env python3
"""Is the business still open on Google? Emailing "I rebuilt your website" to a closed shop is worse than not emailing.
  gopen.py --unsent            every unsent preview
  gopen.py <slug|domain> ...   a built preview or a lead's domain (add name:  domain="Business Name City")
A Google Maps result only counts if it shows the same website or phone number.
OK = open | CLOSED = temporarily/permanently closed (exit 1) | UNSURE = no listing we can tie to them, look by hand."""
import re, sys, json, subprocess, html, urllib.parse as U, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
W = Path.home() / 'webblaze'
PV = json.loads((W / 'prospecting/sequence/previews.json').read_text())
def slug_of(v):
    v = v.get('url') or v.get('slug') or v.get('page') or '' if isinstance(v, dict) else v
    return str(v).rstrip('/').split('/')[-1]
BY = {d: slug_of(v) for d, v in PV.items()}
dig = lambda s: re.sub(r'\D', '', s)[-10:]
def facts(dom, slug):
    f = W / 'docs' / slug / 'index.html'
    if slug and f.exists(): t = f.read_text(errors='ignore')
    else:
        t = ''
        for u in (f'https://{dom}', f'https://www.{dom}', f'http://{dom}', f'http://www.{dom}'):
            try: t = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf8', 'ignore'); break
            except Exception: pass
    ph = [p for p in dict.fromkeys(dig(x) for x in re.findall(r'\(?\b\d{3}\)?[ .\-]{0,2}\d{3}[ .\-]\d{4}\b|tel:[+\d\-() .%]{10,}', t.replace('%20', ' '))) if len(p) == 10]
    m = re.search(r'property="og:site_name" content="([^"]+)', t) or re.search(r'<title[^>]*>([^<]+)', t)
    c = re.search(r'"addressLocality"\s*:\s*"([^"]+)', t)
    return html.unescape(m.group(1)).split('|')[0].strip()[:60] if m else dom, ph[:6], c.group(1) if c else ''
def main(a):
    if a == ['--unsent']:
        o = subprocess.run(['python3', str(W / 'scripts/nextq.py'), '40'], capture_output=True, text=True).stdout
        todo = [(d, s, '') for d, s in re.findall(r'^ PV (\S+) (\S+) db-status: (?:None|approved) steps: (?:None|\[\])', o, re.M)]
    else:
        todo = []
        for x in a:
            x, _, nm = x.partition('='); s = BY.get(x, x if (W / 'docs' / x).is_dir() else ''); d = next((k for k, v in BY.items() if v == x), x)
            todo.append((d, s, nm))
    if not todo: print('nothing to check'); return 1
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(timeout=180000); g = b.new_context(locale='en-US', viewport={'width': 1300, 'height': 1000}).new_page()
        for d, s, nm in todo:
            name, ph, city = facts(d, s); name = nm or name; got = None; seen = ''
            todo_u = ['https://www.google.com/maps/search/' + U.quote(q) + '?hl=en' for q in dict.fromkeys([d, f'{name} {city or "FL"}', f'{name} Florida'] + ph[:2])]; n = 0
            while todo_u and n < 12:
                q = todo_u.pop(0); n += 1
                try:
                    g.goto(q, timeout=60000, wait_until='domcontentloaded')
                    try: g.click('button[aria-label*="Accept"], form[action*="consent"] button', timeout=1500)
                    except Exception: pass
                    g.wait_for_timeout(5500)
                    t = ' / '.join(x.strip() for x in g.evaluate("[...document.querySelectorAll('div[role=main]')].map(e=>e.innerText).join('\\n')").split('\n') if len(x.strip()) > 1)
                except Exception as e: seen = str(e)[:80]; continue
                seen = seen or t[:90]
                if "can't find" in t[:60]: continue
                if '/place/' not in g.url:  # a list of results: open the first few and compare each one
                    todo_u = [u for u in g.evaluate("[...document.querySelectorAll('a[href*=\"/maps/place/\"]')].map(a=>a.href)")[:3] if u not in todo_u] + todo_u; continue
                # whole domain only: 'abc.com' must not match theabc.com (a different company abroad)
                if re.search(r'(?<![\w.-])(www\.)?' + re.escape(d.replace('www.', '')) + r'(?![\w-])', t) or any(x in re.sub(r'\D', '', t) for x in ph): got = (q, t); break
            if not got: print(f'UNSURE {d} | {name} | {ph[:2]} | saw: {seen}', flush=True); continue
            c = re.search(r'(temporarily|permanently) closed', got[1], re.I)
            bad += bool(c); print(('CLOSED ' if c else 'OK     ') + d, '|', got[1].replace('See photos / ', '')[:170], flush=True)
        b.close()
    return 1 if bad else 0
if __name__ == '__main__': sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__) or 1)
