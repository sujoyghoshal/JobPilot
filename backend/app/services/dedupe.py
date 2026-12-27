"""Duplicate detection: source job ID, canonical URL, and company+role fingerprint."""
from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import Job, utcnow

_KEEP_PARAMS = {"gh_jid", "jk", "currentjobid", "jobid", "id"}
_COMPANY_SUFFIX = re.compile(r"\b(private|pvt|limited|ltd|inc|llc|llp|corp|corporation|technologies|technology|solutions|india|software|services|co)\b\.?", re.I)
_TITLE_NOISE = re.compile(r"\(.*?\)|\[.*?\]|-\s*(remote|hybrid|onsite|bangalore|bengaluru|hyderabad|pune|india).*$|\b(i{1,3}|iv|1|2|3)\b", re.I)


def canonical_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip())
    # Only identity-bearing params survive; tracking/referral params are dropped.
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() in _KEEP_PARAMS]
    path = re.sub(r"/+$", "", parts.path) or "/"
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower().replace("www.", ""), path, urlencode(sorted(query)), ""))


def normalize_company(name: str) -> str:
    n = _COMPANY_SUFFIX.sub("", (name or "").lower())
    return re.sub(r"[^a-z0-9]", "", n)


def normalize_title(title: str) -> str:
    t = _TITLE_NOISE.sub("", (title or "").lower())
    t = re.sub(r"\bsr\b\.?", "senior", t)
    t = re.sub(r"\bengg?\b|\bengr\b", "engineer", t)
    t = re.sub(r"\bdev\b", "developer", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def fingerprint(company: str, title: str) -> str:
    return hashlib.sha256(f"{normalize_company(company)}|{normalize_title(title)}".encode()).hexdigest()


def find_duplicate(db: Session, source: str, external_id: str, canon: str, fp: str,
                   window_days: int = 30) -> Optional[Job]:
    """A job is a duplicate if the same source id or canonical URL exists, or the same
    company+role was already discovered in the last `window_days` (reposts / multi-source)."""
    since = utcnow() - timedelta(days=window_days)
    return (
        db.query(Job)
        .filter(or_(
            (Job.source == source) & (Job.external_id == external_id),
            Job.canonical_url == canon,
            (Job.fingerprint == fp) & (Job.discovered_at >= since),
        ))
        .first()
    )
