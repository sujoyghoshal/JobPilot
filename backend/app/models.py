"""SQLAlchemy ORM models. Schema changes must be accompanied by an Alembic migration."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CandidateProfile(Base):
    __tablename__ = "candidate_profile"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    linkedin_url: Mapped[str] = mapped_column(String(300), default="")
    github_url: Mapped[str] = mapped_column(String(300), default="")
    current_company: Mapped[str] = mapped_column(String(200), default="Capgemini")
    current_designation: Mapped[str] = mapped_column(String(200), default="")
    # [{"company": "...", "title": "...", "start": "YYYY-MM-DD", "end": null}]
    employment_history: Mapped[List[Any]] = mapped_column(JSON, default=list)
    target_exp_min: Mapped[float] = mapped_column(Float, default=1.0)
    target_exp_max: Mapped[float] = mapped_column(Float, default=3.0)
    expected_ctc_lpa: Mapped[float] = mapped_column(Float, default=8.0)
    country: Mapped[str] = mapped_column(String(50), default="India")
    accept_all_india: Mapped[bool] = mapped_column(Boolean, default=True)
    preferred_locations: Mapped[List[Any]] = mapped_column(JSON, default=list)
    notice_period_days: Mapped[int] = mapped_column(Integer, default=90)
    target_roles: Mapped[List[Any]] = mapped_column(JSON, default=list)
    priority_companies: Mapped[List[Any]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class MasterResume(Base):
    __tablename__ = "master_resume"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    track: Mapped[str] = mapped_column(String(50), default="general")  # java_backend | telecom_l2 | general
    original_filename: Mapped[str] = mapped_column(String(300), default="")
    file_path: Mapped[str] = mapped_column(String(500), default="")
    raw_text: Mapped[str] = mapped_column(Text, default="")
    # {"summary": str, "skills": {cat: [..]}, "experience": [{company,title,start,end,location,bullets[]}],
    #  "projects": [{name, tech[], bullets[]}], "education": [..], "certifications": [..]}
    structured: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_job_source_external"),
        Index("ix_job_fingerprint", "fingerprint"),
        Index("ix_job_canonical_url", "canonical_url"),
        Index("ix_job_discovered_date", "discovered_date"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(50))  # greenhouse | lever | ashby | adzuna | careers | rss | linkedin_alert ...
    external_id: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[Optional[str]] = mapped_column(String(300))
    employment_type: Mapped[Optional[str]] = mapped_column(String(100))
    experience_text: Mapped[Optional[str]] = mapped_column(String(200))
    exp_min: Mapped[Optional[float]] = mapped_column(Float)
    exp_max: Mapped[Optional[float]] = mapped_column(Float)
    required_skills: Mapped[List[Any]] = mapped_column(JSON, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    description_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    salary_text: Mapped[Optional[str]] = mapped_column(String(200))
    salary_min_lpa: Mapped[Optional[float]] = mapped_column(Float)
    salary_max_lpa: Mapped[Optional[float]] = mapped_column(Float)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    posted_at_source: Mapped[str] = mapped_column(String(50), default="unknown")  # published | updated | alert_received | unknown
    job_url: Mapped[str] = mapped_column(String(1000))
    apply_url: Mapped[Optional[str]] = mapped_column(String(1000))
    canonical_url: Mapped[str] = mapped_column(String(1000))
    fingerprint: Mapped[str] = mapped_column(String(64))
    is_mnc: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    discovered_date: Mapped[date] = mapped_column(Date)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    # Per-job step state: {"contacts": {"status": "done|failed|not_found", "error": str, "at": iso}, ...}
    pipeline_state: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)

    match: Mapped[Optional["JobMatch"]] = relationship(back_populates="job", uselist=False, cascade="all, delete-orphan")
    contacts: Mapped[List["HRContact"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    application: Mapped[Optional["Application"]] = relationship(back_populates="job", uselist=False, cascade="all, delete-orphan")


class JobMatch(Base):
    __tablename__ = "job_match"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"), unique=True)
    master_resume_id: Mapped[Optional[int]] = mapped_column(ForeignKey("master_resume.id", ondelete="SET NULL"))
    score: Mapped[float] = mapped_column(Float, default=0)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    matched_skills: Mapped[List[Any]] = mapped_column(JSON, default=list)
    missing_skills: Mapped[List[Any]] = mapped_column(JSON, default=list)
    concerns: Mapped[List[Any]] = mapped_column(JSON, default=list)
    reasons: Mapped[List[Any]] = mapped_column(JSON, default=list)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(300))
    shortlisted: Mapped[bool] = mapped_column(Boolean, default=False)
    shortlist_note: Mapped[Optional[str]] = mapped_column(String(300))
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    job: Mapped[Job] = relationship(back_populates="match")


class HRContact(Base):
    __tablename__ = "hr_contact"
    __table_args__ = (UniqueConstraint("job_id", "email", name="uq_contact_job_email"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    name: Mapped[Optional[str]] = mapped_column(String(200))
    designation: Mapped[Optional[str]] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200))
    email: Mapped[Optional[str]] = mapped_column(String(320))
    profile_url: Mapped[Optional[str]] = mapped_column(String(500))
    source_url: Mapped[Optional[str]] = mapped_column(String(1000))
    # verified = mailbox confirmed by an email-verification provider (MX/domain alone is never "verified")
    verification_status: Mapped[str] = mapped_column(String(50), default="unverified")  # verified | domain_match | unverified | not_found | bounced
    notes: Mapped[Optional[str]] = mapped_column(Text)
    provider: Mapped[Optional[str]] = mapped_column(String(50))  # posting | hunter | apollo | snov | manual | pasted_post
    company_domain: Mapped[Optional[str]] = mapped_column(String(255))
    confidence: Mapped[Optional[int]] = mapped_column(Integer)  # 0-100, from the provider when given
    verification_detail: Mapped[Optional[str]] = mapped_column(String(200))  # e.g. "hunter verifier: valid (score 96)"
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    job: Mapped[Job] = relationship(back_populates="contacts")


class GeneratedResume(Base):
    __tablename__ = "generated_resume"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"), index=True)
    master_resume_id: Mapped[Optional[int]] = mapped_column(ForeignKey("master_resume.id", ondelete="SET NULL"))
    file_path: Mapped[str] = mapped_column(String(500))
    keywords_used: Mapped[List[Any]] = mapped_column(JSON, default=list)
    summary_source: Mapped[str] = mapped_column(String(30), default="template")  # ai | template
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EmailMessage(Base):
    __tablename__ = "email_message"
    __table_args__ = (UniqueConstraint("job_id", "to_email", name="uq_email_job_recipient"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[Optional[int]] = mapped_column(ForeignKey("hr_contact.id", ondelete="SET NULL"))
    resume_id: Mapped[Optional[int]] = mapped_column(ForeignKey("generated_resume.id", ondelete="SET NULL"))
    to_email: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    # pending_review | draft_created | approved | sending | sent | failed | cancelled
    status: Mapped[str] = mapped_column(String(30), default="pending_review")
    mode: Mapped[str] = mapped_column(String(20), default="review")  # review | auto
    gmail_draft_id: Mapped[Optional[str]] = mapped_column(String(100))
    gmail_message_id: Mapped[Optional[str]] = mapped_column(String(100))
    gmail_thread_id: Mapped[Optional[str]] = mapped_column(String(100))
    error: Mapped[Optional[str]] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    attachment_filename: Mapped[Optional[str]] = mapped_column(String(300))


class Application(Base):
    __tablename__ = "application"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"), unique=True)
    # not_applied | applied | acknowledged | recruiter_response | assessment | interview | rejected | offer | follow_up_required | withdrawn
    status: Mapped[str] = mapped_column(String(30), default="not_applied")
    channel: Mapped[Optional[str]] = mapped_column(String(30))  # email | portal
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    follow_up_date: Mapped[Optional[date]] = mapped_column(Date)
    recruiter_response: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    job: Mapped[Job] = relationship(back_populates="application")
    replies: Mapped[List["ReplyEvent"]] = relationship(back_populates="application", cascade="all, delete-orphan")
    interviews: Mapped[List["Interview"]] = relationship(back_populates="application", cascade="all, delete-orphan")


class ReplyEvent(Base):
    __tablename__ = "reply_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[Optional[int]] = mapped_column(ForeignKey("application.id", ondelete="CASCADE"))
    gmail_message_id: Mapped[str] = mapped_column(String(100), unique=True)
    gmail_thread_id: Mapped[Optional[str]] = mapped_column(String(100))
    from_email: Mapped[Optional[str]] = mapped_column(String(320))
    subject: Mapped[Optional[str]] = mapped_column(String(500))
    snippet: Mapped[Optional[str]] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Optional[Application]] = relationship(back_populates="replies")


class Interview(Base):
    __tablename__ = "interview"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id", ondelete="CASCADE"))
    round_name: Mapped[str] = mapped_column(String(100), default="Round 1")
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    mode: Mapped[Optional[str]] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30), default="scheduled")  # invited | scheduled | completed | cancelled
    notes: Mapped[Optional[str]] = mapped_column(Text)
    source_reply_id: Mapped[Optional[int]] = mapped_column(ForeignKey("reply_event.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="interviews")


class AutomationRun(Base):
    __tablename__ = "automation_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(30))  # scheduler | manual | n8n
    run_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | success | partial | failed | skipped
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    error: Mapped[Optional[str]] = mapped_column(Text)


class AutomationLog(Base):
    __tablename__ = "automation_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(ForeignKey("automation_run.id", ondelete="CASCADE"), index=True)
    step: Mapped[str] = mapped_column(String(50))
    level: Mapped[str] = mapped_column(String(10), default="INFO")
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AppSetting(Base):
    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class OAuthToken(Base):
    __tablename__ = "oauth_token"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(50), unique=True)  # google
    account_email: Mapped[Optional[str]] = mapped_column(String(320))
    encrypted_token: Mapped[str] = mapped_column(Text)
    scopes: Mapped[List[Any]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
