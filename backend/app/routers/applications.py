"""Application and interview tracking."""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Application, Interview, Job, utcnow
from ..security import require_admin
from ..serializers import application_out, interview_out
from ..services.google_auth import GoogleNotConnected
from ..services.reply_classifier import STATUS_RANK

router = APIRouter(prefix="/api", tags=["applications"], dependencies=[Depends(require_admin)])


@router.get("/applications")
def list_apps(status: Optional[str] = None, q: Optional[str] = None, include_not_applied: bool = False,
              db: Session = Depends(get_db)):
    query = db.query(Application).options(selectinload(Application.job), selectinload(Application.replies),
                                          selectinload(Application.interviews)).join(Job)
    if status:
        query = query.filter(Application.status == status)
    elif not include_not_applied:
        query = query.filter(Application.status != "not_applied")
    if q:
        query = query.filter(Job.company.ilike(f"%{q}%"))
    return [application_out(a) for a in query.order_by(Application.updated_at.desc()).limit(1000).all()]


class AppUpdate(BaseModel):
    status: Optional[str] = None
    follow_up_date: Optional[date] = None
    notes: Optional[str] = None
    recruiter_response: Optional[str] = None


@router.put("/applications/{aid}")
def update_app(aid: int, body: AppUpdate, db: Session = Depends(get_db)):
    a = db.get(Application, aid) or _404()
    data = body.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in STATUS_RANK:
        raise HTTPException(422, f"Invalid status. Use one of {list(STATUS_RANK)}")
    for k, v in data.items():
        setattr(a, k, v)
    db.commit()
    return application_out(a)


class PortalApplied(BaseModel):
    applied_on: Optional[datetime] = None
    notes: Optional[str] = None


@router.post("/jobs/{job_id}/mark-applied")
def mark_applied_via_portal(job_id: int, body: PortalApplied, db: Session = Depends(get_db)):
    """You confirm you applied yourself on the official portal (the system cannot verify portal submissions)."""
    job = db.get(Job, job_id) or _404()
    if job.is_demo:
        raise HTTPException(409, "Demo jobs cannot be marked as applied")
    a = job.application or Application(job_id=job.id)
    if a.status not in (None, "not_applied"):
        raise HTTPException(409, f"Already {a.status}")
    a.status, a.channel, a.applied_at = "applied", "portal", body.applied_on or utcnow()
    a.notes = body.notes or "Self-reported: applied via official portal"
    db.add(a)
    db.commit()
    return application_out(a)


@router.post("/replies/check")
def check_replies(db: Session = Depends(get_db)):
    from ..services.gmail_service import GmailClient
    from ..services.reply_tracker import track_replies
    try:
        res = track_replies(db, GmailClient(db))
    except GoogleNotConnected as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return res


# ---------------- Interviews ----------------

@router.get("/interviews")
def list_interviews(db: Session = Depends(get_db)):
    rows = db.query(Interview).options(selectinload(Interview.application).selectinload(Application.job)).all()
    rows.sort(key=lambda i: (i.scheduled_at is None, i.scheduled_at or i.created_at))
    return [interview_out(i) for i in rows]


class InterviewIn(BaseModel):
    application_id: int
    round_name: str = "Round 1"
    scheduled_at: Optional[datetime] = None
    mode: Optional[str] = None
    status: str = "scheduled"
    notes: Optional[str] = None


@router.post("/interviews")
def add_interview(body: InterviewIn, db: Session = Depends(get_db)):
    a = db.get(Application, body.application_id) or _404()
    i = Interview(**body.model_dump())
    db.add(i)
    if STATUS_RANK.get(a.status, 0) < STATUS_RANK["interview"]:
        a.status = "interview"
    db.commit()
    return interview_out(i)


class InterviewUpdate(BaseModel):
    round_name: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    mode: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None


@router.put("/interviews/{iid}")
def update_interview(iid: int, body: InterviewUpdate, db: Session = Depends(get_db)):
    i = db.get(Interview, iid) or _404()
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(i, k, v)
    db.commit()
    return interview_out(i)


@router.delete("/interviews/{iid}")
def delete_interview(iid: int, db: Session = Depends(get_db)):
    i = db.get(Interview, iid) or _404()
    db.delete(i)
    db.commit()
    return {"ok": True}


def _404():
    raise HTTPException(404, "Not found")
