#!/usr/bin/env python3
"""Preview generator: Dr. Sandy Bravar D.C., P.A. (doctorsandy.com), Palm Beach Gardens chiropractor.

Source of truth for every fact:
  - doctorsandy.com (one-page GoDaddy site, 2020): all copy, 3 services, hours, phone, email, brand
    purple #6e427a, Quicksand + Muli fonts, the hero photo (their own site's image).
  - Suite 104A: NPI registry (1124357280) + MerchantCircle listing.
  - 4 reviews: MerchantCircle (verbatim, 2009). Google listing shows 5.0 from 4 reviews (12-08).
Other photos = Pexels (real, no AI). None is labeled as Dr. Sandy (no verified photo of her exists).
Writes public/doctorsandy + docs/doctorsandy (noindex preview). Images copied from _w/doctorsandy/img.
"""
import json, os, shutil

ROOT = os.path.expanduser("~/webblaze")
SLUG = "doctorsandy"
B = f"/{SLUG}"
SRC_IMG = os.path.join(ROOT, "_w", SLUG, "img")

BIZ = "Dr. Sandy Bravar D.C., P.A."
DOC = "Dr. Sandy Bravar Corritori D.C."
PHONE, TEL = "(561) 632-6822", "5616326822"
EMAIL = "DrSandyB@yahoo.com"
ADDR1, ADDR2 = "5600 PGA Boulevard, Suite 104A", "Palm Beach Gardens, FL 33418"
MAP = "https://www.google.com/maps/search/?api=1&query=5600+PGA+Blvd+Suite+104A+Palm+Beach+Gardens+FL+33418"

# Their exact service copy (doctorsandy.com)
SERVICES = [
    ("chiropractic-care", "Chiropractic Care",
     "Our experienced chiropractor is knowledgeable in spinal and chiropractic adjustments. The purpose of spinal "
     "adjustments is to return the spine to a natural state of health and to reduce pain, muscle spasms, and nerve "
     "irritation, so you can enjoy your life pain free.",
     "Spinal adjustments to reduce pain, muscle spasms, and nerve irritation.",
     ("chiropractic-care", "A chiropractor adjusting a patient's lower back")),
    ("auto-accident-injuries", "Auto Accident Injuries",
     "Our chiropractor understands the stress and pain patients are in following personal injury accidents. She "
     "analyzes, diagnoses, and creates an individualized treatment plan for whiplash and soft tissue injuries. She will "
     "thoroughly explain your treatment and we will update your insurance agency on your behalf.",
     "Individualized treatment plans for whiplash and soft tissue injuries.",
     ("auto-accident", "A chiropractor treating a patient's neck")),
    ("work-related-injuries", "Work Related Injuries",
     "Most work injuries are caused by overuse and repetitive stress injuries. Overtime, small tasks done with poor "
     "posture can lead to acute and chronic pain, which can result in reduced worker productivity, lost time from work, "
     "disability, and an inability to perform job tasks. We are happy to treat you for these conditions and help you "
     "with any work ergonomics to improve your issues and prevent future injuries.",
     "Care for overuse and repetitive stress injuries, plus help with work ergonomics.",
     ("work-injury", "A woman at her desk holding her sore neck")),
]

PILLARS = [
    ("The Importance of Your Health",
     "Dr. Sandy B. Corritori D.C. puts your specific needs first. We are proud to provide a high quality level of "
     "customer service, chiropractic experience, and commitment to health and wellness to all of our patients. Our goal "
     "is to improve your lifestyle by caring for your health."),
    ("Experienced Knowledge",
     "With over 15 years of experience, Dr. Corritori D.C. is capable of analyzing your body and creating a custom pain "
     "relief and rehabilitation plan to benefit your health. She also understands the importance of educating you on "
     "chiropractic care so that you can heal quickly. Dr. Corritori D.C. customizes at home care plans so you can "
     "continue to improve in the days between visits."),
    ("A Chiropractor Who Cares",
     "Not only will Dr. Corritori D.C. treat your existing conditions, she aims to prevent pain and illness from "
     "reoccurring. She strives to help you improve your quality of life, achieve your wellness goals, and heal your body "
     "to live your best life possible!"),
]

