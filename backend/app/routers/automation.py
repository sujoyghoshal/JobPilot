"""Automation control, logs and dashboard metrics."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import settings_store
from ..automation_log import log_event
from ..config import get_settings
from ..database import get_db
from ..models import (Application, AutomationLog, AutomationRun, EmailMessage, GeneratedResume, HRContact, Interview, Job,
                      JobMatch, ReplyEvent)
from ..scheduler import next_run_time
from ..security import require_admin, require_admin_or_api_key
from ..services.email_agent import ist_day_bounds_utc
from ..services.pipeline import _run_lock, run_in_background, today_ist

router = APIRouter(prefix="/api/automation", tags=["automation"])


class RunIn(BaseModel):
    dry_run: bool = False
    force: bool = False
    trigger: str = "manual"


@router.post("/run")
def run_now(body: RunIn = RunIn(), who: str = Depends(require_admin_or_api_key)):
    trigger = "n8n" if who == "automation" else "manual"
    if _run_lock.locked():
        return {"started": False, "reason": "A run is already in progress"}
    run_in_background(trigger, dry_run=body.dry_run, force=body.force)
    return {"started": True, "trigger": trigger, "dry_run": body.dry_run}


@router.post("/pause", dependencies=[Depends(require_admin_or_api_key)])
def pause(db: Session = Depends(get_db)):
    settings_store.set_value(db, "automation_paused", True)
    db.commit()
    log_event("control", "Automation paused")
    return {"paused": True}


@router.post("/resume", dependencies=[Depends(require_admin_or_api_key)])
def resume(db: Session = Depends(get_db)):
    settings_store.set_value(db, "automation_paused", False)
    db.commit()
    log_event("control", "Automation resumed")
    return {"paused": False}


@router.get("/status", dependencies=[Depends(require_admin_or_api_key)])
def status(db: Session = Depends(get_db)):
    cfg = settings_store.get_all(db)
    last = db.query(AutomationRun).order_by(AutomationRun.id.desc()).first()
    s = get_settings()
    return {"paused": cfg["automation_paused"], "running": _run_lock.locked(), "dry_run": cfg["dry_run"] or s.dry_run,
            "email_mode": cfg["email"]["mode"], "auto_send_enabled": cfg["email"].get("auto_send_enabled", False),
            "sending_halted": cfg["email"].get("sending_halted"), "daily_email_limit": cfg["email"].get("daily_limit"),
            "max_jobs_per_day": cfg.get("max_jobs_per_day"), "match_threshold": cfg.get("match_threshold"),
            "linkedin_only": (cfg.get("sources") or {}).get("linkedin_only", False), "scheduler_backend": s.scheduler_backend, "next_run": next_run_time(),
            "schedule": f"{s.schedule_hour:02d}:{s.schedule_minute:02d} {s.timezone}", "demo_mode": s.demo_allowed,
            "app_env": s.app_env,
            "last_run": None if not last else {"id": last.id, "status": last.status, "trigger": last.trigger,
                                               "started_at": last.started_at.isoformat(),
                                               "finished_at": last.finished_at.isoformat() if last.finished_at else None,
                                               "stats": last.stats, "dry_run": last.dry_run, "error": last.error}}


@router.get("/runs", dependencies=[Depends(require_admin)])
def runs(limit: int = Query(50, le=500), db: Session = Depends(get_db)):
    return [{"id": r.id, "trigger": r.trigger, "run_date": r.run_date.isoformat(), "status": r.status, "dry_run": r.dry_run,
             "stats": r.stats, "started_at": r.started_at.isoformat(),
             "finished_at": r.finished_at.isoformat() if r.finished_at else None, "error": r.error}
            for r in db.query(AutomationRun).order_by(AutomationRun.id.desc()).limit(limit).all()]


@router.get("/logs", dependencies=[Depends(require_admin)])
def logs(run_id: Optional[int] = None, level: Optional[str] = None, step: Optional[str] = None,
         limit: int = Query(300, le=2000), db: Session = Depends(get_db)):
    q = db.query(AutomationLog)
    if run_id:
        q = q.filter(AutomationLog.run_id == run_id)
    if level:
        q = q.filter(AutomationLog.level == level.upper())
    if step:
        q = q.filter(AutomationLog.step.like(f"{step}%"))
    return [{"id": l.id, "run_id": l.run_id, "step": l.step, "level": l.level, "message": l.message, "details": l.details,
             "created_at": l.created_at.isoformat()} for l in q.order_by(AutomationLog.id.desc()).limit(limit).all()]


@router.get("/dashboard", dependencies=[Depends(require_admin)])
def dashboard(day: Optional[date] = None, include_demo: bool = False, db: Session = Depends(get_db)):
    day = day or today_ist()
    start, end = ist_day_bounds_utc(day)
    demo = [] if include_demo else [Job.is_demo.is_(False)]

    def count(q):
        return q.scalar() or 0

    jobs_today = count(db.query(func.count(Job.id)).filter(Job.discovered_date == day, *demo))
    matched_today = count(db.query(func.count(JobMatch.id)).join(Job).filter(Job.discovered_date == day, JobMatch.shortlisted.is_(True), *demo))
    contacts_today = count(db.query(func.count(func.distinct(HRContact.job_id))).join(Job).filter(
        Job.discovered_date == day, HRContact.email.isnot(None), *demo))
    resumes_today = count(db.query(func.count(GeneratedResume.id)).filter(GeneratedResume.created_at >= start, GeneratedResume.created_at < end))
    sent_today = count(db.query(func.count(EmailMessage.id)).filter(EmailMessage.status == "sent", EmailMessage.sent_at >= start, EmailMessage.sent_at < end))
    hr_collected = count(db.query(func.count(func.distinct(HRContact.email))).join(Job).filter(
        Job.discovered_date == day, HRContact.email.isnot(None), *demo))
    hr_from_list = count(db.query(func.count(func.distinct(HRContact.email))).join(Job).filter(
        Job.discovered_date == day, HRContact.email.isnot(None), HRContact.notes.like("%your HR list file%"), *demo))
    verified_today = count(db.query(func.count(func.distinct(HRContact.job_id))).join(Job).filter(
        Job.discovered_date == day, HRContact.email.isnot(None), HRContact.verification_status == "verified", *demo))
    pending_today = count(db.query(func.count(EmailMessage.id)).join(Job, Job.id == EmailMessage.job_id).filter(
        Job.discovered_date == day, EmailMessage.status.in_(["pending_review", "draft_created", "approved"]), *demo))
    failed_emails_today = count(db.query(func.count(EmailMessage.id)).filter(
        EmailMessage.status.in_(["failed", "bounced"]), EmailMessage.created_at >= start, EmailMessage.created_at < end))
    recruiters_today = count(db.query(func.count(func.distinct(HRContact.job_id))).join(Job).filter(
        Job.discovered_date == day, HRContact.email.isnot(None), *demo))
    hr_not_found_today = count(db.query(func.count(func.distinct(HRContact.job_id))).join(Job).filter(
        Job.discovered_date == day, HRContact.verification_status == "not_found", *demo))
    drafted_today = count(db.query(func.count(EmailMessage.id)).filter(
        EmailMessage.status == "draft_created", EmailMessage.created_at >= start, EmailMessage.created_at < end))
    eligible_today = count(db.query(func.count(JobMatch.id)).join(Job).filter(
        Job.discovered_date == day, JobMatch.rejected.is_(False), *demo))
    failed_today = count(db.query(func.count(AutomationLog.id)).filter(AutomationLog.level == "ERROR", AutomationLog.created_at >= start, AutomationLog.created_at < end))

    totals = {
        "jobs": count(db.query(func.count(Job.id)).filter(*demo)),
        "matched": count(db.query(func.count(JobMatch.id)).join(Job).filter(JobMatch.shortlisted.is_(True), *demo)),
        "contacts": count(db.query(func.count(HRContact.id)).filter(HRContact.email.isnot(None))),
        "resumes": count(db.query(func.count(GeneratedResume.id))),
        "emails_sent": count(db.query(func.count(EmailMessage.id)).filter(EmailMessage.status == "sent")),
        "drafts_pending": count(db.query(func.count(EmailMessage.id)).filter(EmailMessage.status.in_(["pending_review", "draft_created"]))),
        "applications": count(db.query(func.count(Application.id)).filter(Application.status != "not_applied")),
        "replies": count(db.query(func.count(ReplyEvent.id))),
        "interviews": count(db.query(func.count(Interview.id))),
        "offers": count(db.query(func.count(Application.id)).filter(Application.status == "offer")),
    }
    trend = []
    for i in range(13, -1, -1):
        d = day - timedelta(days=i)
        trend.append({
            "date": d.isoformat(),
            "discovered": count(db.query(func.count(Job.id)).filter(Job.discovered_date == d, *demo)),
            "shortlisted": count(db.query(func.count(JobMatch.id)).join(Job).filter(Job.discovered_date == d, JobMatch.shortlisted.is_(True), *demo)),
        })
    status_breakdown = dict(db.query(Application.status, func.count(Application.id)).group_by(Application.status).all())
    top = (db.query(Job, JobMatch).join(JobMatch).filter(Job.discovered_date == day, JobMatch.shortlisted.is_(True), *demo)
           .order_by(JobMatch.score.desc()).limit(8).all())
    return {
        "day": day.isoformat(),
        "today": {"jobs_discovered": jobs_today, "matched_jobs": matched_today, "hr_contacts_found": contacts_today,
                  "resumes_generated": resumes_today, "emails_sent": sent_today,
                  "applications_confirmed": totals["applications"], "recruiter_replies": totals["replies"],
                  "interview_invitations": totals["interviews"], "failed_tasks": failed_today,
                  "max_jobs_target": settings_store.get(db, "max_jobs_per_day"), "verified_hr_emails": verified_today,
                  "hr_emails_collected": hr_collected, "hr_from_list": hr_from_list,
                  "pending_emails": pending_today, "failed_emails": failed_emails_today,
                  "eligible_jobs": eligible_today, "recruiters_identified": recruiters_today,
                  "hr_not_found": hr_not_found_today, "emails_drafted": drafted_today},
        "totals": totals, "trend": trend, "status_breakdown": status_breakdown,
        "top_matches": [{"id": j.id, "company": j.company, "title": j.title, "location": j.location, "score": m.score,
                         "is_demo": j.is_demo, "apply_url": j.apply_url or j.job_url} for j, m in top],
    }


class ResetIn(BaseModel):
    confirm: str


@router.post("/reset-and-run", dependencies=[Depends(require_admin)])
def reset_and_run(body: ResetIn, db: Session = Depends(get_db)):
    """Back up, delete all jobs / matches / contacts / resumes / emails / applications / logs, then fetch again.
    Keeps your profile, master resumes, settings and the Gmail connection."""
    if body.confirm != "DELETE":
        raise HTTPException(422, 'Type DELETE to confirm')
    if _run_lock.locked():
        raise HTTPException(409, "A run is in progress; try again when it finishes")
    from ..models import AppSetting
    from ..services import backup
    name = backup.create_backup().name
    for model in (Interview, ReplyEvent, Application, EmailMessage, GeneratedResume, HRContact, JobMatch, Job,
                  AutomationLog, AutomationRun):
        db.query(model).delete(synchronize_session=False)
    db.query(AppSetting).filter(AppSetting.key.in_(["_hunter_cache", "_send_failures"])).delete(synchronize_session=False)
    db.commit()
    s = get_settings()
    removed = 0
    for folder in (s.resumes_dir, s.exports_dir):
        for f in folder.rglob("*"):
            if f.is_file() and f.suffix.lower() in (".pdf", ".xlsx"):
                f.unlink()
                removed += 1
        for d in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
            if not any(d.iterdir()):
                d.rmdir()
    log_event("control", f"All job data deleted by admin (backup {name}, {removed} files removed); fetching again", "WARNING")
    run_in_background("manual", force=True)
    return {"backup": name, "files_removed": removed, "started": True}


@router.post("/open-linkedin", dependencies=[Depends(require_admin)])
def open_linkedin(db: Session = Depends(get_db)):
    """Open LinkedIn post/job searches (past 24 h, India) in Chrome on this Mac."""
    from ..services.linkedin_tabs import open_in_chrome, search_urls
    cfg = settings_store.get(db, "linkedin_tabs") or {}
    urls = search_urls(cfg.get("post_queries") or None, cfg.get("job_query") or None)
    try:
        where = open_in_chrome(urls)
    except Exception as exc:
        raise HTTPException(500, f"Could not open the browser: {exc}")
    log_event("linkedin", f"Opened {len(urls)} LinkedIn searches in {where}")
    return {"opened": urls, "browser": where}
