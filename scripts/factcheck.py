#!/usr/bin/env python3
"""Fact check: what does a preview say that the client's own live site does NOT say?

  factcheck.py <slug> [--domain D] [--max 150] [--refresh] [--facts-only] [--all-lines]

1. Crawls the live site in a headless browser (same host, follows links, 1 page at a time) and keeps the visible text
   in ~/webblaze/_w/factcheck/<domain>.json (gitignored; reused for 3 days, --refresh reads it again).
2. Reads every docs/<slug> page (main text only: no nav, footer, scripts or preview banner).
3. Prints  FACT = a number, price, year, phone, email, or Capitalised Name that is nowhere on their site
           CODE = raw html/entities a visitor can see on OUR page (always a bug: fix it)
           LINE = a sentence where most word groups are nowhere on their site (= we wrote it)
A hit is a LEAD, not a verdict: general filler is fine, a claim about the business is not. Read each one.
Exit 2 = could not read the live site (never the same as clean), 1 = facts or code to read, 0 = none (LINEs can still be listed: read them).
"""
import html, json, os, re, sys, time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urldefrag

ROOT = os.path.expanduser("~/webblaze")
CACHE = os.path.join(ROOT, "_w", "factcheck")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
SKIP_EXT = re.compile(r"\.(pdf|jpe?g|png|gif|webp|svg|docx?|xlsx?|zip|mp4|ics|css|js|xml)$", re.I)
CODE = re.compile(r'</?(?:div|p|a|span|li|ul|br|strong|h\d)\b[^>]*>|&(?:amp|nbsp|lt|gt|quot|#\d+);|-->|^(?:begin|end) (?:"|inner|internal)|\{\{|\bundefined\b|\[object ')
VOID = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed", "track", "wbr"}
BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "dt", "dd", "div", "section", "figcaption", "blockquote",
         "summary", "label", "option", "button", "tr", "ul", "article", "br", "a"}


class Text(HTMLParser):
    """Visible text blocks outside nav/footer/script/banner."""
    def __init__(self):
        super().__init__(convert_charrefs=True); self.skip = 0; self.stack = []; self.out = [""]

    def handle_starttag(self, t, a):
        a = dict(a); cls = (a.get("class") or "").lower()
        if t in BLOCK and t != "a": self.out.append("")
        elif t in ("a", "span", "small"): self.out[-1] += " "   # chips and icon rows sit side by side, not glued together
        if t in VOID: return
        s = t in ("script", "style", "noscript", "nav", "footer", "svg", "iframe", "select") or "banner" in cls or a.get("aria-hidden") == "true" and t != "span"
        self.stack.append((t, s)); self.skip += s

    def handle_endtag(self, t):
        if t in VOID or t not in [x[0] for x in self.stack]: return
        while self.stack:
            n, s = self.stack.pop(); self.skip -= s
            if n == t: break
        if t in ("a", "span", "small"): self.out[-1] += " "
        if t in BLOCK and t != "a": self.out.append("")

    def handle_data(self, d):
        if not self.skip: self.out[-1] += d


def words(s):
    s = html.unescape(s).lower().replace("’", "'").replace("&", " and ")
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", s)


def crawl(domain, maxn):
    from playwright.sync_api import sync_playwright
    host = domain.lower().replace("www.", "")
    pages, todo, seen, no = {}, [], set(), 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA, ignore_https_errors=True, viewport={"width": 1366, "height": 900})
        ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "media", "font") else r.continue_())
        pg = ctx.new_page()
        todo = ["https://%s/" % host, "http://%s/" % host, "http://www.%s/" % host]
        for s in ("sitemap.xml", "sitemap_index.xml", "page-sitemap.xml", "wp-json/wp/v2/pages?per_page=100&_fields=link"):   # pages no menu links to
            try: x = ctx.request.get(todo[0] + s, timeout=20000); x = x.text().replace("\\/", "/") if x.ok else ""
            except Exception: x = ""
            todo += [u for u in re.findall(r"https?://[^\s<>\"']+", x) if urlsplit(u).netloc.lower().replace("www.", "") == host and not SKIP_EXT.search(urlsplit(u).path)][:200]
        while todo and len(pages) < maxn:
            u = todo.pop(0); key = re.sub(r"^https?://(www\.)?", "", u).rstrip("/")
            if key in seen: continue
            try:
                r = pg.goto(u, timeout=30000, wait_until="domcontentloaded")
                for _ in range(8):   # bot walls answer 202 + empty first, then reload themselves
                    pg.wait_for_timeout(700)
                    try: t = pg.evaluate("document.body ? document.body.innerText : ''")
                    except Exception: t = ""
                    if len(t.strip()) > 80: break
                    pg.wait_for_timeout(900)
                # textContent too: closed menus, tabs and accordions are their words as well
                raw = pg.evaluate("(()=>{const d=document.body.cloneNode(true);d.querySelectorAll('script,style,noscript').forEach(e=>e.remove());"
                                  "return d.innerHTML.replace(/<!--[\\s\\S]*?-->/g,' ').replace(/<[^>]+>/g,' ')+' '+[...document.querySelectorAll('img[alt],meta[name=description],title')].map(e=>e.alt||e.content||e.textContent).join(' ')})()")
                links = pg.evaluate("[...document.querySelectorAll('a[href],area[href],iframe[src],frame[src]')].map(e=>e.href||e.src)")
            except Exception as e:
                print("  could not read %s: %s" % (u, str(e).split("\n")[0][:90]), file=sys.stderr); continue
            st = r.status if r else 0
            seen.add(key)
            no = no + 1 if st in (403, 429) else 0
            if no >= 3: print("  STOPPED: the site refused 3 pages in a row (http %s), not pushing it" % st, file=sys.stderr); break
            if st >= 400 or len(t.strip()) <= 80:
                print("  skipped %s (http %s, %d letters)" % (u, st, len(t.strip())), file=sys.stderr); continue
            pages[u] = t + "\n" + html.unescape(raw)
            for l in links:
                l = urldefrag(urljoin(u, l))[0]; s = urlsplit(l)
                if s.scheme in ("http", "https") and s.netloc.lower().split(":")[0].replace("www.", "") == host and not SKIP_EXT.search(s.path):
                    k = re.sub(r"^https?://(www\.)?", "", l).rstrip("/")
                    if k not in seen: todo.append(l)
        left = len({re.sub(r"^https?://(www\.)?", "", x).rstrip("/") for x in todo} - seen)
        b.close()
    return pages, left


