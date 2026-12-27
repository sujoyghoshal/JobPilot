"""Application email workflow with safety rails.

States: pending_review → draft_created → (approved) → sent | failed. Also: cancelled.
  * An Application becomes `emailed` ONLY when Gmail returns a message id for a sent message.
    (`emailed` is NOT "applied on LinkedIn": JobPilot never submits LinkedIn applications.)
  * Safety stop: quota / rate-limit / suspicious-activity errors, or 3 failures in a row, halt ALL
    sending until the user presses Resume in the dashboard.
  * The same recruiter is never emailed twice within `recruiter_cooldown_days`.
  * Auto-send runs only if settings.email.auto_send_enabled (set via an explicit authorization
    phrase) AND the job meets the auto-send category rules.
  * Daily limit counts messages actually sent today (IST)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import settings_store
from ..config import get_settings
from ..models import Application, EmailMessage, GeneratedResume, HRContact, Job, utcnow
from . import email_composer
from .profile import candidate_facts, profile_dict

IST = ZoneInfo("Asia/Kolkata")


class EmailBlocked(Exception):
    pass


def ist_day_bounds_utc(day: Optional[date] = None):
    """UTC [start, end) of an IST calendar day (default: today in IST)."""
    day = day or datetime.now(IST).date()
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    to_utc = lambda d: d.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return to_utc(start), to_utc(start + timedelta(days=1))


def sent_today(db: Session) -> int:
    start, end = ist_day_bounds_utc()
    return db.query(func.count(EmailMessage.id)).filter(EmailMessage.status == "sent", EmailMessage.sent_at >= start,
                                                        EmailMessage.sent_at < end).scalar() or 0


def is_duplicate(db: Session, job: Job, to_email: str) -> Optional[str]:
    if db.query(EmailMessage).filter(EmailMessage.job_id == job.id, EmailMessage.to_email == to_email).first():
        return "An email for this job and recipient already exists"
    same_role = (db.query(EmailMessage).join(Job, Job.id == EmailMessage.job_id)
                 .filter(Job.fingerprint == job.fingerprint, EmailMessage.status.in_(["sent", "draft_created", "approved"]))
                 .first())
    if same_role:
        return f"Already emailed for the same company/role (email #{same_role.id})"
    app = db.query(Application).filter_by(job_id=job.id).first()
    if app and app.status not in ("not_applied",):
        return f"Application already in status '{app.status}'"
    return None


def prepare_email(db: Session, job: Job, contact: HRContact, resume: Optional[GeneratedResume]) -> EmailMessage:
    if not contact.email:
        raise EmailBlocked("Contact has no email")
    dup = is_duplicate(db, job, contact.email)
    if dup:
        raise EmailBlocked(dup)
    prof = profile_dict(db)
    facts = candidate_facts(db)
    matched = (job.match.matched_skills if job.match else []) or []
    subject, body, _src = email_composer.compose(job, contact, prof, facts.years, matched)
    msg = EmailMessage(job_id=job.id, contact_id=contact.id, resume_id=resume.id if resume else None,
                       to_email=contact.email, subject=subject[:500], body=body, status="pending_review",
                       mode=settings_store.get(db, "email")["mode"])
    db.add(msg)
    db.flush()
    return msg


def qualifies_for_auto_send(db: Session, msg: EmailMessage) -> Optional[str]:
    """None if it may be auto-sent, else the reason it may not."""
    cfg = settings_store.get(db, "email")
    if not (cfg.get("auto_send_enabled") and cfg.get("mode") == "auto" and cfg.get("auto_send_authorized_at")):
        return "Auto-send not authorized (Review Mode)"
    job = db.get(Job, msg.job_id)
    if job.is_demo:
        return "Demo job"
    if not job.match or job.match.rejected:
        return "Job is not a fit (rejected by matching)"
    score = job.match.score
    contact = db.get(HRContact, msg.contact_id) if msg.contact_id else None
    published = _published_by_recruiter(contact)
    if published:
        # The recruiter asked for resumes at this address in their hiring post: send when the role fits
        # your experience (technical role, not senior, stated minimum ≤ your target maximum).
        from .profile import get_or_create_profile
        max_exp = get_or_create_profile(db).target_exp_max or 3
        if job.exp_min is not None and job.exp_min > max_exp:
            return f"Post asks for {job.exp_min:g}+ years (above your {max_exp:g})"
        if score < cfg.get("auto_send_min_score_posts", 50):
            return f"Score {score} below the posts minimum {cfg.get('auto_send_min_score_posts', 50)}"
    elif score < cfg.get("auto_send_min_score", 85):
        return f"Score {score} below auto-send minimum {cfg.get('auto_send_min_score')}"
    if cfg.get("auto_send_require_verified_contact", True) and not (
            contact and (contact.verification_status == "verified" or
                         (published and cfg.get("auto_send_allow_published_emails", True)))):
        return "Contact not verified"
    return None


def _published_by_recruiter(contact: Optional[HRContact]) -> bool:
    """An address the recruiter wrote in their own hiring post next to recruitment wording:
    a company domain that matches the company, or a gmail/outlook address explicitly published for applications."""
    if not contact or not contact.email or contact.provider not in ("pasted_post", "posting", "linkedin_post_email"):
        return False
    from .contact_finder import FREE_MAIL
    if contact.email.split("@")[-1] in FREE_MAIL:
        return "published for job applications" in (contact.verification_detail or "")
    return contact.verification_status == "domain_match"


def _attachment(db: Session, msg: EmailMessage) -> Optional[Path]:
    if msg.resume_id:
        r = db.get(GeneratedResume, msg.resume_id)
        if r and Path(r.file_path).exists():
            return Path(r.file_path)
    return None


def create_draft(db: Session, msg: EmailMessage, gmail, dry_run: bool) -> EmailMessage:
    if msg.gmail_draft_id or msg.status in ("sent", "cancelled"):
        return msg
    if dry_run:
        msg.error = "[dry-run] Draft not created"
        return msg
    try:
        res = gmail.create_draft(msg.to_email, msg.subject, msg.body, _attachment(db, msg))
        msg.gmail_draft_id = res.get("id")
        msg.gmail_message_id = (res.get("message") or {}).get("id")  # draft's message id (not a sent message)
        msg.status = "draft_created"
        msg.error = None
    except Exception as exc:
        msg.error = f"Draft creation failed: {exc}"
    return msg


def send(db: Session, msg: EmailMessage, gmail, dry_run: bool, approved_by_user: bool) -> EmailMessage:
    """Send one message. `approved_by_user` is True only for an explicit click in the dashboard."""
    if msg.status == "sent":
        raise EmailBlocked("Already sent")
    if msg.status == "cancelled":
        raise EmailBlocked("Email was cancelled")
    if not approved_by_user:
        reason = qualifies_for_auto_send(db, msg)
        if reason:
            raise EmailBlocked(reason)
    job = db.get(Job, msg.job_id)
    if job.is_demo:
        raise EmailBlocked("Demo jobs can never be emailed")
    ecfg = settings_store.get(db, "email")
    if ecfg.get("sending_halted"):
        raise EmailBlocked(f"Sending is paused by the safety stop: {ecfg['sending_halted'].get('reason')}. "
                           "Check Gmail, then press Resume sending.")
    cool = recruiter_cooldown_block(db, msg)
    if cool:
        raise EmailBlocked(cool)
    limit = min(ecfg.get("daily_limit", 10), settings_store.MAX_DAILY_EMAILS)
    if sent_today(db) >= limit:
        raise EmailBlocked(f"Daily email limit reached ({limit})")
    other = (db.query(EmailMessage).filter(EmailMessage.id != msg.id, EmailMessage.status == "sent")
             .join(Job, Job.id == EmailMessage.job_id).filter(Job.fingerprint == job.fingerprint).first())
    if other:
        raise EmailBlocked("An application for this company/role was already sent")
    if dry_run or get_settings().dry_run:
        msg.error = "[dry-run] Not sent"
        return msg
    msg.status, msg.attempts = "sending", (msg.attempts or 0) + 1
    db.flush()
    try:
        if msg.gmail_draft_id and gmail.draft_exists(msg.gmail_draft_id):
            res = gmail.send_draft(msg.gmail_draft_id)
        else:
            res = gmail.send(msg.to_email, msg.subject, msg.body, _attachment(db, msg))
        sent_id = res.get("id")
        if not sent_id or "SENT" not in (res.get("labelIds") or ["SENT"]):
            raise RuntimeError(f"Gmail did not confirm send: {res}")
        msg.gmail_message_id, msg.gmail_thread_id = sent_id, res.get("threadId")
        att = _attachment(db, msg)
        msg.attachment_filename = att.name if att else None
        msg.status, msg.sent_at, msg.error = "sent", utcnow(), None
        app = db.query(Application).filter_by(job_id=job.id).first() or Application(job_id=job.id)
        if app.status in (None, "not_applied", "no_response"):
            app.status = "emailed"
        app.channel, app.applied_at = "email", msg.sent_at
        follow = settings_store.get(db, "email").get("follow_up_days", 7)
        app.follow_up_date = (msg.sent_at + timedelta(days=follow)).date()
        db.add(app)
        settings_store.set_value(db, "_send_failures", 0)
    except Exception as exc:
        msg.status, msg.error = "failed", str(exc)[:2000]
        _record_failure(db, str(exc))
    db.flush()
    return msg


_HALT_ERRORS = ("429", "quota", "ratelimit", "rate limit", "userratelimitexceeded", "dailylimitexceeded",
                "suspicious", "unusual activity", "403", "invalid_grant", "too many")


def _record_failure(db: Session, err: str) -> None:
    n = int(settings_store.get(db, "_send_failures") or 0) + 1
    settings_store.set_value(db, "_send_failures", n)
    low = err.lower().replace(" ", "")
    if any(k.replace(" ", "") in low for k in _HALT_ERRORS):
        settings_store.halt_sending(db, f"Gmail error: {err[:200]}")
    elif n >= 3:
        settings_store.halt_sending(db, f"{n} send failures in a row (last: {err[:150]})")


def recruiter_cooldown_block(db: Session, msg: EmailMessage) -> Optional[str]:
    days = int(settings_store.get(db, "email").get("recruiter_cooldown_days", 30) or 0)
    if days <= 0:
        return None
    since = utcnow() - timedelta(days=days)
    prev = (db.query(EmailMessage).filter(EmailMessage.id != msg.id, func.lower(EmailMessage.to_email) == msg.to_email.lower(),
                                          EmailMessage.status == "sent", EmailMessage.sent_at >= since).first())
    if prev:
        return f"{msg.to_email} was already emailed on {prev.sent_at:%d %b %Y}; waiting {days} days before contacting again"
    return None


def reconcile_stuck_sends(db: Session, gmail) -> int:
    """After a crash/timeout an email can stay in `sending`. Look in Gmail's Sent folder: if it was really sent,
    record the real message id; otherwise mark it failed so it is never sent twice by accident."""
    fixed = 0
    cutoff = utcnow() - timedelta(minutes=10)
    for msg in db.query(EmailMessage).filter(EmailMessage.status == "sending").all():
        if msg.created_at and msg.created_at > cutoff and (msg.sent_at is None or msg.sent_at > cutoff):
            continue  # may still be in progress
        subject = msg.subject.replace('"', "")[:120]
        try:
            ids = gmail.search(f'in:sent to:{msg.to_email} subject:"{subject}"', max_results=3)
        except Exception:
            continue
        if ids:
            m = gmail.get_message(ids[0], fmt="minimal")
            msg.status, msg.gmail_message_id, msg.gmail_thread_id = "sent", m.get("id"), m.get("threadId")
            msg.sent_at = msg.sent_at or utcnow()
            msg.error = "Recovered after interruption: found in Gmail Sent folder"
            app = db.query(Application).filter_by(job_id=msg.job_id).first() or Application(job_id=msg.job_id)
            if app.status in (None, "not_applied"):
                app.status = "emailed"
            app.channel, app.applied_at = "email", msg.sent_at
            db.add(app)
        else:
            msg.status, msg.error = "failed", "Interrupted while sending and not found in Gmail Sent folder"
        fixed += 1
    db.flush()
    return fixed
