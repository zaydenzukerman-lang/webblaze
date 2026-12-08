"""Shared paths, name normalization and tiny helpers for the owner finder."""
import json, os, re, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
PROSPECTING = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
SUNBIZ_DIR = os.path.join(DATA, "sunbiz")
DB = os.path.join(DATA, "sunbiz.db")
SITE_CACHE = os.path.join(DATA, "site_cache")      # one JSON per domain
SMTP_CACHE = os.path.join(DATA, "smtp_cache.json")
STATUS_CACHE = os.path.join(DATA, "campaign_status.json")
LOG = os.path.join(DATA, "run.log")

for d in (DATA, SUNBIZ_DIR, SITE_CACHE):
    os.makedirs(d, exist_ok=True)

# South Florida = Miami-Dade, Broward, Palm Beach, Monroe. USPS 3-digit prefixes 330-334 cover all four
# (plus a sliver of Martin/St. Lucie at 3345x/3349x which is harmless to keep).
SOFLA_ZIP3 = ("330", "331", "332", "333", "334")


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


# ---------- business-name normalization ----------
# Legal suffixes and filler that never help identify a company.
SUFFIXES = {
    "llc", "l", "c", "lc", "llp", "lp", "pllc", "plc", "pa", "p", "a", "pc", "inc", "incorporated", "corp",
    "corporation", "co", "company", "ltd", "limited", "the", "of", "and", "dba", "fl", "florida", "usa", "us",
    "group", "services", "service", "enterprises", "enterprise", "holdings", "international", "intl",
}
# Words that are common in our niches: they still count, but are weighted less than distinctive words.
GENERIC = {
    "roofing", "roof", "roofers", "plumbing", "plumber", "plumbers", "hvac", "air", "conditioning", "ac", "cooling",
    "heating", "auto", "repair", "body", "shop", "electric", "electrical", "electrician", "landscaping", "landscape",
    "lawn", "pest", "control", "cabinets", "cabinet", "flooring", "floors", "floor", "pool", "pools", "garage",
    "door", "doors", "appliance", "tree", "fence", "fencing", "concrete", "painting", "painters", "paint", "tile",
    "glass", "cleaners", "cleaning", "dry", "print", "printing", "tax", "taxes", "bookkeeping", "accounting",
    "insurance", "agency", "law", "firm", "attorney", "attorneys", "lawyers", "legal", "dental", "dentistry",
    "chiropractic", "chiro", "florist", "flowers", "jewelry", "jewelers", "pet", "grooming", "catering", "towing",
    "pressure", "washing", "handyman", "window", "windows", "irrigation", "paving", "moving", "movers", "marble",
    "granite", "awning", "awnings", "screen", "enclosures", "construction", "contractors", "contractor", "solutions",
    "systems", "miami", "south", "fort", "lauderdale", "boca", "raton", "palm", "beach", "broward", "dade", "west",
    "north", "east", "coral", "springs", "gables", "doral", "hialeah", "pros", "pro", "experts", "best", "quality",
    "professional", "home", "homes", "center", "care", "clinic", "office", "family", "new", "general", "inc",
    "sign", "signs", "welding", "machine", "locksmith", "upholstery", "immigration", "chiropractor", "dentist",
}


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_name(s):
    """'A&B Roofing, L.L.C.' -> 'a b roofing' (lowercase, no punctuation, no legal suffixes)."""
    s = strip_accents(s or "").lower().replace("&", " and ").replace("'", "")
    s = re.sub(r"\bl\.?\s?l\.?\s?c\.?", " llc ", s)
    s = re.sub(r"\bp\.?\s?a\.?(?=\s|$)", " pa ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    toks = [t for t in s.split() if t not in SUFFIXES]
    return " ".join(toks)


def tokens(s):
    return [t for t in norm_name(s).split() if len(t) > 1]


def domain_label(domain):
    """'www.abc-roofing-fl.com' -> 'abcroofingfl' (second-level label, no punctuation)."""
    d = (domain or "").lower().removeprefix("www.")
    return re.sub(r"[^a-z0-9]", "", d.split(".")[0])


def mask_email(e):
    if not e or "@" not in e:
        return e
    u, d = e.split("@", 1)
    return (u[0] + "***@" + d) if u else "***@" + d
