"""Your own email template: ~/JobPilot/Custom_Mail.txt (edit it like Hr.txt).

First line may be "Subject: …". Everything after is the body. Blanks you can use:
{greeting} {intro} {hr_name} {job_title} {company} {my_name} {my_role} {my_company} {experience}
{skills} {post_link} {phone} {email} {linkedin} {notice_period}
Empty or missing file → the built-in email is used.
"""
from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

DEFAULT = """Subject: Application for {job_title} | {my_name} | {skills}

{greeting}

{intro}

I am currently working as a {my_role} at {my_company}, with {experience} of professional experience. My work involves {skills}, which aligns closely with the requirements of this role.

I have attached my resume for your review. I would welcome the opportunity to discuss how I can contribute to your team.

Post link: {post_link}

Thank you for your time and consideration.

Best regards,
{my_name}
{phone} | {email} | {linkedin}
"""
KEYS = ["greeting", "intro", "hr_name", "job_title", "company", "my_name", "my_role", "my_company", "experience", "skills",
        "post_link", "phone", "email", "linkedin", "notice_period"]


def path():
    from ..config import get_settings
    return get_settings().data_dir.parent / "Custom_Mail.txt"


def load() -> str:
    p = path()
    return p.read_text(errors="replace") if p.exists() else ""


def ensure_file() -> None:
    p = path()
    if not p.exists():
        p.write_text(DEFAULT)


def values(job, contact, profile: Dict, years: float, skills) -> Dict[str, str]:
    from .email_composer import describe_experience, real_link
    name = getattr(contact, "name", None)
    return {
        "greeting": f"Dear {name.split()[0]}," if name else "Dear Hiring Team,",
        "intro": (f"I came across your LinkedIn post about the {job.title} opening at {job.company} and would like to apply."
                  if job.source == "linkedin_post" else
                  f"I am writing to apply for the {job.title} position at {job.company}, which I found on LinkedIn."),
        "hr_name": name or "Hiring Team",
        "job_title": job.title or "", "company": job.company or "",
        "my_name": profile.get("full_name") or "", "my_role": profile.get("current_designation") or "Software Engineer",
        "my_company": profile.get("current_company") or "", "experience": describe_experience(years),
        "skills": ", ".join((skills or [])[:6]) or "software development",
        "post_link": real_link(job), "phone": profile.get("phone") or "", "email": profile.get("email") or "",
        "linkedin": profile.get("linkedin_url") or "",
        "notice_period": f"{profile['notice_period_days']} days" if profile.get("notice_period_days") else "",
    }


def render(template: str, job, contact, profile: Dict, years: float, skills) -> Optional[Tuple[str, str]]:
    """(subject, body) from your template, or None when the template is empty."""
    if not (template or "").strip():
        return None
    v = values(job, contact, profile, years, skills)
    fill = lambda s: re.sub(r"\{(\w+)\}", lambda m: v.get(m.group(1).lower(), m.group(0)), s)
    lines = template.strip("\n").splitlines()
    subject = None
    if lines and lines[0].lower().startswith("subject:"):
        sv = dict(v, skills=", ".join((skills or [])[:3]))          # no made-up skills in the subject
        subject = re.sub(r"\{(\w+)\}", lambda m: sv.get(m.group(1).lower(), m.group(0)), lines[0].split(":", 1)[1].strip())
        lines = lines[1:]
    body = fill("\n".join(lines)).strip()
    # tidy lines whose blanks were empty (e.g. "Post link: " when there is no link, or " |  | ")
    out = []
    for ln in body.splitlines():
        if re.fullmatch(r"\s*[\w ]{2,30}:\s*", ln) or re.fullmatch(r"[\s|,-]*", ln) and ln.strip():
            continue
        out.append(re.sub(r"(\s*\|\s*){2,}", " | ", ln).strip(" |") if "|" in ln else ln)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    if not subject:
        subject = f"Application for {job.title} | {v['my_name']}"
    subject = re.sub(r"(\s*\|\s*)+$", "", re.sub(r"(\s*\|\s*){2,}", " | ", subject)).strip()
    return subject, body
