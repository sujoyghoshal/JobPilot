"""Runtime settings persisted in the app_setting table (editable from the dashboard)."""
from __future__ import annotations

import copy
from typing import Any, Dict

from sqlalchemy.orm import Session

from .models import AppSetting, utcnow

AUTO_SEND_CONFIRMATION_PHRASE = "I AUTHORIZE JOBPILOT TO SEND EMAILS ON MY BEHALF"

MAX_DAILY_EMAILS = 40
MAX_DAILY_JOBS = 5000  # 0 in settings = no limit

DEFAULTS: Dict[str, Any] = {
    "automation_paused": False,
    "dry_run": False,
    "match_threshold": 80,
    # "technical": every technical role that fits your experience (no score cut-off);
    # "threshold": only jobs scoring ≥ match_threshold.
    "shortlist_mode": "technical",
    "posting_window_hours": 24,
    # If fewer than max_jobs_per_day new jobs are found in 24 h, fill up with 48 h, then up to this many days.
    "fallback_window_days": 7,
    "max_jobs_per_day": 100,         # LinkedIn jobs taken into processing per day (best first); 0 = no limit
    "max_shortlist_per_day": 100,
    "min_salary_lpa": 8,
    "summary_email": {"enabled": True},
    # At the 8 AM run, open LinkedIn post/job searches (past 24 h, India) in Chrome for you to browse.
    "linkedin_tabs": {"enabled": True, "post_queries": [], "job_query": ""},  # colourful run summary to your own Gmail after each run             # skip jobs whose DISCLOSED salary tops out below this (undisclosed = kept)
    "hr_list": {"send_on_file_change": True},
    "email": {
        "mode": "review",            # review | auto
        "auto_send_enabled": False,  # requires explicit authorization below
        "auto_send_authorized_at": None,
        "auto_send_min_score": 85,
        "auto_send_require_verified_contact": True,
        "auto_send_allow_published_emails": True,  # company-domain address the recruiter wrote in a hiring post
        "auto_send_min_score_posts": 50,
        "daily_limit": 10,           # start low; configurable up to MAX_DAILY_EMAILS
        "follow_up_days": 7,
        "recruiter_cooldown_days": 30,  # never email the same recruiter twice within this window
        "sending_halted": None,      # {"reason": ..., "at": ...} set by the safety stop
    },
    "sources": {
        "linkedin_only": True,       # discovery uses LinkedIn job-alert emails in Gmail only
        "greenhouse_boards": [],
        "lever_companies": [],
        "ashby_boards": [],
        "career_pages": [],
        "rss_feeds": [],
        "gmail_alerts": {"linkedin": True, "naukri": False, "indeed": False},
        "adzuna": {"enabled": False, "queries": []},
    },
    "contacts": {"hunter_enabled": True, "cache_days": 30},
    "reports": {"google_sheets_enabled": False},
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_all(db: Session) -> Dict[str, Any]:
    stored = {row.key: row.value for row in db.query(AppSetting).all()}
    return _deep_merge(DEFAULTS, stored)


def get(db: Session, key: str) -> Any:
    return get_all(db).get(key)


def set_value(db: Session, key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
        row.updated_at = utcnow()
    db.flush()


def update(db: Session, patch: Dict[str, Any]) -> Dict[str, Any]:
    current = get_all(db)
    for key, value in patch.items():
        if key not in DEFAULTS:
            raise ValueError(f"Unknown setting: {key}")
        if key == "email":
            value = _deep_merge(current["email"], value)
            # Auto-send can never be switched on through a generic update.
            if value.get("auto_send_enabled") and not current["email"].get("auto_send_enabled"):
                raise PermissionError("Auto-send must be enabled through /api/settings/auto-send/authorize")
            if value.get("mode") == "auto" and not value.get("auto_send_enabled"):
                raise PermissionError("Auto mode requires authorized auto-send")
            value["daily_limit"] = max(0, min(int(value.get("daily_limit", 10)), MAX_DAILY_EMAILS))
            # The safety stop is cleared only through resume_sending (an explicit dashboard action).
            value["sending_halted"] = current["email"].get("sending_halted")
        elif key in ("max_jobs_per_day", "max_shortlist_per_day"):
            value = max(0, min(int(value), MAX_DAILY_JOBS))
        elif isinstance(value, dict) and isinstance(current.get(key), dict):
            value = _deep_merge(current[key], value)
        set_value(db, key, value)
    return get_all(db)


def authorize_auto_send(db: Session, phrase: str) -> Dict[str, Any]:
    if phrase.strip() != AUTO_SEND_CONFIRMATION_PHRASE:
        raise PermissionError("Confirmation phrase does not match")
    email = get_all(db)["email"]
    email.update({"auto_send_enabled": True, "mode": "auto", "auto_send_authorized_at": utcnow().isoformat()})
    set_value(db, "email", email)
    return email


def revoke_auto_send(db: Session) -> Dict[str, Any]:
    email = get_all(db)["email"]
    email.update({"auto_send_enabled": False, "mode": "review", "auto_send_authorized_at": None})
    set_value(db, "email", email)
    return email


def halt_sending(db: Session, reason: str) -> None:
    """Safety stop: blocks all sending (and auto-send) until the user resumes it."""
    email = get_all(db)["email"]
    email["sending_halted"] = {"reason": reason[:500], "at": utcnow().isoformat()}
    set_value(db, "email", email)


def resume_sending(db: Session) -> Dict[str, Any]:
    email = get_all(db)["email"]
    email["sending_halted"] = None
    set_value(db, "email", email)
    return email
