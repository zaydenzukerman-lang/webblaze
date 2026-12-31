#!/usr/bin/env python3
"""
WebBlaze Closer — auto-triages the Instantly unibox for the outreach campaign.

- NEGATIVE ("no / remove me / stop / not interested")  -> delete lead from campaign + blocklist (never contacted again)
- POSITIVE ("yes / interested / how much / send it")    -> logged to HOT-LEADS.txt with the reply-stage pitch ready
- AUTO-REPLY / BOT (out-of-office, intercom, etc.)       -> ignored
- AMBIGUOUS                                              -> logged to REVIEW.txt for a human to read

Runs statelessly-safe: remembers what it already processed in .closer_seen.json so it never double-acts.
Usage:  python3 closer.py         (one pass)
Cron:   */30 * * * *  (every 30 min) — see install note at bottom.
"""
import json, os, re, time, hashlib, urllib.request, urllib.error
import subprocess as _sp

HERE = os.path.dirname(os.path.abspath(__file__))
KEY  = open(os.path.expanduser("~/.instantly-key")).read().strip()
CID  = "5da84137-14a1-49ca-bd7e-b70c74132501"   # WebBlaze Miami Outreach
CIDS = [CID, "c8265542-8e61-4a4e-9c8a-7bfef06d93fc"]   # + WebBlaze SEO - Google Maps rank (2026-10-27)
UA   = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
SEEN = os.path.join(HERE, ".closer_seen.json")
HOT  = os.path.join(HERE, "HOT-LEADS.txt")
REV  = os.path.join(HERE, "REVIEW.txt")
LOG  = os.path.join(HERE, "closer.log")

def api(path, method="GET", body=None, json_body=True):
    headers = {"Authorization": "Bearer " + KEY, "User-Agent": UA}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"; data = json.dumps(body).encode()
    req = urllib.request.Request("https://api.instantly.ai/api/v2/" + path, data=data, method=method, headers=headers)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read() or b"{}"), None
    except urllib.error.HTTPError as e:
        return None, (e.code, e.read().decode()[:160])

def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")

# ---- classification ----
NEG = ["opt out","opt-out","optout","don't email","dont email","do not email","don't contact","dont contact","never email","lose my email","delete my email","stop messaging","leave me alone","unsubscribe","remove us","remove me","remove my","take us off","take me off","stop emailing",
       "stop contacting","not interested","no thank","no thanks","we are all set","we're all set",
       "do not contact","do not email","please stop","not looking","already have a","no soliciting",
       "no solicitations","leave us alone","not needed","we're good","we are good","thanks but no","but no thanks",
       "just launched a new","not at this time","keep your information on file","which broker","purchasing the data",
       "how did you get my","how did you get this","stop sending",
       "i am all set","i'm all set","im all set","i'm ok,","im ok,","i'm ok.","im ok.","i'm good,","im good,","no need","we're covered","not for us",
       "dont follow up","don't follow up","happy with our current","happy with our set up","happy with our setup"]
POS = ["interested","yes please","i'd be interested","i would be interested","tell me more","how much",
       "what would it cost","what's the cost","sounds good","let's do","let us do","please build","go ahead",
       "send me","i'd like","i would like","would like to see","let's talk","lets talk","give me a call",
       "call me","set up a call","yes i","yes, i","sure thing","sure, send","sure, let","that would be great","love to see","yes, we can","yes we can",
       "we can talk","can talk about","let's talk","lets talk","how much do you charge","how much is","what do you charge","send me",
       # 2026-11-19: buying-signal QUESTIONS (Dexa Glass "explain your process and pricing" got misfiled as auto
       # because it opened "Thanks for reaching out"; Sherry Jones "And how would you do that?" matched nothing).
       "pricing","your price","your rates","your fees","what does it cost","cost?","your process","explain your",
       "how would you","how do you do","how does it work","how does that work","before scheduling","schedule a call",
       "what's involved","what is involved","more info","more information","details",
       "show me","let's see","lets see","happy to see","like to see"]
