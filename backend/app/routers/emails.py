"""Email drafts and sending. Every send from here is an explicit user action."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..automation_log import log_event
from ..database import get_db
from ..models import EmailMessage, GeneratedResume, HRContact, Job
from ..security import require_admin
from ..serializers import email_out
from ..services import email_agent
from ..services.google_auth import GoogleNotConnected

router = APIRouter(prefix="/api/emails", tags=["emails"], dependencies=[Depends(require_admin)])


def _gmail(db):
    from ..services.gmail_service import GmailClient
    try:
        return GmailClient(db)
    except GoogleNotConnected as exc:
        raise HTTPException(409, str(exc))


@router.get("")
def list_emails(status: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(EmailMessage, Job).join(Job, Job.id == EmailMessage.job_id)
    if status == "drafts":
        q = q.filter(EmailMessage.status.in_(["pending_review", "draft_created", "approved"]))
    elif status == "failed":
        q = q.filter(EmailMessage.status.in_(["failed", "bounced", "sending"]))
    elif status:
        q = q.filter(EmailMessage.status == status)
    return {"items": [email_out(e, j) for e, j in q.order_by(EmailMessage.id.desc()).limit(500).all()],
            "sent_today": email_agent.sent_today(db)}


@router.get("/{eid}")
def get_email(eid: int, db: Session = Depends(get_db)):
    e = db.get(EmailMessage, eid) or _404()
    return email_out(e, db.get(Job, e.job_id))


class PrepareIn(BaseModel):
    job_id: int
    contact_id: int


@router.post("/prepare")
def prepare(body: PrepareIn, db: Session = Depends(get_db)):
    job = db.get(Job, body.job_id) or _404()
    contact = db.get(HRContact, body.contact_id) or _404()
    if contact.job_id != job.id:
        raise HTTPException(422, "Contact does not belong to this job")
    resume = db.query(GeneratedResume).filter_by(job_id=job.id).order_by(GeneratedResume.id.desc()).first()
    try:
        e = email_agent.prepare_email(db, job, contact, resume)
    except email_agent.EmailBlocked as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return email_out(e, job)


class EditIn(BaseModel):
    subject: Optional[str] = Field(None, max_length=500)
    body: Optional[str] = Field(None, max_length=20000)


@router.put("/{eid}")
def edit(eid: int, body: EditIn, db: Session = Depends(get_db)):
    e = db.get(EmailMessage, eid) or _404()
    if e.status in ("sent", "sending"):
        raise HTTPException(409, "Sent emails cannot be edited")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(e, k, v)
    if e.gmail_draft_id:  # draft content changed → remove the old Gmail draft, recreate on next draft/send
        try:
            _gmail(db).delete_draft(e.gmail_draft_id)
        except Exception:
            pass
        e.gmail_draft_id, e.status = None, "pending_review"
    db.commit()
    return email_out(e, db.get(Job, e.job_id))


@router.post("/{eid}/draft")
def create_draft(eid: int, db: Session = Depends(get_db)):
    e = db.get(EmailMessage, eid) or _404()
    email_agent.create_draft(db, e, _gmail(db), dry_run=False)
    db.commit()
    if e.status != "draft_created":
        raise HTTPException(502, e.error or "Draft creation failed")
    return email_out(e, db.get(Job, e.job_id))


@router.post("/{eid}/send")
def send(eid: int, db: Session = Depends(get_db)):
    """Explicit user approval + send. Daily limit and duplicate checks still apply."""
    e = db.get(EmailMessage, eid) or _404()
    try:
        email_agent.send(db, e, _gmail(db), dry_run=False, approved_by_user=True)
    except email_agent.EmailBlocked as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    log_event("emails", f"Manual send #{e.id} to {e.to_email}: {e.status}", "INFO" if e.status == "sent" else "ERROR",
              details={"gmail_message_id": e.gmail_message_id, "error": e.error})
    if e.status != "sent":
        raise HTTPException(502, e.error or "Send failed")
    return email_out(e, db.get(Job, e.job_id))


@router.post("/{eid}/cancel")
def cancel(eid: int, db: Session = Depends(get_db)):
    e = db.get(EmailMessage, eid) or _404()
    if e.status == "sent":
        raise HTTPException(409, "Already sent")
    e.status = "cancelled"
    db.commit()
    return email_out(e, db.get(Job, e.job_id))


def _404():
    raise HTTPException(404, "Not found")