# MerchantCircle, verbatim
REVIEWS = [
    ("Jeff", "Aug 2009", "Great Doctor!",
     "Dr. Sandy Bravar is a wonderful doctor, she was very thorough & explained everything to help me feel comfortable "
     "knowing exactly what she was doing and why she was doing it. She was gentle and I felt immediate relief. After a "
     "few treatments my problems were gone!"),
    ("Cynthia", "Aug 2009", "Dr. Sandy is awesome!",
     "I first started visiting Dr. Sandy because of neck pain and stiffness. I also felt discomfort in my lower back. "
     "Within the first couple of visits to her office, I was 90% better. And within a few more visits I was 100%."),
    ("Tonya M.", "Aug 2009", "Dr. Sandy made me feel at ease",
     "… when I got rear ended and no choice but to seek care for my back I went to see Dr. Sandy. … She was so understanding "
     "and went over EVERYTHING before she did it. She really made me feel so comfortable not to mention how much better "
     "my back & neck feel!!"),
    ("Ashley", "Sep 2009", "Dr. Sandy creates a comfortable environment for her patients",
     "She takes the time to explain what you need and wants you to feel comfortable in her office and in her care. … "
     "I FULLY and HIGHLY recommend Dr. Sandy to anyone who is in need of chiropractic care!"),
]

EXP1 = "With over 15 years of experience, Dr. Corritori D.C. is capable of analyzing your body and creating a custom pain relief and rehabilitation plan to benefit your health."
EXP2 = "She also understands the importance of educating you on chiropractic care so that you can heal quickly."

NAV = [("", "Home"), ("about/", "About"), ("services/", "Services"), ("contact/", "Contact")]

FONTS = "https://fonts.googleapis.com/css2?family=Quicksand:wght@500;600;700&family=Mulish:wght@400;600;700&display=swap"

LD = {
    "@context": "https://schema.org", "@type": "Chiropractor", "name": BIZ,
    "telephone": "+1-561-632-6822", "email": EMAIL, "url": "https://doctorsandy.com/",
    "address": {"@type": "PostalAddress", "streetAddress": "5600 PGA Blvd, Suite 104A",
                "addressLocality": "Palm Beach Gardens", "addressRegion": "FL", "postalCode": "33418",
                "addressCountry": "US"},
    "geo": {"@type": "GeoCoordinates", "latitude": 26.8381398, "longitude": -80.1233856},
    "founder": {"@type": "Person", "name": "Sandy Bravar Corritori", "honorificSuffix": "D.C."},
    "availableService": [{"@type": "MedicalProcedure", "name": s[1]} for s in SERVICES],
}


def img(name, alt, sizes="(max-width:860px) 100vw, 50vw", eager=False, cls=""):
    big = 1254 if name == "hero" else 1600
    h = 836 if name == "hero" else 1067
    load = 'fetchpriority="high"' if eager else 'loading="lazy" decoding="async"'
    c = f' class="{cls}"' if cls else ""
    return (f'<img{c} src="{B}/img/{name}-md.webp" srcset="{B}/img/{name}-md.webp 800w, {B}/img/{name}.webp {big}w" '
            f'sizes="{sizes}" width="{big}" height="{h}" alt="{alt}" {load}>')


