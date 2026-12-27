from datetime import datetime
from types import SimpleNamespace

import pytest

from app import settings_store
from app.models import EmailMessage, HRContact, Job, JobMatch
from app.services import email_agent
from app.services.dedupe import canonical_url, fingerprint
from app.services.pipeline import Pipeline, today_ist
from app.sources.base import RawJob


def test_auth_required(client):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.get("/api/jobs").status_code == 401
        assert anon.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
        assert anon.get("/api/health").status_code == 200


def test_n8n_api_key_can_trigger_status(client):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anon:
        assert anon.get("/api/automation/status", headers={"X-API-Key": "n8n-key"}).status_code == 200
        assert anon.get("/api/automation/status", headers={"X-API-Key": "bad"}).status_code == 401


def test_profile_defaults_and_experience(client):
    p = client.get("/api/profile").json()
    assert p["current_company"] == "Capgemini" and p["notice_period_days"] == 90
    assert "PDCP Developer" in p["target_roles"] and "Kolkata" in p["preferred_locations"]
    p = client.put("/api/profile", json={"employment_history": [{"company": "Capgemini", "start": "2023-06-01"}]}).json()
    assert p["experience_years"] > 1


def test_upload_master_resume(client, java_text):
    r = client.post("/api/master-resumes", data={"name": "Java Backend", "track": "java_backend"},
                    files={"file": ("java.txt", java_text.encode(), "text/plain")})
    assert r.status_code == 200, r.text
    assert r.json()["structured"]["experience"][0]["company"] == "Capgemini"


def test_auto_send_cannot_be_enabled_without_phrase(client, db):
    r = client.put("/api/settings", json={"email": {"auto_send_enabled": True, "mode": "auto"}})
    assert r.status_code == 403
    r = client.post("/api/settings/auto-send/authorize", json={"confirmation_phrase": "yes"})
    assert r.status_code in (403, 409)
    assert client.get("/api/settings").json()["settings"]["email"]["mode"] == "review"


def _mk_job(db, company="Acme", title="Java Developer", score=90.0, demo=False, verified=True):
    url = f"https://acme.example/jobs/{company}-{title}"
    j = Job(source="test", external_id=f"{company}-{title}", company=company, title=title, job_url=url, canonical_url=canonical_url(url),
            fingerprint=fingerprint(company, title), discovered_date=today_ist(), is_demo=demo, description="Java")
    db.add(j)
    db.flush()
    db.add(JobMatch(job_id=j.id, score=score, shortlisted=True, matched_skills=["Java"]))
    c = HRContact(job_id=j.id, company=company, email=f"hr@{company.lower()}.com", verification_status="verified" if verified else "unverified")
    db.add(c)
    db.commit()
    return j, c


class FakeGmail:
    def __init__(self):
        self.sent, self.drafts = [], []

    def create_draft(self, to, subject, body, attachment=None):
        self.drafts.append(to)
        return {"id": f"d{len(self.drafts)}", "message": {"id": f"dm{len(self.drafts)}"}}

    def draft_exists(self, _):
        return True

    def send_draft(self, draft_id):
        self.sent.append(draft_id)
        return {"id": f"s{len(self.sent)}", "threadId": "t1", "labelIds": ["SENT"]}

    def send(self, to, subject, body, attachment=None):
        self.sent.append(to)
        return {"id": f"s{len(self.sent)}", "threadId": "t1", "labelIds": ["SENT"]}


def test_draft_is_not_an_application_and_send_records_id(db):
    job, contact = _mk_job(db)
    msg = email_agent.prepare_email(db, job, contact, None)
    gm = FakeGmail()
    email_agent.create_draft(db, msg, gm, dry_run=False)
    db.commit()
    assert msg.status == "draft_created"
    assert job.application is None or job.application.status == "not_applied"
    # Auto path refused while in Review Mode
    with pytest.raises(email_agent.EmailBlocked):
        email_agent.send(db, msg, gm, dry_run=False, approved_by_user=False)
    email_agent.send(db, msg, gm, dry_run=False, approved_by_user=True)
    db.commit()
    db.refresh(job)
    assert msg.status == "sent" and msg.gmail_message_id == "s1"
    assert job.application.status == "emailed" and job.application.follow_up_date is not None
    with pytest.raises(email_agent.EmailBlocked):
        email_agent.prepare_email(db, job, contact, None)  # duplicate


