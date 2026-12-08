#!/usr/bin/env python3
# WebBlaze — HIGH-VOLUME lead engine via Google Maps (headless browser).
# Maps -> business website domains -> concurrent email harvest -> filtered leads.
# Own files (leads_maps_master.csv / maps_seen.txt) so it never races the OSM engine.
import sys, os, re, csv, io, time, signal, subprocess, threading, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from source_osm import is_chain, is_foreign, is_brand_name, bad_email
import maps_scrape

HERE = os.path.dirname(os.path.abspath(__file__))
MASTER = os.path.join(HERE, "leads_maps_master.csv")
SEENF  = os.path.join(HERE, "maps_seen.txt")
LOG    = os.path.join(HERE, "maps_leadgen.log")
FIELDS = ["name","website","domain","email","phone","city","niche","source"]
# NOTE (head 1208-120531-1480): "niche"/"city" here are the SEARCH words ("moving company"+"Kendall FL"), not facts about the
# business. leadfinder.py keeps them as maps_niche/maps_city and lead_facts.py decides the real niche/city from the site.
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
EMAIL_RE = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}')

NICHES = [
 "roofing contractor","plumber","hvac contractor","air conditioning repair","auto repair shop",
 "auto body shop","upholstery shop","welding shop","electrician","landscaping company",
 "pest control","cabinet maker","sign shop","machine shop","locksmith","flooring contractor",
 "pool service","garage door repair","appliance repair","tree service","fence company",
 "concrete contractor","painting contractor","tile contractor","glass shop","dry cleaner",
 "print shop","tax preparation service","bookkeeping service","insurance agency",
 "immigration attorney","family law attorney","dentist","chiropractor","florist",
 "jewelry store","pet grooming","catering service","towing service","pressure washing",
 "handyman service","window installation","irrigation contractor","paving contractor",
 "cleaning service","moving company","auto glass","marble and granite","awning company","screen enclosure",
 # head 1208-125136-595b: niches that already got replies (CPA/tax, health insurance). Appended, never inserted: see prog_save.
 "cpa firm","accounting firm","health insurance agency",
]
def _load_cities():
    f = os.path.join(HERE, "miami-cities.txt")
    try:
        c = [x.strip() for x in io.open(f, encoding="utf-8") if x.strip()]
        return [(x if x.upper().endswith(" FL") else x + " FL") for x in c]
    except Exception:
        return ["Miami FL","Hialeah FL","Fort Lauderdale FL","Boca Raton FL"]
CITIES = _load_cities()  # all ~84 Miami-area cities => keeps discovering NEW businesses
TASKS = [(n, c) for n in NICHES for c in CITIES]

def prog_save(i):
    """Resume point = the (niche, city) pair, not just a list index, so adding niches/cities can't shift the resume (595b)."""
    i %= len(TASKS)
    io.open(PROG, "w").write("%d\t%s\t%s" % ((i,) + TASKS[i]))

def prog_load():
    try: parts = io.open(PROG).read().strip().split("\t")
    except Exception: return 0
    if len(parts) == 3 and (parts[1], parts[2]) in TASKS: return TASKS.index((parts[1], parts[2]))
    try: return int(parts[0]) % len(TASKS)
    except Exception: return 0

