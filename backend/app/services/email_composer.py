"""Compose personalized, factual application emails."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from . import llm
from .experience import describe_experience
from .text import fence_untrusted


def linkedin_job_id(job) -> str:
    if job.source == "linkedin_alert" and job.external_id:
        return job.external_id.split(":")[-1]
    return ""


def real_link(job) -> str:
    """The job/post URL if it is a real web link (pasted posts without a link get a local placeholder)."""
    u = job.job_url or ""
    return u if u.startswith("http") and "jobpilot.local" not in u else ""


def subject_line(job, profile: Dict[str, Any], skills: Optional[List[str]] = None) -> str:
    """Application for [Job Role] | [Candidate Name] | [Relevant Skills] (only skills the candidate really has)."""
    top = " / ".join((skills or [])[:3])
    parts = [f"Application for {job.title}", profile.get("full_name", ""), top]
    return " | ".join(p for p in parts if p)


def describe_experience_short(profile: Dict[str, Any]) -> str:
    y = profile.get("_years", 0)
    return f"{y:g} yrs experience" if y else ""


def template_body(job, contact_name: Optional[str], profile: Dict[str, Any], years: float, skills: List[str]) -> str:
    greet = f"Dear {contact_name.split()[0]}," if contact_name else "Dear Hiring Team,"
    skills_txt = ", ".join(skills[:6]) if skills else "software development"
    company = profile.get("current_company", "")
    designation = profile.get("current_designation") or "Software Engineer"
    notice = profile.get("notice_period_days")
    lines = [
        greet,
        "",
        (f"I came across your LinkedIn post about the {job.title} opening at {job.company} and would like to apply."
         if job.source == "linkedin_post" else
         f"I am writing to apply for the {job.title} position at {job.company}"
         + (f", which I found on LinkedIn (LinkedIn Job ID: {linkedin_job_id(job)})" if linkedin_job_id(job)
            else (f" (Job ID: {job.external_id.split(':')[-1]})" if job.external_id else "")) + "."),
        "",
        f"I am currently working as a {designation}" + (f" at {company}" if company else "")
        + f", with {describe_experience(years)} of professional experience. My work involves {skills_txt}, "
          f"which aligns closely with the requirements of this role.",
        "",
        "I have attached my resume for your review. I would welcome the opportunity to discuss how I can contribute to your team.",
    ]
    if notice:
        lines += ["", f"Notice period: {notice} days."]
    lines += [
        "",
        *([(f"LinkedIn job link: {job.job_url}" if linkedin_job_id(job) else
             f"Post link: {real_link(job)}" if job.source == "linkedin_post" else f"Job link: {job.job_url}"), ""]
          if real_link(job) else []),
        "Thank you for your time and consideration.",
        "",
        "Best regards,",
        profile.get("full_name", ""),
        " | ".join(x for x in [profile.get("phone"), profile.get("email"), profile.get("linkedin_url")] if x),
    ]
    return "\n".join(lines).strip()


def compose(job, contact, profile: Dict[str, Any], years: float, matched: List[str], use_ai: bool = True) -> Tuple[str, str, str]:
    """Returns (subject, body, source)."""
    p = dict(profile, _years=years)
    from . import custom_mail
    mine = custom_mail.render(custom_mail.load(), job, contact, p, years, matched)
    if mine:   # your own Custom_Mail.txt: used exactly as you wrote it (no AI rewording)
        return mine[0], mine[1], "custom_mail"
    subject = subject_line(job, p, matched)
    body = template_body(job, getattr(contact, "name", None), p, years, matched)
    if not use_ai:
        return subject, body, "template"
    prompt = (
        "Polish this job application email so it is concise (120–180 words), warm and professional. Keep every fact "
        "exactly as given; do not add new skills, numbers, achievements or claims. Keep the greeting, job link, "
        "signature and notice period lines. Return JSON {\"body\": \"...\"}.\n\nEMAIL:\n" + body
        + "\n\nJob context (for tone only):\n" + fence_untrusted((job.description or "")[:2500])
    )
    res = llm.generate_json(prompt)
    if isinstance(res, dict) and isinstance(res.get("body"), str):
        polished = res["body"].strip()
        if _preserves_facts(body, polished, job, profile):
            return subject, polished, "ai"
    return subject, body, "template"


def _preserves_facts(original: str, polished: str, job, profile) -> bool:
    from .skills import extract_skills
    must_keep = [real_link(job), profile.get("full_name", "")]
    if any(m and m not in polished for m in must_keep):
        return False
    if not set(extract_skills(polished)) <= set(extract_skills(original)):
        return False
    import re
    return set(re.findall(r"\d+", polished)) <= set(re.findall(r"\d+", original))
