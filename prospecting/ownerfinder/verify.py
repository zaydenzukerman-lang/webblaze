"""
Stages 4+5 — owner email candidates + gentle SMTP RCPT verification (never sends mail).

Per domain: MX lookup -> ONE connection to the best MX -> EHLO -> MAIL FROM:<> -> RCPT a random
nonexistent address (catch-all probe) -> RCPT each candidate -> QUIT. Never DATA.

Gentleness (this runs from a residential IP):
  * one connection per MX host at a time (domains processed sequentially)
  * global pace: at least SMTP_GAP seconds between domains
  * per MX *provider* circuit breaker: 421/4xx-throttle or 5xx policy/blocklist answers on connect/MAIL
    -> that provider is skipped for the rest of the run (results 'unknown')
  * timeouts -> 'unknown' (Microsoft 365 MX commonly times out on port 25 from consumer ISPs)
Results cached per email in data/smtp_cache.json (30 days).
"""
import random, re, smtplib, socket, string, time
import dns.resolver
from common import SMTP_CACHE, load_json, save_json, log

SMTP_GAP = 2.0
TIMEOUT = 12
EHLO_NAME = "verify.webblaze.io"
MAIL_FROM = ""          # null sender, as used for bounces/DSNs
CACHE_DAYS = 30
ROLE = re.compile(r"^(info|office|contact|admin|appointments?|sales|service|services|hello|support|team|help|mail|"
                  r"frontdesk|reception|inquir(y|ies)|bookings?|schedul(e|ing)|estimates?|quotes?|billing|"
                  r"accounting|accounts|orders|customerservice|cs|general|staff|marketing|dispatch|operations|"
                  r"office\d*|webmaster|postmaster|noreply|no-reply|careers|jobs|hr|intake|legal|law|events|"
                  r"privacy|abuse|security|press|media|news|newsletter|donations?|admissions)$")


def candidates(first, last, domain):
    f, l = re.sub(r"[^a-z]", "", first.lower()), re.sub(r"[^a-z]", "", last.lower())
    if not f or not l:
        return []
    pats = [f, f + "." + l, f + l, f[0] + l, f[0] + "." + l, f + l[0], l, f + "_" + l]
    out = []
    for p in pats:
        e = p + "@" + domain
        if e not in out:
            out.append(e)
    return out


def personal_site_emails(site_emails, first, last):
    """Site emails that belong to this person (by name) or look personal (not a role account)."""
    f, l = (first or "").lower(), (last or "").lower()
    mine, other = [], []
    for e in site_emails:
        loc = e.split("@")[0]
        if ROLE.match(loc):
            continue
        if f and l and (loc in (f, f + "." + l, f + l, f[0] + l, f[0] + "." + l, f + l[0], l, f + "_" + l)
                        or (len(f) > 2 and loc.startswith(f)) or (len(l) > 3 and l in loc)):
            mine.append(e)
        else:
            other.append(e)
    return mine, other


def pattern_of(email, first, last):
    loc = email.split("@")[0]
    f, l = first.lower(), last.lower()
    for name, v in (("first", f), ("first.last", f + "." + l), ("firstlast", f + l), ("flast", f[0] + l),
                    ("f.last", f[0] + "." + l), ("firstl", f + l[0]), ("last", l), ("first_last", f + "_" + l)):
        if loc == v:
            return name
    return None


