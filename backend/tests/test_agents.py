from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

from app.services.contact_finder import extract_contacts
from app.services.reply_classifier import classify, next_status
from app.services.resume_generator import generate_resume, validate_summary
from app.services.resume_parser import parse_resume
from app.sources.ats_boards import GreenhouseAdapter, LeverAdapter
from app.sources.email_alerts import parse_alert_html
from app.sources.web_sources import parse_jobposting_jsonld


def test_contacts_never_guessed_and_freemail_excluded():
    text = ("Interested candidates can write to Priya Sharma (Talent Acquisition) at priya.sharma@acme.com. "
            "Or send to someone@gmail.com. Do not reply to noreply@acme.com")
    found = extract_contacts(text, "https://acme.com/jobs/1", "Acme", "acme.com", check_mx=False)
    assert [c.email for c in found] == ["priya.sharma@acme.com"]
    assert found[0].name == "Priya Sharma" and found[0].verification_status == "domain_match"
    assert extract_contacts("No contact listed here.", "u", "Acme", None, check_mx=False) == []


def test_reply_classifier_and_status_never_regresses():
    assert classify("Interview schedule", "We'd like to schedule your technical round on Zoom", use_llm=False)[0] == "interview_invitation"
    assert classify("Update", "Unfortunately we will not be moving forward", use_llm=False)[0] == "rejected"
    assert classify("Thanks", "We have received your application", use_llm=False)[0] == "application_acknowledgment"
    assert next_status("interview", "application_acknowledgment") == "interview"
    assert next_status("applied", "offer_received") == "offer"


def test_summary_validation_blocks_fabrication(java_text):
    s = parse_resume(java_text)
    ok, _ = validate_summary("Backend engineer with experience in Java, Spring Boot and Hibernate building REST APIs "
                             "for banking clients, delivering tested services through Docker and Jenkins.", s, java_text, 1.8, [])
    assert ok
    bad, why = validate_summary("Backend engineer with deep Kubernetes and AWS expertise who led a team of 15 engineers "
                                "and improved latency by 40% across services.", s, java_text, 1.8, [])
    assert not bad and ("Kubernetes" in why or "AWS" in why or "number" in why)


def test_generated_resume_one_page_and_truthful(tmp_path, java_text):
    structured = parse_resume(java_text)
    master = SimpleNamespace(structured=structured, raw_text=java_text)
    job = SimpleNamespace(company="Acme Corp", title="Java Developer", description="Java Spring Boot Kafka", external_id="x:1")
    res = generate_resume(job, master, {"full_name": "Test Candidate", "current_company": "Capgemini"}, 1.8,
                          ["Java", "Spring Boot", "Kafka"], tmp_path)
    p = Path(res["path"])
    assert p.name == "Acme_Corp_Java_Developer_Resume.pdf" and p.parent.parent == tmp_path
    reader = PdfReader(str(p))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert "Kafka" not in text            # not in master resume → never added
    assert "Jun 2023" in text and "Capgemini" in text
    assert res["summary_source"] == "template"


def test_alert_email_parsing():
    html = """<table><tr><td><a href="https://www.linkedin.com/comm/jobs/view/3912345678/?trk=eml">Java Developer</a>
              <p>Acme Software</p><p>Bengaluru, Karnataka, India</p></td></tr></table>"""
    jobs = parse_alert_html("linkedin", html, None, "m1")
    assert len(jobs) == 1
    j = jobs[0]
    assert j.external_id == "3912345678" and j.job_url == "https://www.linkedin.com/jobs/view/3912345678"
    assert j.company == "Acme Software" and j.description_complete is False


def test_jsonld_career_page():
    html = """<script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
      "title":"Backend Engineer","datePosted":"2026-12-08","hiringOrganization":{"name":"Acme"},
      "identifier":{"value":"BE-42"},"url":"https://careers.acme.com/jobs/42",
      "jobLocation":{"address":{"addressLocality":"Hyderabad","addressCountry":"IN"}},
      "baseSalary":{"currency":"INR","value":{"minValue":900000,"maxValue":1400000,"unitText":"YEAR"}},
      "description":"<p>Java and Spring Boot</p>"}</script>"""
    [j] = parse_jobposting_jsonld(html, "https://careers.acme.com/jobs")
    assert j.external_id == "BE-42" and j.salary_min_lpa == 9.0 and j.salary_max_lpa == 14.0
    assert "Hyderabad" in j.location and j.posted_at.year == 2026


class FakeHTTP:
    def __init__(self, payloads):
        self.payloads = payloads

    def get(self, url, **kw):
        for key, val in self.payloads.items():
            if url.endswith(key):
                return SimpleNamespace(json=lambda v=val: v, text="")
        raise AssertionError(url)


def test_greenhouse_and_lever_adapters():
    gh = GreenhouseAdapter(FakeHTTP({
        "/boards/acme/jobs": {"jobs": [{"id": 1, "title": "SE", "absolute_url": "https://x/1", "location": {"name": "Pune, India"},
                                       "content": "&lt;p&gt;Java&lt;/p&gt;", "updated_at": "2026-12-08T10:00:00Z"}]},
        "/boards/acme": {"name": "Acme Inc"}}), ["acme"]).fetch()
    assert gh[0].company == "Acme Inc" and gh[0].description == "Java" and gh[0].posted_at_source == "updated"
    lv = LeverAdapter(FakeHTTP({"/postings/beta": [{"id": "abc", "text": "Backend Dev", "hostedUrl": "https://l/abc",
                                                    "applyUrl": "https://l/abc/apply", "createdAt": 1765180800000,
                                                    "categories": {"location": "Bengaluru", "commitment": "Full-time"},
                                                    "descriptionPlain": "Spring Boot", "lists": []}]}), ["beta"]).fetch()
    assert lv[0].apply_url.endswith("/apply") and lv[0].posted_at_source == "published" and lv[0].salary_min_lpa is None


def test_summary_rejects_wording_copied_from_job_posting(java_text):
    s = parse_resume(java_text)
    jd = "You will be deploying and managing containers and develop abstractions for a great developer experience."
    ok, why = validate_summary("Software Engineer with experience at Capgemini, skilled in Java and Spring Boot, with "
                               "experience deploying and managing containers and developing abstractions for developers.",
                               s, java_text, 1.8, ["Capgemini"], job_description=jd)
    assert not ok and "abstractions" in why
