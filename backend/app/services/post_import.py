"""Import a hiring post the user copied from LinkedIn (or anywhere) and pasted into JobPilot.

JobPilot never reads LinkedIn itself. The user pastes the post text; we extract the role, skills,
experience and the email address the recruiter PUBLISHED in the post, then create the job, a tailored
resume and an email draft for review. Nothing is invented: unknown fields stay unknown."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import GeneratedResume, HRContact, Job, JobMatch, MasterResume, utcnow
from . import email_agent
from .contact_finder import FREE_MAIL, extract_contacts
from .dedupe import canonical_url, find_duplicate, fingerprint
from .matching import best_match
from .profile import candidate_facts, get_or_create_profile, is_priority_company, profile_dict
from .resume_generator import generate_resume
from .skills import extract_skills
from .text import clean_text, parse_experience, parse_salary_lpa, summarize_extractive

_GENERIC_ROLE = re.compile(r"^(?:smart|talented|passionate|great|young|dynamic|the right|right)?\s*"
                           r"(?:coders?|candidates?|people|talents?|professionals?|freshers?|individuals?|minds?|folks)\b", re.I)
_ROLE_PATTERNS = [
    # "Data Engineers with 2+ years of experience"
    re.compile(r"^[^\w\n]*([A-Z][\w+#./ -]{2,60}?)\s+with\s+\d+(?:\.\d+)?\s*\+?\s*(?:-|to)?\s*\d*\s*\+?\s*(?:years|yrs)", re.I | re.M),
    re.compile(r"(?:role|position|job title|designation|opening)\s*[:\-–]\s*([^\n|,;]{3,80})", re.I),
    re.compile(r"(?:hiring|looking for|we need|urgent(?:ly)? (?:hiring|requirement)(?: for)?)\s*(?:for\s+)?(?:an?\s+|\d+\s+)?"
               r"([A-Z][\w+#./ -]{2,70}?)(?=\s*(?:\(|\n|,|\||!|\.|-\s|–|with\b|at\b|for\b|in\b|having\b|\d))", re.I),
]
_COMPANY_PATTERNS = [
    re.compile(r"\b([A-Z][\w&.]+(?:\s+[A-Z][\w&.]+){0,3})\s+is\s+(?:coming|hiring|looking|conducting|organi[sz]ing|inviting)"),
    re.compile(r"(?:company|client|organisation|organization)\s*[:\-–]\s*([^\n|,;]{2,60})", re.I),
    re.compile(r"\b(?:at|@|join)\s+([A-Z][\w&.]+(?:\s+[A-Z][\w&.]+){0,3})", re.M),
]
_LOCATION = re.compile(r"(?:location|job location|work location)\s*[:\-–]\s*([^\n|;]{2,60})", re.I)


def _first(patterns, text: str, reject=None) -> Optional[str]:
    for p in patterns:
        for m in p.finditer(text):
            v = clean_text(m.group(1)).strip(" -–:.,")
            if len(v) >= 2 and not (reject and reject.search(v)):
                return v
    return None


def _singular(role: str) -> str:
    # "Data Engineers" -> "Data Engineer"
    return re.sub(r"(Engineer|Developer|Analyst|Architect|Tester|Consultant|Specialist|Lead|Manager|Scientist)s\b", r"\1", role)


def guess_fields(text: str) -> Dict[str, Optional[str]]:
    title = _first(_ROLE_PATTERNS, text, reject=_GENERIC_ROLE)
    title = _singular(title) if title else None
    company = _first(_COMPANY_PATTERNS, text, reject=re.compile(r"^(?:We|Our|This|It|Who|Hiring|The)\b"))
    if not company:
        doms = [m.split("@")[1].lower() for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)]
        corp = next((d for d in doms if d not in FREE_MAIL), None)
        if corp:
            company = corp.split(".")[0].replace("-", " ").title()
    loc = _LOCATION.search(text)
    location = clean_text(loc.group(1)) if loc else None
    if not location:
        from .locations import cities_in
        found = cities_in(text)
        if found:
            # the city mentioned first in the post
            low = text.lower()
            location = min(found, key=lambda c: low.find(c.lower()) if c.lower() in low else 10**9)
    return {"title": title, "company": company, "location": location}


class ImportError_(Exception):
    pass


def import_post(db: Session, text: str, post_url: Optional[str], title: Optional[str], company: Optional[str],
                location: Optional[str], gmail=None, send_now: bool = False,
                source_note: str = "the hiring post", trusted_list: bool = False) -> Dict[str, Any]:
    text = (text or "").strip()
    if len(text) < 40:
        raise ImportError_("Paste the full post text")
    g = guess_fields(text)
    title = (title or g["title"] or "").strip()
    company = (company or g["company"] or "").strip()
    if not title or not company:
        raise ImportError_("Could not read the job title or company from the post: please type them in")
    location = (location or g["location"] or "").strip() or None
    digest = hashlib.sha1(text.encode()).hexdigest()[:16]
    url = (post_url or "").strip() or f"https://jobpilot.local/post/{digest}"
    canon, fp = canonical_url(url), fingerprint(company, title)
    dup = find_duplicate(db, "linkedin_post", digest, canon, fp)
    if dup:
        raise ImportError_(f"This job is already in JobPilot (#{dup.id})")

    prof = get_or_create_profile(db)
    full = f"{title}\n{text}"
    lo, hi, exp_text = parse_experience(full)
    smin, smax, sal = parse_salary_lpa(text)
    job = Job(source="linkedin_post", external_id=digest, company=company[:200], title=title[:300], location=location,
              experience_text=exp_text, exp_min=lo, exp_max=hi, required_skills=extract_skills(full), description=text,
              description_complete=True, summary=summarize_extractive(text), salary_text=sal, salary_min_lpa=smin,
              salary_max_lpa=smax, posted_at=utcnow(), posted_at_source="user_pasted", job_url=url, apply_url=url,
              canonical_url=canon, fingerprint=fp, is_mnc=is_priority_company(company, prof.priority_companies),
              discovered_date=_today(), raw={"imported_from": "pasted_post"})
    db.add(job)
    db.flush()
    notes = []

    # Match against master resumes.
    resumes = [{"id": r.id, "structured": r.structured, "track": r.track}
               for r in db.query(MasterResume).filter_by(is_active=True).all()]
    facts = candidate_facts(db)
    match = None
    if resumes:
        res = best_match({c.name: getattr(job, c.name) for c in job.__table__.columns}, resumes, facts)
        if trusted_list and res.rejected and (res.rejection_reason or "").startswith("Title "):
            # You picked this tech job yourself (HR list): the title check is advisory only.
            notes.append(f"Title check skipped (your own list): {res.rejection_reason}")
            res.rejected, res.rejection_reason = False, None
        match = JobMatch(job_id=job.id, master_resume_id=res.resume_id, score=res.score, breakdown=res.breakdown,
                         matched_skills=res.matched_skills, missing_skills=res.missing_skills, concerns=res.concerns,
                         reasons=res.reasons, rejected=res.rejected, rejection_reason=res.rejection_reason,
                         shortlisted=not res.rejected)
        db.add(match)
        db.flush()
    else:
        notes.append("No master resume uploaded: cannot score or build a resume")

    # Contacts: only addresses written in the post itself.
    from .email_extract import analyze, normalize
    checked = analyze(text)
    ok = {a["email"] for a in checked if a["accepted"]}
    for a in checked:
        if not a["accepted"]:
            notes.append(f"{a['email']} not used: {a['reason']}")
    found = extract_contacts(normalize(text), url, company, None, check_mx=True, allow_free_mail=True)
    contacts = []
    for c in found:
        if c.email not in ok:
            continue
        if c.verification_status == "invalid_domain":
            notes.append(f"{c.email} not used: the domain has no mail server (MX)")
            continue
        personal = c.email.split("@")[1] in FREE_MAIL
        hc = HRContact(job_id=job.id, company=company, email=c.email, name=c.name, designation=c.designation,
                       source_url=post_url or "Pasted post", verification_status="unverified" if personal else c.verification_status,
                       provider="pasted_post", company_domain=c.email.split("@")[1],
                       verification_detail="written by the recruiter in the hiring post" + (" · published for job applications" if personal else
                                           " · company domain with mail server" if c.verification_status == "domain_match" else ""),
                       notes=("Personal-domain address published in the hiring post. " if personal else "") +
                             f"Published in {source_note}")
        db.add(hc)
        contacts.append(hc)
    if not contacts:
        db.add(HRContact(job_id=job.id, company=company, email=None, verification_status="not_found",
                         source_url=post_url or "Pasted post", notes="HR Email Not Found in the post"))
        notes.append("HR Email Not Found in the post")
    db.flush()

    # Tailored resume + email draft (never sent here; Review Mode).
    resume_row = email_row = None
    if match and match.rejected:
        notes.append(f"Not a fit: {match.rejection_reason}. No resume or email created")
    elif match:
        master = db.get(MasterResume, match.master_resume_id)
        r = generate_resume(job, master, profile_dict(db), facts.years, match.matched_skills, get_settings().resumes_dir, _today())
        resume_row = GeneratedResume(job_id=job.id, master_resume_id=master.id, file_path=str(r["path"]),
                                     keywords_used=r["keywords"], summary_source=r["summary_source"])
        db.add(resume_row)
        db.flush()
        if contacts:
            best = sorted(contacts, key=lambda c: c.verification_status != "verified")[0]
            try:
                email_row = email_agent.prepare_email(db, job, best, resume_row)
                if gmail is not None and send_now:
                    # The user clicked "Import & Send" for this post: that click is the approval for this one email.
                    try:
                        email_agent.send(db, email_row, gmail, dry_run=False, approved_by_user=True)
                        if email_row.status != "sent":
                            notes.append(f"Send failed: {email_row.error}")
                    except email_agent.EmailBlocked as exc:
                        notes.append(f"Not sent, saved as Gmail draft: {exc}")
                        email_agent.create_draft(db, email_row, gmail, dry_run=False)
                elif gmail is not None and email_agent.qualifies_for_auto_send(db, email_row) is None:
                    # Auto-Send is authorized and this post qualifies (company-domain email written by the recruiter).
                    try:
                        email_agent.send(db, email_row, gmail, dry_run=False, approved_by_user=False)
                        notes.append("Auto-sent (Auto-Send is on)" if email_row.status == "sent" else f"Send failed: {email_row.error}")
                    except email_agent.EmailBlocked as exc:
                        notes.append(f"Not auto-sent: {exc}")
                        email_agent.create_draft(db, email_row, gmail, dry_run=False)
                elif gmail is not None:
                    reason = email_agent.qualifies_for_auto_send(db, email_row)
                    if reason and "Review Mode" not in reason:
                        notes.append(f"Kept for review: {reason}")
                    email_agent.create_draft(db, email_row, gmail, dry_run=False)
                elif send_now:
                    notes.append("Gmail not connected: email saved for review, not sent")
            except email_agent.EmailBlocked as exc:
                notes.append(str(exc))
    db.flush()
    return {"job_id": job.id, "title": title, "company": company, "location": location,
            "score": match.score if match else None, "contacts": [c.email for c in contacts],
            "resume": resume_row.file_path if resume_row else None,
            "email_id": email_row.id if email_row else None, "email_status": email_row.status if email_row else None,
            "notes": notes}


def _today():
    from .pipeline import today_ist
    return today_ist()
