"""Greeting + recipient rules for cold first emails (head 1210-034638-95a1, decision A+B). A wrong name is worse than 'Hi,'.
(A) An owner name found by ownerfinder greets only when it is in the address we write to, or it is a strong registry match:
    conf >= 0.8 AND (confirmed on their site too, OR Sunbiz-only with an EXACT (100) business-name match + same zip/street,
    no likely typo, no first/last swap). If the address itself is a first name that isn't the owner's, (B) wins.
    12-10 hand-check: 'Hi Wiliam,' (Sunbiz typo of William) and 'Hi Mario,' (PROS Miami, sister-location LLC via a weak
    domain match) were wrong at the plain conf >= 0.8 bar; round 2: 'Hi Ohayon,' to ben@ (swapped), Little Royals and
    Sherlock (Sunbiz name 96 = a different business).
(C) Website track: (A) OR the name is on their own site (site_greet_ok). Last names inside the business name/domain
    never count as 'in the address' (head 1210-061010-c5aa).
(B) No usable owner name: greet the address owner when the local-part is a plain first name (robert@, karen.smith@).
Role inboxes like recruiting@/records@/billing@ are never chosen as a new recipient."""
import os, re, sqlite3
HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {l.strip().lower() for l in open("/usr/share/dict/propernames") if l.strip()}
AMBIG = {"art", "bill", "will", "mark", "rich", "sunny", "page", "max", "ray", "case", "carol", "april", "june", "may",
         "grant", "chase", "hope", "joy", "faith", "rose", "dawn", "summer", "frank", "earl", "don", "guy", "royal", "son",
         "marine", "lance", "price", "miles", "glen", "dale", "dean", "gay", "kit", "pat", "sky", "king", "lee", "young",
         "sharon", "jean", "christian", "angel", "star", "bob"}
GENERIC = {"info", "office", "admin", "contact", "team", "hello", "sales", "mail", "service", "support", "help"}
BLOCK_ROLE = re.compile(r"(recruit\w*|records?|careers?|jobs?|hr|humanresources|billing|accounts?|accounting|payroll|"
                        r"no-?reply|do-?not-?reply|tickets?|support-?tickets?|helpdesk)\d*")
BLOCK_ROLE_IN = re.compile(r"recruit|records|careers|billing|payroll|noreply|donotreply|tickets")   # flvrcrecords@
EMAIL_RE = re.compile(r"[a-z0-9](?:[a-z0-9._%+-]{0,62}[a-z0-9_+-])?@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_FN = None


def blocked_role(addr):
    loc = (addr or "").split("@")[0].lower()
    return bool(BLOCK_ROLE.fullmatch(loc) or BLOCK_ROLE_IN.search(loc))


def local_first(to):
    """(B) 'Robert' for robert@ / robert.smith@ when the first token is a real first name; '' otherwise."""
    local = (to or "").split("@")[0].lower()
    if not re.fullmatch(r"[a-z]+([._-][a-z]+)?", local): return ""
    t = re.split(r"[._-]", local)[0]
    return t.title() if len(t) >= 3 and t in NAMES and t not in AMBIG and t not in GENERIC else ""


def biz_words(o, domain=""):
    """Letters of the business name(s) + domain label: 'thomasairconditioning...' (head 1210-061010-c5aa)."""
    o = o or {}; parts = [o.get("business"), o.get("sunbiz_name"), (domain or o.get("domain") or "").split(".")[0]]
    return re.sub(r"[^a-z]", "", " ".join(p or "" for p in parts).lower())


def name_in_local(first, last, to, biz=""):
    """The owner's name is in the address. A LAST name that is also in the business name/domain doesn't count:
    thomasairconditioninginc@ names the company, not Krisna Thomas (head 1210-061010-c5aa). Initial + last (bcristal@
    at cristallawgroup.com) is still the owner's own address."""
    loc = re.sub(r"[^a-z]", "", (to or "").split("@")[0].lower()); f, l = (first or "").lower(), (last or "").lower()
    own = bool(f) and loc in (f[0] + l, l + f[0])
    return bool(loc) and ((len(f) >= 3 and f in loc) or (len(l) >= 4 and l in loc and (l not in (biz or "") or own)))


def likely_typo(first):
    """'Wiliam' (26 filings) next to 'William' (12,866): one edit from a name 20x+ more common in the Sunbiz officer list."""
    global _FN
    if _FN is None:
        try: _FN = dict(sqlite3.connect(os.path.join(HERE, "..", "ownerfinder", "data", "sunbiz.db")).execute("select name, n from firstname"))
        except Exception: _FN = {}
    w = (first or "").upper(); n = _FN.get(w, 0); A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"; s = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    near = {a + b[1:] for a, b in s if b} | {a + b[1] + b[0] + b[2:] for a, b in s if len(b) > 1} | \
           {a + c + b[1:] for a, b in s if b for c in A} | {a + c + b for a, b in s for c in A}
    return any(_FN.get(e, 0) >= max(500, 20 * max(n, 1)) for e in near - {w})


def swapped(first, last):
    """Registry lists 'Ohayon Ben' for Ben Ohayon: first is not a known first name, last is a common one."""
    likely_typo("x"); return _FN.get((first or "").upper(), 0) < 20 and _FN.get((last or "").upper(), 0) >= 200


def owner_greet_ok(o, to, domain=""):
    """(A) True = the owner's first name may greet this address."""
    o = o or {}; f = (o.get("owner_first") or "").strip()
    if not f: return False
    if name_in_local(f, o.get("owner_last"), to, biz_words(o, domain)): return True
    if (o.get("match_confidence") or 0) < 0.8: return False
    if local_first(to): return False          # ben@ with owner 'Ohayon Ben': the address names its reader -> (B) greets them
    if swapped(f, o.get("owner_last")): return False
    if o.get("source") == "both": return True
    ev = o.get("match_evidence") or ""       # 12-10 round 2: 'Sherlock Homes Inspection Group' (96, no address) = a different company
    return (o.get("source") == "sunbiz" and bool(re.match(r"name:.* 100 \+.*(zip|street)", ev)) and not likely_typo(f))


def name_on_site(o):
    """ownerfinder read the owner's name off the business's own site (source website/both)."""
    return bool((o or {}).get("owner_first")) and (o or {}).get("source") in ("website", "both")


def site_greet_ok(o, to, domain=""):
    """Website track (head 1210-061010-c5aa): greet the owner by name only if rule (A) passes OR the name is printed on
    their own site. A registry-only name ('Hi Jorge,' from a 97 match to K P Roofing Masters LLC) -> 'Hi,'.
    An address that is someone else's first name (tatiana@) never gets the site owner's name."""
    return owner_greet_ok(o, to, domain) or (name_on_site(o) and not local_first(to))


def better_to(o, old, domain, site, role_re):
    """A new recipient only if it is the OWNER's own address, printed on their site, on their domain, replacing a role
    inbox or bare initials (info@ -> jsloto@). Else ''."""
    o = o or {}; best = (o.get("best_email") or "").strip().lower()
    if not best or best == (old or "").lower() or not EMAIL_RE.fullmatch(best) or best not in site: return ""
    if best.split("@")[1] != (domain or "").lower().removeprefix("www.") or blocked_role(best): return ""
    if not name_in_local(o.get("owner_first"), o.get("owner_last"), best): return ""
    ol = (old or "").split("@")[0].lower()
    return best if (role_re.fullmatch(ol) or len(re.sub(r"[^a-z]", "", ol)) <= 3) else ""
