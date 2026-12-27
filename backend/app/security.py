"""Admin authentication (single user), password hashing, token encryption, API key checks."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings

PBKDF2_ITERATIONS = 390_000
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256:{iterations}:{salt}:{base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        # ":" separator (no "$") so the hash survives docker-compose env interpolation
        algo, iterations, salt, expected = stored.replace("$", ":").split(":", 3)
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
        return hmac.compare_digest(base64.b64encode(digest).decode(), expected)
    except (ValueError, TypeError):
        return False


def check_credentials(username: str, password: str) -> bool:
    s = get_settings()
    if not hmac.compare_digest(username, s.admin_username):
        return False
    if s.admin_password_hash:
        return verify_password(password, s.admin_password_hash)
    if s.admin_password and not s.is_production:
        return hmac.compare_digest(password, s.admin_password)
    return False


def create_access_token(subject: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": subject, "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_token(token: str) -> Optional[str]:
    try:
        return jwt.decode(token, get_settings().secret_key, algorithms=["HS256"]).get("sub")
    except jwt.PyJWTError:
        return None


def require_admin(creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> str:
    if creds is None or not creds.credentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    sub = decode_token(creds.credentials)
    if sub != get_settings().admin_username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return sub


def require_admin_or_api_key(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    x_api_key: Optional[str] = Header(default=None),
) -> str:
    """Admin JWT, or the automation API key (n8n)."""
    key = get_settings().automation_api_key
    if x_api_key and key and hmac.compare_digest(x_api_key, key):
        return "automation"
    return require_admin(creds)


# ---- Token encryption (OAuth credentials at rest) ----

def _fernet() -> Fernet:
    s = get_settings()
    key = s.token_encryption_key
    if not key:
        if s.is_production:
            raise RuntimeError("TOKEN_ENCRYPTION_KEY is not set")
        # Deterministic dev key derived from SECRET_KEY (development only).
        key = base64.urlsafe_b64encode(hashlib.sha256(("dev-" + s.secret_key).encode()).digest()).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_text(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_text(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Unable to decrypt stored token; was TOKEN_ENCRYPTION_KEY changed?") from exc