# emails we never want (builders/agencies/tracking) beyond bad_email's list
EMAIL_JUNK = ("sentry","wixpress.com","example.com","@2x","godaddy","cloudflare","w3.org",
 "yourdomain","domain.com","email.com","test.com","abc.com","guacdigital.com",
 "getjobber.com","housecallpro","thryv","wix.com","squarespace","duda","vistaprint",
 "latinotype.com","myfonts.com","fonts.com","fontshare","typekit","fontspring",
 "sentry.io","@sentry","wpengine","kinsta","hubspot.com","mailchimp",
 "mystore.com","micahrich.com","yourstore.com","shopify.com","bigcommerce.com",
 "myftpupload.com","mysite.com","wordpress.com","weebly.com","godaddysites.com",
 "sentry-next.wixpress","business.site","square.site","godaddy.com",
 "dharmamarketing","marketing.cloud",".agency","seo",".marketing",
 "johndoe","janedoe","john.doe","jane.doe","name@","youremail","your.email","noreply","no-reply",
 "way.com","ubreakifix.com","mysite.com","yelp.com","angi.com","thumbtack","carvana","carmax",
 "latofonts.com","fonts.google","typography","dafont","1001fonts",
 "astigmatic.com","impallari","typedesign","typedesign@","fontfabric","typotheque",
 "@astigmatic","typeface","letterhead-studio","fonts@",
 "pixelspread","pixelspread.com","webdesign","digitalagency","webflow.io","framer.website",
 "insitesoft.com","testaccount","test@","demo@","admin@admin","insitesoft",
 "therankinggeeks","eyebytes","rankinggeeks",".ai","geeks","webdev","devteam",
 "webador.com","webador","jimdo","strikingly","site123","weebly","ionos",
 "aptleasing","rentcafe","webcommunitywebsite","aptleasing.in",".in","apartments.com",
 "indiantypefoundry","typefoundry","fontfoundry","monotype","linotype",
 "linkeo.net","linkeo","hibu","yodle","vivial","localiq",
 "getsquire","bowlero","bowlerocorp","booksy","vagaro","fresha","mindbody",
 "coinhubatm","coinhub","key.me","aspendental",".org","bitcoindepot","athena",
 ".css",".js",".min","slick-slider","schools.")

def log(m):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), m); print(line, flush=True)
    with io.open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")

# ---- HANG GUARD (head 1208-004737-109d) -------------------------------------------------------------------------
# 12-07 04:06 the engine froze for 20 h inside a Maps search after 'Target page, context or browser has been closed'
# (0% CPU, driver idle). Fix, all in-process (launchd KeepAlive restarts us on ANY exit, ThrottleInterval 60 s):
#  1. maps_scrape raises BrowserDead when the browser/context dies -> we relaunch (one retry with a fresh browser)
#     instead of logging 0 results; 5 dead searches in a row -> exit 4 so launchd starts a clean process.
#  2. A watchdog thread puts a HARD deadline on every search (SEARCH_MAX) and email harvest (HARVEST_MAX). If one is
#     blown it kills our own child processes (playwright driver + Chromium), saves progress PAST the stuck search,
#     and exits 3. No outside watcher needed.
#  3. Weekday guard: no Maps browser Mon-Fri 09:02-10:00 (sequence.py's 9:30 live Maps re-pull gets Google alone).
SEARCH_MAX  = int(os.environ.get("LEADGEN_SEARCH_MAX", "150"))   # normal search ~10-30 s, worst legit ~100 s
HARVEST_MAX = int(os.environ.get("LEADGEN_HARVEST_MAX", "600"))
DEAD_EXIT   = 5
GUARD_FROM, GUARD_TO = (9, 2), (10, 0)
PROG = os.path.join(HERE, ".maps_progress")

def descendants(pid):
    out = []
    try: kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=10).stdout.split()
    except Exception: kids = []
    for k in kids:
        out += descendants(int(k)) + [int(k)]
    return out

def kill_children():
    for c in descendants(os.getpid()):
        try: os.kill(c, signal.SIGKILL)
        except Exception: pass

class Watchdog(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True); self.lk = threading.Lock(); self.deadline = None; self.what = ""; self.resume = None
    def arm(self, secs, what, resume_idx):
        with self.lk: self.deadline = time.time() + secs; self.what = what; self.resume = resume_idx
    def disarm(self):
        with self.lk: self.deadline = None
    def run(self):
        while True:
            time.sleep(2)
            with self.lk: dl, what, resume = self.deadline, self.what, self.resume
            if dl and time.time() > dl:
                try:
                    log("  !! WATCHDOG: '%s' blew its hard limit; killing browser children, exiting 3 for a launchd restart" % what)
                    if resume is not None: prog_save(resume)   # skip the stuck search on restart
                except Exception: pass
                kill_children()
                os._exit(3)

