"""DEMONSTRATION DATA ONLY.

Seeds clearly fictional, `is_demo=True` jobs so you can explore the dashboard before connecting
real sources. Disabled when APP_ENV=production. Demo rows:
  * have company names prefixed "[DEMO]" and URLs on example.com (RFC 2606 reserved domain),
  * are never emailed (email_agent refuses demo jobs) and are excluded from reports by default."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Job, JobMatch
from .dedupe import canonical_url, fingerprint
from .matching import best_match
from .profile import candidate_facts
from .skills import extract_skills
from .text import parse_experience, summarize_extractive

DEMO_JOBS = [
    ("[DEMO] Example Networks", "Software Engineer - 5G Layer 2 (PDCP)", "Bengaluru, India",
     "We are looking for a developer with 1-3 years of experience in C/C++ on 5G NR Layer 2 (PDCP, RLC, MAC). "
     "Knowledge of 3GPP specifications, multithreading and Linux. Good to have: DPDK, O-RAN."),
    ("[DEMO] Sample Fintech", "Java Developer (Spring Boot)", "Hyderabad, India",
     "2+ years of experience building REST APIs with Java, Spring Boot, Hibernate and MySQL. Microservices, Docker, "
     "Git, Agile. Nice to have: Kafka, AWS."),
    ("[DEMO] Placeholder Cloud", "Senior Staff Architect", "Gurgaon, India",
     "10+ years of experience designing distributed systems. Java, Kubernetes, AWS."),
]


def seed_demo(db: Session) -> int:
    if not get_settings().demo_allowed:
        raise PermissionError("Demo data is disabled (set DEMO_MODE=true outside production)")
    from .pipeline import today_ist
    from ..models import MasterResume
    resumes = [{"id": r.id, "structured": r.structured, "track": r.track} for r in db.query(MasterResume).filter_by(is_active=True)]
    facts = candidate_facts(db)
    n = 0
    for i, (company, title, loc, desc) in enumerate(DEMO_JOBS, start=1):
        url = f"https://example.com/demo-job/{i}"
        if db.query(Job).filter_by(source="demo", external_id=f"demo-{i}").first():
            continue
        lo, hi, txt = parse_experience(desc)
        job = Job(source="demo", external_id=f"demo-{i}", company=company, title=title, location=loc, description=desc,
                  experience_text=txt, exp_min=lo, exp_max=hi, required_skills=extract_skills(desc),
                  summary=summarize_extractive(desc), job_url=url, apply_url=url, canonical_url=canonical_url(url),
                  fingerprint=fingerprint(company, title), is_demo=True, discovered_date=today_ist(),
                  posted_at_source="unknown", raw={"demo": True})
        db.add(job)
        db.flush()
        if resumes:
            res = best_match({c.name: getattr(job, c.name) for c in job.__table__.columns}, resumes, facts)
            db.add(JobMatch(job_id=job.id, master_resume_id=res.resume_id, score=res.score, breakdown=res.breakdown,
                            matched_skills=res.matched_skills, missing_skills=res.missing_skills, concerns=res.concerns,
                            reasons=res.reasons, rejected=res.rejected, rejection_reason=res.rejection_reason,
                            shortlisted=not res.rejected and res.score >= 80))
        n += 1
    return n


def clear_demo(db: Session) -> int:
    return db.query(Job).filter(Job.is_demo.is_(True)).delete(synchronize_session=False)
