"""Paste a hiring post → job + tailored resume + email draft (Review Mode)."""
from __future__ import annotations

import re
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..automation_log import log_event
from ..database import get_db
from ..security import require_admin
from ..services.post_import import ImportError_, guess_fields, import_post

router = APIRouter(prefix="/api/posts", tags=["posts"], dependencies=[Depends(require_admin)])


class PostIn(BaseModel):
    text: str = Field(..., max_length=20000)
    post_url: Optional[str] = Field(None, max_length=1000)
    title: Optional[str] = Field(None, max_length=300)
    company: Optional[str] = Field(None, max_length=200)
    location: Optional[str] = Field(None, max_length=200)
    send_now: bool = False


class GuessIn(BaseModel):
    text: str = Field(..., max_length=20000)


@router.post("/guess")
def guess(body: GuessIn):
    return guess_fields(body.text)


@router.post("/import")
def import_(body: PostIn, db: Session = Depends(get_db)):
    if body.post_url and not body.post_url.startswith(("http://", "https://")):
        raise HTTPException(422, "Post link must start with https://")
    gmail = None
    try:
        from ..services.gmail_service import GmailClient
        gmail = GmailClient(db)
    except Exception:
        gmail = None
    try:
        out = import_post(db, body.text, body.post_url, body.title, body.company, body.location, gmail, body.send_now)
    except ImportError_ as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    log_event("posts", f"Imported hiring post: {out['company']} / {out['title']} (score {out['score']})")
    return out


class ManyIn(BaseModel):
    posts: List[GuessIn] = Field(..., max_length=100)
    urls: List[Optional[str]] = Field(default_factory=list)


HIRING = re.compile(r"hiring|opening|vacanc|looking for|job|role|position|opportunit|walk-?in|requirement", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@router.post("/import-many")
def import_many(body: ManyIn, db: Session = Depends(get_db)):
    """Import several posts collected from the LinkedIn page you are viewing (via the bookmark).
    Only hiring posts that contain an email address are imported; others are skipped with a reason."""
    gmail = None
    try:
        from ..services.gmail_service import GmailClient
        gmail = GmailClient(db)
    except Exception:
        pass
    results = []
    for i, p in enumerate(body.posts):
        url = body.urls[i] if i < len(body.urls) else None
        url = url if url and url.startswith("https://www.linkedin.com/") else None
        t = p.text or ""
        if not EMAIL.search(t):
            results.append({"ok": False, "skipped": "no email in post", "preview": t[:80]})
            continue
        if not HIRING.search(t):
            results.append({"ok": False, "skipped": "not a hiring post", "preview": t[:80]})
            continue
        try:
            out = import_post(db, t, url, None, None, None, gmail)
            db.commit()
            results.append({"ok": True, **out})
        except ImportError_ as exc:
            db.rollback()
            results.append({"ok": False, "skipped": str(exc), "preview": t[:80]})
        except Exception as exc:
            db.rollback()
            results.append({"ok": False, "error": str(exc)[:200], "preview": t[:80]})
    n = sum(r["ok"] for r in results)
    sent = sum(1 for r in results if r.get("email_status") == "sent")
    log_event("posts", f"Imported {n} of {len(results)} posts from LinkedIn page ({sent} auto-sent)")
    return {"imported": n, "sent": sent, "results": results}


class ExtractTestIn(BaseModel):
    text: Optional[str] = Field(None, max_length=20000)
    url: Optional[str] = Field(None, max_length=1000)
    save: bool = False


@router.post("/test-extraction")
def test_extraction(body: ExtractTestIn, db: Session = Depends(get_db)):
    """Debug tool: shows exactly what JobPilot reads from one hiring post and why each email is used or rejected."""
    from ..services.contact_finder import _domain_matches, mx_valid
    from ..services.email_extract import analyze
    from ..services.text import parse_experience
    from ..sources.linkedin_post_emails import HIRING as POST_HIRING, SEEKER

    text = (body.text or "").strip()
    access = None
    if body.url and not text:
        access = ("JobPilot does not open LinkedIn pages automatically (LinkedIn does not allow automated access, "
                  "and posts need your login). Open the post, click '…more', copy the text and paste it here, "
                  "or use the 'Send hiring posts to JobPilot' bookmark.")
        return {"retrieved": False, "access": access, "content": "", "emails": [], "saved": None}
    g = guess_fields(text)
    lo, hi, exp_text = parse_experience(text)
    emails = analyze(text)
    for e in emails:
        if e["accepted"]:
            mx = mx_valid(e["domain"])
            match = _domain_matches(e["domain"], g.get("company") or "", None)
            e["mail_server"] = bool(mx)
            e["verification"] = ("rejected: domain has no mail server" if mx is False else
                                 "company domain matches the company · mail server OK (mailbox not provider-verified)" if match else
                                 "personal-domain address published by the recruiter for applications" if e["free_mail"] else
                                 "domain does not match the company name (agency/consultant?) · kept for review")
            if mx is False:
                e["accepted"], e["reason"] = False, "domain has no mail server (MX)"
    kind = ("job seeker post, not a hiring post" if SEEKER.search(text) else
            "hiring post" if POST_HIRING.search(text) or HIRING.search(text) else "not a hiring post")
    saved = None
    if body.save:
        if not any(e["accepted"] for e in emails):
            saved = {"ok": False, "error": "Not saved: no usable HR email in the post"}
        else:
            try:
                from ..services.gmail_service import GmailClient
                try:
                    gm = GmailClient(db)
                except Exception:
                    gm = None
                out = import_post(db, text, body.url, None, None, None, gm)
                db.commit()
                saved = {"ok": True, **out}
            except ImportError_ as exc:
                db.rollback()
                saved = {"ok": False, "error": str(exc)}
    return {"retrieved": True, "access": access, "content": text, "post_type": kind,
            "company": g.get("company"), "role": g.get("title"), "location": g.get("location"),
            "experience": exp_text, "exp_min": lo, "exp_max": hi, "emails": emails, "saved": saved}


@router.post("/hr-list")
async def upload_hr_list(file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None),
                         send_now: bool = Form(False), db: Session = Depends(get_db)):
    """Upload your HR.txt list. Every entry gets a tailored resume and an email.
    send_now=True (you ticked "Send emails now") sends them right away, within the daily email limit."""
    from datetime import datetime
    from ..services.hr_list import inbox_path, process_hr_list
    raw = (await file.read()) if file is not None else b""
    if len(raw) > 2_000_000:
        raise HTTPException(413, "File too large (max 2 MB)")
    text = raw.decode("utf-8", errors="replace") if raw.strip() else (text or "")
    gmail = None
    try:
        from ..services.gmail_service import GmailClient
        gmail = GmailClient(db)
    except Exception:
        pass
    started = datetime.utcnow()
    out = process_hr_list(db, text, gmail, send_now=send_now and gmail is not None,
                          log=lambda m, lvl="INFO": log_event("hr_list", m, level=lvl))
    try:
        from ..services.hr_list import send_admin_summary
        send_admin_summary(db, gmail, started, out, "HR list")
    except Exception as exc:
        log_event("hr_list", f"Summary email not sent: {str(exc)[:150]}", level="WARNING")
    if text.strip():
        arch = inbox_path().parent / "processed"
        arch.mkdir(parents=True, exist_ok=True)
        (arch / f"HR_{datetime.now():%Y%m%d_%H%M%S}.txt").write_text(text)
    out["gmail_connected"] = gmail is not None
    db.commit()
    return out