def test_daily_limit_and_demo_block(db):
    settings_store.update(db, {"email": {"daily_limit": 1}})
    gm = FakeGmail()
    j1, c1 = _mk_job(db, "Alpha")
    j2, c2 = _mk_job(db, "Beta")
    m1 = email_agent.prepare_email(db, j1, c1, None)
    m2 = email_agent.prepare_email(db, j2, c2, None)
    email_agent.send(db, m1, gm, False, approved_by_user=True)
    with pytest.raises(email_agent.EmailBlocked, match="Daily email limit"):
        email_agent.send(db, m2, gm, False, approved_by_user=True)
    j3, c3 = _mk_job(db, "Gamma", demo=True)
    m3 = email_agent.prepare_email(db, j3, c3, None)
    with pytest.raises(email_agent.EmailBlocked, match="Demo"):
        email_agent.send(db, m3, gm, False, approved_by_user=True)


def test_auto_send_rules(db):
    settings_store.authorize_auto_send(db, settings_store.AUTO_SEND_CONFIRMATION_PHRASE)
    db.commit()
    j, c = _mk_job(db, "Delta", score=90, verified=False)
    m = email_agent.prepare_email(db, j, c, None)
    assert email_agent.qualifies_for_auto_send(db, m) == "Contact not verified"
    j2, c2 = _mk_job(db, "Epsilon", score=95, verified=True)
    m2 = email_agent.prepare_email(db, j2, c2, None)
    assert email_agent.qualifies_for_auto_send(db, m2) is None


def test_pipeline_end_to_end_dry_run(client, java_text, monkeypatch):
    client.put("/api/profile", json={"employment_history": [{"company": "Capgemini", "start": "2023-06-01"}],
                                     "full_name": "Test Candidate"})
    client.post("/api/master-resumes", data={"name": "Java", "track": "java_backend"},
                files={"file": ("java.txt", java_text.encode(), "text/plain")})
    now = datetime.utcnow()
    raws = [
        RawJob(source="lever", external_id="a:1", company="Acme", title="Java Developer", job_url="https://jobs.lever.co/acme/1",
               location="Bengaluru, India", posted_at=now, posted_at_source="published",
               description="1-3 years experience. Java, Spring Boot, Hibernate, REST APIs, MySQL, Docker, Git. "
                           "Contact careers@acme.com"),
        RawJob(source="lever", external_id="a:2", company="Acme", title="Backend Developer", job_url="https://jobs.lever.co/acme/2",
               location="Pune, India", posted_at=now, posted_at_source="published", description="2-4 years. Java, Spring Boot"),
        RawJob(source="lever", external_id="a:1", company="Acme", title="Java Developer", job_url="https://jobs.lever.co/acme/1",
               location="Bengaluru, India", posted_at=now, posted_at_source="published", description="dup"),
        RawJob(source="lever", external_id="b:1", company="Beta", title="Java Developer", job_url="https://jobs.lever.co/beta/1",
               location="Austin, USA", posted_at=now, posted_at_source="published", description="Java"),
        RawJob(source="lever", external_id="c:1", company="Gamma", title="Java Developer", job_url="https://jobs.lever.co/c/1",
               location="Hyderabad", posted_at=datetime(2020, 1, 1), posted_at_source="published", description="Java"),
    ]
    monkeypatch.setattr(Pipeline, "collect_raw_jobs", lambda self, db: raws)
    monkeypatch.setattr("app.services.contact_finder.mx_valid", lambda d: True)
    res = Pipeline("manual", dry_run=True).run()
    st = res["stats"]
    assert res["status"] == "success", res
    assert st["new_jobs"] == 2 and st["duplicates"] == 1 and st["filtered_location"] == 1 and st["filtered_old"] == 1
    assert st["shortlisted"] == 1  # best role per company
    assert st["resumes"] == 1 and st["sent"] == 0 and st["drafts"] == 0
    emails = client.get("/api/emails?status=drafts").json()["items"]
    assert len(emails) == 1 and emails[0]["status"] == "pending_review" and emails[0]["gmail_message_id"] is None
    dash = client.get("/api/automation/dashboard").json()
    assert dash["today"]["jobs_discovered"] == 2 and dash["today"]["emails_sent"] == 0
    logs = client.get(f"/api/automation/logs?run_id={res['run_id']}").json()
    assert {"discovery", "matching", "shortlist", "resumes", "reports"} <= {l["step"] for l in logs}
    r = client.get("/api/reports/excel")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_demo_seed_labelled(client, java_text):
    client.post("/api/master-resumes", data={"name": "Java", "track": "java_backend"},
                files={"file": ("java.txt", java_text.encode(), "text/plain")})
    assert client.post("/api/demo/seed").json()["seeded"] == 3
    items = client.get("/api/jobs").json()["items"]
    assert all(i["is_demo"] and i["company"].startswith("[DEMO]") for i in items)
    assert client.get("/api/jobs?include_demo=false").json()["total"] == 0


def test_backup_roundtrip(client):
    name = client.post("/api/backups").json()["name"]
    assert name in client.get("/api/backups").json()
