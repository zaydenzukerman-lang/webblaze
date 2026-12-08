#!/usr/bin/env python3
"""
Stage 1b — stream-parse the Sunbiz quarterly fixed-width files into a local SQLite index.

Only South Florida entities are kept (principal / mailing / officer zip starting 330-334, or a
fictitious-name county of Miami-Dade, Broward, Palm Beach, Monroe). Only fields the matcher needs.

Corporate file (cordata*.zip, 1440-char records, layout: https://dos.sunbiz.org/data-definitions/cor.html)
  1-12 doc number | 13-204 name | 205 status A/I | 206-220 filing type
  221-262 principal addr1 | 263-304 addr2 | 305-332 city | 333-334 state | 335-344 zip | 345-346 country
  347-388 mail addr1 | 389-430 addr2 | 431-458 city | 459-460 state | 461-470 zip | 471-472 country
  473-480 file date | 481-494 FEI | 495 more-than-6-officers | 496-503 last txn date
  545-586 registered agent name | 587 RA type P/C | 588-629 RA addr | 630-657 city | 658-659 st | 660-668 zip
  669.. 6 officers x 128: title 4 | type 1 (P/C) | name 42 | addr 42 | city 28 | state 2 | zip 9
Fictitious-name file (ficdata.zip, 2098-char records, layout: https://dos.sunbiz.org/data-definitions/fic.html)
  1-12 doc | 13-204 name | 205-216 county | 217-256 addr1 | 257-296 addr2 | 297-324 city | 325-326 st
  327-336 zip | 339-346 filed | 352 status | 361-368 expires
  389.. 10 owners x 171: doc 12 | name 55 | format 1 (P/C) | addr 40 | city 28 | st 2 | zip 10 | country 2 | FEI 9 | charter 12
Person names are stored 'LAST  FIRST  MIDDLE' in fixed sub-columns (20/14/...); we split on those.

Usage: python3 sunbiz_index.py          (rebuilds data/sunbiz.db; ~10 min for the full state file)
"""
import glob, io, os, re, sqlite3, sys, time, zipfile
from collections import Counter
from common import DB, SUNBIZ_DIR, SOFLA_ZIP3, norm_name, log

SOFLA_COUNTIES = {"MIAMI-DADE", "DADE", "MIAMI DADE", "BROWARD", "PALM BEACH", "MONROE"}


def z5(z):
    z = re.sub(r"\D", "", z or "")
    return z[:5]


def sofla(z):
    return z[:3] in SOFLA_ZIP3


def split_person(raw):
    """Fixed sub-columns: last(20) first(14) middle(...). Returns (first, last, display) or None."""
    raw = raw.rstrip()
    if not raw.strip():
        return None
    last, first, mid = raw[:20].strip(), raw[20:34].strip(), raw[34:].strip()
    if not first and "," in last:  # occasional 'LAST, FIRST' in one column
        last, _, first = last.partition(",")
        last, first = last.strip(), first.strip()
    if not first:
        parts = raw.split()
        if len(parts) >= 2:
            last, first = parts[0], parts[1]
    first = first.split()[0] if first else ""
    disp = " ".join(x for x in (first, mid.split()[0] if mid else "", last) if x)
    return first.title(), last.title(), disp.title()


def schema(cx):
    cx.executescript("""
    DROP TABLE IF EXISTS ent; DROP TABLE IF EXISTS person; DROP TABLE IF EXISTS tok; DROP TABLE IF EXISTS firstname;
    CREATE TABLE ent(doc TEXT PRIMARY KEY, src TEXT, name TEXT, norm TEXT, squash TEXT, status TEXT, ftype TEXT,
                     addr TEXT, city TEXT, zip TEXT, maddr TEXT, mcity TEXT, mzip TEXT, county TEXT,
                     file_date TEXT, last_txn TEXT, ra_name TEXT, ra_type TEXT);
    CREATE TABLE person(doc TEXT, role TEXT, ptype TEXT, raw TEXT, first TEXT, last TEXT, display TEXT,
                        addr TEXT, city TEXT, zip TEXT, charter TEXT);
    CREATE TABLE tok(token TEXT, doc TEXT);
    CREATE TABLE firstname(name TEXT PRIMARY KEY, n INTEGER);
    """)


def finish(cx, firsts):
    log("sunbiz: building indexes")
    cx.executemany("INSERT OR REPLACE INTO firstname VALUES(?,?)", [(k, v) for k, v in firsts.items() if v >= 3])
    cx.executescript("""
    CREATE INDEX tok_t ON tok(token); CREATE INDEX ent_sq ON ent(squash); CREATE INDEX person_doc ON person(doc);
    CREATE INDEX person_name ON person(last, first); CREATE INDEX ent_zip ON ent(zip);
    """)
    cx.commit()


def add_tokens(cx, doc, norm):
    for t in set(norm.split()):
        if len(t) > 1:
            cx.execute("INSERT INTO tok VALUES(?,?)", (t, doc))


def open_records(zpath, reclen):
    """Yield fixed-width records from every member of a zip, streaming (never loads the file)."""
    with zipfile.ZipFile(zpath) as zf:
        for member in zf.namelist():
            with zf.open(member) as raw:
                f = io.TextIOWrapper(raw, encoding="latin-1", newline="")
                for line in f:
                    line = line.rstrip("\r\n")
                    if len(line) < 200:
                        continue
                    yield line.ljust(reclen)