# Definite automation — checked BEFORE positive (OOO replies often contain polite/positive-sounding words)
AUTO_STRONG = ["automatic reply","auto reply","auto-reply","autoreply","out of office","out of the office",
        "on vacation","maternity leave","currently away","away from the office","away until","on leave",
        "annual leave","undeliverable","delivery status notification","mailer-daemon","do not reply",
        "this is an automated","automated response","automatic response","paternity leave",
        "thank you for contacting","thank you for choosing","we received your message","we've received your message","regular office hours","messages received outside","thanks for emailing","we have received your","we will respond to your email","respond to your email within",
        "has been received and is being reviewed","your request (","type your reply above this line","reply above this line",
        "i am currently checking and responding","within one business day","within 24 hours",
        "no longer with","please send all e-mails to","please send all emails to",
        "this inbox is not closely monitored",
        # redirect bots (2026-11-23 AOS Center intake chat): "send business proposals to X"
        "this chat is dedicated to","if you have a business proposal","business proposal or partnership inquiry",
        "please email your information to","this inbox is dedicated to","this mailbox is dedicated to"]
# Soft bot phrases — checked AFTER positive (so a real "yes, thanks for reaching out" still counts)
AUTO_SOFT = ["thank you for contacting","thanks for reaching out","thanks for contacting","we will get back",
        "thank you for reaching out","thank you for emailing","we appreciate you contacting","get back in touch with you soon",
        "someone will reach out","we'll get back to you","will get back to you as soon"]
AUTO_DOMAINS = ["intercom-mail.com","intercom.io","mailer-daemon","postmaster","noreply","no-reply"]

STANDALONE_POS = {"sure","yes","yes!","sure!","ok","okay","yep","yeah","please","interested","definitely","absolutely"}
STANDALONE_NEG = {"stop","no","unsubscribe","remove","pass","nope","no.","stop.","remove.","unsubscribe."}

# 12-30 (Mimir's find): "Yes, no problem", "No worries, send me the invoice", "Can you stop by?" all came back negative, and a
# negative puts the business on the do-not-email list. "stop by/in/over" is a visit, not an opt-out.
VISIT = re.compile(r"\bstop(ping)? (by|in|over)\b(?!-)(?! (the )?(future|removing|deleting|taking|e-?mail|call|contact|text|messag|send))")   # (?!-) = "stop over-emailing us" is an opt-out
# 12-30 (Mimir 71a2): opt-outs that need a pattern, not a fixed phrase. "Don't reach out until January", "Will I lose my number?" and "we do not solicit" (footers) stay out.
NEG_RE = re.compile(r"(?:^|[.,!?;:]\s*|\b(?:please|just|and|now) )lose (my|our|this) (phone |cell )?(number|info|contact)"
                    r"|(?<!\byou )(?<!\bwe )(?<!\bi )\b(don'?t|do not|never|stop) (ever )?reach(ing)? out( to (me|us))?( again| any ?more| ever|[.!]|$)"
                    r"|(?<!we )\b(do not|don'?t) solicit\b"
                    # 12-31 (Mimir's list 4): "Yes I want off this list", "Interested in you leaving me alone", "Cease and desist"
                    r"|\b(want|get|like|need)( (me|us))?( to (be|get))? off (of )?(this|your|the) ((e-?mail|mailing|contact) )?list\b"
                    r"|\bleaving (me|us) alone\b|^(please )?cease (and|&) desist\b", re.M)
# 12-31 (Mimir's list 4): a flat refusal as the whole first sentence. "Absolutely not" came back POSITIVE (short reply with "absolutely").
# "Absolutely not a problem" / "Not a chance I can today" run on, so they don't match and go the normal way.
REFUSE = re.compile(r"((absolutely|definitely|certainly) not|nah|not a chance)( thanks| thank you)?\s*([.,!;-]|$)")
# "we're good with moving forward" / "we're good to go" is a yes (real client words, 09-25), not "we're good" = no thanks.
GOOD_YES = re.compile(r"\b(we're|we are|i'm|im) good,? (to (go|proceed|start|move)|with (moving|going|that|this|it)\b)"
                      r"|\bno (thanks|thank you) (needed|necessary)(?=\s*([.,!;-]|$))")   # "No thanks needed, just send the invoice"
