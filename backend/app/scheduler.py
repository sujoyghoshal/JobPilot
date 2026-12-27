"""APScheduler: daily run at 08:00 Asia/Kolkata, plus a light reply check every 2 hours."""
from __future__ import annotations

import logging
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import get_settings

log = logging.getLogger("jobpilot.scheduler")
_scheduler: Optional[BackgroundScheduler] = None


def _daily_job():
    from .services.pipeline import run_pipeline
    log.info("Scheduled daily run: %s", run_pipeline("scheduler"))


def _scan_job():
    """Hourly search + filter of new LinkedIn alert emails (up to the daily job limit)."""
    from .services.pipeline import run_pipeline
    log.info("Scheduled scan: %s", run_pipeline("scheduler_scan"))


def _reply_job():
    from . import settings_store
    from .automation_log import log_event
    from .database import session_scope
    from .services.gmail_service import GmailClient
    from .services.reply_tracker import track_replies
    try:
        with session_scope() as db:
            if settings_store.get(db, "automation_paused"):
                return
            res = track_replies(db, GmailClient(db))
    except Exception as exc:
        log.info("Reply check skipped: %s", exc)
        return
    if res["new_replies"]:  # logged after commit so the log writer never waits on our transaction
        log_event("replies", f"Periodic check: {res['new_replies']} new replies", details=res)


def _hr_file_job():
    """Every 2 minutes: if you edited ~/JobPilot/Hr.txt, process the new entries."""
    from . import settings_store
    from .automation_log import log_event
    from .database import session_scope
    from .services.hr_list import check_watched_file
    msgs = []
    try:
        with session_scope() as db:
            if settings_store.get(db, "automation_paused"):
                return
            try:
                from .services.gmail_service import GmailClient
                gm = GmailClient(db)
            except Exception:
                gm = None
            check_watched_file(db, gm, log=lambda m, lvl="INFO": msgs.append((m, lvl)))
    except Exception as exc:
        msgs.append((f"Hr.txt processing failed: {str(exc)[:200]}", "WARNING"))
    for m, lvl in msgs:
        log_event("hr_list", m, level=lvl)


def start_scheduler() -> Optional[BackgroundScheduler]:
    global _scheduler
    s = get_settings()
    if s.scheduler_backend != "apscheduler" or _scheduler is not None:
        return _scheduler
    _scheduler = BackgroundScheduler(timezone=s.timezone, job_defaults={"coalesce": True, "max_instances": 1,
                                                                         "misfire_grace_time": 3 * 3600})
    _scheduler.add_job(_daily_job, CronTrigger(hour=s.run_hour_minute[0], minute=s.run_hour_minute[1], timezone=s.timezone),
                       id="daily_run", replace_existing=True)
    # 15 searches a day: every hour 08:30–22:30 IST (the 08:00 daily run is the first).
    _scheduler.add_job(_scan_job, CronTrigger(hour="8-22", minute=30, timezone=s.timezone), id="hourly_scan",
                       replace_existing=True)
    _scheduler.add_job(_reply_job, CronTrigger(hour="10-22/2", minute=15, timezone=s.timezone), id="reply_check",
                       replace_existing=True)
    _scheduler.add_job(_hr_file_job, "interval", minutes=2, id="hr_file_watch", replace_existing=True)
    _scheduler.start()
    log.info("Scheduler started: daily at %02d:%02d %s", *s.run_hour_minute, s.timezone)
    return _scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def next_run_time() -> Optional[str]:
    if _scheduler:
        job = _scheduler.get_job("daily_run")
        if job and job.next_run_time:
            return job.next_run_time.isoformat()
    return None
