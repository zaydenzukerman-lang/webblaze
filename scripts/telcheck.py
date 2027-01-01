#!/usr/bin/env python3
"""Phone link check: a link must dial (or text, or email) exactly what it shows.
Usage: python3 ~/webblaze/scripts/telcheck.py <slug|docs/slug> ...   or   --unsent   or   --all
FAIL = link text or its aria-label/title shows one number and the link dials another; the dialled number is not a full number or is
       made up (555-555-5555); a WhatsApp link has no country code; a mailto: link shows another address. (exit 1)
WARN = the dialled number is printed nowhere on that site, so nobody can see that it is right: compare it with the client's own site."""
import re, sys, os, glob, collections
from html.parser import HTMLParser
from urllib.parse import unquote
ROOT = os.path.expanduser('~/webblaze/docs')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
KEY = {c: d for d, cs in {'2': 'abc', '3': 'def', '4': 'ghi', '5': 'jkl', '6': 'mno', '7': 'pqrs', '8': 'tuv', '9': 'wxyz'}.items() for c in cs}
NUM = re.compile(r'(?<![\d.])(?:\+?1[\s.\-–—·•/]*)?\(?\s*([2-9]\d{2})\s*\)?[\s.\-–—·•/)]*(\d{3})[\s.\-–—·•/]*(\d{4})(?!\d)')
VANITY = re.compile(r'(?<![\w.])(?:1[\s.\-]*)?\(?([2-9]\d{2})\)?[\s.\-]+([A-Z0-9][A-Z0-9\-\s]{5,9}[A-Z0-9])(?!\w)')
MAIL = re.compile(r'[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+')
VOID = {'br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr', 'area', 'base', 'col', 'embed', 'track'}

def dialled(href):
    """Digits the phone will call ('' = not a plain number). Foreign numbers keep their country code with a +."""
    h = unquote(re.sub(r'(?i)^(tel|sms):(//)?', '', href.strip()))
    h = re.split(r'(?i)[,;?&]|\s*(?:ext|x|#)\.?\s*\d*$', h)[0].strip()
    d = ''.join(KEY.get(c.lower(), c) for c in h if c.isalnum())
    if not d.isdigit(): return ''
    if len(d) == 11 and d[0] == '1': return d[1:]
    return '+' + d if h.startswith('+') else d

def shown(text):
    out = {''.join(m) for m in NUM.findall(text)}
    for a, b in VANITY.findall(text):
        v = a + ''.join(KEY.get(c.lower(), c) for c in b if c.isalnum())
        if re.search('[A-Z]', b) and len(v) >= 10: out.add(v[:10])
    return out

def made_up(d):
    return bool(re.search(r'(\d)\1{6}$', d) or d.endswith('1234567') or d.endswith('5551234'))

class Links(HTMLParser):
    def __init__(s): super().__init__(convert_charrefs=True); s.out, s.cur, s.skip, s.text = [], None, 0, []
    def handle_starttag(s, t, a):
        a = dict(a)
        if t in ('script', 'style', 'template'): s.skip += 1
        if t == 'a':
            s.end(); h = a.get('href') or ''
            if re.match(r'(?i)\s*(tel|sms|mailto):|https?://(wa\.me|api\.whatsapp\.com)/', h): s.cur = [h.strip(), '', ' '.join(filter(None, (a.get('aria-label'), a.get('title'))))]
        elif t in ('br', 'div', 'p', 'li', 'small', 'span'):
            s.text.append(' ')
            if s.cur: s.cur[1] += ' '
    def handle_endtag(s, t):
        if t in ('script', 'style', 'template'): s.skip = max(0, s.skip - 1)
        if t == 'a': s.end()
        if t not in VOID and t not in ('b', 'strong', 'em', 'i', 'a', 'span'): s.text.append(' \n ')
    def handle_data(s, d):
        if s.skip: return
        s.text.append(d)
        if s.cur: s.cur[1] += d
    def end(s):
        if s.cur: s.out.append(tuple(s.cur))
        s.cur = None

def check(slug, root=ROOT):
    base = f'{root}/{slug}'; files = sorted(glob.glob(f'{base}/**/*.html', recursive=True)) if os.path.isdir(base) else [base] if base.endswith('.html') and os.path.isfile(base) else []
    fails, dials, printed, n = collections.defaultdict(list), collections.defaultdict(list), set(), 0
    for f in files:
        p = Links(); p.feed(open(f, errors='ignore').read()); p.close(); p.end(); rel = f[len(base):] or f
        printed |= shown(''.join(p.text))
        for href, text, label in p.out:
            n += 1
            if href.lower().startswith('mailto:'):
                to = unquote(href[7:].split('?')[0]).strip().lower()
                for what in (text, label):
                    see = {m.lower().strip('.') for m in MAIL.findall(what)}
                    if see and to and not any(t in what.lower() for t in re.split(r'[,;]\s*', to)): fails[f'shows {", ".join(sorted(see))}, emails {to}'].append(rel)
                continue
            wa = re.match(r'(?i)https?://(?:wa\.me/\+?|api\.whatsapp\.com/send/?\?phone=\+?)(\d+)', href)
            if not wa and href.lower().startswith('http'): continue
            if wa and re.fullmatch(r'[2-9]\d{9}', wa.group(1)): fails[f'WhatsApp link {wa.group(1)} has no country code, so it opens a foreign number: put a 1 in front'].append(rel); continue
            d = dialled('+' + wa.group(1)) if wa else dialled(href)
            if re.match(r'(?i)sms:[?&]', href): continue            # share-by-text link: no number on purpose
            if not re.fullmatch(r'[2-9]\d{9}|\+\d{8,15}', d): fails[f'"{href}" is not a full phone number'].append(rel); continue
            if made_up(d): fails[f'{d} is a made-up number'].append(rel); continue
            dials[d].append(rel)
            for what in (text, label):
                see = shown(what)
                if see and d not in see: fails[f'shows {", ".join(sorted(see))}, dials {d}'].append(rel)
    warns = {f'dials {d}, which is printed nowhere on the site': v for d, v in dials.items() if d not in printed and not d.startswith('+')}
    return len(files), n, dict(fails), warns

if __name__ == '__main__':
    args = sys.argv[1:]
    if not args: print(__doc__); sys.exit(2)
    if '--unsent' in args:
        import a11ycheck; slugs = a11ycheck.unsent_slugs()
    elif '--all' in args: slugs = sorted(d for d in os.listdir(ROOT) if glob.glob(f'{ROOT}/{d}/**/*.html', recursive=True)) + sorted(f for f in os.listdir(ROOT) if f.endswith('.html'))
    else: slugs = [os.path.basename(os.path.normpath(a)) for a in args]
    bad = 0
    for s in slugs:
        pages, n, fails, warns = check(s); none = not pages
        bad += bool(fails) or none
        print(f"{'FAIL' if fails or none else 'WARN' if warns else 'OK  '} {s}: {pages} pages, {n} phone/email links" + (' (no pages: wrong slug?)' if none else ''))
        for lab, d in (('FAIL', fails), ('warn', warns)):
            for k, v in d.items(): u = sorted(set(v)); print(f"    {lab} {k}  [{len(u)} page{'s' * (len(u) != 1)}: {', '.join(u[:3])}{' ...' if len(u) > 3 else ''}]")
    sys.exit(1 if bad else 0)
