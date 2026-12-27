"""Recruitment-email extraction from hiring-post text.

Handles multiline posts, mailto: links, HTML entities, zero-width characters and common
obfuscation ("name [at] company [dot] com"). An address is accepted only when recruitment
wording (resume / CV / apply / hiring …) appears near it, so unrelated personal contact
details are never collected. Nothing is guessed: only addresses literally written in the text.
"""
from __future__ import annotations

import html
import re
from typing import Dict, List

from .contact_finder import FREE_MAIL

EMAIL_RE = re.compile(r"(?<![\w.+-])([a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9-]{1,63})*\.[a-z]{2,24})(?![\w-])", re.I)
RECRUIT = re.compile(
    r"\b(resumes?|résumés?|cvs?|apply|applications?|hiring|candidates?|send|share|drop|forward|e-?mail|mail|reach out|"
    r"interested|profiles?|openings?|vacanc(y|ies)|positions?|roles?|referrals?|walk-?in|join)\b", re.I)
DISCLAIMER = re.compile(r"sends? messages only from|only from|never asks?|never charges?|fraud|scam|beware|disclaimer|"
                        r"free service|not affiliated|unsubscribe|privacy|report (it|this)|grievance|complain", re.I)
SYSTEM = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|mailer-daemon|notifications?|bounce|postmaster|unsubscribe)\b", re.I)
_ZW = re.compile(r"[​-‏⁠﻿­]")
_OBF = [
    (re.compile(r"\s*[\[\(\{<]\s*at\s*[\]\)\}>]\s*", re.I), "@"),
    (re.compile(r"\s*[\[\(\{<]\s*dot\s*[\]\)\}>]\s*", re.I), "."),
    # "name at company dot com" only when BOTH words are spelled out (plain " at " alone is normal English)
    (re.compile(r"\b([a-z0-9._%+-]+)\s+at\s+([a-z0-9-]+)\s+dot\s+([a-z]{2,24})\b", re.I), r"\1@\2.\3"),
]


def normalize(text: str) -> str:
    """Make hidden or obfuscated addresses plain text so the regex can read them."""
    t = html.unescape(text or "")
    t = _ZW.sub("", t)
    t = re.sub(r"mailto:", " ", t, flags=re.I)
    t = t.replace("＠", "@")
    for rx, rep in _OBF:
        t = rx.sub(rep, t)
    return t


def analyze(text: str) -> List[Dict]:
    """Every address in the text, each with accepted=True/False and the exact reason."""
    t = normalize(text)
    out, seen = [], set()
    for m in EMAIL_RE.finditer(t):
        email = m.group(1).strip(".").lower()
        if email in seen:
            continue
        seen.add(email)
        local, domain = email.split("@", 1)
        # recruitment wording must be in the same paragraph, close to the address
        p_start = max(t.rfind("\n\n", 0, m.start()), m.start() - 200, 0)
        l_end = t.find("\n", m.end())
        ctx = t[p_start: min(l_end if l_end != -1 else len(t), m.end() + 80)]
        reason = None
        if SYSTEM.match(local):
            reason = "system / no-reply address"
        elif domain.endswith(("linkedin.com", "licdn.com")):
            reason = "LinkedIn system address"
        elif domain.rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp", "svg"):
            reason = "image file name, not an email"
        elif DISCLAIMER.search(t[max(0, m.start() - 120): m.end() + 60]):
            reason = "disclaimer / anti-fraud / footer notice, not a recruiter address"
        elif not RECRUIT.search(ctx):
            reason = "no recruitment wording (resume / CV / apply / hiring) near it: not collected"
        out.append({"email": email, "domain": domain, "free_mail": domain in FREE_MAIL, "accepted": reason is None,
                    "reason": reason or ("published for applications (personal-domain address)" if domain in FREE_MAIL
                                         else "published for applications"),
                    "context": " ".join(ctx.split())[:300]})
    return out


def recruitment_emails(text: str) -> List[str]:
    return [a["email"] for a in analyze(text) if a["accepted"]]
