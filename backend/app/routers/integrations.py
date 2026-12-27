"""Integration Health: real connection status + Test buttons for every integration."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import settings_store
from ..automation_log import log_event
from ..config import get_settings
from ..database import get_db
from ..models import GeneratedResume, Job, OAuthToken
from ..scheduler import next_run_time
from ..security import require_admin
from ..services.recruiter_discovery import Apollo, Hunter, ProviderError, RecruiterAgent, Snov, record_status

router = APIRouter(prefix="/api/integrations", tags=["integrations"], dependencies=[Depends(require_admin)])

NAMES = {"linkedin": "LinkedIn job source (Gmail alerts)", "gmail": "Gmail OAuth", "hunter": "Hunter.io",
         "apollo": "Apollo.io", "snov": "Snov.io", "ollama": "Ollama (local AI)", "gemini": "Gemini API",
         "sheets": "Google Sheets", "sqlite": "SQLite database", "scheduler": "Scheduler"}


def _configured(name: str, db: Session) -> bool:
    s = get_settings()
    return {
        "linkedin": db.query(OAuthToken).filter_by(provider="google").first() is not None,
        "gmail": db.query(OAuthToken).filter_by(provider="google").first() is not None,
        "hunter": bool(s.hunter_api_key), "apollo": bool(s.apollo_api_key),
        "snov": bool(s.snov_client_id and s.snov_client_secret),
        "ollama": s.ai_provider == "ollama", "gemini": bool(s.gemini_api_key),
        "sheets": db.query(OAuthToken).filter_by(provider="google").first() is not None,
        "sqlite": True, "scheduler": s.scheduler_backend in ("apscheduler", "n8n"),
    }[name]


@router.get("")
def health(db: Session = Depends(get_db)):
    st = settings_store.get(db, "_integration_status") or {}
    out = []
    for name, label in NAMES.items():
        cur = st.get(name) or {}
        conf = _configured(name, db)
        if not conf:
            state = "not_configured"
        elif cur.get("last_error") and (not cur.get("last_ok") or cur.get("last_error_at", "") > cur.get("last_ok", "")):
            state = "failed"
        else:
            state = "connected" if cur.get("last_ok") else "configured"
        out.append({"name": name, "label": label, "state": state, "last_ok": cur.get("last_ok"),
                    "last_error": cur.get("last_error"), "last_error_at": cur.get("last_error_at"),
                    "quota": cur.get("quota"), "detail": cur.get("detail")})
    return out


def _test(name: str, db: Session) -> Dict[str, Any]:
    s = get_settings()
    if not _configured(name, db):
        raise HTTPException(409, f"{NAMES[name]} is not configured")
    if name in ("gmail", "linkedin", "sheets"):
        from ..services.gmail_service import GmailClient
        gm = GmailClient(db)
        if name == "gmail":
            prof = gm.svc.users().getProfile(userId="me").execute()
            return {"detail": f"Connected as {prof.get('emailAddress')} ({prof.get('messagesTotal')} messages)"}
        if name == "linkedin":
            from ..sources.email_alerts import ALERT_QUERIES
            n1 = len(gm.search(ALERT_QUERIES["linkedin"], max_results=100))
            n7 = len(gm.search(ALERT_QUERIES["linkedin"].replace("newer_than:1d", "newer_than:7d"), max_results=300))
            return {"detail": f"{n1} LinkedIn job-alert emails in the last 24 h, {n7} in the last 7 days"}
        from googleapiclient.discovery import build
        from ..services.google_auth import get_credentials
        sid = s.google_sheet_id or settings_store.get(db, "_google_sheet_id")
        svc = build("sheets", "v4", credentials=get_credentials(db), cache_discovery=False)
        if sid:
            meta = svc.spreadsheets().get(spreadsheetId=sid, fields="properties.title,sheets.properties.title").execute()
            return {"detail": f"Sheet '{meta['properties']['title']}' with {len(meta.get('sheets', []))} tabs"}
        return {"detail": "Authorized; the report sheet is created on the first run"}
    if name == "hunter":
        q = Hunter(s.hunter_api_key).account()
        return {"detail": f"Plan {q.get('plan')}: {q.get('searches_available', 0) - (q.get('searches_used') or 0)} searches left",
                "quota": q}
    if name == "apollo":
        Apollo(s.apollo_api_key).account()
        return {"detail": "API key accepted"}
    if name == "snov":
        q = Snov(s.snov_client_id, s.snov_client_secret).account()
        return {"detail": f"Credits balance: {q.get('balance')}", "quota": q}
    if name in ("ollama", "gemini"):
        from ..services import llm
        info = llm.status()
        if name == "ollama":
            if not info.get("ollama_reachable"):
                raise RuntimeError(f"Ollama not reachable at {s.ollama_base_url}")
            return {"detail": f"Models: {', '.join(info.get('ollama_models') or [])}"}
        import httpx
        r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": s.gemini_api_key}, timeout=15)
        if r.status_code != 200:
            raise RuntimeError(f"Gemini HTTP {r.status_code}")
        return {"detail": "Gemini API key accepted"}
    if name == "sqlite":
        n = db.execute(text("select count(*) from job")).scalar()
        ok = db.execute(text("pragma quick_check")).scalar()
        return {"detail": f"{n} jobs stored · integrity {ok}"}
    if name == "scheduler":
        nr = next_run_time()
        if not nr:
            raise RuntimeError("Scheduler not running")
        return {"detail": f"Next daily run {nr}; hourly scans 08:30–22:30"}
    raise HTTPException(404, "Unknown integration")


@router.post("/gmail/test-email")
def test_email(db: Session = Depends(get_db)):
    """Send a real test email WITH a PDF attachment to your own connected Gmail address."""
    from ..services.gmail_service import GmailClient
    try:
        gm = GmailClient(db)
        me = gm.svc.users().getProfile(userId="me").execute()["emailAddress"]
    except Exception as exc:
        raise HTTPException(409, f"Gmail not connected: {exc}")
    res_row = db.query(GeneratedResume).order_by(GeneratedResume.id.desc()).first()
    from pathlib import Path
    att = Path(res_row.file_path) if res_row and Path(res_row.file_path).exists() else None
    body = ("This is a JobPilot AI test email sent to your own address through the Gmail API.\n\n"
            + (f"Attached: {att.name} (latest tailored resume).\n" if att else "No resume PDF exists yet, so nothing is attached.\n")
            + f"\nSent at {datetime.now().strftime('%d %b %Y %H:%M')}.")
    try:
        r = gm.send(me, "JobPilot AI – test email", body, att)
    except Exception as exc:
        record_status(db, "gmail", False, str(exc)[:300])
        db.commit()
        raise HTTPException(502, f"Gmail API error: {str(exc)[:300]}")
    if not r.get("id"):
        raise HTTPException(502, f"Gmail did not return a message id: {r}")
    record_status(db, "gmail", True)
    db.commit()
    log_event("integrations", f"Test email sent to own address (Gmail id {r['id']}, attachment {att.name if att else 'none'})")
    return {"ok": True, "to": me, "gmail_message_id": r["id"], "thread_id": r.get("threadId"),
            "label_ids": r.get("labelIds"), "attachment": att.name if att else None,
            "note": "Gmail accepted the message (real message id). Delivery is confirmed when it appears in your inbox."}


class HRTestIn(BaseModel):
    job_id: Optional[int] = None


@router.post("/hr-finder/test")
def test_hr_finder(body: HRTestIn, db: Session = Depends(get_db)):
    """Run the Recruiter Discovery Agent for one job WITHOUT saving contacts (dry lookup)."""
    job = db.get(Job, body.job_id) if body.job_id else (db.query(Job).filter(Job.is_demo.is_(False)).order_by(Job.id.desc()).first())
    if not job:
        raise HTTPException(404, "No job to test with")
    logs = []
    agent = RecruiterAgent(db, log=lambda m, lvl="INFO": logs.append(f"{lvl}: {m}"))
    found = agent.discover(job)
    db.commit()
    return {"job": f"{job.company} / {job.title}", "providers": [p.name for p in agent.providers],
            "disabled": agent.disabled, "log": logs,
            "found": [{"email": r.email, "name": r.name, "designation": r.designation, "provider": r.provider,
                       "verification": r.verification_status, "detail": r.verification_detail, "confidence": r.confidence}
                      for r in found],
            "result": "found" if found else "HR_EMAIL_NOT_FOUND"}


@router.post("/{name}/test")
def test(name: str, db: Session = Depends(get_db)):
    if name not in NAMES:
        raise HTTPException(404, "Unknown integration")
    try:
        res = _test(name, db)
    except HTTPException:
        raise
    except (ProviderError, Exception) as exc:
        msg = str(exc)[:300]
        for secret in (get_settings().hunter_api_key, get_settings().apollo_api_key, get_settings().snov_client_secret,
                       get_settings().gemini_api_key):
            if secret:
                msg = msg.replace(secret, "***")
        record_status(db, name, False, msg)
        db.commit()
        return {"ok": False, "error": msg}
    record_status(db, name, True, quota=res.get("quota"))
    st = settings_store.get(db, "_integration_status")
    st[name]["detail"] = res.get("detail")
    settings_store.set_value(db, "_integration_status", st)
    db.commit()
    return {"ok": True, **res}