def _parse_cor_member(args):
    """Worker: parse one zip member, return (read, ents, persons) for active South-FL records."""
    zpath, member = args
    ents, persons, n = [], [], 0
    with zipfile.ZipFile(zpath) as zf, zf.open(member) as raw:
        for line in io.TextIOWrapper(raw, encoding="latin-1", newline=""):
            n += 1
            if len(line) < 1000 or line[204] != "A":
                continue
            r = line.rstrip("\r\n").ljust(1440)
            pz, mz = z5(r[334:344]), z5(r[460:470])
            offs = [r[668 + 128 * i: 668 + 128 * (i + 1)] for i in range(6)]
            offs = [o for o in offs if o[5:47].strip()]
            if not (sofla(pz) or sofla(mz) or any(sofla(z5(o[119:128])) for o in offs)):
                continue
            doc, name = r[0:12].strip(), r[12:204].strip()
            nm = norm_name(name)
            ents.append((doc, "cor", name, nm, nm.replace(" ", ""), "A", r[205:220].strip(),
                         (r[220:262].strip() + " " + r[262:304].strip()).strip(), r[304:332].strip(), pz,
                         (r[346:388].strip() + " " + r[388:430].strip()).strip(), r[430:458].strip(), mz, "",
                         r[472:480].strip(), r[495:503].strip(), r[544:586].strip(), r[586].strip()))
            for o in offs:
                title, ptype, praw = o[0:4].strip(), o[4].strip() or "P", o[5:47]
                sp = split_person(praw) if ptype != "C" else None
                first, last, disp = sp if sp else ("", "", praw.strip())
                persons.append((doc, title, ptype, praw.strip(), first, last, disp,
                                o[47:89].strip(), o[89:117].strip(), z5(o[119:128]), ""))
            if r[586] == "P" and r[544:586].strip():
                sp = split_person(r[544:586])
                if sp:
                    persons.append((doc, "RA", "P", r[544:586].strip(), sp[0], sp[1], sp[2],
                                    r[587:629].strip(), r[629:657].strip(), z5(r[659:668]), ""))
    return member, n, ents, persons


def index_cor(cx, firsts):
    from multiprocessing import Pool
    zips = sorted(glob.glob(os.path.join(SUNBIZ_DIR, "cordata*.zip")))
    if not zips:
        log("sunbiz: no cordata zip yet — run sunbiz_download.py"); return 0
    members = zipfile.ZipFile(zips[-1]).namelist()
    total = kept = 0
    t0 = time.time()
    with Pool(min(6, os.cpu_count() or 2)) as pool:
        for member, n, ents, persons in pool.imap_unordered(_parse_cor_member, [(zips[-1], m) for m in members]):
            total += n; kept += len(ents)
            cx.executemany("INSERT OR REPLACE INTO ent VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ents)
            cx.executemany("INSERT INTO person VALUES(?,?,?,?,?,?,?,?,?,?,?)", persons)
            for e in ents:
                add_tokens(cx, e[0], e[3])
            for p in persons:
                if p[4] and p[1] != "RA":
                    firsts[p[4].upper()] += 1
            cx.commit()
            log("sunbiz cor: %s done — %d read, %d South-FL active kept so far (%.0fs)" % (member, total, kept, time.time() - t0))
    log("sunbiz cor: done, %d read, %d South-FL active kept" % (total, kept))
    return kept


def index_fic(cx, firsts):
    zips = sorted(glob.glob(os.path.join(SUNBIZ_DIR, "ficdata*.zip")))
    if not zips:
        log("sunbiz: no ficdata zip"); return 0
    n = kept = 0
    for r in open_records(zips[-1], 2098):
        n += 1
        if r[351] != "A":
            continue
        county, zp = r[204:216].strip().upper(), z5(r[326:336])
        if not (county in SOFLA_COUNTIES or sofla(zp)):
            continue
        doc, name = r[0:12].strip(), r[12:204].strip()
        nm = norm_name(name)
        kept += 1
        cx.execute("INSERT OR REPLACE INTO ent VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            doc, "fic", name, nm, nm.replace(" ", ""), "A", "FICT",
            (r[216:256].strip() + " " + r[256:296].strip()).strip(), r[296:324].strip(), zp, "", "", "", county,
            r[338:346].strip(), "", "", ""))
        add_tokens(cx, doc, nm)
        for i in range(10):
            o = r[388 + 171 * i: 388 + 171 * (i + 1)]
            raw = o[12:67]
            if not raw.strip():
                continue
            fmt = o[67]
            first = last = disp = ""
            if fmt == "P":
                sp = split_person(raw)
                if sp:
                    first, last, disp = sp
                    firsts[first.upper()] += 1
            cx.execute("INSERT INTO person VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                doc, "OWNER", "P" if fmt == "P" else "C", raw.strip(), first, last, disp or raw.strip(),
                o[68:108].strip(), o[108:136].strip(), z5(o[138:148]), o[159:171].strip()))
    log("sunbiz fic: done, %d read, %d South-FL active kept" % (n, kept))
    return kept


def main():
    tmp = DB + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    cx = sqlite3.connect(tmp)
    cx.execute("PRAGMA journal_mode=OFF"); cx.execute("PRAGMA synchronous=OFF")
    schema(cx)
    firsts = Counter()
    index_fic(cx, firsts)
    if "--fic-only" not in sys.argv:
        index_cor(cx, firsts)
    finish(cx, firsts)
    cx.close()
    os.replace(tmp, DB)
    log("sunbiz: index written to %s (%d MB)" % (DB, os.path.getsize(DB) >> 20))


if __name__ == "__main__":
    main()
