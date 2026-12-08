"""
Stage 2 — match a lead to Sunbiz registry entities and pick the most likely owner.

Candidate generation (all indexed SQLite lookups):
  * name candidates from the website (legal "X LLC" strings, JSON-LD/og/title names, footer (c) line)
    -> rarest distinctive tokens -> token postings
  * the domain label ('abcroofingfl') -> exact / prefix lookups on the squashed entity name
  * owner-ish people found on the website -> officer rows with that first+last name in South FL
Scoring: fuzzy name similarity (rapidfuzz) + bonuses for zip / street number / city agreement with
the website, and for a website person who is also an officer of that entity.
"""
import re, sqlite3
from functools import lru_cache
from rapidfuzz import fuzz
from common import DB, GENERIC, norm_name, domain_label

TITLE_RANK = {"OWNER": 0, "CEO": 1, "P": 2, "PRES": 2, "PD": 2, "PRE": 2, "PT": 2, "PS": 2, "PTD": 2, "PDST": 2,
              "MGR": 3, "MGRM": 3, "MANA": 3, "AMBR": 3, "MBR": 3, "AUTH": 3, "MGM": 3, "MM": 3, "MEMB": 3, "AP": 4,
              "D": 5, "DIR": 5, "DIRE": 5, "VP": 6, "COO": 6, "CFO": 7, "T": 8, "TREA": 8, "S": 8, "SECR": 8,
              "ST": 8, "AR": 9, "RA": 10}
TITLE_NAME = {"OWNER": "Owner", "CEO": "CEO", "P": "President", "PRES": "President", "PD": "President/Director",
              "MGR": "Manager", "MGRM": "Managing Member", "MANA": "Manager", "AMBR": "Authorized Member",
              "MBR": "Member", "AUTH": "Authorized Member", "AP": "Authorized Person", "D": "Director",
              "DIR": "Director", "DIRE": "Director", "VP": "Vice President", "RA": "Registered Agent",
              "T": "Treasurer", "TREA": "Treasurer", "S": "Secretary", "SECR": "Secretary"}
LABEL_SUFFIXES = ("llc", "inc", "corp", "co", "fl", "florida", "miami", "usa", "us", "pa", "group", "services",
                  "service", "online", "web", "site", "net", "home", "official", "southflorida", "sfl", "sofla")
JUNK_NAMES = re.compile(r"(?i)^(home|homepage|welcome|contact( us)?|about( us)?|index|untitled|services|"
                        r"blog|page not found|404|coming soon|website|just another wordpress site)$")


