"""Outbound link check: every external http(s) link / iframe / script / image on a preview must still load.
linkcheck.py only checks LOCAL files; this checks what a prospect hits when they click OUT (their booking page,
patient portal, Google Maps, Facebook, PDFs on their own site, embeds).
Usage: python3 ~/webblaze/scripts/extlinks.py <slug> [<slug>...]   |   --unsent
       -v  also list every OK url.  Exit 1 if any link is DEAD.
Verdicts: DEAD = 404/410/5xx/DNS/connection fail on 2 tries (GET, browser UA, follow redirects).
          BLOCK = 401/403/405/406/429/999 (bot walls: Facebook, LinkedIn, Yelp, Cloudflare) = not proof it's broken.
          SLOW = timeout/refused from this Mac (gov sites often drop us) = check by hand.  OK = 2xx/3xx. (Sindri wb-2 2026-12-20)"""
import html, os, re, subprocess, sys, collections
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, quote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.expanduser("~/webblaze/docs")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
TAG = re.compile(r'<(a|iframe|img|script|source|link|video|audio|embed)\b([^>]*)>', re.I | re.S)
ATTR = re.compile(r'''\b(href|src|data-src)\s*=\s*(?:"([^"]+)"|'([^']+)')''', re.I)
SKIP_HOST = ("webblaze.io", "fonts.googleapis.com", "fonts.gstatic.com", "schema.org", "www.w3.org", "w3.org")
BLOCKISH = {"401", "402", "403", "405", "406", "412", "417", "429", "999"}   # 402/412/417 = investopedia/download.com/hotmail bot walls

def slugs(args):
    if "--unsent" in args:
        from a11ycheck import unsent_slugs
        return unsent_slugs()
    return [a for a in args if not a.startswith("-")]

def collect(slug):
    out = collections.defaultdict(set)   # url -> pages
    root = os.path.join(DOCS, slug)
    for d, _, fs in os.walk(root):
        for f in fs:
            if not f.endswith(".html"): continue
            fp = os.path.join(d, f)
            txt = open(fp, errors="ignore").read()
            txt = re.sub(r"<!--.*?-->", "", txt, flags=re.S)
            for m in TAG.finditer(txt):
                tag = m.group(1).lower(); attrs = m.group(2)
                if tag == "link" and not re.search(r'rel\s*=\s*["\'](?:stylesheet|preload)', attrs, re.I): continue  # canonical/preconnect aren't clicks
                for a in ATTR.finditer(attrs):
                    u = html.unescape(a.group(2) or a.group(3)).strip()
                    if u.startswith("//"): u = "https:" + u
                    if not u.startswith(("http://", "https://")): continue
                    host = urlsplit(u).netloc.lower().split(":")[0]
                    if not host or host.removeprefix("www.") in SKIP_HOST or host.endswith(".webblaze.io"): continue
                    out[u.split("#")[0]].add(os.path.relpath(fp, root))
    return out

def probe(u):
    u = quote(u, safe=":/?#[]@!$&'()*+,;=%~")   # raw spaces/apostrophes in their old CMS urls: browsers encode them, curl rejects them (000)
    best = None
    for _ in range(2):
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code} %{url_effective}", "-L", "--max-redirs", "8",
                            "--max-time", "20", "--connect-timeout", "8", "-A", UA, "-H", "Accept: text/html,*/*;q=0.8",
                            "-H", "Accept-Language: en-US,en;q=0.9", u], capture_output=True, text=True)
        code, _, final = r.stdout.partition(" ")
        if code == "000":   # curl exit code says WHY: 6 = no such host (really gone), 7/28 = refused/timeout (maybe just us), 35/60 = cert
            code = {6: "NOHOST", 7: "REFUSED", 28: "TIMEOUT", 92: "TIMEOUT", 35: "SSL", 60: "SSL", 51: "SSL"}.get(r.returncode, "ERR%d" % r.returncode)
            if code == "SSL":
                r2 = subprocess.run(["curl", "-s", "-k", "-o", "/dev/null", "-w", "%{http_code}", "-L", "--max-time", "20", "--connect-timeout", "8", "-A", UA, u],
                                    capture_output=True, text=True)
                if r2.stdout[:1] in "23": code = "CERT" + r2.stdout
        if code == "400" and re.match(r"https?://([\w-]+\.)?(facebook|instagram)\.com/", u): code = "403"   # both answer 400 to EVERY script (even /nasa)
        best = (code, final)
        if code[:1] in "23" or code in BLOCKISH or code.startswith(("CERT", "NOHOST")): break
    return best

def verdict(code):
    if code[:1] in "23": return "OK"
    if code in BLOCKISH: return "BLOCK"
    if code.startswith("CERT"): return "CERT"
    if code in ("TIMEOUT", "REFUSED"): return "SLOW"   # check by hand / from another network before calling it dead
    return "DEAD"

def main(args):
    verbose = "-v" in args
    per = {s: collect(s) for s in slugs(args)}
    allu = sorted({u for m in per.values() for u in m})
    res = {}
    with ThreadPoolExecutor(16) as ex:
        for i, (u, r) in enumerate(zip(allu, ex.map(probe, allu)), 1):
            res[u] = r
            if i % 50 == 0: print("  ..%d/%d probed" % (i, len(allu)), file=sys.stderr, flush=True)
    dead = 0
    for s, m in per.items():
        rows = [(verdict(res[u][0]), res[u][0], u, sorted(m[u])) for u in sorted(m)]
        bad = [r for r in rows if r[0] != "OK"]
        dead += sum(r[0] == "DEAD" for r in rows)
        print("%-22s %3d outbound urls  %d dead  %d blocked/cert/slow" % (s, len(rows), sum(r[0] == "DEAD" for r in rows), sum(r[0] in ("BLOCK", "CERT", "SLOW") for r in rows)))
        for v, c, u, pages in (rows if verbose else bad):
            print("   %-5s %-7s %s  <- %s%s" % (v, c, u, ", ".join(pages[:3]), " +%d" % (len(pages) - 3) if len(pages) > 3 else ""))
    print("TOTAL %d slugs, %d distinct urls, %d dead" % (len(per), len(allu), sum(verdict(res[u][0]) == "DEAD" for u in allu)))
    return 1 if dead else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