class Verifier:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.cache = load_json(SMTP_CACHE, {})
        self.blocked = {}          # provider -> reason
        self.last = 0.0
        self.stats = {"sessions": 0, "rcpts": 0}

    def save(self):
        save_json(SMTP_CACHE, self.cache)

    @staticmethod
    def mx(domain):
        try:
            ans = dns.resolver.resolve(domain, "MX", lifetime=8)
            return [str(r.exchange).rstrip(".").lower() for r in sorted(ans, key=lambda r: r.preference)
                    if str(r.exchange).rstrip(".")]
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except Exception:
            # 12-17 Garbo: timeout / SERVFAIL / our own DNS blip = UNKNOWN, not "no MX". It used to cache every guess
            # as invalid for 30 days (19 of 73 'no MX' domains had a real MX, e.g. roofing-masters.com on 12-12).
            return None

    @staticmethod
    def provider(host):
        for key, name in (("google.com", "google"), ("googlemail", "google"), ("outlook.com", "microsoft"),
                          ("protection.outlook", "microsoft"), ("secureserver.net", "godaddy"),
                          ("zoho", "zoho"), ("pphosted", "proofpoint"), ("mimecast", "mimecast"),
                          ("yahoodns", "yahoo"), ("icloud", "apple"), ("emailsrvr", "rackspace"),
                          ("barracuda", "barracuda"), ("ionos", "ionos"), ("titan.email", "titan")):
            if key in host:
                return name
        return ".".join(host.split(".")[-2:])

    def check_domain(self, domain, emails):
        """Return {email: status}, status in valid/invalid/catchall/unknown, plus domain-level info."""
        now = time.time()
        res, todo = {}, []
        for e in emails:
            c = self.cache.get(e)
            if c and now - c["t"] < CACHE_DAYS * 86400:
                res[e] = c["s"]
            else:
                todo.append(e)
        info = {"mx": None, "provider": None, "catchall": None, "note": ""}
        dc = self.cache.get("@" + domain)
        if dc:
            info.update(dc.get("info", {}))
        if not todo:
            return res, info
        mxs = self.mx(domain)
        if mxs is None:
            for e in todo:
                res[e] = "unknown"
            info["note"] = "MX lookup failed (DNS), not cached"
            return res, info
        if not mxs:
            for e in todo:
                res[e] = "invalid"; self.cache[e] = {"s": "invalid", "t": now, "why": "no MX"}
            info["note"] = "no MX"
            return res, info
        host = mxs[0]
        prov = self.provider(host)
        info.update(mx=host, provider=prov)
        if not self.enabled or prov in self.blocked:
            for e in todo:
                res[e] = "unknown"
            info["note"] = "skipped (%s)" % (self.blocked.get(prov) or "smtp disabled")
            return res, info
        wait = self.last + SMTP_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        self.last = time.time()
        statuses, catchall, note = self._session(host, prov, domain, todo)
        self.last = time.time()
        info.update(catchall=catchall, note=note)
        for e in todo:
            s = statuses.get(e, "unknown")
            if s == "valid" and catchall:
                s = "catchall"
            res[e] = s
            if s != "unknown":
                self.cache[e] = {"s": s, "t": now}
        if catchall is not None:
            self.cache["@" + domain] = {"t": now, "info": info}
        return res, info

    def _session(self, host, prov, domain, emails):
        out = {}
        try:
            s = smtplib.SMTP(timeout=TIMEOUT)
            code, msg = s.connect(host, 25)
            self.stats["sessions"] += 1
            if code != 220:
                self._trip(prov, code, msg); return out, None, "connect %s" % code
            code, msg = s.ehlo(EHLO_NAME)
            if code != 250:
                code, msg = s.helo(EHLO_NAME)
            code, msg = s.mail(MAIL_FROM)
            if code != 250:
                self._trip(prov, code, msg); s.quit(); return out, None, "MAIL %s" % code
            probe = "zq" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(12)) + "@" + domain
            pc, pm = s.rcpt(probe)
            self.stats["rcpts"] += 1
            if pc in (421, 450, 451, 452) or (pc >= 500 and self._policy(pm) and not self._nouser(pm)):
                self._trip(prov, pc, pm); s.quit(); return out, None, "probe %s" % pc
            catchall = pc in (250, 251)
            for e in emails:
                c, m = s.rcpt(e)
                self.stats["rcpts"] += 1
                if c in (250, 251):
                    out[e] = "valid"
                elif c >= 500 and (self._nouser(m) or not self._policy(m)):
                    out[e] = "invalid"
                else:
                    out[e] = "unknown"
                    if c in (421, 450, 451, 452) or self._policy(m):
                        self._trip(prov, c, m); break
            try:
                s.quit()
            except Exception:
                pass
            return out, catchall, ""
        except (socket.timeout, TimeoutError):
            return out, None, "timeout"
        except (smtplib.SMTPServerDisconnected, ConnectionRefusedError, OSError, smtplib.SMTPException) as ex:
            return out, None, "error %s" % type(ex).__name__

    @staticmethod
    def _nouser(msg):
        m = (msg or b"").decode("utf-8", "ignore").lower() if isinstance(msg, bytes) else str(msg).lower()
        return any(k in m for k in ("5.1.1", "5.1.0", "user unknown", "unknown user", "does not exist", "no such user",
                                    "not found", "invalid recipient", "recipient not found", "mailbox unavailable",
                                    "no mailbox", "unknown recipient", "address rejected"))

    @staticmethod
    def _policy(msg):
        m = (msg or b"").decode("utf-8", "ignore").lower() if isinstance(msg, bytes) else str(msg).lower()
        return any(k in m for k in ("spamhaus", "blocked", "blacklist", "blocklist", "policy", "reputation",
                                    "rbl", "dnsbl", "not allowed", "denied", "access denied", "client host",
                                    "rate limit", "too many", "try again later", "pbl", "dynamic", "residential"))

    def _trip(self, prov, code, msg):
        m = (msg or b"").decode("utf-8", "ignore")[:120] if isinstance(msg, bytes) else str(msg)[:120]
        if prov not in self.blocked:
            self.blocked[prov] = "%s %s" % (code, m)
            log("smtp: circuit breaker tripped for %s: %s %s" % (prov, code, m))