# ---------------------------------------------------------------- master prompt for Claude (HR.txt collection)
def _prompt_path():
    from ..config import get_settings
    return get_settings().data_dir / "prompts" / "masterprompt_claude.txt"


class PromptIn(BaseModel):
    text: str = Field(..., min_length=10, max_length=20000)


@router.get("/master-prompt")
def get_master_prompt():
    p = _prompt_path()
    return {"text": p.read_text() if p.exists() else "", "path": str(p)}


@router.put("/master-prompt")
def save_master_prompt(body: PromptIn):
    p = _prompt_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body.text)
    return {"ok": True, "path": str(p)}


@router.get("/hr-file")
def hr_file_status(db: Session = Depends(get_db)):
    from .. import settings_store
    from ..services.hr_list import watched_file
    p = watched_file()
    key = "_hr_file" if p.name == "Hr.txt" else f"_hr_file_{p.stem.lower()}"
    return {"path": str(p), "exists": p.exists(), "last": settings_store.get(db, key) or {},
            "send_on_file_change": (settings_store.get(db, "hr_list") or {}).get("send_on_file_change", True)}


@router.post("/hr-file/process")
def hr_file_process_now(db: Session = Depends(get_db)):
    """Process ~/JobPilot/Hr.json (or Hr.txt) now: new entries only; entries already in JobPilot are skipped."""
    from ..services.hr_list import check_watched_file
    try:
        from ..services.gmail_service import GmailClient
        gm = GmailClient(db)
    except Exception:
        gm = None
    out = check_watched_file(db, gm, log=lambda m, lvl="INFO": log_event("hr_list", m, level=lvl), force=True)
    if out is None:
        raise HTTPException(404, "Hr.json / Hr.txt not found in the JobPilot folder (or nothing changed)")
    return out


# ---------------------------------------------------------------- Custom_Mail.txt (your own email template)
class MailIn(BaseModel):
    text: str = Field("", max_length=20000)


@router.get("/custom-mail")
def get_custom_mail():
    from ..services import custom_mail
    return {"text": custom_mail.load(), "path": str(custom_mail.path()), "keys": custom_mail.KEYS,
            "default": custom_mail.DEFAULT}


@router.put("/custom-mail")
def save_custom_mail(body: MailIn):
    from ..services import custom_mail
    custom_mail.path().write_text(body.text)
    return {"ok": True, "path": str(custom_mail.path()), "active": bool(body.text.strip())}


@router.post("/custom-mail/preview")
def preview_custom_mail(body: MailIn, db: Session = Depends(get_db)):
    """Fill your template with the latest job so you can see the real email before it is sent."""
    from types import SimpleNamespace
    from ..models import HRContact, Job
    from ..services import custom_mail
    from ..services.profile import candidate_facts, profile_dict
    job = db.query(Job).order_by(Job.id.desc()).first() or SimpleNamespace(
        title="Java Developer", company="Example Pvt Ltd", source="linkedin_post", job_url="", apply_url="", external_id="")
    contact = (db.query(HRContact).filter(HRContact.job_id == getattr(job, "id", 0), HRContact.email.isnot(None)).first()
               if getattr(job, "id", None) else None)
    skills = (job.match.matched_skills if getattr(job, "match", None) else None) or []
    out = custom_mail.render(body.text, job, contact, profile_dict(db), candidate_facts(db).years, skills)
    if not out:
        return {"subject": None, "body": None, "note": "Template is empty: the built-in email will be used"}
    return {"subject": out[0], "body": out[1], "job": f"{job.company} · {job.title}",
            "to": getattr(contact, "email", None)}