class Matcher:
    def __init__(self, path=DB):
        self.cx = sqlite3.connect(path, check_same_thread=False)
        self.cx.row_factory = sqlite3.Row
        self.firstnames = {r[0] for r in self.cx.execute("SELECT name FROM firstname WHERE n >= 10")}

    @lru_cache(maxsize=200000)
    def tok_count(self, t):
        return self.cx.execute("SELECT count(*) FROM tok WHERE token=?", (t,)).fetchone()[0]

    def docs_for_token(self, t, limit=4000):
        return {r[0] for r in self.cx.execute("SELECT doc FROM tok WHERE token=? LIMIT ?", (t, limit))}

    def ent(self, doc):
        return self.cx.execute("SELECT * FROM ent WHERE doc=?", (doc,)).fetchone()

    def persons(self, doc):
        return [dict(r) for r in self.cx.execute("SELECT * FROM person WHERE doc=?", (doc,))]

    # ------------------------------------------------------------------ candidates
    def candidates(self, names, label, people):
        docs = set()
        for nm in names:
            toks = [t for t in norm_name(nm).split() if len(t) > 2 and t not in GENERIC]
            toks = sorted({t: self.tok_count(t) for t in toks}.items(), key=lambda x: x[1])
            toks = [t for t, c in toks if c > 0]
            if not toks:
                continue
            if len(toks) >= 2 and self.tok_count(toks[0]) > 300:
                docs |= self.docs_for_token(toks[0]) & self.docs_for_token(toks[1])
            elif self.tok_count(toks[0]) <= 4000:
                docs |= self.docs_for_token(toks[0])
        variants = {label}
        for _ in range(2):
            for v in list(variants):
                for s in LABEL_SUFFIXES:
                    if v.endswith(s) and len(v) - len(s) >= 4:
                        variants.add(v[: -len(s)])
        for v in variants:
            for r in self.cx.execute("SELECT doc FROM ent WHERE squash >= ? AND squash < ? LIMIT 40", (v, v + "~")):
                docs.add(r[0])
        for k in range(len(label) - 1, 5, -1):  # entity name is a prefix of the domain: abcroofing <- abcroofingmiami
            for r in self.cx.execute("SELECT doc FROM ent WHERE squash = ? LIMIT 20", (label[:k],)):
                docs.add(r[0])
        for p in people[:6]:
            for r in self.cx.execute("SELECT doc FROM person WHERE last=? AND first=? AND ptype='P' LIMIT 60", (p["last"].title(), p["first"].title())):
                docs.add(r[0])
        return docs

    # ------------------------------------------------------------------ scoring
    @staticmethod
    def name_sim(cands, label, e):
        en, esq = e["norm"], e["squash"]
        if not esq:
            return 0, ""
        best, why = 0, ""
        for c in cands:
            cn = norm_name(c)
            if not cn:
                continue
            s = max(fuzz.ratio(cn.replace(" ", ""), esq), 0.95 * fuzz.token_sort_ratio(cn, en))
            if s > best:
                best, why = s, "name:" + c
        if label and len(label) >= 5:
            s = fuzz.ratio(label, esq)
            cover = min(len(esq), len(label)) / max(len(esq), len(label))
            if len(esq) >= 6 and cover >= 0.6 and (label.startswith(esq) or esq.startswith(label)):
                s = max(s, 86 + 12 * cover)
            if s > best:
                best, why = s, "domain"
        # entity names made only of generic words ('roofing services') are weak evidence
        if all(t in GENERIC for t in en.split()):
            best *= 0.8
        return best, why

    def match(self, lead, site):
        label = domain_label(lead["domain"])
        names = [n for n in (site.get("legal", []) + site.get("names", [])) if not JUNK_NAMES.match(n.strip())][:12]
        people = site.get("people", [])
        docs = self.candidates(tuple(names), label, people)
        zips, streets = set(site.get("zips", [])), set(site.get("streets", []))
        city = (lead.get("city") or "").upper()
        ppl = {(p["first"].lower(), p["last"].lower()) for p in people}
        scored = []
        for d in docs:
            e = self.ent(d)
            if not e:
                continue
            ns, why = self.name_sim(names, label, e)
            if ns < 70:
                continue
            pers = self.persons(d)
            bonus, ev = 0, []
            ez = {e["zip"], e["mzip"]} | {p["zip"] for p in pers if p["role"] != "RA"}
            if zips & ez:
                bonus += 12; ev.append("zip")
            if streets and any((e["addr"] or "").startswith(s + " ") or (e["maddr"] or "").startswith(s + " ")
                               for s in streets):
                bonus += 12; ev.append("street")
            if city and city in {(e["city"] or "").upper(), (e["mcity"] or "").upper()}:
                bonus += 6; ev.append("city")
            hit = [p for p in pers if (p["first"].lower(), p["last"].lower()) in ppl]
            if hit:
                bonus += 15; ev.append("site-person")
            if site.get("nonsofla") and not (zips & ez):
                bonus -= 10; ev.append("site-outside-SoFla")
            if why == "domain" and not ({"zip", "street", "city", "site-person"} & set(ev)):
                bonus -= 6  # a bare domain-name resemblance is weak on its own
            if e["src"] == "cor" and e["ftype"] in ("DOMNP", "FORNP", "NPREG"):
                bonus -= 15  # nonprofits are almost never our leads
            scored.append({"doc": d, "ent": e, "persons": pers, "name_score": round(ns, 1), "why": why,
                           "bonus": bonus, "evidence": ev, "score": ns + bonus})
        scored.sort(key=lambda x: -x["score"])
        if not scored:
            return None
        top = scored[0]
        # head 1208-120030-2209: a NAME-ONLY match (no zip/street/city/site-person agreement) is trusted only when the
        # registry name is the whole business, not a fragment of it. 'KNIGHT LLC' (Michael Knight) for neatwithknight.com
        # and 'MAYFIELD GROUP LLC' (Mitchell Mansfield) for mayfielddesigngroup.com scored 100 on a one-word site
        # fragment and put a stranger's name in the greeting. Rejected -> no owner -> sequence says "Hi,".
        if not ({"zip", "street", "city", "site-person"} & set(top["evidence"])) and not self.covers(top, label):
            top["rejected"] = "name-only fragment: %r vs %s" % (top["ent"]["name"], label)
            return None
        # ambiguity: two different entities nearly tied with no corroborating evidence
        runner = next((s for s in scored[1:] if s["ent"]["norm"] != top["ent"]["norm"]), None)
        amb = runner is not None and runner["score"] >= top["score"] - 3 and not top["evidence"]
        s = top["score"]
        if s >= 100 and top["name_score"] >= 88 and not amb:
            conf = "high"
        elif s >= 92 and not amb:
            conf = "medium"
        elif s >= 85:
            conf = "low"
        else:
            return None
        top["confidence"] = conf
        top["conf_num"] = round(min(1.0, s / 115), 2) if not amb else round(min(0.6, s / 115), 2)
        top["ambiguous"] = amb
        return top

    @staticmethod
    def covers(top, label):
        """Uncorroborated match is OK only if the entity name IS the business: it matches the whole domain label
        (suffixes like group/fl/miami trimmed), or the site name it matched has 2+ distinctive words and matches ~exactly."""
        esq = top["ent"]["squash"] or ""
        variants = {label}
        for _ in range(2):
            for v in list(variants):
                for sfx in LABEL_SUFFIXES:
                    if v.endswith(sfx) and len(v) - len(sfx) >= 4: variants.add(v[: -len(sfx)])
        if len(esq) >= 4 and any(fuzz.ratio(v, esq) >= 90 for v in variants):
            return True
        nm = top["why"][5:] if top["why"].startswith("name:") else ""
        distinct = [t for t in norm_name(nm).split() if len(t) > 2 and t not in GENERIC]
        return len(distinct) >= 2 and top["name_score"] >= 95

    # ------------------------------------------------------------------ owner pick
    def owner(self, m, site_people):
        """Pick the most likely owning individual for a matched entity."""
        pers = list(m["persons"])
        # fictitious-name owner that is a company -> use that company's officers
        for p in list(pers):
            if p["ptype"] == "C" and p.get("charter"):
                pers += [dict(q, via=p["raw"]) for q in self.persons(p["charter"])]
        people = [p for p in pers if p["ptype"] == "P" and p["first"] and p["last"]]
        if not people:
            return None
        site = {(p["first"].lower(), p["last"].lower()) for p in site_people}

        def rank(p):
            t = re.sub(r"[^A-Z]", "", (p["role"] or "").upper())
            r = TITLE_RANK.get(t, TITLE_RANK.get(t[:4], 7))
            return (0 if (p["first"].lower(), p["last"].lower()) in site else 1, r)
        people.sort(key=rank)
        best = people[0]
        t = re.sub(r"[^A-Z]", "", (best["role"] or "").upper())
        title = TITLE_NAME.get(t) or TITLE_NAME.get(t[:4]) or ("President" if t.startswith("P") else
                 "Manager" if t.startswith("M") else best["role"])
        return {"first": best["first"], "last": best["last"], "display": best["display"],
                "title": title, "title_code": best["role"],
                "rank": rank(best)[1], "on_site": rank(best)[0] == 0}
