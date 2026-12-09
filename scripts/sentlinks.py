"""Curl every webblaze.io / dais.webblaze.io link that went out in an email; print the dead ones.
Sources: Instantly backups (real sent bodies), sequence previews (page + email-preview.jpg), reply threads.
Usage: python3 ~/webblaze/scripts/sentlinks.py      exit 1 if any link is dead. (Sindri wb-5 2026-12-08)"""
import glob, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
P = os.path.expanduser("~/webblaze/prospecting")
URL = re.compile(r"https?://(?:www\.|dais\.)?webblaze\.io/[A-Za-z0-9_./%-]*")
src = glob.glob(P + "/backups/instantly_*/*") + glob.glob(P + "/backups/instantly_*.csv") + glob.glob(P + "/backups/instantly_*.json*")
urls = {}
for f in src:
    if os.path.isfile(f):
        for u in URL.findall(open(f, errors="ignore").read()): urls.setdefault(u.rstrip(".,)"), f)
for d, slug in json.load(open(P + "/sequence/previews.json")).items():
    for u in ("https://webblaze.io/%s/" % slug, "https://webblaze.io/%s/email-preview.jpg" % slug): urls.setdefault(u, "previews.json")
# drop truncated previews ('content_preview' cuts text mid-URL): keep a URL only if no longer URL starts with it
keep = [u for u in urls if not any(v != u and v.startswith(u) and v[len(u)] != "/" and u[-1] != "/" for v in urls) and "%s" not in u]   # cut mid-segment = truncated
def code(u):
    r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-L", "--max-time", "25", u], capture_output=True, text=True)
    return r.stdout
with ThreadPoolExecutor(8) as ex: res = dict(zip(keep, ex.map(code, keep)))
bad = {u: c for u, c in res.items() if c != "200"}
for u, c in sorted(bad.items()): print("DEAD", c, u, "<-", os.path.basename(urls[u]))
print("checked %d sent links (%d dais), %d dead" % (len(res), sum("dais." in u for u in res), len(bad)))
sys.exit(1 if bad else 0)
