import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="jobpilot_test_")
os.environ.update({
    "APP_ENV": "test", "DATA_DIR": _tmp, "SECRET_KEY": "test-secret-key-test-secret-key-0123456789",
    "ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "test-password", "AI_PROVIDER": "none", "DEMO_MODE": "true",
    "SCHEDULER_BACKEND": "none", "AUTOMATION_API_KEY": "n8n-key", "RATE_LIMIT_PER_MINUTE": "100000",
    "LOGIN_RATE_LIMIT_PER_MINUTE": "100000",
    # Neutralise values from a real .env so tests never use your actual credentials or Google files
    "ADMIN_PASSWORD_HASH": "", "TOKEN_ENCRYPTION_KEY": "", "GOOGLE_CLIENT_SECRETS_FILE": "/nonexistent/client.json",
    "DRY_RUN": "false", "GEMINI_API_KEY": "", "ADZUNA_APP_ID": "", "ADZUNA_APP_KEY": "",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def client():
    with TestClient(app) as c:
        token = c.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


@pytest.fixture
def java_text():
    return (FIXTURES / "java_resume.txt").read_text()


@pytest.fixture
def telecom_text():
    return (FIXTURES / "telecom_resume.txt").read_text()
