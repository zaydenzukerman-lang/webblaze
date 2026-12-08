"""
Stage 0 — load our leads and figure out which ones have NOT been emailed yet.

Sources:
  ../leads_maps_master.csv   master lead file the feeder reads (domain, website, email, city, niche)
  Instantly campaign (READ-ONLY leads/list)  -> timestamp_last_contact per email, cached in
  data/campaign_status.json for 12h. A lead counts as contacted if Instantly has a last-contact time.
  Leads never fed to the campaign at all are uncontacted too.
"""
import csv, io, os, re, sys, time
from collections import defaultdict
from common import PROSPECTING, STATUS_CACHE, load_json, save_json, log

MASTER = os.path.join(PROSPECTING, "leads_maps_master.csv")
CID = "5da84137-14a1-49ca-bd7e-b70c74132501"
EMAIL_RE = re.compile(r"[a-z0-9._%+\-]+@[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.[a-z]{2,}")
FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "msn.com", "live.com",
            "bellsouth.net", "comcast.net", "att.net", "me.com", "ymail.com", "protonmail.com", "mail.com"}
ROLE_LOCALS = ("info", "office", "contact", "admin", "appointment", "appointments", "sales", "service", "services",
               "hello", "support", "team", "help", "mail", "frontdesk", "front.desk", "reception", "inquiries",
               "inquiry", "booking", "bookings", "schedule", "scheduling", "estimates", "estimate", "quotes", "quote",
               "billing", "accounting", "accounts", "orders", "customerservice", "cs", "general", "staff", "marketing",
               "dispatch", "operations", "ops", "management", "manager", "careers", "jobs", "hr", "intake", "law",
               "legal", "dental", "smile", "smiles", "care", "clinic", "events", "catering", "shop", "store", "repair",
               "pest", "roofing", "plumbing", "hvac", "insurance", "tax", "taxes", "web", "website", "email",
               "customercare", "clientservices", "newclients", "request", "requests", "connect", "fl", "miami")


def is_role(email):
    loc, _, dom = email.partition("@")
    if dom in FREEMAIL:
        return False
    loc = loc.lower()
    return loc in ROLE_LOCALS or any(loc.startswith(r) for r in ("info", "office", "contact", "appointment", "sales",
                                                                  "service", "support", "admin", "hello"))


def campaign_status(refresh=False):
    """email -> last-contact timestamp ('' if never contacted). READ-ONLY paging of Instantly leads/list."""
    cache = load_json(STATUS_CACHE, {})
    if cache.get("_fetched") and time.time() - cache["_fetched"] < 12 * 3600 and not refresh:
        return cache["leads"]
    sys.path.insert(0, PROSPECTING)
    import feed_campaign  # has api() + KEY; importing does not run main()
    out, cur, pages = {}, None, 0
    while True:
        body = {"campaign": CID, "limit": 100}
        if cur:
            body["starting_after"] = cur
        d, err = feed_campaign.api("leads/list", "POST", body)
        if err or not d:
            log("instantly leads/list error %s — using %d leads fetched so far" % (err, len(out)))
            break
        for it in d.get("items", []):
            out[(it.get("email") or "").lower()] = it.get("timestamp_last_contact") or ""
        pages += 1
        cur = d.get("next_starting_after")
        if not cur or not d.get("items"):
            break
        time.sleep(0.3)
    log("instantly: %d campaign leads, %d contacted" % (len(out), sum(1 for v in out.values() if v)))
    save_json(STATUS_CACHE, {"_fetched": time.time(), "leads": out})
    return out


def load_leads():
    rows, seen = [], set()
    for r in csv.DictReader(io.open(MASTER, encoding="utf-8")):
        m = EMAIL_RE.search((r.get("email") or "").lower())
        if not m:
            continue
        e = m.group(0).rstrip(".")
        dom = (r.get("domain") or "").lower().removeprefix("www.").strip()
        if not dom or dom in seen:
            continue
        seen.add(dom)
        rows.append({"domain": dom, "website": r.get("website") or "https://" + dom, "lead_email": e,
                     "city": (r.get("city") or "").replace(" FL", "").strip(), "niche": r.get("niche") or "",
                     "phone": r.get("phone") or "", "business": r.get("name") or dom})
    return rows


def select(limit, only_uncontacted=True, role_only=True, refresh_status=False):
    """Pick `limit` leads round-robin across niches so the pilot is a fair mix."""
    leads = load_leads()
    status = campaign_status(refresh_status) if only_uncontacted else {}
    pool = []
    for L in leads:
        if only_uncontacted and status.get(L["lead_email"]):
            continue
        if role_only and not is_role(L["lead_email"]):
            continue
        pool.append(L)
    by = defaultdict(list)
    for L in pool:
        by[L["niche"]].append(L)
    out, i = [], 0
    niches = sorted(by)
    while len(out) < limit and any(by.values()):
        n = niches[i % len(niches)]
        if by[n]:
            out.append(by[n].pop(len(by[n]) // 2 if i % 2 else 0))  # mix early + later-scraped leads
        i += 1
        if i > limit * 100:
            break
    log("leads: %d total, %d eligible (uncontacted=%s role_only=%s), selected %d"
        % (len(leads), len(pool), only_uncontacted, role_only, len(out)))
    return out, len(pool)
