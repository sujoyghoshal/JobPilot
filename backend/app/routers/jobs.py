"""Jobs, matches and HR contacts."""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, HttpUrl
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Application, GeneratedResume, HRContact, Job, JobMatch, MasterResume
from ..security import require_admin
from ..serializers import contact_out, job_out
from ..services.contact_finder import FREE_MAIL, _domain_matches, company_domain_hint, mx_valid
from ..services.matching import best_match
from ..services.profile import candidate_facts
from ..services.skills import extract_skills
from ..services.text import parse_experience, parse_salary_lpa, summarize_extractive

router = APIRouter(prefix="/api", tags=["jobs"], dependencies=[Depends(require_admin)])


def _filtered(db: Session, date_from, date_to, q, role, location, min_score, status, shortlisted, include_demo, source):
    query = db.query(Job).options(selectinload(Job.match), selectinload(Job.contacts), selectinload(Job.application))
    if date_from:
        query = query.filter(Job.discovered_date >= date_from)
    if date_to:
        query = query.filter(Job.discovered_date <= date_to)
    if q:
        query = query.filter(Job.company.ilike(f"%{q}%"))
    if role:
        query = query.filter(Job.title.ilike(f"%{role}%"))
    if location:
        query = query.filter(Job.location.ilike(f"%{location}%"))
    if source:
        query = query.filter(Job.source == source)
    if not include_demo:
        query = query.filter(Job.is_demo.is_(False))
    if min_score is not None or shortlisted:
        query = query.join(JobMatch)
        if min_score is not None:
            query = query.filter(JobMatch.score >= min_score)
        if shortlisted:
            query = query.filter(JobMatch.shortlisted.is_(True))
    if status:
        if status == "not_applied":
            query = query.outerjoin(Application).filter(or_(Application.id.is_(None), Application.status == "not_applied"))
        else:
            query = query.join(Application).filter(Application.status == status)
    return query


@router.get("/jobs")
def list_jobs(date_from: Optional[date] = None, date_to: Optional[date] = None, q: Optional[str] = None,
              role: Optional[str] = None, location: Optional[str] = None, min_score: Optional[float] = None,
              status: Optional[str] = None, shortlisted: bool = False, include_demo: bool = True,
              source: Optional[str] = None, limit: int = Query(200, le=1000), offset: int = 0,
              db: Session = Depends(get_db)):
    query = _filtered(db, date_from, date_to, q, role, location, min_score, status, shortlisted, include_demo, source)
    total = query.count()
    if min_score is not None or shortlisted:
        query = query.order_by(JobMatch.score.desc(), Job.id.desc())
    else:
        query = query.order_by(Job.discovered_at.desc(), Job.id.desc())
    return {"total": total, "items": [job_out(j) for j in query.offset(offset).limit(limit).all()]}


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id) or _404()
    return job_out(job, full=True)


@router.post("/jobs/{job_id}/rematch")
def rematch(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id) or _404()
    resumes = [{"id": r.id, "structured": r.structured, "track": r.track} for r in db.query(MasterResume).filter_by(is_active=True)]
    if not resumes:
        raise HTTPException(409, "Upload a master resume first")
    res = best_match({c.name: getattr(job, c.name) for c in job.__table__.columns}, resumes, candidate_facts(db))
    m = job.match or JobMatch(job_id=job.id)
    keep_shortlist = m.shortlisted
    for k, v in dict(master_resume_id=res.resume_id, score=res.score, breakdown=res.breakdown, matched_skills=res.matched_skills,
                     missing_skills=res.missing_skills, concerns=res.concerns, reasons=res.reasons, rejected=res.rejected,
                     rejection_reason=res.rejection_reason).items():
        setattr(m, k, v)
    m.shortlisted = keep_shortlist and not res.rejected
    db.add(m)
    db.commit()
    return job_out(job, full=True)


class DescriptionIn(BaseModel):
    description: str


@router.put("/jobs/{job_id}/description")
def set_description(job_id: int, body: DescriptionIn, db: Session = Depends(get_db)):
    """The user pastes the full JD they read on LinkedIn; we re-extract skills/experience/salary and rescore."""
    job = db.get(Job, job_id) or _404()
    text = body.description.strip()
    if len(text) < 80:
        raise HTTPException(422, "Paste the full job description (at least a few sentences)")
    job.description = text[:50000]
    job.description_complete = True
    full = f"{job.title}\n{text}"
    job.required_skills = extract_skills(full)
    lo, hi, exp_text = parse_experience(full)
    job.exp_min, job.exp_max, job.experience_text = lo, hi, exp_text
    if job.salary_min_lpa is None and job.salary_max_lpa is None:
        smin, smax, sal_text = parse_salary_lpa(text)
        job.salary_min_lpa, job.salary_max_lpa, job.salary_text = smin, smax, sal_text or job.salary_text
    job.summary = summarize_extractive(text)
    raw = dict(job.raw or {})
    raw["description_source"] = "pasted_by_user"
    job.raw = raw
    db.commit()  # keep the pasted text even if scoring cannot run yet
    if not db.query(MasterResume).filter_by(is_active=True).first():
        return job_out(job, full=True)
    return rematch(job_id, db)


