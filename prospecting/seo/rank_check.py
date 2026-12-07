#!/usr/bin/env python3
"""
rank_check.py "<query>" [lat lng] [--city "Coral Terrace FL"] [--target "<name|domain|listing id>"] [--top N] [--centre-only]

Google Maps rank re-check (signed out, headless). Parsing lives in maps_rank.py (shared with seofinder):
  - Sponsored/ad cards are skipped and never get a position.
  - Each listing is counted ONCE (by Google listing ID). Google repeats cards when you scroll; before 2026-12-07
    that made one listing show at two positions (Alfonso Glass #16 AND #22 in the cache).
  - DEFAULT METHOD = map centred on the town (explicit lat/lng > --city > the town at the end of the query).
    It ALSO runs the old no-coordinates search (what seofinder used for the email numbers) and prints both,
    unless --centre-only. If the town can't be placed it says so: NO silent Fort Myers default any more.

Records the search point + timestamp so results are reproducible.
JSON tail: {query, lat, lng, when, count, rows (centred), ads_skipped, dupes_skipped, target, old:{...}}
"""
import sys, json, datetime, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maps_rank as mr

FT_MYERS = (26.6406, -81.8723)   # kept for run_cpa_rerun.py imports; NOT a default any more


def scrape(query, lat, lng, max_scrolls=14):
    """Backward-compatible: (rows, url). Centred on lat/lng, ads skipped, each listing counted once."""
    r = mr.search(query, lat, lng, max_scrolls=max_scrolls)
    return r["rows"], r["url"]


def _print(label, r, topn, target):
    print(f"# [{label}] {r['url']}")
    print(f"#   counted {len(r['rows'])} listings | sponsored skipped: {len(r['ads'])} | repeat cards dropped: {r['dupes']}"
          + (" | BLOCKED (captcha)" if r["blocked"] else ""))
    for row in r["rows"][:topn]:
        print(f"  #{row['pos']:>2}  {row['name'][:42]:42}  {row['rating'] or '-':>3} ({row['reviews'] if row['reviews'] is not None else '-'})")
    hit = mr.find(r["rows"], target) if target else None
    if target:
        print(f"  TARGET '{target}': " + (f"#{hit['pos']}  rating {hit['rating']} reviews {hit['reviews']}  id {hit['place_id']}"
                                          if hit else f"NOT FOUND in {len(r['rows'])} counted listings"))
    return hit


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip()); return
    opt = {}
    for flag in ("--target", "--top", "--city"):
        if flag in args:
            i = args.index(flag); opt[flag] = args[i + 1]; del args[i:i + 2]
    centre_only = "--centre-only" in args
    args = [a for a in args if a != "--centre-only"]
    if not args:
        print(__doc__); sys.exit(1)
    query, target, topn = args[0], opt.get("--target"), int(opt.get("--top", 10))
    if len(args) >= 3:
        lat, lng, where = float(args[1]), float(args[2]), "given lat/lng"
    else:
        city = opt.get("--city") or mr.city_from_query(query)
        pt = mr.city_centre(city) if city else None
        if not pt:
            print(f"# ERROR: couldn't find the town centre for {query!r} (city={city!r}). Pass lat lng or --city \"Town FL\".")
            sys.exit(2)
        (lat, lng), where = pt, f"centre of {city}"

    now = datetime.datetime.now().isoformat(timespec="minutes")
    print(f"# {query}  @ {lat},{lng} ({where})  signed-out  {now}")
    cen = mr.search(query, lat, lng)
    hit = _print("town-centred, PRIMARY", cen, topn, target)
    old = old_hit = None
    if not centre_only:
        import time; time.sleep(6)
        old = mr.search(query)
        old_hit = _print("old method, no map position", old, topn, target)
    if target:
        print(f"BOTH: centred {('#%d' % hit['pos']) if hit else 'not found'} | old "
              + ("(skipped)" if centre_only else (('#%d' % old_hit['pos']) if old_hit else 'not found')))
    if cen["rows"] and not any(r.get("reviews") for r in cen["rows"]):
        print("# NOTE: review COUNTS can be gated for headless Google; ratings are reliable. See PLAYBOOK 2026-11-06.")

    def slim(r, h):
        return None if r is None else {"url": r["url"], "count": len(r["rows"]), "ads_skipped": len(r["ads"]),
                                       "dupes_skipped": r["dupes"], "blocked": r["blocked"],
                                       "target_pos": h["pos"] if h else None, "rows": r["rows"]}
    print("JSON " + json.dumps({"query": query, "lat": lat, "lng": lng, "when": now, "method": "centre",
                                "count": len(cen["rows"]), "rows": cen["rows"], "ads_skipped": len(cen["ads"]),
                                "dupes_skipped": cen["dupes"], "blocked": cen["blocked"],
                                "target": {"query": target, "pos": hit["pos"] if hit else None,
                                           "old_pos": old_hit["pos"] if old_hit else None} if target else None,
                                "old": slim(old, old_hit)}))


if __name__ == "__main__":
    main()