# Friendly signs in a reply that only matched the short-word rules -> "ambiguous", a person reads it (follow-ups stop either way).
SOFT = re.compile(r"\?|\b(no (problem|worries|rush|hurry|issue|idea|question|website|site|link|attachment|preview|picture|photo|image)s?"
                  r"|no hay problema|claro|visit|go ahead|yes|yep|yeah|sure|call me|send (it|me|the|over)"
                  # 12-31 (Mimir's list 3): "Nope, looks good, send the invoice" / "No, call the office instead" / "No, mornings are better".
                  # "Ours looks good" / "our site is fine" is a real no, so praise only counts right after the "no".
                  r"|((?<=no[,.!] )|(?<=nope[,.!] ))(looks (good|great|amazing|awesome|perfect|fine)|love it)"
                  r"|(call|text|try|ask|ask for|talk to|speak to|speak with) (?!(some|any|no)(one|body)|around)(the|our|my|him|her|them|us|for)"
                  r"|remove (the|that|those|these|old)(?!.*\b(e-?mails?|address|list|contact)\b)"
                  r"|((mon|tues|wednes|thurs|fri|satur|sun)days?|mornings?|afternoons?|evenings?|weekends?|weekdays?|tomorrow|(next|this) week|noon|\d{1,2}(:\d\d)? ?[ap]m)"
                  r" ((is|are|would be) (better|best|good|great|fine|ok|okay|easier|perfect)|works?)"
                  # 12-31 (list 4): "No, use this number instead" / "No, afternoon please" / "No changes, publish it"
                  r"|(?<!not )(?<!don't )(?<!dont )use (this|that|my|our|his|her|the) (other |new |office |cell |direct )?(number|cell|phone|e-?mail|address)|(?<!not )(?<!don't )(?<!dont )publish (it|this|that|the)"
                  r"|((?<=no[,.!] )|(?<=nope[,.!] ))((in )?the |this )?((mon|tues|wednes|thurs|fri|satur|sun)day|morning|afternoon|evening|tomorrow|next week)s? (please|instead)"
                  r"|pass (it|this|that) (on|along|to|over))\b")
# ...but these always stay an opt-out, whatever else the short reply says ("Can you stop?", "No, don't call me").
HARD_NEG = re.compile(r"\b(stop|unsubscribe)\b|\b(don'?t|do not|never|quit|no more) (ever )?(e-?mail|call|send|contact|text|write|messag)")

