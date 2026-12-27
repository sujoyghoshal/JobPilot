"""Settings, Google integration, reports, backups, demo data, AI status."""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import settings_store
from ..automation_log import log_event
from ..config import get_settings
from ..database import get_db
from ..security import require_admin
from ..services import backup, google_auth, llm
from ..services.pipeline import today_ist
from ..services.reports import build_rows, write_excel

router = APIRouter(prefix="/api", tags=["settings"])
admin = [Depends(require_admin)]


def _public_settings(db: Session) -> Dict[str, Any]:
    return {k: v for k, v in settings_store.get_all(db).items() if not k.startswith("_")}


@router.get("/settings", dependencies=admin)
def get_settings_api(db: Session = Depends(get_db)):
    return {"settings": _public_settings(db), "auto_send_phrase": settings_store.AUTO_SEND_CONFIRMATION_PHRASE}


@router.put("/settings", dependencies=admin)
def update_settings(patch: Dict[str, Any], db: Session = Depends(get_db)):
    patch = {k: v for k, v in patch.items() if not k.startswith("_")}
    try:
        settings_store.update(db, patch)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    db.commit()
    return {"settings": _public_settings(db)}


class AuthorizeIn(BaseModel):
    confirmation_phrase: str


@router.post("/settings/auto-send/authorize", dependencies=admin)
def authorize_auto_send(body: AuthorizeIn, db: Session = Depends(get_db)):
    if not google_auth.connection_status(db)["connected"]:
        raise HTTPException(409, "Connect Gmail before enabling auto-send")
    try:
        email = settings_store.authorize_auto_send(db, body.confirmation_phrase)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    db.commit()
    log_event("control", "AUTO-SEND AUTHORIZED by admin", "WARNING", details={"at": email["auto_send_authorized_at"]})
    return email


@router.post("/settings/auto-send/revoke", dependencies=admin)
def revoke_auto_send(db: Session = Depends(get_db)):
    email = settings_store.revoke_auto_send(db)
    db.commit()
    log_event("control", "Auto-send revoked; Review Mode active")
    return email


@router.post("/settings/sending/resume", dependencies=admin)
def resume_sending(db: Session = Depends(get_db)):
    email = settings_store.resume_sending(db)
    settings_store.set_value(db, "_send_failures", 0)
    db.commit()
    log_event("control", "Email sending resumed by admin after safety stop", "WARNING")
    return email


# ---------------- Google OAuth ----------------

@router.get("/google/status", dependencies=admin)
def google_status(db: Session = Depends(get_db)):
    return google_auth.connection_status(db)


@router.post("/google/connect", dependencies=admin)
def google_connect(db: Session = Depends(get_db)):
    try:
        return {"auth_url": google_auth.start_authorization(db)}
    except google_auth.GoogleNotConnected as exc:
        raise HTTPException(409, str(exc))


@router.get("/google/oauth/callback")
def google_callback(code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None,
                    db: Session = Depends(get_db)):
    """Browser redirect target. Protected by the one-time OAuth `state` value, not by the admin JWT."""
    front = get_settings().frontend_url.rstrip("/")
    if error or not code:
        return RedirectResponse(f"{front}/settings?google=error")
    try:
        email = google_auth.complete_authorization(db, code, state or "")
        log_event("control", f"Google account connected: {email}")
        return RedirectResponse(f"{front}/settings?google=connected")
    except Exception as exc:
        log_event("control", f"Google OAuth failed: {exc}", "ERROR")
        return RedirectResponse(f"{front}/settings?google=error")


@router.post("/google/disconnect", dependencies=admin)
def google_disconnect(db: Session = Depends(get_db)):
    settings_store.revoke_auto_send(db)
    google_auth.disconnect(db)
    db.commit()
    return {"connected": False}


# ---------------- Reports ----------------

@router.get("/reports/excel", dependencies=admin)
def export_excel(date_from: Optional[date] = None, date_to: Optional[date] = None, all_jobs: bool = False,
                 include_demo: bool = False, db: Session = Depends(get_db)):
    rows = build_rows(db, date_from, date_to, shortlisted_only=not all_jobs, include_demo=include_demo)
    suffix = f"{date_from or 'all'}_{date_to or today_ist()}"
    path = write_excel(rows, get_settings().exports_dir / f"JobPilot_Export_{suffix}.xlsx")
    return FileResponse(path, filename=path.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/reports/sheets", dependencies=admin)
def sync_sheets(day: Optional[date] = None, db: Session = Depends(get_db)):
    from ..services.sheets_service import sync_daily_sheet
    day = day or today_ist()
    try:
        return sync_daily_sheet(db, build_rows(db, day, day), day)
    except google_auth.GoogleNotConnected as exc:
        raise HTTPException(409, str(exc))


# ---------------- Backups ----------------

@router.get("/backups", dependencies=admin)
def list_backups():
    return backup.list_backups()


@router.post("/backups", dependencies=admin)
def create_backup():
    p = backup.create_backup()
    log_event("backup", f"Backup created: {p.name}")
    return {"name": p.name}


class RestoreIn(BaseModel):
    name: str


@router.post("/backups/restore", dependencies=admin)
def restore(body: RestoreIn):
    try:
        backup.restore_backup(body.name)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, str(exc))
    log_event("backup", f"Database restored from {body.name}", "WARNING")
    return {"restored": body.name}


@router.get("/backups/{name}", dependencies=admin)
def download_backup(name: str):
    if name not in backup.list_backups():
        raise HTTPException(404, "Not found")
    return FileResponse(get_settings().backups_dir / name, filename=name)


# ---------------- Demo data / AI ----------------

@router.post("/demo/seed", dependencies=admin)
def demo_seed(db: Session = Depends(get_db)):
    from ..services.demo import seed_demo
    try:
        n = seed_demo(db)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    db.commit()
    return {"seeded": n}


@router.post("/demo/clear", dependencies=admin)
def demo_clear(db: Session = Depends(get_db)):
    from ..services.demo import clear_demo
    n = clear_demo(db)
    db.commit()
    return {"deleted": n}


@router.get("/ai/status", dependencies=admin)
def ai_status():
    return llm.status()