def guard_wait(now=None):
    """Seconds to sleep if we are inside the weekday Maps re-pull window, else 0."""
    t = time.localtime(now or time.time())
    if t.tm_wday >= 5: return 0
    m = t.tm_hour * 60 + t.tm_min
    a, b = GUARD_FROM[0] * 60 + GUARD_FROM[1], GUARD_TO[0] * 60 + GUARD_TO[1]
    return (b - m) * 60 - t.tm_sec if a <= m < b else 0

def scrape_safe(q, dog, idx):
    """One Maps search under the watchdog. Returns (domains, browser_died)."""
    for attempt in (1, 2):
        dog.arm(SEARCH_MAX, "maps '%s' (try %d)" % (q, attempt), idx + 1)
        try:
            return maps_scrape.scrape(q), False
        except maps_scrape.BrowserDead as e:
            log("  ! maps '%s': browser died (%s); %s" % (q, e, "relaunching" if attempt == 1 else "skipping"))
        except Exception as e:
            log("  ! maps '%s': %s" % (q, str(e).splitlines()[0][:200])); return [], False
        finally:
            dog.disarm()
        kill_children()   # make sure the dead browser's leftovers are gone before relaunching
    return [], True

REQUEUE = os.path.join(HERE, ".maps_requeue")   # one 'niche|city' per line; run once on start, then resume

def pop_requeue():
    """Take the next re-queued (niche, city) and remove it from the file BEFORE it runs (at most once: a query that
    hangs again is skipped by the watchdog, not retried forever)."""
    try: lines = [x.strip() for x in io.open(REQUEUE, encoding="utf-8") if x.strip() and "|" in x]
    except Exception: return None
    if not lines: return None
    io.open(REQUEUE, "w", encoding="utf-8").write("".join(x + "\n" for x in lines[1:]))
    n, c = [x.strip() for x in lines[0].split("|", 1)]
    return n, c

def load_seen():
    return set(x.strip() for x in io.open(SEENF, encoding="utf-8")) if os.path.exists(SEENF) else set()

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        return urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "ignore")
    except Exception:
        return ""

def harvest_email(domain):
    """Fetch homepage + /contact, return the best public email or ''."""
    found = []
    for path in ("", "/contact", "/contact-us", "/about"):
        html = fetch("https://" + domain + path) or (fetch("http://" + domain + path) if path == "" else "")
        if not html: continue
        # prefer mailto:
        for m in re.findall(r'mailto:([^"\'?>]+)', html):
            found.append(m.strip().lower())
        for m in EMAIL_RE.findall(html):
            found.append(m.strip().lower())
        if found: break
    for e in found:
        e = urllib.parse.unquote(e).strip().strip('.').rstrip('%20').strip()
        if not e or len(e) > 60 or " " in e or "%" in e or e.count("@") != 1: continue
        if any(c in e for c in "<>&\"'\\/"): continue  # reject captured HTML/markup blobs
        if any(j in e for j in EMAIL_JUNK): continue
        if e.endswith((".png",".jpg",".jpeg",".gif",".webp",".svg")): continue
        if bad_email(e): continue
        # prefer an email on the business's own domain
        return e
    return ""

