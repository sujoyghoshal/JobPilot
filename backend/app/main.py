"""JobPilot AI: FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .ratelimit import RateLimitMiddleware
from .routers import applications, auth, automation, emails, integrations, jobs, posts, profile, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jobpilot")


def init_db() -> None:
    """Apply Alembic migrations (falls back to create_all when Alembic config is absent, e.g. tests)."""
    from pathlib import Path
    ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    if ini.exists():
        from alembic import command
        from alembic.config import Config
        cfg = Config(str(ini))
        cfg.attributes["skip_logging"] = True  # keep the app's logging config (alembic.ini would reset it to WARN)
        cfg.set_main_option("script_location", str(ini.parent / "alembic"))
        cfg.set_main_option("sqlalchemy.url", get_settings().db_url)
        command.upgrade(cfg, "head")
    else:  # pragma: no cover
        from .database import Base, engine
        Base.metadata.create_all(engine)


def _mark_interrupted_runs() -> None:
    """A run that was 'running' when the server stopped can never finish: record it as interrupted."""
    from .database import session_scope
    from .models import AutomationRun, utcnow
    with session_scope() as db:
        for r in db.query(AutomationRun).filter(AutomationRun.status == "running").all():
            r.status, r.finished_at = "interrupted", utcnow()
            r.error = "Server restarted while this run was in progress. Run again to finish the remaining steps."


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    problems = s.validate_for_production()
    if problems:
        raise RuntimeError("Refusing to start in production:\n - " + "\n - ".join(problems))
    for w in s.warnings():
        log.warning("Config: %s", w)
    if not s.admin_password_hash and not s.admin_password:
        log.warning("No admin credentials configured. Set ADMIN_PASSWORD_HASH (see README).")
    if s.app_env != "test":
        init_db()
        _mark_interrupted_runs()
        if get_settings().app_env != "test":
            from .services import custom_mail
            custom_mail.ensure_file()   # creates ~/JobPilot/Custom_Mail.txt with the default email (edit it freely)
        from .scheduler import start_scheduler
        start_scheduler()
    yield
    from .scheduler import shutdown_scheduler
    shutdown_scheduler()


app = FastAPI(title="JobPilot AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origin_list, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-API-Key"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Internal server error. See automation logs."}, status_code=500)


for r in (auth, profile, jobs, posts, emails, applications, automation, settings, integrations):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    s = get_settings()
    return {"status": "ok", "env": s.app_env, "demo_mode": s.demo_allowed}
