from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional

from .models import Application, EmailMessage, GeneratedResume, HRContact, Interview, Job, JobMatch, MasterResume, ReplyEvent


def _iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


def job_out(j: Job, full: bool = False) -> Dict[str, Any]:
    d = {
        "id": j.id, "source": j.source, "external_id": j.external_id, "company": j.company, "title": j.title,
        "location": j.location, "employment_type": j.employment_type, "experience_text": j.experience_text,
        "exp_min": j.exp_min, "exp_max": j.exp_max, "required_skills": j.required_skills,
        "salary_text": j.salary_text, "salary_min_lpa": j.salary_min_lpa, "salary_max_lpa": j.salary_max_lpa,
        "posted_at": _iso(j.posted_at), "posted_at_source": j.posted_at_source, "job_url": j.job_url,
        "apply_url": j.apply_url or j.job_url, "is_mnc": j.is_mnc, "is_demo": j.is_demo,
        "discovered_at": _iso(j.discovered_at), "discovered_date": _iso(j.discovered_date), "summary": j.summary,
        "description_complete": j.description_complete, "pipeline_state": j.pipeline_state or {},
        "match": match_out(j.match) if j.match else None,
        "contacts_count": len([c for c in j.contacts if c.email]),
        "application_status": j.application.status if j.application else "not_applied",
    }
    if full:
        d["description"] = j.description
        d["contacts"] = [contact_out(c) for c in j.contacts]
    return d


def match_out(m: JobMatch) -> Dict[str, Any]:
    return {"score": m.score, "breakdown": m.breakdown, "matched_skills": m.matched_skills,
            "missing_skills": m.missing_skills, "concerns": m.concerns, "reasons": m.reasons, "rejected": m.rejected,
            "rejection_reason": m.rejection_reason, "shortlisted": m.shortlisted, "shortlist_note": m.shortlist_note,
            "master_resume_id": m.master_resume_id}


def contact_out(c: HRContact, job: Optional[Job] = None) -> Dict[str, Any]:
    d = {"id": c.id, "job_id": c.job_id, "name": c.name, "designation": c.designation, "company": c.company,
         "email": c.email, "profile_url": c.profile_url, "source_url": c.source_url,
         "verification_status": c.verification_status, "notes": c.notes, "created_at": _iso(c.created_at),
         "provider": c.provider, "company_domain": c.company_domain, "confidence": c.confidence,
         "verification_detail": c.verification_detail, "verified_at": _iso(c.verified_at)}
    if job is not None:
        d.update(job_title=job.title, apply_url=job.apply_url or job.job_url, is_demo=job.is_demo)
    return d


def master_resume_out(r: MasterResume, full: bool = False) -> Dict[str, Any]:
    d = {"id": r.id, "name": r.name, "track": r.track, "original_filename": r.original_filename,
         "is_active": r.is_active, "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at),
         "skills_count": sum(len(v) for v in (r.structured.get("skills") or {}).values()),
         "experience_count": len(r.structured.get("experience") or [])}
    if full:
        d["structured"] = r.structured
        d["raw_text"] = r.raw_text
    return d


def generated_resume_out(g: GeneratedResume, job: Optional[Job] = None) -> Dict[str, Any]:
    return {"id": g.id, "job_id": g.job_id, "master_resume_id": g.master_resume_id, "file_name": Path(g.file_path).name,
            "folder": Path(g.file_path).parent.name, "keywords_used": g.keywords_used, "summary_source": g.summary_source,
            "created_at": _iso(g.created_at), "exists": Path(g.file_path).exists(),
            "company": job.company if job else None, "job_title": job.title if job else None}


def email_out(e: EmailMessage, job: Optional[Job] = None) -> Dict[str, Any]:
    return {"id": e.id, "job_id": e.job_id, "contact_id": e.contact_id, "resume_id": e.resume_id, "to_email": e.to_email,
            "subject": e.subject, "body": e.body, "status": e.status, "mode": e.mode, "gmail_draft_id": e.gmail_draft_id,
            "gmail_message_id": e.gmail_message_id if e.status == "sent" else None,
            "gmail_thread_id": e.gmail_thread_id, "error": e.error, "attempts": e.attempts,
            "created_at": _iso(e.created_at), "sent_at": _iso(e.sent_at), "attachment_filename": e.attachment_filename,
            "company": job.company if job else None, "job_title": job.title if job else None,
            "match_score": job.match.score if job and job.match else None}


def reply_out(r: ReplyEvent) -> Dict[str, Any]:
    return {"id": r.id, "gmail_message_id": r.gmail_message_id, "gmail_thread_id": r.gmail_thread_id,
            "from_email": r.from_email, "subject": r.subject, "snippet": r.snippet, "category": r.category,
            "confidence": r.confidence, "received_at": _iso(r.received_at),
            "gmail_link": f"https://mail.google.com/mail/u/0/#all/{r.gmail_thread_id or r.gmail_message_id}"}


def application_out(a: Application) -> Dict[str, Any]:
    j = a.job
    return {"id": a.id, "job_id": a.job_id, "status": a.status, "channel": a.channel, "applied_at": _iso(a.applied_at),
            "follow_up_date": _iso(a.follow_up_date), "recruiter_response": a.recruiter_response, "notes": a.notes,
            "updated_at": _iso(a.updated_at), "company": j.company, "job_title": j.title, "location": j.location,
            "apply_url": j.apply_url or j.job_url, "is_demo": j.is_demo, "match_score": j.match.score if j.match else None,
            "replies": [reply_out(r) for r in sorted(a.replies, key=lambda r: r.received_at or r.created_at, reverse=True)],
            "interviews_count": len(a.interviews)}


def interview_out(i: Interview) -> Dict[str, Any]:
    j = i.application.job
    return {"id": i.id, "application_id": i.application_id, "round_name": i.round_name, "scheduled_at": _iso(i.scheduled_at),
            "mode": i.mode, "status": i.status, "notes": i.notes, "source_reply_id": i.source_reply_id,
            "company": j.company, "job_title": j.title, "created_at": _iso(i.created_at)}
