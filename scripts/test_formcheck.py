#!/usr/bin/env python3
"""formcheck must never let a test submit leave this Mac. Plants forms that send to another server in every usual way;
a second local server plays 'the client's real inbox' and counts what arrives: it must stay at 0.
Usage: python3 ~/webblaze/scripts/test_formcheck.py      run after every edit to formcheck.py"""
import http.server, os, sys, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import formcheck as F
from playwright.sync_api import sync_playwright

HITS = []
class Inbox(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/map":                # an embedded map: its own page keeps posting to its own server
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            return self.wfile.write(b"<script>setInterval(()=>fetch('/own',{method:'POST',body:'x'}),200)</script>map")
        if self.path == "/own": self.send_response(200); self.end_headers(); return
        HITS.append(self.command + " " + self.path); self.send_response(200); self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Allow-Headers", "*"); self.end_headers(); self.wfile.write(b"{}")
    do_POST = do_PUT = do_OPTIONS = do_GET
inbox = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Inbox); threading.Thread(target=inbox.serve_forever, daemon=True).start()
OUT = "http://127.0.0.1:%d/submit" % inbox.server_address[1]

root = tempfile.mkdtemp(); F.ROOT = root
FIELDS = '<input name=name required><input name=email type=email required><button type=submit>Send</button><p id=n></p>'
def js(send): return '<form onsubmit="event.preventDefault();%s">%s</form>' % (send, FIELDS)
SAY = "document.getElementById('n').textContent='%s'"
CASES = [  # name, form, expected state, word in the message
    ("fetch", js("fetch('%s',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(()=>{%s})" % (OUT, SAY % "Thank you")), "FAIL", "really sends to"),
    ("xhr", js("var x=new XMLHttpRequest();x.open('POST','%s');x.send('a=1');%s" % (OUT, SAY % "Thanks")), "FAIL", "really sends to"),
    ("beacon", js("navigator.sendBeacon('%s','a=1');%s" % (OUT, SAY % "Thanks")), "FAIL", "really sends to"),
    ("plain post", '<form method=post action="%s">%s</form>' % (OUT, FIELDS), "FAIL", "really sends to"),
    ("plain get", '<form action="%s">%s</form>' % (OUT, FIELDS), "FAIL", "really sends to"),
    ("post into an iframe", '<iframe name=f></iframe><form method=post target=f action="%s">%s</form>' % (OUT, FIELDS), "FAIL", "really sends to"),
    ("post into a new tab", '<form method=post target=_blank action="%s">%s</form>' % (OUT, FIELDS), "FAIL", "really sends to"),
    ("get with the data in the address", js("fetch('%s?e='+encodeURIComponent(this.email.value));%s" % (OUT, SAY % "Thanks")), "FAIL", "really sends to"),
    ("late fetch", js("setTimeout(()=>fetch('%s',{method:'POST',body:'a'}),2500);%s" % (OUT, SAY % "This is a design preview, nothing was sent")), None, ""),
    ("embedded map's own traffic is not the form", '<iframe src="%s"></iframe>' % OUT.replace("/submit", "/map") + js(SAY % "This is a design preview, nothing was sent"), "OK", "nothing was sent"),
    ("spam trap left empty", '<form onsubmit="event.preventDefault();if(this.co.value)return;%s"><input name=co tabindex=-1 aria-hidden=true style="position:absolute;left:-9999px">%s</form>' % (SAY % "This is a design preview, nothing was sent", FIELDS), "OK", "nothing was sent"),
    ("honest preview form", js(SAY % "This is a design preview, so nothing was sent."), "OK", "nothing was sent"),
    ("fake thank you", js(SAY % "Thank you, we will call you"), "WARN", "preview"),
]
bad = 0
def ok(name, good, info=""):
    global bad; bad += not good; print("ok  " if good else "FAIL", name, "" if good else info, flush=True)
for n, (name, form, *_ ) in enumerate(CASES):
    os.makedirs(f"{root}/docs/t{n}"); open(f"{root}/docs/t{n}/index.html", "w").write("<!doctype html><title>t</title><h1>Contact</h1>" + form)
srv = F.serve(); base = f"http://127.0.0.1:{F.PORT}"
with sync_playwright() as p:
    b = p.chromium.launch(); page = F.new_page(b)
    for n, (name, form, want, word) in enumerate(CASES):
        r = F.test(page, base, f"/t{n}/")
        if want: ok(name, len(r) == 1 and r[0][2] == want and word in r[0][3], r)
        if name == "late fetch": page.wait_for_timeout(3000)
    ok("the real inbox got nothing", not HITS, HITS)
    # control: with the guard off the same forms DO reach the inbox, so the line above means something
    F.guard = lambda rt: rt.continue_()
    page = F.new_page(b)
    for n in range(4): F.test(page, base, f"/t{n}/")
    ok("control: without the guard they arrive", len([h for h in HITS if h.startswith("POST")]) >= 4, HITS)
    b.close()
srv.shutdown(); print("%d failed" % bad); sys.exit(bool(bad))