def strip_quote(text, strict=False):
    """Return only the NEW reply text, cutting off the quoted original message.
    strict=True: if everything was stripped, return "" instead of falling back to the full
    text (the fallback is right for classify -- never silently drop a reply -- but wrong for
    praise-matching, where full text includes OUR quoted email; see 11-13 Fajardo misfile)."""
    if not text: return ""
    # HTML replies often arrive as ONE line -- normalize breaks to newlines so the
    # line-based quote detection below actually gets lines (11-13 Fajardo misfile).
    import html as _html
    text = _html.unescape(re.sub(r"(?i)<\s*br\s*/?\s*>|</\s*(p|div|blockquote)\s*>", "\n", text))
    out = []
    for ln in text.replace("\r", "").split("\n"):
        low = ln.strip().lower()
        if (low.startswith(">") or low.startswith("from:") or low.startswith("sent:")
            or low.startswith("to:") or low.startswith("subject:")
            or "-----original message" in low or "wrote:" in low
            or low.startswith("on ") and "wrote" in low
            or ("get outlook" in low) or low.startswith("date:")
            or (len(low) >= 8 and set(low) <= set("_-–—= "))          # underscore/dash separator line
            or "@meetwebblaze" in low or "@nowwebblaze" in low or "@getwebblaze" in low
            or "@appwebblaze" in low or "@hubwebblaze" in low or "@trywebblaze" in low
            or "@hqwebblaze" in low or "@prowebblaze" in low or "zayden zukerman" in low
            or "<blockquote" in low                                   # start of an HTML-quoted original
            or low.startswith(("de:", "enviado:", "enviado el:", "para:", "asunto:"))   # 12-30: Spanish Outlook quote header
            or "escribió:" in low or "escribio:" in low               # 12-30: Spanish Gmail/iPhone quote header
            or "not interested? just reply" in low                    # 12-30: the sequencer's own opt-out line = quoted us
            or ("email again" in low and "stop" in low)):             # OUR opt-out boilerplate = quoted us
            break
        out.append(ln)
    cleaned = re.sub(r"<[^>]+>", " ", "\n".join(out))                 # drop residual html tags
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    if strict: return cleaned
    return cleaned if cleaned else text.strip()   # fall back to full text if we stripped everything

def classify(sender, subject, text):
    reply = strip_quote(text)                       # classify ONLY the new reply, not the quoted email
    low = GOOD_YES.sub("fine to go", VISIT.sub("visit", reply.lower().replace("\u2019", "'"))).strip()   # iPhones type a curly apostrophe: "don\u2019t email me"
    words = [w.strip(".,!?;:'\"") for w in low.split()]
    subj = subject.lower().strip()
    dom = sender.split("@")[-1].lower() if "@" in sender else sender.lower()
    if any(d in dom for d in AUTO_DOMAINS): return "auto"
    if subj.startswith("automatic reply") or subj.startswith("auto") or subj.startswith("out of office"): return "auto"
    if any(k in low for k in NEG) or NEG_RE.search(low): return "negative"    # explicit opt-out phrase always wins
    # one-word / short opt-outs ("stop", "no", "remove", "no thanks", "not interested")
    short_neg = lambda t: "ambiguous" if SOFT.search(t) and not HARD_NEG.search(t) else "negative"
    if words and len(words) <= 6 and any(w in STANDALONE_NEG for w in words): return short_neg(low)
    # opt-out on the FIRST line, even with a long signature underneath ("Stop\n\nAventura Dental Arts, LLC | ...")
    first = next((ln.strip().lower() for ln in low.replace("\r","").split("\n") if ln.strip()), "")
    fw = [w.strip(".,!?;:'\"") for w in first.split()]
    if fw and (len(fw) <= 4 and any(w in STANDALONE_NEG for w in fw) or fw[0] in ("stop","unsubscribe","remove") and (len(fw) < 2 or fw[1] not in ("by","in","over","into"))): return short_neg(first)
    if REFUSE.match(first): return short_neg(first)
    # one-word yes ("sure", "yes", "ok") on the first line = they want the preview
    if fw and len(fw) <= 3 and any(w in STANDALONE_POS for w in fw) and not any(w in STANDALONE_NEG for w in fw): return "positive"
    if any(k in low for k in AUTO_STRONG): return "auto" # definite OOO/bounce before positive
    # Whole-word match (2026-11-23): "sure," used to fire inside "disclosure," in HIPAA footers -> AOS intake
    # bot redirect got filed as a HOT LEAD. Phrases must start and end on a word boundary.
    if any(re.search(r"(?<![a-z])" + re.escape(k.strip()) + r"(?![a-z])", low) for k in POS): return "positive"
    # Soft bot phrase + a QUESTION = a human asking us something, never auto-ignore it -> human review.
    if any(k in low for k in AUTO_SOFT): return "ambiguous" if "?" in reply else "auto"
    return "ambiguous"