def page(path, title, desc, body, active):
    nav = "".join(f'<li><a href="{B}/{p}"' + (' aria-current="page" class="on"' if p == active else "") + f'>{n}</a></li>'
                  for p, n in NAV)
    fnav = "".join(f'<li><a href="{B}/{p}">{n}</a></li>' for p, n in NAV)
    fsvc = "".join(f'<li><a href="{B}/services/{s[0]}/">{s[1]}</a></li>' for s in SERVICES)
    pre = '<link rel="preload" as="image" href="%s/img/hero-md.webp" imagesrcset="%s/img/hero-md.webp 800w, %s/img/hero.webp 1254w" imagesizes="100vw">' % (B, B, B) if path == "" else ""
    html = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{B}/site.css">
{pre}
<link rel="preload" as="style" href="{FONTS}" onload="this.rel='stylesheet'">
<noscript><link rel="stylesheet" href="{FONTS}"></noscript>
<meta name="robots" content="noindex,nofollow">
<meta name="description" content="{desc}">
<script type="application/ld+json">{json.dumps(LD)}</script>
</head><body>
<div class="pv">Free preview designed for <b>{BIZ}</b> by WebBlaze</div>
<header class="hd"><div class="wrap hdin">
<a class="logo" href="{B}/"><span class="dot" aria-hidden="true"></span>Dr. Sandy Bravar Corritori <em>D.C.</em></a>
<input type="checkbox" id="mn" class="mnc" aria-label="Open menu"><label for="mn" class="burger" aria-hidden="true"><span></span></label>
<nav aria-label="Main"><ul>{nav}<li class="navcall"><a class="btn sm" href="tel:{TEL}">Call {PHONE}</a></li></ul></nav>
</div></header>
<main>
{body}
</main>
<footer class="ft"><div class="wrap ftgrid">
<div><p class="flogo">{BIZ}</p><p>{ADDR1}<br>{ADDR2}</p><p><a href="tel:{TEL}">{PHONE}</a><br><a href="mailto:{EMAIL}">{EMAIL}</a></p><p><a href="{MAP}" target="_blank" rel="noopener">Get directions</a></p></div>
<div><h2 class="fh">Hours</h2><p>Monday – Friday<br>By appointment</p><p><a class="btn light sm" href="{B}/contact/#book">Request a visit</a></p></div>
<div><h2 class="fh">Services</h2><ul class="fl">{fsvc}</ul></div>
<div><h2 class="fh">Pages</h2><ul class="fl">{fnav}</ul></div>
</div>
<div class="wrap fbot"><span>© 2026 {BIZ} - All Rights Reserved.</span><span>Preview by <a href="https://webblaze.io">WebBlaze</a></span></div>
</footer>
<a class="callbar" href="tel:{TEL}">Call {PHONE}</a>
<script src="{B}/site.js" defer></script>
</body></html>
"""
    return path, html


def svc_cards(link_book=True):
    out = []
    for i, (slug, name, _full, short, _im) in enumerate(SERVICES, 1):
        out.append(f'<article class="svc"><p class="num">0{i}</p><h3><a href="{B}/services/{slug}/">{name}</a></h3>'
                   f'<p>{short}</p><div class="svcact"><a class="btn sm" href="{B}/contact/?s={slug}#book">Book this visit</a>'
                   f'<a class="more" href="{B}/services/{slug}/">Learn more</a></div></article>')
    return f'<div class="svcs">{"".join(out)}</div>'


def reviews():
    cards = "".join(f'<figure class="rv"><p class="rvt">{t}</p><blockquote>“{q}”</blockquote>'
                    f'<figcaption>{n} <span>· {d}</span></figcaption></figure>' for n, d, t, q in REVIEWS)
    return (f'<section class="sec alt"><div class="wrap"><div class="shead"><p class="eyebrow">Patient reviews</p>'
            f'<h2 class="h2">What patients say about Dr. Sandy</h2>'
            f'<p class="small">5.0 stars on Google. Reviews below are from her MerchantCircle listing.</p></div>'
            f'<div class="rvs">{cards}</div></div></section>')


def visit_block():
    return (f'<section class="sec band"><div class="wrap two">'
            f'<div><p class="eyebrow light">Contact us</p><h2 class="h2">Visit or Call to Schedule an Appointment</h2>'
            f'<p>Please contact us directly with any questions, comments, or scheduling inquiries you may have.</p>'
            f'<div class="cta"><a class="btn light" href="tel:{TEL}">Call {PHONE}</a><a class="btn ghost light" href="{B}/contact/#book">Request a visit online</a></div></div>'
            f'<div class="vcard"><p class="vt">{BIZ}</p><p>{ADDR1}<br>{ADDR2}</p>'
            f'<p><b>Hours</b><br>Monday – Friday: By Appointment</p>'
            f'<p><a href="{MAP}" target="_blank" rel="noopener">Get directions on Google Maps</a></p></div>'
            f'</div></section>')


pages = []

# HOME
pill = "".join(f'<div class="pil"><h3>{h}</h3><p>{t}</p></div>' for h, t in PILLARS)
home = f"""<section class="hero">
{img("hero", "A chiropractor examining a patient's neck and shoulder", "100vw", eager=True)}
<div class="wrap heroin"><div class="circle">
<p class="eyebrow light">Chiropractor in Palm Beach Gardens</p>
<h1>Helping you live your healthiest you!</h1>
<p>Come find out how great you can feel, call us today to set up your first visit.</p>
<div class="cta c"><a class="btn light" href="tel:{TEL}">Call {PHONE}</a><a class="btn ghost light" href="{B}/contact/#book">Request a visit</a></div>
</div></div></section>
<section class="facts"><div class="wrap factrow">
<p><b>15+ years</b><span>of chiropractic experience</span></p>
<p><b>5.0 ★</b><span>on Google</span></p>
<p><b>PGA Boulevard</b><span>Suite 104A, Palm Beach Gardens</span></p>
<p><b>Mon – Fri</b><span>by appointment</span></p>
</div></section>
<section class="sec"><div class="wrap two">
<div class="ph">{img("care", "A chiropractor checking a patient's upper back")}</div>
<div><p class="eyebrow">About us</p><h2 class="h2">A chiropractor who puts your specific needs first</h2>
<p class="lead">{PILLARS[0][1]}</p>
<p>{EXP1}</p>
<a class="btn ghost" href="{B}/about/">About Dr. Sandy</a></div>
</div></section>
<section class="sec lav"><div class="wrap"><div class="shead"><p class="eyebrow">Our services</p><h2 class="h2">How Dr. Sandy can help</h2></div>
{svc_cards()}
</div></section>
{reviews()}
{visit_block()}"""
pages.append(page("", f"{DOC} | Chiropractor in Palm Beach Gardens, FL",
                  "Chiropractic care, auto accident injuries and work related injuries with Dr. Sandy Bravar Corritori D.C. on PGA Boulevard, Palm Beach Gardens. Call (561) 632-6822.",
                  home, ""))

# ABOUT
about = f"""<section class="phead"><div class="wrap"><p class="eyebrow light">About us</p><h1>Dr. Sandy Bravar Corritori, D.C.</h1>
<p>A chiropractor who cares, on PGA Boulevard in Palm Beach Gardens.</p></div></section>
<section class="sec"><div class="wrap two rev">
<div class="prose"><p class="lead">{PILLARS[0][1]}</p>
<h2>Experienced Knowledge</h2><p>{PILLARS[1][1]}</p>
<h2>A Chiropractor Who Cares</h2><p>{PILLARS[2][1]}</p>
<div class="cta"><a class="btn" href="{B}/contact/#book">Request a visit</a><a class="btn ghost" href="tel:{TEL}">Call {PHONE}</a></div></div>
<div><div class="ph">{img("about", "A chiropractor assessing a seated patient's lower back")}</div>
<div class="person"><div class="mono" aria-hidden="true">SB</div><div><h2 class="h3">Dr. Sandy Bravar Corritori</h2>
<p class="role">Doctor of Chiropractic</p><p class="small">Over 15 years of experience. Treats chiropractic conditions, auto accident injuries and work related injuries, with custom at home care plans between visits.</p></div></div></div>
</div></section>
<section class="sec lav"><div class="wrap"><div class="shead"><p class="eyebrow">Our approach</p><h2 class="h2">What every visit is built around</h2></div>
<div class="pils">{pill}</div></div></section>
{visit_block()}"""
pages.append(page("about/", f"About {DOC} | Palm Beach Gardens Chiropractor",
                  "Dr. Sandy B. Corritori D.C. puts your specific needs first. Over 15 years of experience creating custom pain relief and rehabilitation plans.",
                  about, "about/"))

# SERVICES overview
svco = f"""<section class="phead"><div class="wrap"><p class="eyebrow light">Our services</p><h1>Chiropractic care in Palm Beach Gardens</h1>
<p>Pick a service to learn more, or book it straight away.</p></div></section>
<section class="sec"><div class="wrap two">
<div><p class="lead">{EXP1} {EXP2}</p>
<p>{PILLARS[2][1]}</p></div>
<div class="ph">{img("treatment-room", "A patient lying on a treatment table during a session")}</div>
</div></section>
<section class="sec lav"><div class="wrap">{svc_cards()}</div></section>
{visit_block()}"""
pages.append(page("services/", f"Services | {DOC}",
                  "Chiropractic care, auto accident injuries and work related injuries in Palm Beach Gardens, FL.",
                  svco, "services/"))

# SERVICE DETAIL
for slug, name, full, short, (im, alt) in SERVICES:
    others = "".join(f'<li><a href="{B}/services/{s[0]}/">{s[1]}</a></li>' for s in SERVICES if s[0] != slug)
    body = f"""<section class="phead"><div class="wrap"><p class="eyebrow light"><a href="{B}/services/">Services</a></p><h1>{name}</h1>