def live(domain, maxn, refresh):
    os.makedirs(CACHE, exist_ok=True); f = os.path.join(CACHE, domain + ".json")
    if not refresh and os.path.exists(f) and time.time() - os.path.getmtime(f) < 3 * 86400:
        d = json.load(open(f)); return d["pages"], d["left"]
    pages, left = crawl(domain, maxn)
    if pages: json.dump({"pages": pages, "left": left}, open(f, "w"))
    return pages, left


def main(a):
    if not a or a[0].startswith("-"): print(__doc__); return 2
    opt = lambda n, d=None: a[a.index(n) + 1] if n in a else d
    slug = a[0].strip("/").split("/")[-1]; base = os.path.join(ROOT, "docs", slug)
    if not os.path.isfile(os.path.join(base, "index.html")): print("FAIL no docs/%s/index.html" % slug); return 2
    dom = opt("--domain") or {v: k for k, v in json.load(open(os.path.join(ROOT, "prospecting/sequence/previews.json"))).items()}.get(slug)
    if not dom: print("FAIL no domain for %s in previews.json, pass --domain" % slug); return 2
    pages, left = live(dom, int(opt("--max", 150)), "--refresh" in a)
    if not pages: print("FAIL could not read %s: NOTHING was checked" % dom); return 2
    lw = [w for t in pages.values() for w in words(t) + ["|"]]
    L3 = set(zip(lw, lw[1:], lw[2:])); lset = set(lw)
    digits = {re.sub(r"\D", "", x) for t in pages.values() for x in re.findall(r"[\d(][\d\s().,/-]*\d|\d", t)}
    alldig = " ".join(digits); ltxt = " ".join(pages.values()).lower()
    print("%s vs %s: read %d live pages (%d words)%s" % (slug, dom, len(pages), len(lw), ", %d MORE NOT READ (raise --max)" % left if left else ""))
    facts, lines, code = {}, {}, {}
    for dp, _, fs in os.walk(base):
        for fn in fs:
            if not fn.endswith(".html"): continue
            rel = os.path.relpath(dp, base); P = Text(); P.feed(open(os.path.join(dp, fn), encoding="utf-8").read())
            for blk in P.out:
                blk = re.sub(r"\s+", " ", blk).strip()
                if not blk: continue
                m = CODE.search(blk)
                if m: code.setdefault(rel, blk[max(0, m.start() - 40):m.end() + 60])
                for sent in re.split(r"(?<=[a-z0-9)][.!?])\s+(?=[A-Z\"“])", blk):
                    w = words(sent)
                    for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", sent):
                        if e.lower().rstrip(".") not in ltxt: facts.setdefault(("email", e), []).append((rel, sent))
                    for n in re.findall(r"\$?\d[\d,.()\s-]*\d%?|\$?\d%?", sent):
                        d = re.sub(r"\D", "", n)
                        if d not in digits and not (len(d) >= 5 and d in alldig): facts.setdefault(("number", n.strip()), []).append((rel, sent))
                    for nm in re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][a-z]+(?:[ -][A-Z][a-z]+)+|\b[A-Z]{3,}\b", sent):
                        miss = [x for x in words(nm) if x not in lset]
                        if miss: facts.setdefault(("name", nm), []).append((rel, sent))
                    if len(w) >= 6:
                        g = list(zip(w, w[1:], w[2:])); cov = sum(x in L3 for x in g) / len(g)
                        if cov < 0.5: lines.setdefault(sent, [cov, set()])[1].add(rel)
    for rel, x in sorted(code.items()): print("CODE raw code shown as text on %-26s %s" % (rel, x))
    for (k, v), where in sorted(facts.items()):
        print("FACT %-6s %-28s %-26s x%d  %s" % (k, v[:28], where[0][0][:26], len(where), where[0][1][:130]))
    if "--facts-only" not in a:
        for s, (cov, where) in sorted(lines.items(), key=lambda x: (sorted(x[1][1])[0], x[1][0])):
            print("LINE %3d%% %-26s %s%s" % (cov * 100, sorted(where)[0][:26], "(x%d pages) " % len(where) if len(where) > 1 else "", s[:400 if "--all-lines" in a else 240]))
    print("%s: %d facts + %d lines not found on their site" % (slug, len(facts), len(lines)))
    return 1 if facts or code else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
