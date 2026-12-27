"""Candidate profile helpers and defaults."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ..models import CandidateProfile
from .experience import total_experience_years
from .matching import CandidateFacts

DEFAULT_ROLES = [
    "Software Engineer", "Java Developer", "Spring Boot Developer", "Backend Developer", "Full Stack Developer",
    "5G Telecom Developer", "Layer 2 Developer", "PDCP Developer", "C/C++ Developer", "Cloud Engineer",
    "Associate Software Engineer", "Technical Analyst",
]
DEFAULT_LOCATIONS = ["Kolkata", "Bengaluru", "Hyderabad", "Gurgaon", "Noida", "Delhi NCR"]
DEFAULT_PRIORITY_COMPANIES = [
    "Google", "Microsoft", "Amazon", "Oracle", "SAP", "Cisco", "Intel", "Qualcomm", "Nokia", "Ericsson", "Samsung",
    "Mavenir", "Radisys", "Altiostar", "Juniper", "VMware", "Adobe", "Salesforce", "IBM", "Accenture", "Deloitte",
    "JPMorgan Chase", "Goldman Sachs", "Morgan Stanley", "Walmart", "Atlassian", "Uber", "Visa", "Mastercard",
    "PayPal", "Siemens", "Bosch", "Thoughtworks", "EPAM", "Publicis Sapient", "Infosys", "TCS", "Wipro", "HCLTech",
]


def get_or_create_profile(db: Session) -> CandidateProfile:
    p = db.query(CandidateProfile).first()
    if p is None:
        p = CandidateProfile(
            current_company="Capgemini", employment_history=[], target_exp_min=1, target_exp_max=3,
            expected_ctc_lpa=8, country="India", accept_all_india=True, preferred_locations=DEFAULT_LOCATIONS,
            notice_period_days=90, target_roles=DEFAULT_ROLES, priority_companies=DEFAULT_PRIORITY_COMPANIES,
        )
        db.add(p)
        db.flush()
    return p


def experience_years(p: CandidateProfile) -> float:
    years = total_experience_years(p.employment_history or [])
    return years


def profile_dict(db: Session) -> Dict[str, Any]:
    p = get_or_create_profile(db)
    data = {c.name: getattr(p, c.name) for c in p.__table__.columns}
    data["experience_years"] = experience_years(p)
    return data


def candidate_facts(db: Session) -> CandidateFacts:
    p = get_or_create_profile(db)
    years = experience_years(p)
    return CandidateFacts(years=years, target_roles=p.target_roles or DEFAULT_ROLES,
                          preferred_locations=p.preferred_locations or DEFAULT_LOCATIONS,
                          accept_all_india=p.accept_all_india, expected_ctc_lpa=p.expected_ctc_lpa,
                          exp_min=p.target_exp_min, exp_max=p.target_exp_max)


def is_priority_company(company: str, priority: list) -> bool:
    c = (company or "").lower()
    return any(pc.lower() in c for pc in priority or [])
