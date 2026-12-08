#!/usr/bin/env python3
"""
WebBlaze owner finder — single entrypoint.

  python3 ownerfinder/run.py --limit 200            # pilot: 200 uncontacted, role-email leads, mixed niches
  python3 ownerfinder/run.py --limit 0              # all eligible leads
  options: --no-smtp  --include-contacted  --include-personal  --refresh-sites  --refresh-status

Stages (each cached under ownerfinder/data/, which is gitignored — the repo is public):
  1 Sunbiz bulk download + SQLite index (only built if data/sunbiz.db is missing)
  2 website crawl (data/site_cache/)          3 registry match + owner pick
  4 email candidates                           5 SMTP verification (data/smtp_cache.json)
  6 output: data/owners.csv, data/owners.json, data/summary.txt
Never sends email, never writes to Instantly (read-only leads/list to learn who was contacted).
"""
import argparse, csv, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, DB, log, mask_email, save_json
import leads as leadsmod
import website, verify
from match import Matcher

FIELDS = ["domain", "business", "lead_email", "owner_first", "owner_last", "owner_title", "source",
          "match_confidence", "best_email", "email_status", "alt_emails", "niche", "city", "sunbiz_doc",
          "sunbiz_name", "sunbiz_address", "match_evidence", "email_basis"]


def ensure_db():
    if os.path.exists(DB):
        return
    log("no sunbiz.db — downloading + indexing Sunbiz bulk data (one-time, ~10 min)")
    import sunbiz_download, sunbiz_index
    sunbiz_download.main(); sunbiz_index.main()


def resolve(lead, site, m, matcher):
    """Combine registry + website evidence into one owner guess."""
    owner_reg = matcher.owner(m, site["people"]) if m else None
    strong_site = [p for p in site["people"] if website.role_rank(p["role"]) <= 11]  # owner..cpa, not 'mentioned'
    site_owner = strong_site[0] if strong_site else None
    if owner_reg and site_owner and (owner_reg["first"].lower(), owner_reg["last"].lower()) == \
            (site_owner["first"].lower(), site_owner["last"].lower()):
        return owner_reg, "both"
    if owner_reg and owner_reg.get("on_site"):
        return owner_reg, "both"
    if owner_reg and m["confidence"] in ("high", "medium") and owner_reg["rank"] < 10:
        return owner_reg, "sunbiz"
    if site_owner:
        return {"first": site_owner["first"], "last": site_owner["last"], "title": site_owner["role"].title()}, "website"
    return None, ""  # low-confidence registry matches are not trusted for an owner name


def process(lead, site, matcher, verifier):
    m = matcher.match(lead, site)
    owner, source = resolve(lead, site, m, matcher)
    row = {k: "" for k in FIELDS}
    biz = (site["legal"] or site["names"] or [lead["domain"]])[0]
    row.update(domain=lead["domain"], business=(m["ent"]["name"] if m else biz)[:80], lead_email=lead["lead_email"],
               niche=lead["niche"], city=lead["city"])
    if m:
        e = m["ent"]
        row.update(sunbiz_doc=m["doc"], sunbiz_name=e["name"], sunbiz_address="%s, %s %s" % (e["addr"], e["city"], e["zip"]),
                   match_evidence="%s %.0f +%s" % (m["why"][:40], m["name_score"], ",".join(m["evidence"]) or "-"))
    conf = m["conf_num"] if m and source in ("sunbiz", "both") else (0.5 if source == "website" else 0)
    if source == "both":
        conf = max(conf, 0.9)
    row["match_confidence"] = conf
    mine, other = verify.personal_site_emails(site["emails"], owner["first"] if owner else "", owner["last"] if owner else "")
    if not owner:
        if other:  # no name but a personal-looking address is on the site
            st, _ = verifier.check_domain(lead["domain"], other[:3])
            row.update(best_email=other[0], email_status=st.get(other[0], "unknown"), email_basis="site-personal-noname")
        return row
    row.update(owner_first=owner["first"], owner_last=owner["last"], owner_title=owner.get("title") or "", source=source)
    cands = mine + [c for c in verify.candidates(owner["first"], owner["last"], lead["domain"]) if c not in mine]
    st, info = verifier.check_domain(lead["domain"], cands)
    valid = [c for c in cands if st.get(c) == "valid"]
    if mine:
        best, basis = mine[0], "found-on-site"
    elif valid:
        best, basis = valid[0], "smtp-valid"
    elif any(st.get(c) == "catchall" for c in cands):
        # catch-all: can't verify — use the most common small-business pattern (first@), else first.last@
        best, basis = cands[0], "catchall-guess(first@)"
    elif all(st.get(c) == "invalid" for c in cands):
        best, basis = "", "all-candidates-rejected"
    else:
        best, basis = cands[0], "unverified-guess(first@)"
    row.update(best_email=best, email_status=st.get(best, "invalid" if not best else "unknown"),
               alt_emails=";".join([c for c in valid if c != best] or [c for c in cands[1:4] if st.get(c) != "invalid"]),
               email_basis=basis + (" mx=%s" % info.get("provider") if info.get("provider") else "")
               + (" note=%s" % info["note"] if info.get("note") else ""))
    return row