class ShortlistIn(BaseModel):
    shortlisted: bool


@router.post("/jobs/{job_id}/shortlist")
def set_shortlist(job_id: int, body: ShortlistIn, db: Session = Depends(get_db)):
    job = db.get(Job, job_id) or _404()
    if not job.match:
        raise HTTPException(409, "Job not matched yet")
    job.match.shortlisted = body.shortlisted
    job.match.shortlist_note = "Manually shortlisted" if body.shortlisted else "Manually removed"
    db.commit()
    return job_out(job)


@router.delete("/jobs/{job_id}")
def delete_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id) or _404()
    db.delete(job)
    db.commit()
    return {"ok": True}


# ---------------- Contacts ----------------

@router.get("/contacts")
def list_contacts(q: Optional[str] = None, status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(HRContact, Job).join(Job, Job.id == HRContact.job_id)
    if q:
        query = query.filter(or_(HRContact.company.ilike(f"%{q}%"), HRContact.name.ilike(f"%{q}%"), HRContact.email.ilike(f"%{q}%")))
    if status:
        query = query.filter(HRContact.verification_status == status)
    return [contact_out(c, j) for c, j in query.order_by(HRContact.id.desc()).limit(1000).all()]


class ContactIn(BaseModel):
    name: Optional[str] = None
    designation: Optional[str] = None
    email: EmailStr
    profile_url: Optional[HttpUrl] = None
    source_url: HttpUrl  # where you saw it publicly: required so every contact is traceable


@router.post("/jobs/{job_id}/contacts")
def add_contact(job_id: int, body: ContactIn, db: Session = Depends(get_db)):
    """Add a contact you found published (e.g. on the company's careers page). The source URL is required."""
    job = db.get(Job, job_id) or _404()
    email = body.email.lower()
    domain = email.split("@")[1]
    if domain in FREE_MAIL:
        raise HTTPException(422, "Personal email domains are not accepted; use a professional address")
    if db.query(HRContact).filter_by(job_id=job_id, email=email).first():
        raise HTTPException(409, "Contact already exists for this job")
    matches = _domain_matches(domain, job.company, company_domain_hint(job.job_url, job.apply_url))
    mx = mx_valid(domain)
    status = "invalid_domain" if mx is False else "domain_match" if matches else "unverified"  # mailbox not verified
    db.query(HRContact).filter_by(job_id=job_id, verification_status="not_found").delete()
    c = HRContact(job_id=job_id, company=job.company, email=email, name=body.name, designation=body.designation,
                  profile_url=str(body.profile_url) if body.profile_url else None, source_url=str(body.source_url),
                  verification_status=status, notes="Added manually")
    db.add(c)
    db.commit()
    return contact_out(c, job)


@router.delete("/contacts/{cid}")
def delete_contact(cid: int, db: Session = Depends(get_db)):
    c = db.get(HRContact, cid) or _404()
    db.delete(c)
    db.commit()
    return {"ok": True}


def _404():
    raise HTTPException(404, "Not found")


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, db: Session = Depends(get_db)):
    """Retry the failed / missing steps for one job (recruiter lookup, resume, email) without repeating done ones."""
    from ..services.pipeline import Pipeline
    job = db.get(Job, job_id) or _404()
    if not job.match or job.match.rejected:
        raise HTTPException(409, "This job is not shortlisted (rejected or not scored)")
    p = Pipeline("retry")
    done = []
    if not any(c.email for c in job.contacts):
        # forget the cached "nothing found" so providers are asked again
        from .. import settings_store
        cache = settings_store.get(db, "_recruiter_cache") or {}
        cache.pop(job.company.strip().lower(), None)
        settings_store.set_value(db, "_recruiter_cache", cache)
        from ..services.recruiter_discovery import RecruiterAgent
        found = p.contacts_for_job(db, job, RecruiterAgent(db))
        done.append("recruiter lookup: " + ("found" if found else "HR_EMAIL_NOT_FOUND"))
        db.flush()
        db.refresh(job)
    if not db.query(GeneratedResume).filter_by(job_id=job.id).first():
        done.append("resume: " + ("created" if p.resume_for_job(db, job) else "failed"))
        db.flush()
    gm = None
    try:
        from ..services.gmail_service import GmailClient
        gm = GmailClient(db)
    except Exception:
        pass
    st = p.email_for_job(db, job, gm)
    if st:
        done.append(f"email: {st}")
    db.commit()
    db.refresh(job)
    return {"steps": done, "pipeline_state": job.pipeline_state, "job": job_out(job, full=True)}
