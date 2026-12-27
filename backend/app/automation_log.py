"""Structured automation logging to the database and stdout."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from .database import session_scope
from .models import AutomationLog

logger = logging.getLogger("jobpilot")


def log_event(step: str, message: str, level: str = "INFO", run_id: Optional[int] = None,
              details: Optional[Dict[str, Any]] = None) -> None:
    """Write a log row in its own transaction so failures elsewhere never lose logs."""
    getattr(logger, level.lower(), logger.info)("[%s] %s", step, message)
    try:
        with session_scope() as db:
            db.add(AutomationLog(run_id=run_id, step=step, level=level.upper(), message=message[:4000],
                                 details=details or {}))
    except Exception:  # pragma: no cover - logging must never crash the pipeline
        logger.exception("Failed to persist automation log")
