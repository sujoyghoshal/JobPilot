"""LinkedIn-alert flow: text alerts, Hunter filtering, daily caps, safety stop, cooldown, subject, paste-JD."""
from types import SimpleNamespace

import pytest

from app import settings_store
from app.models import EmailMessage, HRContact, Job
from app.services import email_agent
from app.services.contact_finder import hunter_company_contacts
from app.services.email_composer import subject_line
from app.services.matching import score_job
from app.services.pipeline import Pipeline, today_ist
from app.sources.base import RawJob
from app.sources.email_alerts import parse_alert_text
from app.services.post_import import guess_fields

from tests.test_api import FakeGmail, _mk_job


def test_plain_text_linkedin_alert():
    text = """Your job alert for java developer in India

Java Developer
Infosys
Pune, Maharashtra, India
View job: https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc

Backend Engineer
Wipro · Chennai, Tamil Nadu, India
View job: https://www.linkedin.com/jobs/view/backend-engineer-at-wipro-4099999999
"""
    jobs = parse_alert_text("linkedin", text, None, "m1")
    ids = {j.external_id for j in jobs}
    assert ids == {"4012345678", "4099999999"}
    by = {j.external_id: j for j in jobs}
    assert by["4012345678"].company == "Infosys" and "Pune" in by["4012345678"].location
    assert by["4099999999"].company == "Wipro" and "Chennai" in by["4099999999"].location
    assert all(j.job_url.startswith("https://www.linkedin.com/jobs/view/") and not j.description_complete for j in jobs)


def test_provisional_score_without_jd():
    job = {"title": "Java Developer", "company": "Infosys", "location": "Pune, India", "description": "Java Developer\nInfosys",
           "description_complete": False, "required_skills": ["Java"], "exp_min": None, "exp_max": None}
    resume = {"id": 1, "track": "java_backend", "structured": {"skills": {"Languages": ["Java", "SQL"]}}}
    from tests.test_core import FACTS
    res = score_job(job, resume, FACTS, track="java_backend")
    assert res.breakdown.get("provisional") is True
    assert any("not accessible" in c for c in res.concerns)


class _Resp:
    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


def test_hunter_keeps_only_sourced_hr_emails():
    data = {"data": {"domain": "acme.com", "emails": [
        {"value": "priya@acme.com", "first_name": "Priya", "last_name": "S", "position": "Talent Acquisition Lead",
         "department": "hr", "sources": [{"uri": "https://acme.com/careers"}], "verification": {"status": "valid"}},
        {"value": "guess@acme.com", "position": "Recruiter", "department": "hr", "sources": [],
         "verification": {"status": "valid"}},  # pattern guess: no public source
        {"value": "dev@acme.com", "position": "Software Engineer", "department": "it",
         "sources": [{"uri": "https://x.com"}], "verification": {"status": "valid"}},  # not HR
        {"value": "bad@acme.com", "position": "HR Manager", "department": "hr",
         "sources": [{"uri": "https://x.com"}], "verification": {"status": "invalid"}},
    ]}}
    res = hunter_company_contacts("Acme", lambda url, params: _Resp(data), "k")
    assert [c.email for c in res["contacts"]] == ["priya@acme.com"]
    assert res["contacts"][0].verification_status == "verified"
    assert "Not necessarily the person who posted" in res["contacts"][0].notes


def test_hunter_error_is_reported_not_raised():
    def boom(url, params):
        raise RuntimeError("429 Too Many Requests")
    res = hunter_company_contacts("Acme", boom, "k")
    assert res["contacts"] == [] and "429" in res["error"]


def test_subject_format():
    job = SimpleNamespace(title="Java Developer", source="linkedin_alert", external_id="4012345678")
    s = subject_line(job, {"full_name": "Test Candidate"}, ["Java", "Spring Boot", "SQL", "Kafka"])
    assert s == "Application for Java Developer | Test Candidate | Java / Spring Boot / SQL"