<p>{short}</p></div></section>
<section class="sec"><div class="wrap two rev">
<div class="prose"><p class="lead">{full}</p>
<div class="note"><b>Care between visits.</b> Dr. Corritori D.C. customizes at home care plans so you can continue to improve in the days between visits.</div>
<div class="cta"><a class="btn" href="{B}/contact/?s={slug}#book">Book {name.lower()}</a><a class="btn ghost" href="tel:{TEL}">Call {PHONE}</a></div>
<p><a href="{B}/services/">&larr; All services</a></p></div>
<div><div class="ph">{img(im, alt)}</div>
<aside class="panel"><h2 class="h3">Other services</h2><ul class="fl dark">{others}</ul></aside></div>
</div></section>
{visit_block()}"""
    pages.append(page(f"services/{slug}/", f"{name} in Palm Beach Gardens | {DOC}", short, body, "services/"))

# CONTACT + BOOK
opts = "".join(f'<option value="{s[0]}">{s[1]}</option>' for s in SERVICES)
chips = "".join(f'<button type="button" class="chip" data-svc="{s[0]}">{s[1]}</button>' for s in SERVICES)
contact = f"""<section class="phead"><div class="wrap"><p class="eyebrow light">Contact us</p><h1>Visit or Call to Schedule an Appointment</h1>
<p>Please contact us directly with any questions, comments, or scheduling inquiries you may have.</p></div></section>
<section class="sec"><div class="wrap two rev">
<div><div class="panel"><h2 class="h3">{BIZ}</h2>
<p>{ADDR1}<br>{ADDR2}</p>
<p><a class="big" href="tel:{TEL}">{PHONE}</a><br><a href="mailto:{EMAIL}">{EMAIL}</a></p>
<p><b>Hours</b><br>Monday – Friday: By Appointment</p>
<p><a class="btn ghost" href="{MAP}" target="_blank" rel="noopener">Get directions</a></p></div>
<div class="mapbox"><iframe title="Map to {BIZ}" loading="lazy" referrerpolicy="no-referrer-when-downgrade" src="https://maps.google.com/maps?q=5600%20PGA%20Blvd%20Suite%20104A%20Palm%20Beach%20Gardens%20FL%2033418&z=15&output=embed"></iframe></div></div>
<div id="book" class="panel sticky"><h2 class="h3">Request a visit</h2><p class="small">Choose what you're coming in for. We'll call you to set the time.</p>
<div class="chips">{chips}</div>
<form class="form" data-preview>
<label>Service<select name="service" data-svc-select><option value="">Not sure yet</option>{opts}</select></label>
<label>Name<input name="name" autocomplete="name" required></label>
<label>Phone<input name="phone" type="tel" autocomplete="tel" required></label>
<label>Email<input name="email" type="email" autocomplete="email"></label>
<label>Message<textarea name="msg" rows="3"></textarea></label>
<button class="btn" type="submit">Send request</button>
<p class="ok" hidden>Thanks! This is a preview, so nothing was sent. On the real site this goes straight to Dr. Sandy's office.</p>
</form></div>
</div></section>"""
pages.append(page("contact/", f"Contact & Appointments | {DOC}",
                  "Call (561) 632-6822 or request a visit. 5600 PGA Boulevard, Suite 104A, Palm Beach Gardens, FL 33418. Monday to Friday by appointment.",
                  contact, "contact/"))

CSS = r""":root{--p:#6e427a;--pd:#4f2c59;--pl:#f4eef6;--ink:#2a2230;--mut:#615868;--line:#e3d9e6;--bg:#fff}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font:17px/1.7 'Mulish',system-ui,sans-serif;color:var(--ink);background:var(--bg);padding-bottom:56px}
img{max-width:100%;height:auto;display:block}a{color:var(--p)}
h1,h2,h3{font-family:'Quicksand',system-ui,sans-serif;font-weight:600;line-height:1.2;margin:0 0 .5em;color:var(--pd)}
.wrap{max-width:1160px;margin:0 auto;padding:0 22px}
.pv{background:#241a29;color:#e8dcec;text-align:center;font-size:13px;padding:7px 10px}.pv b{color:#fff}
.hd{position:sticky;top:0;z-index:20;background:#fff;border-bottom:1px solid var(--line)}
.hdin{display:flex;align-items:center;justify-content:space-between;min-height:72px;gap:16px}
.logo{font:600 clamp(17px,2.4vw,22px) 'Quicksand',sans-serif;color:var(--p);text-decoration:none;display:flex;align-items:center;gap:10px}
.logo em{font-style:normal;color:var(--mut);font-weight:500}.dot{width:22px;height:22px;border-radius:50%;background:var(--p);flex:none}
nav ul{display:flex;gap:28px;list-style:none;margin:0;padding:0;align-items:center}
nav a{text-decoration:none;color:var(--ink);font-weight:600;font-size:15.5px;padding:6px 0;border-bottom:2px solid transparent}
nav a.on,nav a:hover{color:var(--p);border-color:var(--p)}nav .navcall a{border:0;color:#fff;padding:9px 18px}
.mnc{position:absolute;opacity:0;pointer-events:none}.burger{display:none;width:44px;height:44px;cursor:pointer;position:relative}
.burger span,.burger span:before,.burger span:after{content:"";position:absolute;left:10px;width:24px;height:2px;background:var(--pd)}
.burger span{top:21px}.burger span:before{top:-8px;left:0}.burger span:after{top:8px;left:0}
@media(max-width:900px){.burger{display:block}nav{position:absolute;left:0;right:0;top:100%;background:#fff;border-bottom:1px solid var(--line);display:none}
nav ul{flex-direction:column;align-items:stretch;gap:0;padding:6px 22px 18px}nav a{display:block;padding:13px 0;border:0;border-bottom:1px solid var(--line)}
nav .navcall{padding-top:12px}nav .navcall a{text-align:center}.mnc:checked~nav{display:block}}
.btn{display:inline-flex;align-items:center;justify-content:center;background:var(--p);color:#fff;border:2px solid var(--p);padding:12px 26px;font:700 15px 'Mulish',sans-serif;text-decoration:none;border-radius:999px;cursor:pointer;min-height:48px}
.btn:hover{background:var(--pd);border-color:var(--pd)}.btn.sm{padding:8px 18px;min-height:40px;font-size:14px}
.btn.ghost{background:transparent;color:var(--p)}.btn.ghost:hover{background:var(--p);color:#fff}
.btn.light{background:#fff;color:var(--pd);border-color:#fff}.btn.light:hover{background:var(--pl)}
.btn.ghost.light{background:transparent;color:#fff;border-color:#fff}.btn.ghost.light:hover{background:#fff;color:var(--pd)}
.cta{display:flex;gap:12px;flex-wrap:wrap;margin:1.4em 0 .6em}.cta.c{justify-content:center}
.eyebrow{font-size:13px;letter-spacing:.14em;text-transform:uppercase;font-weight:700;color:var(--p);margin:0 0 .7em}.eyebrow.light{color:#eadff0}.eyebrow a{color:inherit}
.hero{position:relative;min-height:min(84vh,700px);display:flex;align-items:center;overflow:hidden;background:#e9e7ea}
.hero>img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:30% 40%}
.heroin{position:relative;z-index:2;display:flex;justify-content:flex-end;padding-top:40px;padding-bottom:40px;width:100%}
.circle{width:min(520px,44vw);aspect-ratio:1;border-radius:50%;background:rgba(110,66,122,.93);color:#fff;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;padding:60px}
.circle h1{color:#fff;font-size:clamp(30px,3.6vw,46px);margin-bottom:.35em}.circle p{margin:0;max-width:24em}
@media(max-width:900px){.hero{display:block;min-height:0}.hero>img{position:static;height:300px}.heroin{padding:0;display:block;max-width:none}
.circle{width:auto;aspect-ratio:auto;border-radius:0;padding:36px 22px 40px;background:var(--p)}}
.facts{background:var(--pd);color:#fff}.factrow{display:grid;grid-template-columns:repeat(4,1fr);gap:0}
.factrow p{margin:0;padding:22px 18px;border-left:1px solid rgba(255,255,255,.18)}.factrow p:first-child{border-left:0}
.factrow b{display:block;font:700 20px 'Quicksand',sans-serif}.factrow span{font-size:14px;color:#e3d6e8}
@media(max-width:760px){.factrow{grid-template-columns:1fr 1fr}.factrow p:nth-child(3){border-left:0}.factrow p{border-top:1px solid rgba(255,255,255,.18)}}
.sec{padding:clamp(48px,7vw,92px) 0}.alt{background:#faf8fb}.lav{background:var(--pl)}
.shead{max-width:640px;margin-bottom:34px}.h2{font-size:clamp(28px,3.6vw,40px)}.h3{font-size:24px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:clamp(28px,5vw,64px);align-items:center}.two.rev{align-items:start}
@media(max-width:860px){.two{grid-template-columns:1fr}}
.ph img{width:100%;border-radius:6px;aspect-ratio:3/2;object-fit:cover}
.lead{font-size:19px}.small{font-size:14.5px;color:var(--mut)}
.svcs{display:grid;grid-template-columns:repeat(3,1fr);gap:22px}@media(max-width:900px){.svcs{grid-template-columns:1fr}}
.svc{background:#fff;border:1px solid var(--line);border-top:4px solid var(--p);padding:28px;border-radius:6px;display:flex;flex-direction:column}
.svc h3{font-size:24px}.svc h3 a{color:var(--pd);text-decoration:none}.svc h3 a:hover{text-decoration:underline}.svc p{color:var(--mut);margin:0 0 1.2em}
.num{font:700 14px 'Quicksand',sans-serif;color:var(--p);letter-spacing:.12em;margin:0 0 6px!important}
.svcact{margin-top:auto;display:flex;align-items:center;gap:18px;flex-wrap:wrap}.more{font-weight:700;font-size:14.5px;text-decoration:none}.more:after{content:" \2192"}
.rvs{display:grid;grid-template-columns:repeat(2,1fr);gap:22px}@media(max-width:760px){.rvs{grid-template-columns:1fr}}
.rv{margin:0;background:#fff;border:1px solid var(--line);padding:28px;border-radius:6px}
.rvt{font:600 19px 'Quicksand',sans-serif;color:var(--pd);margin:0 0 .5em}.rvt:before{content:"★★★★★";display:block;color:#b8860b;letter-spacing:3px;font-size:15px;margin-bottom:6px}
.rv blockquote{margin:0 0 1em;color:var(--ink)}.rv figcaption{font-weight:700}.rv figcaption span{font-weight:400;color:var(--mut)}
.band{background:var(--p);color:#fff}.band h2{color:#fff}
.vcard{background:#fff;color:var(--ink);padding:30px;border-radius:6px}.vt{font:700 20px 'Quicksand',sans-serif;color:var(--pd);margin-top:0}
.phead{background:var(--p);color:#fff;padding:clamp(44px,6vw,76px) 0}.phead h1{color:#fff;font-size:clamp(32px,4.8vw,52px);margin:0;max-width:18em}.phead p{margin:.6em 0 0;color:#efe6f2;max-width:40em}
.prose h2{font-size:27px;margin-top:1.3em}
.note{background:var(--pl);border-left:4px solid var(--p);padding:16px 20px;margin:1.4em 0}
.panel{background:#fff;border:1px solid var(--line);padding:clamp(22px,3vw,34px);border-radius:6px;margin-top:22px}.two>div>.panel:first-child,#book{margin-top:0}
.sticky{position:sticky;top:96px}@media(max-width:860px){.sticky{position:static}}
.fl{list-style:none;margin:0;padding:0}.fl li{padding:4px 0}.fl a{color:#eadff0;text-decoration:none}.fl a:hover{text-decoration:underline}
.fl.dark li{border-bottom:1px solid var(--line);padding:10px 0}.fl.dark a{color:var(--p);font-weight:700}
.person{display:grid;grid-template-columns:72px 1fr;gap:18px;align-items:start;margin-top:22px;background:var(--pl);padding:22px;border-radius:6px}
.person h2{margin:0}.role{color:var(--p);font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:12.5px;margin:.2em 0 .5em}.person .small{margin:0}
.mono{width:72px;height:72px;border-radius:50%;background:var(--p);color:#fff;display:grid;place-items:center;font:700 24px 'Quicksand',sans-serif}
.pils{display:grid;grid-template-columns:repeat(3,1fr);gap:0;background:#fff;border-radius:6px;border:1px solid var(--line)}
.pil{padding:30px;border-left:1px solid var(--line)}.pil:first-child{border-left:0}.pil h3{font-size:22px}.pil p{margin:0;color:var(--mut);font-size:16px}
@media(max-width:860px){.pils{grid-template-columns:1fr}.pil{border-left:0;border-top:1px solid var(--line)}.pil:first-child{border-top:0}}
.big{font:700 24px 'Quicksand',sans-serif;text-decoration:none}
.mapbox{margin-top:22px;border-radius:6px;overflow:hidden;border:1px solid var(--line)}.mapbox iframe{display:block;width:100%;height:300px;border:0}
.chips{display:grid;gap:10px;margin:18px 0 20px}
.chip{text-align:left;background:#fff;border:1.5px solid var(--line);padding:13px 18px;border-radius:6px;cursor:pointer;font:600 15.5px 'Mulish',sans-serif;color:var(--ink);min-height:50px}
.chip:hover{border-color:var(--p)}.chip.sel{border-color:var(--p);background:var(--pl);box-shadow:inset 4px 0 0 var(--p)}
.form{display:grid;gap:14px}.form label{display:grid;gap:5px;font-size:14px;font-weight:700}
.form input,.form textarea,.form select{font:inherit;font-size:16px;padding:12px;border:1px solid #d6cbd9;background:#faf8fb;border-radius:6px;width:100%}
.form input:focus,.form textarea:focus,.form select:focus{outline:2px solid var(--p);background:#fff}
.form input:user-invalid{border-color:#b42318}
.ok{background:#ecf7ef;color:#14532d;padding:12px;border-radius:6px;margin:0}
a:focus-visible,button:focus-visible,.btn:focus-visible{outline:3px solid #b8860b;outline-offset:2px}
.ft{background:#241a29;color:#d9cddd;padding:56px 0 20px;font-size:15.5px}.ft a{color:#eadff0}
.flogo{font:700 19px 'Quicksand',sans-serif;color:#fff;margin-top:0}.fh{color:#fff;font-size:17px;margin:0 0 .8em}
.ftgrid{display:grid;grid-template-columns:1.4fr 1fr 1fr 1fr;gap:30px}@media(max-width:860px){.ftgrid{grid-template-columns:1fr 1fr}}@media(max-width:520px){.ftgrid{grid-template-columns:1fr}}
.fbot{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;border-top:1px solid #43354a;margin-top:34px;padding-top:16px;font-size:13px}
.callbar{display:none}
@media(max-width:900px){.callbar{display:block;position:fixed;left:0;right:0;bottom:0;z-index:30;background:var(--p);color:#fff;text-align:center;font-weight:700;padding:15px;text-decoration:none}}
@media(min-width:901px){body{padding-bottom:0}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""

JS = r"""(function(){
var sels=document.querySelectorAll('[data-svc-select]');
function set(v){sels.forEach(function(s){s.value=v});document.querySelectorAll('[data-svc]').forEach(function(c){c.classList.toggle('sel',c.getAttribute('data-svc')===v);c.setAttribute('aria-pressed',c.getAttribute('data-svc')===v)});}
document.querySelectorAll('[data-svc]').forEach(function(c){c.addEventListener('click',function(){set(c.getAttribute('data-svc'))})});
sels.forEach(function(s){s.addEventListener('change',function(){set(s.value)})});
var q=new URLSearchParams(location.search).get('s');if(q)set(q);
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').hidden=false;})});
})();
"""

for out in ("public", "docs"):
    base = os.path.join(ROOT, out, SLUG)
    os.makedirs(os.path.join(base, "img"), exist_ok=True)
    for p, html in pages:
        d = os.path.join(base, p)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w").write(html)
    open(os.path.join(base, "site.css"), "w").write(CSS)
    open(os.path.join(base, "site.js"), "w").write(JS)
    for f in os.listdir(SRC_IMG):
        shutil.copy2(os.path.join(SRC_IMG, f), os.path.join(base, "img", f))
print(len(pages), "pages ->", [p for p, _ in pages])
