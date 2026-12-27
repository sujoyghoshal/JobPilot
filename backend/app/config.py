"""Application configuration. All secrets come from environment variables / .env."""
from __future__ import annotations

import re

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "development"  # development | production | test
    app_name: str = "JobPilot AI"
    data_dir: Path = Field(default=BASE_DIR.parent / "data")
    database_url: Optional[str] = None
    timezone: str = "Asia/Kolkata"

    # Security
    secret_key: str = "change-me"
    admin_username: str = "admin"
    admin_password_hash: Optional[str] = None  # pbkdf2_sha256:iterations:salt:hash
    admin_password: Optional[str] = None  # dev convenience only; refused in production
    access_token_minutes: int = 720
    token_encryption_key: Optional[str] = None  # Fernet key for OAuth tokens
    automation_api_key: Optional[str] = None  # used by n8n to trigger runs
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"  # comma-separated
    rate_limit_per_minute: int = 120
    login_rate_limit_per_minute: int = 10

    # Modes
    demo_mode: bool = False
    dry_run: bool = False
    scheduler_backend: str = "apscheduler"  # apscheduler | n8n | none
    schedule_hour: int = 8
    schedule_minute: int = 0

    # AI
    ai_provider: str = "ollama"  # ollama | gemini | none
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-flash"
    ai_timeout_seconds: int = 90

    # Google
    google_client_secrets_file: Optional[Path] = None
    google_client_id: Optional[str] = None       # alternative to the JSON file
    google_client_secret: Optional[str] = None
    google_redirect_uri: Optional[str] = None    # alias of GOOGLE_OAUTH_REDIRECT_URI
    google_oauth_redirect_uri: str = "http://localhost:5173/api/google/oauth/callback"
    frontend_url: str = "http://localhost:5173"
    google_sheet_id: Optional[str] = None

    # Job APIs (optional, free tiers)
    adzuna_app_id: Optional[str] = None
    adzuna_app_key: Optional[str] = None
    hunter_api_key: Optional[str] = None  # hunter.io: published professional emails with sources + verifier
    apollo_api_key: Optional[str] = None
    snov_client_id: Optional[str] = None
    snov_client_secret: Optional[str] = None
    # Job-search defaults (used for first-run settings; change live values in the dashboard)
    linkedin_only: bool = True
    daily_job_limit: int = 100
    job_max_age_hours: int = 24
    target_country: str = "India"
    target_experience_years: float = 2.0
    min_match_score: float = 80.0
    expected_ctc_lpa: float = 8.0
    auto_send_enabled: bool = False  # informational only: auto-send is switched on in the dashboard with a typed phrase
    daily_email_limit: int = 40
    daily_run_time: Optional[str] = None  # "HH:MM"; overrides schedule_hour/minute when set
    http_user_agent: str = "JobPilotAI/1.0 (personal job search; respects robots.txt)"

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'jobpilot.db').as_posix()}"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.strip("[]").replace('"', "").split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def demo_allowed(self) -> bool:
        return self.demo_mode and not self.is_production

    @property
    def resumes_dir(self) -> Path:
        return self.data_dir / "resumes"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.resumes_dir, self.uploads_dir, self.exports_dir, self.backups_dir):
            d.mkdir(parents=True, exist_ok=True)

    def validate_for_production(self) -> List[str]:
        problems = []
        if self.is_production:
            if self.secret_key in ("", "change-me") or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be a random string of 32+ characters in production")
            if not self.admin_password_hash:
                problems.append("ADMIN_PASSWORD_HASH is required in production (plain ADMIN_PASSWORD is refused)")
            if not self.token_encryption_key:
                problems.append("TOKEN_ENCRYPTION_KEY is required in production")
            if self.demo_mode:
                problems.append("DEMO_MODE must be false in production")
        if self.daily_run_time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", self.daily_run_time):
            problems.append("DAILY_RUN_TIME must be HH:MM (24-hour), e.g. 08:00")
        if not 0 <= self.daily_email_limit <= 40:
            problems.append("DAILY_EMAIL_LIMIT must be between 0 and 40")
        if bool(self.snov_client_id) != bool(self.snov_client_secret):
            problems.append("Set both SNOV_CLIENT_ID and SNOV_CLIENT_SECRET (or neither)")
        return problems

    def warnings(self) -> List[str]:
        """Non-fatal: missing optional integrations."""
        w = []
        if not (self.hunter_api_key or self.apollo_api_key or self.snov_client_id):
            w.append("No HR email provider configured (HUNTER_API_KEY / APOLLO_API_KEY / SNOV_*): only emails "
                     "published in posts will be found")
        if not self.google_client_configured:
            w.append("Google OAuth client file not found: Gmail and Sheets cannot connect")
        return w

    @property
    def google_client_configured(self) -> bool:
        f = self.google_client_secrets_file
        return bool((f and Path(f).exists()) or (self.google_client_id and self.google_client_secret))

    @property
    def run_hour_minute(self):
        if self.daily_run_time:
            h, m = self.daily_run_time.split(":")
            return int(h), int(m)
        return self.schedule_hour, self.schedule_minute


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