def test_limits_are_clamped(db):
    out = settings_store.update(db, {"max_jobs_per_day": 500, "email": {"daily_limit": 100}})
    assert out["max_jobs_per_day"] == 500 and out["email"]["daily_limit"] == 40
    assert settings_store.update(db, {"max_jobs_per_day": 0})["max_jobs_per_day"] == 0  # 0 = no limit
    assert settings_store.DEFAULTS["email"]["daily_limit"] == 10


class FailingGmail(FakeGmail):
    def __init__(self, err):
        super().__init__()
        self.err = err

    def draft_exists(self, _):
        return False

    def send(self, *a, **k):
        raise RuntimeError(self.err)


def test_quota_error_halts_sending(db):
    j1, c1 = _mk_job(db, "Alpha")
    j2, c2 = _mk_job(db, "Beta")
    m1 = email_agent.prepare_email(db, j1, c1, None)
    email_agent.send(db, m1, FailingGmail("HttpError 429: userRateLimitExceeded"), dry_run=False, approved_by_user=True)
    assert m1.status == "failed"
    assert settings_store.get(db, "email")["sending_halted"]
    m2 = email_agent.prepare_email(db, j2, c2, None)
    with pytest.raises(email_agent.EmailBlocked, match="safety stop"):
        email_agent.send(db, m2, FakeGmail(), dry_run=False, approved_by_user=True)
    # A generic settings update cannot clear the stop; only resume_sending can.
    settings_store.update(db, {"email": {"sending_halted": None}})
    assert settings_store.get(db, "email")["sending_halted"]
    settings_store.resume_sending(db)
    email_agent.send(db, m2, FakeGmail(), dry_run=False, approved_by_user=True)
    assert m2.status == "sent"


def test_three_failures_in_a_row_halt(db):
    for name in ("A1", "A2", "A3"):
        j, c = _mk_job(db, name)
        m = email_agent.prepare_email(db, j, c, None)
        email_agent.send(db, m, FailingGmail("connection reset"), dry_run=False, approved_by_user=True)
    assert "3 send failures" in settings_store.get(db, "email")["sending_halted"]["reason"]


def test_same_recruiter_cooldown(db):
    j1, c1 = _mk_job(db, "Gamma", "Java Developer")
    j2, _ = _mk_job(db, "Delta", "Backend Developer")
    c2 = HRContact(job_id=j2.id, company="Delta", email=c1.email, verification_status="verified")
    db.add(c2)
    db.flush()
    m1 = email_agent.prepare_email(db, j1, c1, None)
    email_agent.send(db, m1, FakeGmail(), dry_run=False, approved_by_user=True)
    assert m1.status == "sent"
    m2 = EmailMessage(job_id=j2.id, contact_id=c2.id, to_email=c1.email, subject="s", body="b", status="pending_review")
    db.add(m2)
    db.flush()
    with pytest.raises(email_agent.EmailBlocked, match="already emailed"):
        email_agent.send(db, m2, FakeGmail(), dry_run=False, approved_by_user=True)


def test_daily_job_cap_keeps_best(db, monkeypatch):
    settings_store.update(db, {"max_jobs_per_day": 2})
    raw = [RawJob(source="linkedin_alert", external_id=str(4000000000 + i), company=f"Co{i}", title=t,
                  job_url=f"https://www.linkedin.com/jobs/view/{4000000000 + i}", location="Pune, India",
                  description=f"{t}\nCo{i}", description_complete=False)
           for i, t in enumerate(["Sales Executive", "Java Developer", "Backend Engineer", "Marketing Intern"])]
    from app.models import CandidateProfile
    db.add(CandidateProfile(id=1, full_name="T", target_roles=["Java Developer", "Backend Engineer"]))
    db.commit()
    p = Pipeline("test")
    monkeypatch.setattr(p, "collect_raw_jobs", lambda _db: raw)
    p.step_discovery(db)
    titles = {j.title for j in db.query(Job).filter(Job.discovered_date == today_ist())}
    assert titles == {"Java Developer", "Backend Engineer"}
    assert p.stats["over_daily_cap"] == 2


