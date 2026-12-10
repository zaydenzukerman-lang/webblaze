"""READ-ONLY day-by-day replay of the REAL sequence.send() (non-dry path) with SMTP, all file writes, Gmail check,
live rank re-pull and pause faked. State carries over in memory from one send day to the next.
Usage: python3 replay_days.py [module_name]   (default 'sequence'; pass 'sequence_old' to replay the backup)"""
import sys, os, json, hashlib, time, glob, datetime as DT, collections
os.environ["SEO_CACHE_READONLY"] = "1"
D = os.path.expanduser("~/webblaze/prospecting"); sys.path.insert(0, D); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); os.chdir(D)
watch = [f for f in glob.glob("**/*.json", recursive=True) if "backups" not in f] + ["sequence.py"]
md5 = lambda: {f: hashlib.md5(open(f, "rb").read()).hexdigest() for f in watch if os.path.exists(f)}
before = md5()
modname = sys.argv[1] if len(sys.argv) > 1 else "sequence"
import types
if modname == "sequence":
    S = __import__(modname)
else:   # backup copy: exec it AS IF it lived in prospecting/ so its HERE/DB/PAUSE paths are the real (read-only) ones
    S = types.ModuleType("sequence_old"); S.__file__ = os.path.join(D, "sequence.py"); sys.modules["sequence_old"] = S
    exec(compile(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "%s.py" % modname)).read(), S.__file__, "exec"), S.__dict__)
CLOCK = [DT.datetime(2026, 12, 10, 9, 30)]
class FakeDT(DT.datetime):
    @classmethod
    def now(cls, tz=None): return CLOCK[0]
S.datetime = FakeDT
_st = time.strftime
S.time.strftime = lambda f, t=None: CLOCK[0].strftime(f) if t is None else _st(f, t)
S.time.sleep = lambda s: None
OVER = {}
_jl = S.jload
S.jload = lambda p, d=None: json.loads(json.dumps(OVER[p])) if p in OVER else _jl(p, d)
S.jsave = lambda p, o: OVER.__setitem__(p, json.loads(json.dumps(o)))
S.check = lambda db=None, save=True: None
S.bounce_pause = lambda db: ""
S.build_approve = lambda db: None
S.recheck_rank = lambda x, dry=False: True
S.gate_log = lambda *a: None
LOGS = []; S.log = lambda m: LOGS.append((CLOCK[0].date(), m))
S.to_call_list = lambda L, why: None
class FakeSMTP:
    def __init__(self, *a): pass
    def login(self, *a): pass
    def quit(self): pass
S.smtplib.SMTP_SSL = FakeSMTP
SENT = []
def fake_send_one(x, step, smtp, to=None):
    SENT.append((CLOCK[0].date(), step, x["domain"]))
    return dict(n=step, sent_at=S.now(), message_id="<sim>", subject="sim", to=x["to"])
S.send_one = fake_send_one

NDAYS = int(os.environ.get("NDAYS", "9"))
days = [DT.date(2026, 12, 10) + DT.timedelta(days=i) for i in range(NDAYS)]
days = [d for d in days if d.weekday() < 5]
sendday_idx = {d: i for i, d in enumerate(days)}
for d in days:
    CLOCK[0] = DT.datetime(d.year, d.month, d.day, 9, 30)
    S.send(False)
# per-day summary + follow-up slip (in SEND days) from the moment each follow-up first became due
db = OVER.get(S.DB) or _jl(S.DB, [])
per = collections.OrderedDict((d, [0, 0]) for d in days)
slips = []
for d, step, dom in SENT:
    per[d][0 if step == 0 else 1] += 1
for x in db:
    st = x["steps"]
    if not st: continue
    t0 = DT.datetime.fromisoformat(st[0]["sent_at"])
    for s in st[1:]:
        sd = DT.date.fromisoformat(s["sent_at"][:10])
        if sd < days[0]: continue
        due = (t0 + DT.timedelta(days=S.STEP_DAYS[s["n"]])).date()
        first_send_day = next(dd for dd in days + [sd] if dd >= due)
        slips.append((sendday_idx.get(sd, 99) - sendday_idx.get(first_send_day, 99), x["domain"], s["n"], str(due), str(sd)))
# follow-ups still waiting after the last day
now = DT.datetime.combine(days[-1], DT.time(9, 30))
waiting = [(x["domain"], len(x["steps"])) for x in db if x["status"] == "sent" and not x.get("no_followup")
           and len(x["steps"]) in S.STEP_DAYS and now >= DT.datetime.fromisoformat(x["steps"][0]["sent_at"]) + DT.timedelta(days=S.STEP_DAYS[len(x["steps"])])]
print("module:", modname, "| TOTAL_CAP =", getattr(S, "TOTAL_CAP", None), "| NEW_CAP =", getattr(S, "NEW_CAP", None))
for d, (n0, nf) in per.items(): print("%s %s  new %d + follow-ups %d = %d" % (d, d.strftime("%a"), n0, nf, n0 + nf))
print("follow-up slip (send days): ", dict(collections.Counter(s[0] for s in slips)))
for s in sorted(slips, reverse=True)[:6]: print("   ", s)
print("still waiting after", days[-1], ":", len(waiting), waiting[:6])
after = md5(); print("files unchanged:", before == after, [f for f in after if before.get(f) != after[f]])