def summarize(rows, eligible, secs, verifier):
    n = len(rows) or 1
    pct = lambda k: "%d (%.0f%%)" % (k, 100.0 * k / n)
    named = [r for r in rows if r["owner_first"]]
    by = lambda s: sum(1 for r in named if r["source"] == s)
    st = lambda s: sum(1 for r in rows if r["best_email"] and r["email_status"] == s)
    lines = [
        "Owner finder run — %s" % time.strftime("%Y-%m-%d %H:%M"),
        "leads processed: %d   (eligible pool: %d)   runtime %.0fs (%.1fs/lead)" % (len(rows), eligible, secs, secs / n),
        "owner name found: %s  [sunbiz only %d | website only %d | both %d]" % (pct(len(named)), by("sunbiz"), by("website"), by("both")),
        "registry match (any confidence): %s" % pct(sum(1 for r in rows if r["sunbiz_doc"])),
        "best_email valid (SMTP-verified): %s" % pct(st("valid")),
        "best_email catch-all (unverifiable): %s" % pct(st("catchall")),
        "best_email unknown (timeout/blocked/no answer): %s" % pct(st("unknown")),
        "best_email invalid / none: %s" % pct(sum(1 for r in rows if not r["best_email"] or r["email_status"] == "invalid")),
        "email found on site for owner: %d" % sum(1 for r in rows if r["email_basis"].startswith("found-on-site")),
        "smtp sessions %d, rcpts %d, providers circuit-broken: %s" % (verifier.stats["sessions"], verifier.stats["rcpts"],
                                                                       verifier.blocked or "none"),
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--no-smtp", action="store_true")
    ap.add_argument("--include-contacted", action="store_true")
    ap.add_argument("--include-personal", action="store_true", help="also leads whose email is not a role account")
    ap.add_argument("--refresh-sites", action="store_true")
    ap.add_argument("--refresh-status", action="store_true")
    ap.add_argument("--workers", type=int, default=16, help="parallel website crawls (each domain still 1 req/s)")
    a = ap.parse_args()
    t0 = time.time()
    ensure_db()
    sel, eligible = leadsmod.select(a.limit if a.limit > 0 else 10 ** 9, not a.include_contacted,
                                    not a.include_personal, a.refresh_status)
    matcher = Matcher()
    log("crawling %d sites (%d workers)" % (len(sel), a.workers))
    def crawl(L):
        try:
            return website.extract(website.crawl(L["domain"], L["website"], a.refresh_sites), matcher.firstnames, L["domain"])
        except Exception as ex:
            return {"names": [], "legal": [], "zips": [], "streets": [], "people": [], "emails": [], "other_emails": [],
                    "pages": [], "error": str(ex)[:100]}
    with ThreadPoolExecutor(a.workers) as ex:
        sites = list(ex.map(crawl, sel))
    log("crawl done in %.0fs; matching + verifying" % (time.time() - t0))
    verifier = verify.Verifier(enabled=not a.no_smtp)
    rows = []
    for i, (L, s) in enumerate(zip(sel, sites)):
        try:
            rows.append(process(L, s, matcher, verifier))
        except Exception as ex:
            log("error %s: %s" % (L["domain"], ex))
        if i % 25 == 24:
            verifier.save(); log("%d/%d done" % (i + 1, len(sel)))
    verifier.save()
    with open(os.path.join(DATA, "owners.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)
    save_json(os.path.join(DATA, "owners.json"), rows)
    save_json(os.path.join(DATA, "sites_extracted.json"), {L["domain"]: s for L, s in zip(sel, sites)})
    summ = summarize(rows, eligible, time.time() - t0, verifier)
    open(os.path.join(DATA, "summary.txt"), "w").write(summ + "\n")
    print("\n" + summ)
    print("\nexamples:")
    for r in [r for r in rows if r["owner_first"]][:10]:
        print("  %-28s %-14s %-12s %-9s %-24s %s conf=%s" % (r["domain"][:28], r["owner_first"], r["owner_last"], r["source"],
                                                       mask_email(r["best_email"]), r["email_status"], r["match_confidence"]))


if __name__ == "__main__":
    main()
