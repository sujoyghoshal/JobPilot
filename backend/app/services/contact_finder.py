"""Find recruiter / hiring-team contacts that are publicly published with the job posting.

Policy:
  * Sources: the job description text, then the official job page (if robots.txt allows).
  * Email addresses are never guessed or built from name patterns (no "firstname.lastname@").
  * Free-mail / personal domains and no-reply addresses are excluded.
  * Every contact keeps the URL where it was found and a verification status."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import urlsplit

from .dedupe import normalize_company

EMAIL_RE = re.compile(r"(?<![\w.+-])([A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,24})(?![\w-])")
PROFILE_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+/?")
FREE_MAIL = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "hotmail.com", "outlook.com", "live.com", "rediffmail.com",
    "icloud.com", "aol.com", "protonmail.com", "proton.me", "ymail.com", "zoho.com", "gmx.com", "mail.com",
}
ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "smartrecruiters.com", "icims.com",
             "linkedin.com", "naukri.com", "indeed.com", "adzuna", "workable.com", "successfactors", "taleo.net")
NOREPLY = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|mailer-daemon|notifications?|alerts?)@", re.I)
NAME_BEFORE = re.compile(r"([A-Z][a-z]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z]+){0,2})\s*[,(\-–|:]*\s*"
                         r"(?:\(([^)]{3,60})\))?\s*[,\-–|:]*\s*(?:at|@|email|e-mail|mail)?\s*[:\-]?\s*$")
DESIGNATION_WORDS = re.compile(r"(talent acquisition|recruit\w*|hr\b|human resources|hiring manager|people (?:team|partner)|"
                               r"sourcing|staffing)", re.I)
ROLE_MAILBOX = re.compile(r"^(careers?|jobs|hr|recruit\w*|talent|hiring|resumes?|cv|apply|people)\b", re.I)


@dataclass
class FoundContact:
    email: str
    name: Optional[str]
    designation: Optional[str]
    profile_url: Optional[str]
    source_url: str
    verification_status: str
    notes: str


def company_domain_hint(job_url: str, apply_url: Optional[str]) -> Optional[str]:
    """The company's own domain if the job is hosted on it (not on an ATS / job board)."""
    for u in (apply_url, job_url):
        host = urlsplit(u or "").netloc.lower()
        if host and not any(a in host for a in ATS_HOSTS):
            parts = host.split(".")
            return ".".join(parts[-3:]) if parts[-2] in ("co", "com") and len(parts) > 2 else ".".join(parts[-2:])
    return None


def _domain_matches(email_domain: str, company: str, hint: Optional[str]) -> bool:
    if hint and (email_domain == hint or email_domain.endswith("." + hint)):
        return True
    root = email_domain.split(".")[-2] if email_domain.count(".") >= 1 else email_domain
    norm = normalize_company(company)
    if bool(norm) and len(root) >= 3 and (root in norm or norm in root.replace("-", "")):
        return True
    # Initials: tcs.com ↔ "Tata Consultancy Services", ltts.com ↔ "L&T Technology Services"
    words = [w for w in re.split(r"[^a-z0-9]+", (company or "").lower())
             if w and w not in ("pvt", "private", "ltd", "limited", "inc", "llp", "the", "of", "and", "india")]
    initials = "".join(w[0] for w in words)
    return len(initials) >= 2 and root in (initials, initials + "s")


def mx_valid(domain: str) -> Optional[bool]:
    try:
        import dns.resolver
        return len(dns.resolver.resolve(domain, "MX", lifetime=5)) > 0
    except Exception as exc:
        name = type(exc).__name__
        if name in ("NXDOMAIN", "NoAnswer", "NoNameservers"):
            return False
        return None  # network unavailable → unknown


