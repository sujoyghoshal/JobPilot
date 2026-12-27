"""Google OAuth 2.0 (Gmail + Sheets). Tokens are stored Fernet-encrypted in SQLite."""
from __future__ import annotations

import json
import secrets
from typing import Optional

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import OAuthToken, utcnow
from ..security import decrypt_text, encrypt_text
from .. import settings_store

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",   # job alerts + reply tracking
    "https://www.googleapis.com/auth/gmail.compose",    # drafts
    "https://www.googleapis.com/auth/gmail.send",       # sending (only used when authorized)
    "https://www.googleapis.com/auth/spreadsheets",     # daily report sheet
]


class GoogleNotConnected(Exception):
    pass


def _flow(state: Optional[str] = None):
    from google_auth_oauthlib.flow import Flow
    s = get_settings()
    redirect = s.google_redirect_uri or s.google_oauth_redirect_uri
    if s.google_client_secrets_file and s.google_client_secrets_file.exists():
        return Flow.from_client_secrets_file(str(s.google_client_secrets_file), scopes=SCOPES, state=state, redirect_uri=redirect)
    if s.google_client_id and s.google_client_secret:
        cfg = {"web": {"client_id": s.google_client_id, "client_secret": s.google_client_secret,
                       "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token",
                       "redirect_uris": [redirect]}}
        return Flow.from_client_config(cfg, scopes=SCOPES, state=state, redirect_uri=redirect)
    raise GoogleNotConnected("Google OAuth client not configured: set GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET "
                             "or GOOGLE_CLIENT_SECRETS_FILE. See README → Google setup.")


def start_authorization(db: Session) -> str:
    state = secrets.token_urlsafe(24)
    flow = _flow(state)
    flow.code_verifier = secrets.token_urlsafe(64)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    settings_store.set_value(db, "_oauth_pending", {"state": state, "verifier": flow.code_verifier,
                                                    "created": utcnow().isoformat()})
    db.commit()
    return url


def complete_authorization(db: Session, code: str, state: str) -> str:
    pending = settings_store.get_all(db).get("_oauth_pending") or {}
    if not pending or not secrets.compare_digest(pending.get("state", ""), state or ""):
        raise PermissionError("OAuth state mismatch; start the connection again")
    flow = _flow(state)
    flow.code_verifier = pending.get("verifier")
    flow.fetch_token(code=code)
    creds = flow.credentials
    from googleapiclient.discovery import build
    profile = build("gmail", "v1", credentials=creds, cache_discovery=False).users().getProfile(userId="me").execute()
    save_credentials(db, creds, profile.get("emailAddress"))
    settings_store.set_value(db, "_oauth_pending", None)
    db.commit()
    return profile.get("emailAddress", "")


def save_credentials(db: Session, creds, account_email: Optional[str] = None) -> None:
    row = db.query(OAuthToken).filter_by(provider="google").first()
    payload = encrypt_text(creds.to_json())
    if row is None:
        db.add(OAuthToken(provider="google", account_email=account_email, encrypted_token=payload,
                          scopes=list(creds.scopes or SCOPES)))
    else:
        row.encrypted_token = payload
        if account_email:
            row.account_email = account_email
    db.flush()


def get_credentials(db: Session):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    row = db.query(OAuthToken).filter_by(provider="google").first()
    if row is None:
        raise GoogleNotConnected("Google account not connected. Connect it in Settings → Integrations.")
    creds = Credentials.from_authorized_user_info(json.loads(decrypt_text(row.encrypted_token)), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_credentials(db, creds)
        db.commit()
    return creds


def connection_status(db: Session) -> dict:
    row = db.query(OAuthToken).filter_by(provider="google").first()
    s = get_settings()
    return {"connected": row is not None, "account_email": row.account_email if row else None,
            "client_configured": s.google_client_configured}


def disconnect(db: Session) -> None:
    db.query(OAuthToken).filter_by(provider="google").delete()
    db.flush()
