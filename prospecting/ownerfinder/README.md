# Owner finder

Turns a generic lead email (info@, office@, appointment@) into the owner's name plus a likely personal work
email, verified where possible. Uses only Python 3 and free data, with no paid APIs.

```
pip3 install --user --break-system-packages paramiko dnspython rapidfuzz
python3 ownerfinder/run.py --limit 200      # pilot: uncontacted leads with role emails, mixed niches
python3 ownerfinder/run.py --limit 0        # every eligible lead
  --no-smtp            skip SMTP checks (MX lookup only)
  --include-contacted  also leads Instantly has already emailed
  --include-personal   also leads whose email is freemail or already personal
  --refresh-sites / --refresh-status   ignore the site cache / the 12h Instantly status cache
```

**All data lives in `ownerfinder/data/`, which is gitignored. The repo is public, so never commit lead data.**

## Stages (each one cached, so reruns are cheap)
1. **Sunbiz registry** (`sunbiz_download.py`, `sunbiz_index.py`). Downloads the free quarterly bulk files from the
   Florida Division of Corporations public SFTP (`sftp.floridados.gov`, user `Public`, using the published password).
   It pulls `cordata_*.zip` (~1.7 GB, 12.8M records) and `ficdata.zip` (DBAs). Both are stream-parsed per the
   published fixed-width layouts. The index keeps only active South-Florida entities (zip 330–334, or DBA county
   Miami-Dade, Broward, Palm Beach or Monroe) and is written to `data/sunbiz.db` (~1.7M corps/LLCs, 255k DBAs,
   4.2M officer, owner and agent rows). Rebuilding takes about 1 min. The first run of `run.py` builds it automatically.
2. **Website crawl** (`website.py`). Fetches the homepage plus up to 5 about/team/contact pages. It sends an honest
   UA, respects robots.txt, makes 1 request per second per domain and uses a 12s timeout. Raw HTML is cached in
   `data/site_cache/`. From the pages it extracts business names (JSON-LD, og:site_name, title, footer ©, "X LLC"),
   zips, street numbers, people with owner-type roles and on-site emails.
3. **Match** (`match.py`). Candidates come from rare name tokens, the domain label (exact or prefix on the
   squashed name) and website people found in the officer table. Each candidate gets a rapidfuzz name score plus
   bonuses for zip, street, city or a site person who is also an officer. It is penalized when the site is outside
   South Florida, when the match is domain-only, or when the entity is a nonprofit. Confidence is high, medium or
   low, and only high or medium matches supply an owner. The owner is chosen in this order: a person on both the
   site and the registry, then OWNER/CEO/President, then Manager/Authorized Member, then Director, then the others.
4. **Email candidates** (`verify.py`). Any personal email on the site for that person comes first. After that it
   tries first@, first.last@, firstlast@, flast@, f.last@, firstl@, last@ and first_last@.
5. **SMTP verification**. Looks up MX, opens one connection per domain and sends `MAIL FROM:<>`. It sends RCPT to a
   random address first to detect a catch-all, then RCPT to each candidate, then QUIT. It never sends DATA.
   Domains are processed one at a time with at least 2s between them. A circuit breaker stops probing a provider
   for the rest of the run after any 4xx throttle or policy/blocklist reply. Timeouts are recorded as `unknown`.
   Results are cached for 30 days in `data/smtp_cache.json`.
6. **Output**. Writes `data/owners.csv`, `data/owners.json` and `data/summary.txt`, plus `data/sites_extracted.json`
   for debugging.

## Columns
`domain, business, lead_email, owner_first, owner_last, owner_title, source (sunbiz/website/both),
match_confidence (0–1), best_email, email_status (valid/catchall/unknown/invalid), alt_emails`, plus
`sunbiz_doc / sunbiz_name / sunbiz_address / match_evidence / email_basis` so each row can be audited.

## Caveats
* **Data accuracy.** The registry lists *officers*, not necessarily the person who runs the shop day to day.
  A "Manager" can be a parent company's manager, an accountant or a relative. Treat `source=sunbiz` with
  medium confidence as "probably right" and spot-check it before personalizing heavily. Rows with `source=both`
  are the most reliable.
* The quarterly corporate file on the SFTP is from July 2026 (the October one had not been posted yet). Entities
  formed since then are missing. The daily files in `doc/cor/` could fill that gap later.
* **Catch-all domains** accept every address, so `catchall` only means the address cannot be disproven.
  `best_email` is then a guess (first@ is the most common pattern at small businesses).
* **IP reputation.** SMTP probing from a residential IP can get that IP listed (Spamhaus PBL/CBL) or throttled
  by Google. Keep the pace slow, never run it from the machine or IP that sends campaign mail, and never point
  EHLO or MAIL FROM at the sending domains. Microsoft 365 MX usually times out on port 25 from consumer ISPs, so
  those rows come back `unknown`.
* Only `unknown` results are not cached. Re-running retries them.