# 2026-11-05 (Hermes): we have ZERO testimonials, so any real praise in a reply matters. These are
# deliberately multi-word (an adjective attached to "looks"/"love"/"work"/"this/it"), not bare
# positive words, so "no thanks, great day" doesn't false-positive and sarcasm like "at least mine
# loads" (no phrase here matches it) doesn't either. Additive only -- never changes the normal
# negative/positive/ambiguous handling, just also tags + logs a candidate quote.
PRAISE_PHRASES = ["looks great", "looks amazing", "looks good", "looks awesome", "love it", "love this",
    "really like it", "really like this", "better than mine", "nice work", "great work", "amazing work",
    "impressive", "that's awesome", "thats awesome", "this is awesome", "wow"]
TESTIMONIALS = os.path.join(HERE, "TESTIMONIALS.txt")


def extract_praise(text):
    """Returns (matched_phrase, the_sentence_it_was_in) or (None, None). Operates on the same
    quote-stripped text classify() uses, so a praise line quoted FROM our own old email never
    counts -- only something the lead actually just wrote."""
    reply = strip_quote(text, strict=True)   # no full-text fallback: quoted-only reply = no praise
    low = reply.lower()
    for phrase in PRAISE_PHRASES:
        if phrase not in low: continue
        parts = re.split(r"(?<=[.!?])\s+|\n+", reply)
        line = next((p.strip() for p in parts if phrase in p.lower()), reply.strip())
        return phrase, line[:300]
    return None, None


def log_testimonial(sender, e, phrase, line):
    biz = ""
    try:
        biz = ((e.get("from_address_json") or [{}])[0].get("name") or "").strip()
    except Exception:
        pass
    if not biz and "@" in sender: biz = sender.split("@")[-1]
    with open(TESTIMONIALS, "a", encoding="utf-8") as f:
        f.write("[%s] %s | %s | matched \"%s\"\n  \"%s\"\n\n" % (
            time.strftime("%Y-%m-%d %H:%M"), sender, biz or "(unknown)", phrase, line))


def load_seen():
    try: return set(json.load(open(SEEN)))
    except Exception: return set()

def save_seen(seen):
    json.dump(sorted(seen), open(SEEN, "w"))

def reply_pitch():
    p = os.path.join(HERE, "campaign-copy", "REPLY-when-interested.txt")
    return open(p, encoding="utf-8").read() if os.path.exists(p) else "(reply-stage pitch template missing)"

def remove_lead(email):
    """delete from campaign + add to blocklist"""
    for cid in CIDS:
        d, _ = api("leads/list", "POST", {"campaign": cid, "search": email, "limit": 5})
        for it in (d.get("items") if d else []):
            if it["email"].lower() == email.lower():
                api("leads/" + it["id"], "DELETE", body=None)   # DELETE, no json body
    api("block-lists-entries", "POST", {"bl_value": email})

# Dais campaigns (founding, civic, agenda trigger, newsroom). Their own auto-reply job (com.dais.replies) is OFF since 11-30.
DAIS_CIDS = {"844dfb52-b74e-41de-b57c-4ee095903889", "78c0dafe-6976-4429-be0b-f49a91020355",
             "47811f8f-3dbb-4cea-8e7c-b6b89ee2a391", "096c7a1e-522b-42ad-9f5c-2dfb6b151a98"}
