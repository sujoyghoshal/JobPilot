"""Hiring posts that LinkedIn itself emailed to your Gmail.

LinkedIn sends post notifications ("X shared a post: …"), newsletters and digests to your inbox.
We read those emails through your authorized Gmail connection; LinkedIn is never logged in to,
scrolled or scraped. Only chunks that are hiring posts (not job seekers) and contain an email
next to recruitment wording are returned.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List
from urllib.parse import unquote

from ..services.email_extract import recruitment_emails

QUERY = ("from:linkedin.com newer_than:{d}d -from:jobalerts-noreply@linkedin.com -from:jobs-listings@linkedin.com "
         "(hiring OR resume OR cv OR opening OR \"share your\" OR \"send your\" OR \"drop your\" OR \"interested candidates\")")
HIRING = re.compile(r"\bhiring\b|we are looking for|we're looking for|opening|vacanc|interested candidates|"
                    r"(send|share|drop|forward|mail)\s+(your|their|updated)?\s*(resume|cv|profile)|walk-?in|immediate joiner", re.I)
SEEKER = re.compile(r"actively looking|open to work|#opentowork|i am looking for|i'm looking for|seeking (a |new )?"
                    r"(job|role|opportunit)|looking for (a )?(new )?(job|role|opportunit)", re.I)
_LINK = re.compile(r"(?:Read more:|Read on LinkedIn|View post:?|See post:?)?\s*(https://www\.linkedin\.com/\S+)", re.I)
_URN = re.compile(r"urn(?::|%3A)li(?::|%3A)(?:activity|ugcPost|share)(?::|%3A)\d+", re.I)


def _post_url(link: str) -> str:
    m = _URN.search(link)
    if m:
        return f"https://www.linkedin.com/feed/update/{unquote(m.group(0))}/"
    return link.split("?", 1)[0].replace("/comm/", "/")


def chunks(text: str) -> List[Dict[str, str]]:
    """Split one LinkedIn email into posts: each post's text runs up to its own 'Read more' link."""
    out, last = [], 0
    for m in _LINK.finditer(text):
        body = text[last:m.start()].strip()
        last = m.end()
        if len(body) > 40:
            out.append({"text": body, "url": _post_url(m.group(1))})
    tail = text[last:].strip()
    if len(tail) > 40 and out:
        out[-1]["text"] += "\n" + tail
    elif len(tail) > 40:
        out.append({"text": tail, "url": ""})
    return out


def hiring_posts_from_text(text: str) -> List[Dict[str, str]]:
    posts = []
    for c in chunks(text or ""):
        t = c["text"]
        if HIRING.search(t) and not SEEKER.search(t) and recruitment_emails(t):
            posts.append(c)
    return posts


def fetch_post_emails(gmail, log: Callable[[str, str], None], days: int = 1) -> List[Dict[str, str]]:
    from ..services.gmail_service import body_parts
    from ..services.text import html_to_text
    ids = gmail.search(QUERY.format(d=max(1, int(days))), max_results=100)
    posts, seen = [], set()
    for mid in ids:
        msg = gmail.get_message(mid)
        parts = body_parts(msg)
        text = parts["text"] or (html_to_text(parts["html"]) if parts["html"] else "")
        for p in hiring_posts_from_text(text):
            key = p["url"] or p["text"][:200]
            if key not in seen:
                seen.add(key)
                p["gmail_id"] = mid
                posts.append(p)
    log("INFO", f"LinkedIn emails in Gmail (last {days} day): {len(ids)} scanned, "
                f"{len(posts)} hiring posts with a published HR email")
    return posts
