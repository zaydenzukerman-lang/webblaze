"""Accessibility self-check for a built preview: the six failures WebAIM Million 2026 finds on most home pages
(low-contrast text, image alt, form labels, empty links, empty buttons, <html lang>), run with axe-core
(the engine inside Lighthouse) on EVERY page, in a real browser, at desktop width.

Usage: python3 ~/webblaze/scripts/a11ycheck.py ~/webblaze/docs/<slug> [more...]   (exit 1 = a violation; public/<slug> works too)
       python3 ~/webblaze/scripts/a11ycheck.py --unsent      (every preview in previews.json not emailed yet)
Options: -v = list every failing element (default: first 3 per rule per page)
Automated checks find only part of the problems: never call a site 'ADA compliant' because this passes.
"""
import os, sys, json, glob, threading, functools, http.server, socketserver
from playwright.sync_api import sync_playwright

ROOT = os.path.expanduser("~/webblaze/docs")
AXE = os.path.expanduser("~/webblaze/node_modules/axe-core/axe.min.js")
RULES = ["color-contrast", "image-alt", "label", "link-name", "button-name", "html-has-lang"]
# Reveal-on-scroll sites start text at opacity 0; axe would score that faded text. Show everything first.
SHOW = "*,*::before,*::after{animation:none!important;transition:none!important}" \
       ".reveal,.fade,.fade-up,.fadeup,[data-reveal],[data-aos]{opacity:1!important;transform:none!important}"


def unsent_slugs():
    sys.path.insert(0, os.path.expanduser("~/webblaze/prospecting"))
    import sequence as s
    db = {x["domain"]: x for x in s.jload(s.DB, [])}
    sent = set(s.jload(s.LF_SENT, [])); pv = s.jload(s.PREVIEWS, {})
    on_call = {c.get("domain") for c in s.jload(s.CALL_LIST, [])}
    out = []
    for d, slug in pv.items():
        r = db.get(d)
        if (not r or r["status"] == "approved") and d not in sent and d not in on_call:
            out.append(slug)
    return out


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Quiet, directory=ROOT)
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv):
    verbose = "-v" in argv; argv = [a for a in argv if a != "-v"]
    global ROOT
    pub = os.path.expanduser("~/webblaze/public")
    if any(os.path.abspath(a).startswith(pub + os.sep) for a in argv): ROOT = pub   # builders test in public/ before deploy
    slugs = unsent_slugs() if "--unsent" in argv else [os.path.relpath(os.path.abspath(a), ROOT) if os.path.abspath(a).startswith(ROOT + os.sep) else os.path.basename(os.path.abspath(a)) for a in argv]
    if not slugs: print(__doc__); return 2
    axe = open(AXE).read(); srv = serve(); port = srv.server_address[1]; bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900})
        for slug in slugs:
            pages = sorted(glob.glob(os.path.join(ROOT, slug, "**", "*.html"), recursive=True))
            pages = [f for f in pages if "email-preview" not in f]
            n = 0; groups = {}
            for fp in pages:
                rel = os.path.relpath(fp, ROOT).replace("index.html", "")
                try:
                    pg.goto(f"http://127.0.0.1:{port}/{rel}", wait_until="load", timeout=30000)
                    pg.add_style_tag(content=SHOW)
                    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)"); pg.wait_for_timeout(250)
                    pg.evaluate("window.scrollTo(0, 0)")
                    pg.add_script_tag(content=axe)
                    res = pg.evaluate("r => axe.run(document, {runOnly:{type:'rule', values:r}, resultTypes:['violations']})", RULES)
                except Exception as e:
                    print(f"  ERR {rel}: {e}".splitlines()[0]); bad += 1; continue
                for v in res["violations"]:
                    n += len(v["nodes"])
                    for nd in v["nodes"]:
                        d = (nd.get("any") or nd.get("all") or nd.get("none") or [{}])[0].get("data") or {}
                        # group repeats (same rule + same colors, or same element html) across pages
                        key = (v["id"], f"{d.get('fgColor')} on {d.get('bgColor')} = {d.get('contrastRatio')}:1 (need {d.get('expectedContrastRatio')})"
                               if v["id"] == "color-contrast" else nd["html"][:120])
                        g = groups.setdefault(key, {"pages": set(), "ex": nd["html"][:120], "sel": " ".join(nd["target"])[:80]})
                        g["pages"].add(rel)
                        if verbose:
                            print(f"  FAIL {rel} {v['id']}: {' '.join(nd['target'])[:90]} | {nd['html'][:110]}")
            for (rule, what), g in sorted(groups.items(), key=lambda kv: -len(kv[1]["pages"])):
                print(f"  FAIL {rule}: {what} | {len(g['pages'])} page(s) e.g. {sorted(g['pages'])[0]} | {g['sel']} | {g['ex']}")
            bad += n
            print(f"{'OK  ' if not n else 'FAIL'} {slug}: {len(pages)} pages, {n} failing elements")
        b.close()
    srv.shutdown()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