_LS_KEYS = None
def is_leadstatus_lead(sender):
    """True if the sender's email or (non-freemail) domain appears in LEAD-STATUS.md. Re-read once per run."""
    global _LS_KEYS
    if _LS_KEYS is None:
        try:
            t = open(os.path.join(HERE, "LEAD-STATUS.md"), encoding="utf-8").read().lower()
        except Exception:
            t = ""
        em = {e for e in re.findall(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", t) if "webblaze" not in e.split("@")[1]}
        free = {"gmail.com", "yahoo.com", "aol.com", "hotmail.com", "outlook.com", "icloud.com", "bellsouth.net", "comcast.net"}
        _LS_KEYS = (em, {e.split("@")[1] for e in em} - free)
    s = (sender or "").lower()
    return s in _LS_KEYS[0] or s.split("@")[-1] in _LS_KEYS[1]


def main():
    seen = load_seen()
    items = []
    # 2026-11-30: read ALL received replies, not per-campaign. Lionela Colon's decline was filed by Instantly under an old
    # TEST campaign (it matched our quoted signature's zayden@webblaze.io to a test lead), so a per-campaign pull never saw
    # it and Zayden wasn't told for 4 hours. Two pages of the newest replies, every campaign (or none).
    cur = None
    for _ in range(2):
        d, err = api("emails?email_type=received&limit=100" + ("&starting_after=" + cur if cur else ""))
        if err:
            log("ERROR fetching unibox: %s" % (err,)); break
        items += d.get("items", []) if isinstance(d, dict) else []
        cur = d.get("next_starting_after") if isinstance(d, dict) else None
        if not cur: break
    new_pos = []; new_neg = []; new_amb = []; processed = 0
    for e in items:
        sender  = e.get("from_address_email") or e.get("from_address") or "?"
        subject = e.get("subject") or ""
        bodyobj = e.get("body") or {}
        text    = (bodyobj.get("text") or bodyobj.get("html") or e.get("preview") or "")
        key = e.get("id") or hashlib.md5((sender + subject + str(e.get("timestamp_created",""))).encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key); processed += 1
        kind = classify(sender, subject, text)
        snippet = " ".join(text.split())[:200]
        # 2026-11-30 (head): EVERY human reply from a lead in LEAD-STATUS goes to head with the exact words, whatever the
        # tag (yes, no, maybe). Only clear automation (OOO, auto-acks) is skipped.
        try:
            dais = e.get("campaign_id") in DAIS_CIDS
            if kind != "auto" and (is_leadstatus_lead(sender) or dais):
                words = strip_quote(text, strict=True) or strip_quote(text)
                words = re.sub(r"<[^>]+>", " ", words); words = re.sub(r"[ \t]+", " ", words).strip()
                _sp.Popen(["python3", os.path.expanduser("~/claude-telegram-bot/team.py"), "ask", "head",
                    "AUTO ALERT from closer.py (NOT an order): a %s replied in Instantly. From: %s | Subject: %s | "
                    "Classified: %s | Their exact words:\n%s\n\n(Garbo also gets this and will bring a draft. Nothing is sent without your OK.)"
                    % ("DAIS lead" if dais else "LEAD-STATUS lead", sender, subject, kind.upper(), words[:2000])])
                if dais:   # 2026-11-30: com.dais.replies is OFF (head), so Dais replies come here -> head + Mimir, never auto-answered
                    _sp.Popen(["python3", os.path.expanduser("~/claude-telegram-bot/team.py"), "ask", "support",
                        "AUTO ALERT from closer.py (NOT an order): a DAIS reply came in (auto-answer is OFF). From: %s | Subject: %s | "
                        "Classified: %s | Their exact words:\n%s\n\nHead has it too. Nothing is sent without head's OK." % (sender, subject, kind.upper(), words[:2000])])
                _sp.Popen(["python3", os.path.expanduser("~/claude-telegram-bot/team.py"), "ask", "email",
                    "AUTO ALERT from closer.py (NOT head): LEAD-STATUS lead %s replied (%s). Head has the exact words. DRAFT an answer "
                    "within 30 min and send the draft to head; DO NOT SEND. Their words:\n%s" % (sender, kind.upper(), words[:2000])])
                log("LEAD-STATUS lead replied -> head + Garbo alerted: %s (%s)" % (sender, kind))
        except Exception as ex:
            log("lead-status alert failed for %s: %s" % (sender, ex))
        phrase, praise_line = extract_praise(text)       # additive -- doesn't touch kind/handling below
        if phrase:
            log_testimonial(sender, e, phrase, praise_line)
            log("PRAISE -> TESTIMONIALS.txt: %s (matched \"%s\")" % (sender, phrase))
        if kind == "negative":
            remove_lead(sender)
            lead_addr = (e.get("lead") or "").strip()
            if lead_addr and lead_addr.lower() != sender.lower():   # replied from a forwarding/different address
                remove_lead(lead_addr); log("   also removed the address we originally emailed: %s" % lead_addr)
            new_neg.append(sender)
            log("NEGATIVE -> removed + blocklisted: %s  (\"%s\")" % (sender, snippet[:80]))
        elif kind == "positive":
            new_pos.append((sender, subject, snippet))
            log("POSITIVE -> HOT LEAD: %s  (\"%s\")" % (sender, snippet[:80]))
        elif kind == "ambiguous":
            new_amb.append((sender, subject, snippet))
            log("AMBIGUOUS -> review: %s  (\"%s\")" % (sender, snippet[:80]))
        else:
            log("auto/bot -> ignored: %s" % sender)
    save_seen(seen)

    if new_pos:
        with open(HOT, "a", encoding="utf-8") as f:
            for sender, subject, snip in new_pos:
                f.write("\n" + "="*70 + "\n")
                f.write("HOT LEAD  %s\n" % time.strftime("%Y-%m-%d %H:%M"))
                f.write("FROM: %s\nSUBJECT: %s\nTHEY SAID: %s\n" % (sender, subject, snip))
                f.write("-"*70 + "\nREPLY WITH THIS:\n" + reply_pitch() + "\n")
    if new_amb:
        with open(REV, "a", encoding="utf-8") as f:
            for sender, subject, snip in new_amb:
                f.write("[%s] %s | %s | %s\n" % (time.strftime("%Y-%m-%d %H:%M"), sender, subject, snip))

    log("pass done: %d new (%d hot, %d removed, %d review)" % (processed, len(new_pos), len(new_neg), len(new_amb)))
    # 2026-11-05 (Zayden): hand hot leads to the EMAIL AGENT to handle end-to-end — do NOT ping Zayden per reply.
    # Ambiguous stays in REVIEW.txt only (email agent sweeps it); no phone notification. Escalation is the agent's job.
    if new_pos:
        try:
            import subprocess as _sp
            for sender, subject, snip in new_pos:
                # 2026-11-30 (head's correction): this is an AUTOMATED alert from closer.py, NOT an order from head, and it
                # must never authorize a client-facing send (THE TEN rule 7). New lead replies = draft -> head -> send on head's word.
                task = ("AUTO ALERT from closer.py (a script, NOT head): new WARM reply in Instantly from %s (subject: %s). They said: \"%s\". "
                        "Read the full thread in the Instantly Unibox and DRAFT a reply in Zayden's voice within 30 minutes. "
                        "Send the draft to head for Zayden's OK. DO NOT SEND anything until head says so."
                        % (sender, subject, snip[:300]))
                _sp.Popen(["python3", os.path.expanduser("~/claude-telegram-bot/team.py"), "ask", "email", task])
            log("handed %d hot lead(s) to email agent" % len(new_pos))
        except Exception as ex:
            log("email-agent handoff failed: %s" % ex)
    if new_pos:
        print("\n*** %d HOT LEAD(S) — see HOT-LEADS.txt and reply fast! ***" % len(new_pos))
        # Mac notification + sound so Zayden replies within minutes, not days
        import subprocess
        try:
            from reply_desk import add_hot          # reply from zayden@webblaze.io, not the outreach inboxes
            for sender, subject, snip in new_pos: add_hot(sender, subject, snip)
        except Exception as ex:
            log("reply desk error: %s" % ex)
        for sender, subject, snip in new_pos:
            msg = (snip[:120]).replace('"', "'").replace("\\", "")
            subprocess.run(["osascript", "-e",
                'display notification "%s" with title "HOT LEAD: %s" subtitle "Reply desk opened: reply from zayden@webblaze.io" sound name "Glass"' % (msg, sender.replace('"', ""))])

if __name__ == "__main__":
    main()
