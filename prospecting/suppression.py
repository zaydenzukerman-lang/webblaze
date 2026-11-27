"""Leads we DELETED from Instantly to free lead-cap slots (2026-11-27, head's order).

Once a lead is deleted, Instantly's own "skip_if_in_workspace" dedupe can no longer see it, so without this list a
feeder could upload (and cold-email) the same person again. Every lead uploader checks this before POST /leads:
  webblaze: feed_campaign.py, seo_instantly.py      dais: dais_instantly.api (press/tips/agenda/dais feeders)
File: one lowercase email per line. Append-only; never remove lines.
"""
import os

PATH = os.path.expanduser("~/webblaze/prospecting/suppression_deleted.txt")
_cache = {"mtime": None, "emails": frozenset()}


def suppressed():
    try:
        m = os.path.getmtime(PATH)
    except OSError:
        return frozenset()
    if m != _cache["mtime"]:
        with open(PATH, encoding="utf-8") as f:
            _cache["emails"] = frozenset(l.strip().lower() for l in f if l.strip())
        _cache["mtime"] = m
    return _cache["emails"]


def is_suppressed(email):
    return (email or "").strip().lower() in suppressed()


def add(emails):
    with open(PATH, "a", encoding="utf-8") as f:
        for e in emails:
            if e and e.strip(): f.write(e.strip().lower() + "\n")