def test_linkedin_only_without_gmail_fetches_nothing(db, monkeypatch):
    settings_store.update(db, {"sources": {"linkedin_only": True}})
    p = Pipeline("test")
    monkeypatch.setattr(p, "gmail", lambda _db: None)
    assert p.collect_raw_jobs(db) == []


def test_paste_description_rescores(client):
    from app.database import session_scope
    with session_scope() as s:
        j = Job(source="linkedin_alert", external_id="4011111111", company="Acme", title="Java Developer",
                job_url="https://www.linkedin.com/jobs/view/4011111111", canonical_url="x", fingerprint="acme|java developer",
                discovered_date=today_ist(), description="Java Developer\nAcme", description_complete=False)
        s.add(j)
        s.flush()
        jid = j.id
    jd = ("We are hiring a Java Developer with 2-4 years of experience in Java, Spring Boot, Microservices, REST APIs "
          "and SQL. You will build backend services in Bengaluru.")
    r = client.put(f"/api/jobs/{jid}/description", json={"description": jd})
    # 409 when no master resume is uploaded; the description is still saved
    assert r.status_code in (200, 409)
    got = client.get(f"/api/jobs/{jid}").json()
    assert got["description_complete"] is True and "Spring Boot" in got["required_skills"]
    assert got["exp_min"] == 2
    assert client.put(f"/api/jobs/{jid}/description", json={"description": "too short"}).status_code == 422


def test_real_linkedin_digest_text_format():
    text = """Hi Candidate,

Mastercard is hiring for a Lead AI Ops Engineer role. This is based on your alert for "java".

See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/?keywords=java&originToLandingJobPostings=4496465444
---------------------------------------------------------

Software Engineer 1
PowerSchool
Bengaluru

This company is actively hiring
View job: https://www.linkedin.com/comm/jobs/view/4496465444/?trackingId=x

---------------------------------------------------------

Agentic AI & Full Stack Developer
Persistent Systems
India

1,298 company alumni
Apply with resume & profile
View job: https://www.linkedin.com/comm/jobs/view/4494630965/?trackingId=y

---------------------------------------------------------

Associate Software Engineer
Acme Corp
Plano, TX
View job: https://www.linkedin.com/comm/jobs/view/4494630999/?trackingId=z
"""
    from app.services.locations import is_india
    jobs = {j.external_id: j for j in parse_alert_text("linkedin", text, None, "m")}
    assert set(jobs) == {"4496465444", "4494630965", "4494630999"}
    assert (jobs["4496465444"].company, jobs["4496465444"].location) == ("PowerSchool", "Bengaluru")
    assert (jobs["4494630965"].company, jobs["4494630965"].location) == ("Persistent Systems", "India")
    assert "actively_recruiting" not in jobs["4494630965"].raw["badges"]
    assert is_india(jobs["4494630999"].location) is False


def test_fills_40_from_24h_then_48h_then_week(db, monkeypatch):
    from datetime import timedelta
    from app.models import CandidateProfile, utcnow
    settings_store.update(db, {"max_jobs_per_day": 3})
    db.add(CandidateProfile(id=1, full_name="T", target_roles=["Java Developer"]))
    db.commit()
    now = utcnow()
    def rj(i, title, hours):
        return RawJob(source="linkedin_alert", external_id=str(4100000000 + i), company=f"C{i}", title=title,
                      job_url=f"https://www.linkedin.com/jobs/view/{4100000000 + i}", location="Pune, India",
                      description=title, description_complete=False, posted_at=now - timedelta(hours=hours),
                      posted_at_source="alert_received")
    raw = [rj(1, "Java Developer", 100), rj(2, "Java Developer", 30), rj(3, "HR Executive", 2),
           rj(4, "Java Developer", 5), rj(5, "Java Developer", 24 * 9)]
    p = Pipeline("test")
    monkeypatch.setattr(p, "collect_raw_jobs", lambda _db: raw)
    p.step_discovery(db)
    got = {j.company for j in db.query(Job).filter(Job.discovered_date == today_ist())}
    assert got == {"C4", "C2", "C1"}  # 24h, then 48h, then 4 days; HR title and 9-day-old job left out


