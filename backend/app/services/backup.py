"""Database backup and restore (SQLite online backup API: safe while the app is running)."""
from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List

from ..config import get_settings

_NAME = re.compile(r"^jobpilot_\d{8}_\d{6}\.db$")


def _db_path() -> Path:
    url = get_settings().db_url
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Backup/restore supports SQLite only")
    return Path(url.replace("sqlite:///", "", 1))


def create_backup(keep: int = 30) -> Path:
    s = get_settings()
    dest = s.backups_dir / f"jobpilot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    src = sqlite3.connect(_db_path())
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    for old in list_backups()[keep:]:
        (s.backups_dir / old).unlink(missing_ok=True)
    return dest


def list_backups() -> List[str]:
    d = get_settings().backups_dir
    return sorted((p.name for p in d.glob("jobpilot_*.db") if _NAME.match(p.name)), reverse=True)


def restore_backup(name: str) -> Path:
    if not _NAME.match(name):
        raise ValueError("Invalid backup name")
    src = get_settings().backups_dir / name
    if not src.exists():
        raise FileNotFoundError(name)
    sqlite3.connect(src).execute("PRAGMA integrity_check").fetchone()
    create_backup()  # safety copy of the current state first
    from ..database import engine
    engine.dispose()
    target = _db_path()
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    shutil.copyfile(src, target)
    return target