def save_results(niche, city, q, doms, dog, resume, seen):
    """Dedupe Maps domains, harvest emails (under the watchdog), append new leads to the master CSV."""
    fresh = []
    for d in doms:
        if d in seen: continue
        if is_chain(d) or is_foreign(d) or is_brand_name(d): continue
        seen.add(d)
        with io.open(SEENF, "a", encoding="utf-8") as f: f.write(d + "\n")
        fresh.append(d)
    # harvest emails concurrently (hard limit: a trickling site can't freeze the engine)
    rows = []
    if fresh:
        dog.arm(HARVEST_MAX, "email harvest for '%s' (%d sites)" % (q, len(fresh)), resume)
        with ThreadPoolExecutor(max_workers=8) as ex:
            emails = list(ex.map(harvest_email, fresh))
        dog.disarm()
        for d, e in zip(fresh, emails):
            if not e: continue
            rows.append({"name": d, "website": "https://"+d, "domain": d, "email": e,
                         "phone": "", "city": city, "niche": niche, "source": "gmaps"})
    if rows:
        with io.open(MASTER, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for r in rows: w.writerow([r[k] for k in FIELDS])
    total = sum(1 for _ in io.open(MASTER, encoding="utf-8")) - 1
    log("%s | %s | scraped %d, +%d leads | maps total: %d" %
        (niche, city, len(doms), len(rows), total))

def handle(niche, city, dog, resume, seen):
    """One standalone search (used for re-queued ones). A watchdog hit resumes the main loop at `resume`."""
    w = guard_wait()
    if w > 0:
        log("  weekday guard: Maps re-pull window, sleeping %ds until 10:00" % w); time.sleep(w)
    q = "%s %s" % (niche, city)
    doms, died = scrape_safe(q, dog, resume - 1)
    if died: return
    save_results(niche, city, q, doms, dog, resume, seen)

def ensure():
    if not os.path.exists(MASTER):
        with io.open(MASTER, "w", encoding="utf-8", newline="") as f: csv.writer(f).writerow(FIELDS)

def main():
    ensure()
    seen = load_seen()
    zero_streak = 0   # consecutive queries that scraped nothing => likely Google block
    dead_streak = 0   # consecutive searches whose browser died even after a relaunch
    dog = Watchdog(); dog.start()
    # progress persistence: resume at the (niche,city) we left off after a reboot/hang
    tasks = TASKS
    start = prog_load()
    rq = pop_requeue()
    while rq:   # re-queued searches first (e.g. one the watchdog skipped); same pipeline, resume point unchanged
        log("  requeue: running '%s %s'" % rq)
        handle(rq[0], rq[1], dog, start, seen)
        rq = pop_requeue()
    passn = 0
    while True:
        passn += 1
        for idx in range(start, len(tasks)):
            niche, city = tasks[idx]
            try: prog_save(idx)
            except Exception: pass
            w = guard_wait()
            if w > 0:
                log("  weekday guard: Maps re-pull window, sleeping %ds until 10:00" % w); time.sleep(w)
            q = "%s %s" % (niche, city)
            doms, died = scrape_safe(q, dog, idx)
            if died:
                dead_streak += 1
                if dead_streak >= DEAD_EXIT:
                    log("  !! browser died on %d searches in a row; exiting 4 so launchd starts a clean process" % dead_streak)
                    try: prog_save(idx + 1)
                    except Exception: pass
                    kill_children(); sys.exit(4)
                continue   # a crash is not an 'empty' result: don't feed the Google-block streak
            dead_streak = 0
            # block detection: several empty scrapes in a row = throttled/CAPTCHA
            if len(doms) == 0:
                zero_streak += 1
                # sparse niches (sign shop, machine shop) legitimately return 0 in many
                # small cities, so only treat a LONG streak as a real Google block.
                if zero_streak >= 12:
                    log("  ! %d empty scrapes in a row — likely Google block; backing off 15 min" % zero_streak)
                    time.sleep(900); zero_streak = 0
                continue
            else:
                zero_streak = 0
            save_results(niche, city, q, doms, dog, idx + 1, seen)
            time.sleep(1.0)
        start = 0  # completed a full pass; next pass re-covers everything (dedup via seen)
        try: prog_save(0)
        except Exception: pass
        log("=== full Maps pass %d done; sleeping 600s ===" % passn)
        time.sleep(600)

if __name__ == "__main__":
    main()