POST = """We are hiring! 🚀
Role: Java Backend Developer
Company: Acme Technologies
Experience: 1-3 years
Location: Pune
Skills: Java, Spring Boot, Microservices, REST APIs, SQL
Interested candidates can share their resume at hr.jobs@gmail.com
#hiring #java"""


def test_guess_fields_from_post():
    g = guess_fields(POST)
    assert g["title"] == "Java Backend Developer" and g["company"] == "Acme Technologies" and g["location"] == "Pune"


def test_import_post_creates_job_contact_and_review_draft(client, monkeypatch):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    r = client.post("/api/posts/import", json={"text": POST, "post_url": "https://www.linkedin.com/posts/x-123"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["company"] == "Acme Technologies" and out["contacts"] == ["hr.jobs@gmail.com"]
    job = client.get(f"/api/jobs/{out['job_id']}").json()
    assert job["source"] == "linkedin_post" and job["exp_min"] == 1 and "Spring Boot" in job["required_skills"]
    c = job["contacts"][0]
    assert c["verification_status"] == "unverified" and "published" in c["notes"].lower()
    # same post again → duplicate
    assert client.post("/api/posts/import", json={"text": POST}).status_code == 422


def test_reset_and_run_requires_confirm_and_clears(client, monkeypatch, db):
    import app.routers.automation as auto
    started = []
    monkeypatch.setattr(auto, "run_in_background", lambda *a, **k: started.append(a))
    _mk_job(db, "Zed")
    assert client.post("/api/automation/reset-and-run", json={"confirm": "no"}).status_code == 422
    r = client.post("/api/automation/reset-and-run", json={"confirm": "DELETE"})
    assert r.status_code == 200 and r.json()["backup"] and started
    db.expire_all()
    assert db.query(Job).count() == 0


# ------------------------------------------------------------------ recruiter discovery agent
from app.services.recruiter_discovery import ProviderError, Recruiter, RecruiterAgent


class _P:
    def __init__(self, name, result=None, err=None, verify=("verified", "x: valid")):
        self.name, self.result, self.err, self._v, self.calls = name, result or [], err, verify, 0

    def find(self, job, domain):
        self.calls += 1
        if self.err:
            raise self.err
        return "acme.com", self.result

    def verify(self, email):
        return self._v


def _job(db, company="Acme", desc="Java role"):
    j, _ = _mk_job(db, company)
    j.description = desc
    for c in list(j.contacts):
        db.delete(c)
    db.flush()
    return j


def test_provider_fallback_on_quota_and_verification(db):
    job = _job(db)
    hunter = _P("hunter", err=ProviderError("HTTP 429", quota=True))
    apollo = _P("apollo", [Recruiter(email="ta@acme.com", designation="Talent Acquisition", provider="apollo",
                                     verification_status="domain_match", relevance=50)])
    agent = RecruiterAgent(db, providers=[hunter, apollo])
    found = agent.discover(job)
    assert [r.email for r in found] == ["ta@acme.com"] and "hunter" in agent.disabled
    # hunter (the only verifier) is disabled after quota → mailbox stays unconfirmed, NOT "verified"
    assert found[0].verification_status == "domain_match"


def test_mx_domain_match_alone_is_not_verified(db, monkeypatch):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    job = _job(db, "Acme", "Send your resume to careers@acme.com")
    found = RecruiterAgent(db, providers=[]).discover(job)
    assert found[0].email == "careers@acme.com" and found[0].verification_status != "verified"
    v = RecruiterAgent(db, providers=[_P("hunter")]).discover(job)
    assert v[0].verification_status == "verified" and "valid" in v[0].verification_detail


def test_not_found_is_cached_and_marked(db):
    job = _job(db)
    p = _P("hunter")
    pl = Pipeline("test")
    assert pl.contacts_for_job(db, job, RecruiterAgent(db, providers=[p])) is False
    assert job.pipeline_state["contacts"]["status"] == "not_found"
    db.flush()
    db.refresh(job)
    assert any(c.verification_status == "not_found" and "HR_EMAIL_NOT_FOUND" in c.notes for c in job.contacts)
    RecruiterAgent(db, providers=[p]).discover(job)
    assert p.calls == 1  # second lookup served from cache


def test_reconcile_stuck_send(db):
    from datetime import timedelta
    from app.models import utcnow
    j, c = _mk_job(db, "Recon")
    m = EmailMessage(job_id=j.id, contact_id=c.id, to_email=c.email, subject="Application for X", body="b",
                     status="sending", created_at=utcnow() - timedelta(hours=1))
    db.add(m)
    db.flush()

    class G:
        def search(self, q, max_results=3):
            return ["g1"]

        def get_message(self, mid, fmt="full"):
            return {"id": "g1", "threadId": "t1"}
    assert email_agent.reconcile_stuck_sends(db, G()) == 1
    assert m.status == "sent" and m.gmail_message_id == "g1"


# ------------------------------------------------------------------ bulk post import + LinkedIn tabs
def test_import_many_keeps_only_hiring_posts_with_email(client, monkeypatch):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    posts = [{"text": POST.replace("hr.jobs@gmail.com", "careers@acmetech.com")},
             {"text": "Great conference today, thanks everyone! #ai"},
             {"text": "Congrats team! mail me at a@b.com for coffee"}]
    r = client.post("/api/posts/import-many", json={"posts": posts, "urls": ["https://www.linkedin.com/feed/update/urn:li:activity:1/", "https://evil.example/x", None]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["imported"] == 1 and out["sent"] == 0          # Review Mode: drafted, not sent
    res = out["results"]
    assert res[0]["ok"] and res[0]["contacts"] == ["careers@acmetech.com"]
    assert res[1]["skipped"] == "no email in post" and res[2]["skipped"] == "not a hiring post"


def test_published_by_recruiter_needs_company_domain():
    from app.services.email_agent import _published_by_recruiter
    mk = lambda email, prov="pasted_post", st="domain_match", d="": SimpleNamespace(email=email, provider=prov, verification_status=st, verification_detail=d)
    assert _published_by_recruiter(mk("hiring@celebaltech.com"))
    assert not _published_by_recruiter(mk("hr.jobs@gmail.com"))               # gmail without recruitment wording
    assert _published_by_recruiter(mk("hr.jobs@gmail.com", st="unverified", d="written by the recruiter in the hiring post · published for job applications"))
    assert not _published_by_recruiter(mk("hiring@celebaltech.com", prov="hunter"))
    assert not _published_by_recruiter(mk("x@other.com", st="unverified"))     # domain does not match company
    assert not _published_by_recruiter(None)


def test_initials_domain_match():
    from app.services.contact_finder import _domain_matches
    assert _domain_matches("tcs.com", "Tata Consultancy Services", None)
    assert _domain_matches("celebaltech.com", "Celebal Technologies", None)
    assert not _domain_matches("random.com", "Tata Consultancy Services", None)


def test_linkedin_search_urls_are_last_24h_india():
    from app.services.linkedin_tabs import search_urls
    urls = search_urls()
    assert urls and all(u.startswith("https://www.linkedin.com/") for u in urls)
    jobs = [u for u in urls if "/jobs/search" in u]
    assert jobs and "f_TPR=r86400" in jobs[0] and "102713980" in jobs[0]


def test_email_extraction_formats_and_rejections():
    from app.services.email_extract import analyze
    t = ("We are hiring Java Developer (2+ years)\nInterested candidates can share your CV at talent.acq [at] celebaltech [dot] com\n"
         'Or <a href="mailto:hr.priya@gmail.com">email me</a>\n\nWeekend photos.\nFollow me: john.doe@yahoo.com\n'
         "noreply@company.com send resume\nSend your resume to\ncareers@infosys.com")
    r = {a["email"]: a for a in analyze(t)}
    assert r["talent.acq@celebaltech.com"]["accepted"] and r["hr.priya@gmail.com"]["accepted"] and r["careers@infosys.com"]["accepted"]
    assert not r["john.doe@yahoo.com"]["accepted"] and "no recruitment wording" in r["john.doe@yahoo.com"]["reason"]
    assert not r["noreply@company.com"]["accepted"]
    assert "cv@talent.acq" not in r


def test_linkedin_post_email_chunks():
    from app.sources.linkedin_post_emails import hiring_posts_from_text
    text = ("Priya Sharma shared a post: We are hiring Java Developers, 2+ years, Pune. Share your resume at hiring@acmetech.com\n"
            "Read more: https://www.linkedin.com/comm/feed/update/urn:li:activity:7531011736125198336?origin=X&lipi=abc\n"
            "Vikas shared a post: I'm actively looking for Java roles. Mail me at vikas@gmail.com resume\n"
            "Read more: https://www.linkedin.com/comm/feed/update/urn:li:activity:7531235986689908736?origin=X\n")
    posts = hiring_posts_from_text(text)
    assert len(posts) == 1
    assert posts[0]["url"] == "https://www.linkedin.com/feed/update/urn:li:activity:7531011736125198336/"
    assert "hiring@acmetech.com" in posts[0]["text"]


def test_extraction_debug_endpoint(client, monkeypatch):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    r = client.post("/api/posts/test-extraction", json={"url": "https://www.linkedin.com/posts/x"}).json()
    assert r["retrieved"] is False and "does not open LinkedIn" in r["access"]
    r = client.post("/api/posts/test-extraction", json={"text": POST, "save": True}).json()
    assert r["company"] == "Acme Technologies" and r["emails"][0]["email"] == "hr.jobs@gmail.com" and r["emails"][0]["accepted"]
    assert r["saved"]["ok"] and r["saved"]["job_id"]


# ------------------------------------------------------------------ HR.txt list upload
HR_TXT = """LinkedIn Tech Jobs - 2 Years Experience
1. Job Title : Full Stack .NET Developer
   Company   : Demo Softech
   Location  : Jaipur
   Experience: 2-3 years
   HR Email  : hr.demo.jobs@gmail.com
   Post Link : https://lnkd.in/p/g2uqaxaZ

2. Job Title : PostgreSQL Developer (Contract)
   Company   : Nimbuslabs Pvt Ltd (Ravi Kumar)
   Location  : Not stated
   Experience: 2+ years
   HR Email  : hr@nimbuslabs.example.com

3. Job Title : PostgreSQL Developer (repost)
   Company   : Nimbuslabs Private Limited
   HR Email  : hr@nimbuslabs.example.com

4. Job Title : Java Developer
   Company   : HCLTech
   HR Email  : hcl.hiring.desk@gmail.com

5. Job Title : Tester
   Company   : NoMail Ltd
"""


def test_parse_hr_list():
    from app.services.hr_list import parse_hr_list
    e = parse_hr_list(HR_TXT)
    assert [x["company"] for x in e] == ["Demo Softech", "Nimbuslabs Pvt Ltd", "Nimbuslabs Private Limited", "HCLTech", "NoMail Ltd"]
    assert e[0]["emails"] == ["hr.demo.jobs@gmail.com"] and e[0]["link"] == "https://lnkd.in/p/g2uqaxaZ" and not e[0].get("skip")
    assert e[1]["location"] is None and not e[1].get("skip")
    assert "duplicate" in e[2]["skip"] and "scam" in e[3]["skip"] and "no HR email" in e[4]["skip"]


def test_hr_list_upload_and_empty(client, monkeypatch, tmp_path):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    r = client.post("/api/posts/hr-list", files={"file": ("HR.txt", b"   ", "text/plain")}).json()
    assert r["empty"] is True and r["imported"] == 0
    r = client.post("/api/posts/hr-list", files={"file": ("HR.txt", HR_TXT.encode(), "text/plain")}, data={"send_now": "false"}).json()
    assert r["total"] == 5 and r["imported"] == 2
    ok = [x for x in r["results"] if x["ok"]]
    assert ok[0]["contacts"] == ["hr.demo.jobs@gmail.com"] and ok[1]["contacts"] == ["hr@nimbuslabs.example.com"]


def test_master_prompt_roundtrip_and_domain_field(client):
    assert client.put("/api/posts/master-prompt", json={"text": "Find 20 hiring posts..."}).json()["ok"]
    assert client.get("/api/posts/master-prompt").json()["text"] == "Find 20 hiring posts..."
    from app.services.hr_list import parse_hr_list
    e = parse_hr_list("1. Job Title : Firmware Engineer\n   Domain    : Embedded C/C++\n   Company   : Acme\n   HR Email  : hr@acme.in\n")[0]
    assert e["skills"] == "Embedded C/C++" and "Skills: Embedded C/C++" in __import__("app.services.hr_list", fromlist=["x"]).entry_text(e)


def test_watched_hr_file_only_processes_changes(db, monkeypatch, tmp_path):
    import app.services.contact_finder as cf
    import app.services.hr_list as hl
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    f = tmp_path / "Hr.txt"
    monkeypatch.setattr(hl, "watched_files", lambda: [f])
    assert hl.check_watched_file(db, None) is None                     # no file
    f.write_text("   ")
    assert hl.check_watched_file(db, None)["empty"] is True             # empty → skipped
    f.write_text(HR_TXT)
    assert hl.check_watched_file(db, None)["imported"] == 2
    assert hl.check_watched_file(db, None) is None                     # unchanged → nothing
    f.write_text(HR_TXT + "\n6. Job Title : Java Developer\n   Company   : Zeta Labs\n   HR Email  : jobs@zetalabs.in\n")
    out = hl.check_watched_file(db, None)
    assert out["imported"] == 1                                         # only the new entry


def test_hr_list_paste_text(client, monkeypatch):
    import app.services.contact_finder as cf
    monkeypatch.setattr(cf, "mx_valid", lambda d: True)
    r = client.post("/api/posts/hr-list", data={"text": HR_TXT, "send_now": "false"}).json()
    assert r["total"] == 5 and r["imported"] == 2


def test_run_now_sends_waiting_hr_list_emails(db):
    j, c = _mk_job(db, "Listco")
    c.notes = "Published in your HR list file"
    j2, c2 = _mk_job(db, "Otherco")                                  # not from Hr.txt → must stay waiting
    for jj, cc in ((j, c), (j2, c2)):
        db.add(EmailMessage(job_id=jj.id, contact_id=cc.id, to_email=cc.email, subject="Application for X", body="b",
                            status="pending_review"))
    db.commit()
    p = Pipeline("manual")
    p.log = lambda *a, **k: None
    p._send_waiting_hr_list_emails(db, FakeGmail())
    db.expire_all()
    st = {m.to_email: m.status for m in db.query(EmailMessage).all()}
    assert st == {"hr@listco.com": "sent", "hr@otherco.com": "pending_review"}


def test_custom_mail_template_render():
    from app.services import custom_mail
    job = SimpleNamespace(title="Java Developer", company="Acme", source="linkedin_post", job_url="https://lnkd.in/p/x",
                          apply_url="https://lnkd.in/p/x", external_id="e")
    prof = {"full_name": "Test Candidate", "current_designation": "Software Engineer", "current_company": "Capgemini",
            "phone": "", "email": "me@x.com", "linkedin_url": ""}
    subj, body = custom_mail.render(custom_mail.DEFAULT, job, SimpleNamespace(name="Priya Sharma"), prof, 1.5, ["Java", "Spring Boot"])
    assert subj == "Application for Java Developer | Test Candidate | Java, Spring Boot"
    assert body.startswith("Dear Priya,") and "LinkedIn post about the Java Developer opening at Acme" in body
    assert "Post link: https://lnkd.in/p/x" in body and body.rstrip().endswith("me@x.com")
    job2 = SimpleNamespace(**{**job.__dict__, "job_url": "https://jobpilot.local/post/1", "apply_url": ""})
    _, b2 = custom_mail.render(custom_mail.DEFAULT, job2, None, prof, 1.5, [])
    assert "Post link" not in b2 and "Dear Hiring Team," in b2
    assert custom_mail.render("   ", job, None, prof, 1.5, []) is None


def test_custom_mail_endpoints(client):
    r = client.put("/api/posts/custom-mail", json={"text": "Subject: Hi {company}\n{greeting}\nI want {job_title}."}).json()
    assert r["active"]
    p = client.post("/api/posts/custom-mail/preview", json={"text": "Subject: Hi {company}\n{greeting}\nI want {job_title}."}).json()
    assert p["subject"].startswith("Hi ") and "I want" in p["body"]
    client.put("/api/posts/custom-mail", json={"text": ""})


def test_hr_name_from_list_and_summary_tables(db, monkeypatch):
    import app.services.contact_finder as cf
    from datetime import datetime, timedelta
    from app.services.hr_list import parse_hr_list
    from app.services.summary_email import build
    assert parse_hr_list(HR_TXT)[1]["hr_name"] == "Ravi Kumar"
    j, c = _mk_job(db, "Toppy", score=91)
    c.name = "Priya Sharma"
    m = EmailMessage(job_id=j.id, contact_id=c.id, to_email=c.email, subject="s", body="b", status="sent",
                     sent_at=datetime.utcnow(), attachment_filename="Toppy_Resume.pdf")
    db.add(m)
    db.commit()
    out = build(db, 0, datetime.utcnow() - timedelta(minutes=5), "success", {"sent": 1}, "Sujoy")
    h = out["html"]
    assert "HR name" in h and "Priya Sharma" in h and "Job role" in h and "Top picks · 80%+" in h and "91%" in h



def test_hr_json_same_rules_as_txt():
    import json
    from app.services.hr_list import parse_hr_list
    data = {"jobs": [
        {"job_title": "Full Stack .NET Developer", "domain": ".NET", "company": "Demo Softech", "location": "Jaipur",
         "experience": "2-3 years", "hr_email": "hr.demo.jobs@gmail.com", "post_link": "https://lnkd.in/p/g2uqaxaZ"},
        {"job_title": "PostgreSQL Developer", "company": "Nimbuslabs Pvt Ltd", "hr_name": "Ravi Kumar",
         "location": "Not stated", "experience": "2+ years", "hr_email": ["hr@nimbuslabs.example.com"]},
        {"job_title": "PostgreSQL Developer (repost)", "company": "Nimbuslabs Private Limited", "hr_email": "hr@nimbuslabs.example.com"},
        {"job_title": "Java Developer", "company": "HCLTech", "hr_email": "hcl.desk@gmail.com"}]}
    e = parse_hr_list(json.dumps(data))
    assert e[0]["emails"] == ["hr.demo.jobs@gmail.com"] and e[0]["link"] == "https://lnkd.in/p/g2uqaxaZ" and e[0]["skills"] == ".NET"
    assert e[1]["company"] == "Nimbuslabs Pvt Ltd" and e[1]["hr_name"] == "Ravi Kumar" and e[1]["location"] is None
    assert "duplicate" in e[2]["skip"] and "scam" in e[3]["skip"]
    assert len(parse_hr_list(json.dumps(data["jobs"]))) == 4          # a plain list works too