def extract_contacts(text: str, source_url: str, company: str, hint: Optional[str],
                     check_mx: bool = True, allow_free_mail: bool = False) -> List[FoundContact]:
    if not text:
        return []
    out: List[FoundContact] = []
    seen = set()
    profiles = PROFILE_RE.findall(text)
    for m in EMAIL_RE.finditer(text):
        email = m.group(1).strip(".").lower()
        domain = email.split("@", 1)[1]
        if email in seen or NOREPLY.match(email) or domain.endswith((".png", ".jpg", ".gif")) or \
                (domain in FREE_MAIL and not allow_free_mail):
            continue
        seen.add(email)
        line_start = text.rfind("\n", 0, m.start()) + 1
        before = text[max(line_start, m.start() - 120): m.start()]
        name = designation = None
        nm = NAME_BEFORE.search(before)
        if nm and not DESIGNATION_WORDS.fullmatch(nm.group(1) or ""):
            name = nm.group(1)
            designation = nm.group(2)
        ctx = text[max(0, m.start() - 150): m.end() + 80]
        dm = DESIGNATION_WORDS.search(ctx)
        if not designation and dm:
            designation = dm.group(0).title()
        matches_domain = _domain_matches(domain, company, hint)
        mx = mx_valid(domain) if check_mx else None
        if mx is False:
            status = "invalid_domain"
        elif matches_domain and mx:
            status = "domain_match"        # published, company domain with MX; mailbox itself NOT verified
        elif matches_domain:
            status = "domain_match"
        else:
            status = "unverified"          # published in posting but domain ≠ company (e.g. agency)
        notes = "Role mailbox" if ROLE_MAILBOX.match(email) else "Named contact" if name else "Published address"
        prof = next((p for p in profiles if name and name.split()[0].lower() in p.lower()), None)
        out.append(FoundContact(email=email, name=name, designation=designation, profile_url=prof,
                                source_url=source_url, verification_status=status, notes=notes))
    return out


def find_contacts_for_job(job, http=None, check_mx: bool = True) -> List[FoundContact]:
    hint = company_domain_hint(job.job_url, job.apply_url)
    found = extract_contacts(job.description or "", job.job_url, job.company, hint, check_mx)
    if not found and http is not None and job.job_url and not job.source.endswith("_alert"):
        # Official job page only (never LinkedIn/Naukri/Indeed pages), robots.txt respected.
        try:
            from .text import html_to_text
            r = http.get(job.job_url, check_robots=True)
            found = extract_contacts(html_to_text(r.text), job.job_url, job.company, hint, check_mx)
        except Exception:
            pass
    rank = {"verified": 0, "domain_match": 1, "unverified": 2, "invalid_domain": 9}
    found.sort(key=lambda c: (rank.get(c.verification_status, 5), c.name is None))
    return [c for c in found if c.verification_status != "invalid_domain"]


# ---------------------------------------------------------------------------
# Authorized contact discovery: Hunter.io Domain Search (https://hunter.io/api-documentation)
# Hunter lists professional emails it found published on the web, with the source URLs.
# We keep ONLY emails that have at least one public source (pattern-guessed emails are dropped),
# whose position is HR / recruiting, and whose verification is not "invalid".
# ---------------------------------------------------------------------------
HR_POSITION = re.compile(r"recruit|talent|\bhr\b|human resources|people (?:partner|ops|operations|team)|hiring|"
                         r"staffing|sourcing|acquisition", re.I)


def hunter_company_contacts(company: str, http_get, api_key: str) -> dict:
    """Returns {"domain": str|None, "contacts": [FoundContact...], "error": str|None}. One API credit per call."""
    try:
        r = http_get("https://api.hunter.io/v2/domain-search",
                     params={"company": company, "department": "hr", "type": "personal", "limit": 10, "api_key": api_key})
        data = r.json().get("data") or {}
    except Exception as exc:
        return {"domain": None, "contacts": [], "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    domain = data.get("domain")
    out = []
    for e in data.get("emails") or []:
        sources = [s.get("uri") for s in (e.get("sources") or []) if s.get("uri")]
        email = (e.get("value") or "").lower()
        position = e.get("position") or ""
        verification = ((e.get("verification") or {}).get("status") or "unknown").lower()
        if not email or not sources or verification == "invalid":
            continue  # no public source = guessed pattern → never used
        if e.get("department") != "hr" and not HR_POSITION.search(position):
            continue
        dom = email.split("@")[-1]
        if dom in FREE_MAIL:
            continue
        on_company_domain = bool(domain) and (dom == domain or dom.endswith("." + domain))
        if verification == "valid" and on_company_domain:
            status = "verified"
        elif on_company_domain:
            status = "domain_match"
        else:
            status = "unverified"
        name = " ".join(x for x in [e.get("first_name"), e.get("last_name")] if x) or None
        out.append(FoundContact(
            email=email, name=name, designation=position or "HR / Talent Acquisition", profile_url=e.get("linkedin"),
            source_url=sources[0], verification_status=status,
            notes=f"Company recruiter via Hunter.io (published on {len(sources)} page(s); email check: {verification}). "
                  f"Not necessarily the person who posted this job."))
    rank = {"verified": 0, "domain_match": 1, "unverified": 2}
    out.sort(key=lambda c: (rank.get(c.verification_status, 5), not bool(re.search(r"recruit|talent", c.designation or "", re.I))))
    return {"domain": domain, "contacts": out, "error": None}
