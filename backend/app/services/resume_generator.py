"""Tailored one-page ATS-friendly PDF resumes (ReportLab).

Fidelity guarantees:
  * Content comes only from the master resume's structured JSON. Tailoring = selection + ordering.
  * Employment titles, companies and dates are copied verbatim.
  * The AI summary is accepted only if every skill, number and credential it mentions exists in
    the master resume. Otherwise a deterministic template summary is used."""
from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape

from . import llm
from .experience import describe_experience
from .resume_parser import all_resume_skills
from .skills import canonical_set, extract_skills
from .text import fence_untrusted


def safe_filename(s: str, max_len: int = 60) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")
    return (s[:max_len].rstrip("_")) or "Unknown"


def resume_path(base_dir: Path, company: str, role: str, day: Optional[date] = None) -> Path:
    day = day or date.today()
    folder = base_dir / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe_filename(company)}_{safe_filename(role)}_Resume.pdf"
    n = 2
    while path.exists():
        path = folder / f"{safe_filename(company)}_{safe_filename(role)}_Resume_{n}.pdf"
        n += 1
    return path


def _relevance(text: str, keywords: List[str]) -> int:
    low = text.lower()
    return sum(1 for k in keywords if k.lower() in low) + len(set(extract_skills(text)) & set(keywords))


# ---------------- Summary ----------------

def template_summary(structured: Dict[str, Any], profile: Dict[str, Any], years: float, matched: List[str],
                     job_title: str) -> str:
    title = profile.get("current_designation") or (structured.get("experience") or [{}])[0].get("title") or "Software Engineer"
    company = profile.get("current_company") or (structured.get("experience") or [{}])[0].get("company", "")
    skills = ", ".join(matched[:6]) if matched else ", ".join(all_resume_skills(structured)[:6])
    at = f" at {company}" if company else ""
    return (f"{title} with {describe_experience(years)} of professional experience{at}, working with {skills}. "
            f"Seeking to contribute as a {job_title}.")


_GENERIC_WORDS = {
    "software", "engineer", "engineering", "developer", "development", "experience", "experienced", "professional",
    "skilled", "skills", "building", "builds", "built", "applications", "application", "services", "service",
    "seeking", "contribute", "currently", "working", "years", "months", "strong", "solid", "background", "proven",
    "delivering", "delivered", "focus", "focused", "passionate", "hands", "using", "including", "across", "within",
    "teams", "systems", "system", "solutions", "technologies", "technical", "expertise", "proficient", "knowledge",
    "familiar", "ability", "role", "roles", "backend", "frontend", "stack", "scalable", "reliable", "quality",
    "projects", "project", "personal", "commercial", "practical", "modern", "end-to-end", "web", "based",
}


def _content_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z\-]{4,}", (text or "").lower())}


def validate_summary(candidate: str, structured: Dict[str, Any], raw_text: str, years: float,
                     extra_allowed: List[str], job_description: str = "") -> Tuple[bool, str]:
    if not candidate or not (120 <= len(candidate) <= 700):
        return False, "length out of range"
    allowed = canonical_set(all_resume_skills(structured))
    for s in extract_skills(candidate):
        if s.lower() not in allowed:
            return False, f"mentions skill not in resume: {s}"
    corpus = (raw_text or "") + " " + str(structured)
    allowed_numbers = {str(int(years)), f"{years:g}", str(round(years)), "1", "2", "3", "5g", "4g"}
    for num in re.findall(r"\d+(?:\.\d+)?%?", candidate):
        if num not in corpus and num.rstrip("%") not in allowed_numbers:
            return False, f"mentions number not in resume: {num}"
    if re.search(r"\bcertifi(ed|cation)\b", candidate, re.I) and not structured.get("certifications"):
        return False, "claims certification"
    # Wording lifted from the job posting that the resume never uses is a claim the resume can't support.
    resume_words = _content_words(corpus) | _content_words(" ".join(extra_allowed))
    copied = sorted((_content_words(candidate) & _content_words(job_description)) - resume_words - _GENERIC_WORDS)
    if copied:
        return False, f"uses job-posting wording not supported by the resume: {', '.join(copied[:5])}"
    low_corpus = corpus.lower() + " " + " ".join(extra_allowed).lower()
    for word in re.findall(r"\b[A-Z][a-zA-Z]{3,}\b", candidate):
        if word.lower() not in low_corpus and word.lower() not in _COMMON_CAPS:
            return False, f"unknown proper noun: {word}"
    return True, "ok"


_COMMON_CAPS = {"software", "engineer", "developer", "seeking", "experienced", "professional", "backend", "full",
                "stack", "with", "skilled", "passionate", "proven", "strong", "hands", "currently", "results",
                "detail", "oriented", "motivated", "eager", "focused", "telecom", "cloud", "associate", "technical",
                "analyst", "years", "year", "months", "experience", "india", "the", "this", "possess"}


def tailored_summary(structured, raw_text, profile, years, matched, job) -> Tuple[str, str]:
    facts = {
        "current_title": profile.get("current_designation"), "current_company": profile.get("current_company"),
        "total_experience": describe_experience(years), "skills": all_resume_skills(structured),
        "original_summary": structured.get("summary", ""),
        "experience_bullets": [b for r in structured.get("experience", []) for b in r.get("bullets", [])][:12],
    }
    prompt = (
        "Write a 2–3 sentence professional resume summary (60–90 words) tailored to the job below.\n"
        "Use ONLY the CANDIDATE FACTS. Do not add skills, tools, numbers, employers or certifications that are "
        "not in the facts. Prefer skills that the job also asks for. No first person. Return JSON {\"summary\": \"...\"}.\n\n"
        f"CANDIDATE FACTS: {facts}\n\nTARGET ROLE: {job.title} at {job.company}\n"
        + fence_untrusted((job.description or "")[:5000])
    )
    res = llm.generate_json(prompt)
    if isinstance(res, dict) and isinstance(res.get("summary"), str):
        ok, _why = validate_summary(res["summary"].strip(), structured, raw_text, years,
                                    [job.company, job.title, profile.get("current_company", "")],
                                    job_description=job.description or "")
        if ok:
            return res["summary"].strip(), "ai"
    return template_summary(structured, profile, years, matched, job.title), "template"


# ---------------- Tailoring ----------------

def tailor(structured: Dict[str, Any], keywords: List[str], bullets_per_role: int = 5, max_projects: int = 3) -> Dict[str, Any]:
    out = dict(structured)
    kw_lower = {k.lower() for k in keywords}
    skills = structured.get("skills") or {}
    ordered = {}
    listed = canonical_set(i for items in skills.values() for i in items)
    # ATS keywords evidenced in experience/projects but absent from the skills section.
    evidenced = [k for k in keywords if k.lower() not in listed]
    if evidenced:
        ordered["Role-Relevant Skills"] = evidenced[:10]
    for cat, items in sorted(skills.items(), key=lambda kv: -sum(1 for i in kv[1] if canonical_set([i]) & kw_lower)):
        ordered[cat] = sorted(items, key=lambda i: 0 if canonical_set([i]) & kw_lower else 1)
    out["skills"] = ordered
    roles = []
    for r in structured.get("experience", []):
        bullets = r.get("bullets", [])
        ranked = sorted(enumerate(bullets), key=lambda ib: (-_relevance(ib[1], keywords), ib[0]))
        roles.append({**r, "bullets": [b for _, b in ranked[:bullets_per_role]]})
    out["experience"] = roles
    projects = sorted(structured.get("projects", []),
                      key=lambda p: -_relevance(" ".join([p.get("name", "")] + p.get("tech", []) + p.get("bullets", [])), keywords))
    out["projects"] = [{**p, "bullets": p.get("bullets", [])[:3]} for p in projects[:max_projects]]
    return out


# ---------------- Rendering ----------------

def _styles(base: float):
    return {
        "name": ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=base + 8, leading=base + 10, alignment=TA_CENTER),
        "contact": ParagraphStyle("contact", fontName="Helvetica", fontSize=base - 0.5, leading=base + 2, alignment=TA_CENTER,
                                  textColor=colors.HexColor("#333333")),
        "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=base + 1, leading=base + 3, spaceBefore=5, spaceAfter=1,
                            textColor=colors.HexColor("#1F3A5F")),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=base, leading=base + 2.4),
        "role": ParagraphStyle("role", fontName="Helvetica-Bold", fontSize=base, leading=base + 2.4, spaceBefore=2),
        "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=base, leading=base + 2.2),
    }


def _build_story(d: Dict[str, Any], profile: Dict[str, Any], summary: str, base: float) -> list:
    st = _styles(base)
    e = lambda s: escape(str(s or ""))
    story = []
    name = profile.get("full_name") or d.get("name") or ""
    contact = [profile.get("email") or d.get("contact", {}).get("email"), profile.get("phone") or d.get("contact", {}).get("phone"),
               profile.get("linkedin_url"), profile.get("github_url")]
    story.append(Paragraph(e(name), st["name"]))
    story.append(Paragraph(" | ".join(e(c) for c in contact if c), st["contact"]))

    def section(title):
        story.append(Paragraph(title.upper(), st["h"]))
        story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#1F3A5F"), spaceAfter=2))

    def bullets(items):
        if items:
            story.append(ListFlowable([ListItem(Paragraph(e(b), st["bullet"]), leftIndent=10, value="•") for b in items],
                                      bulletType="bullet", start="•", leftIndent=10, bulletFontSize=base - 1))

    section("Professional Summary")
    story.append(Paragraph(e(summary), st["body"]))
    if d.get("skills"):
        section("Technical Skills")
        for cat, items in d["skills"].items():
            story.append(Paragraph(f"<b>{e(cat)}:</b> {e(', '.join(items))}", st["body"]))
    if d.get("experience"):
        section("Professional Experience")
        for r in d["experience"]:
            dates = " – ".join(x for x in [r.get("start"), r.get("end") or "Present"] if x)
            head = " | ".join(x for x in [e(r.get("title")), e(r.get("company")), e(r.get("location"))] if x)
            story.append(Paragraph(f"{head}<font name='Helvetica'> &nbsp; {e(dates)}</font>", st["role"]))
            bullets(r.get("bullets"))
    if d.get("projects"):
        section("Projects")
        for p in d["projects"]:
            tech_txt = ", ".join(p.get("tech", []))
            tech = f" <font name='Helvetica'>({e(tech_txt)})</font>" if tech_txt and tech_txt not in (p.get("name") or "") else ""
            story.append(Paragraph(f"{e(p.get('name'))}{tech}", st["role"]))
            bullets(p.get("bullets"))
    if d.get("education"):
        section("Education")
        for ed in d["education"]:
            story.append(Paragraph(e(ed if isinstance(ed, str) else " | ".join(str(v) for v in ed.values())), st["body"]))
    if d.get("certifications"):
        section("Certifications")
        story.append(Paragraph(e(" • ".join(d["certifications"])), st["body"]))
    if d.get("achievements"):
        section("Achievements")
        bullets(d["achievements"][:3])
    return story


def _render(d, profile, summary, base) -> Tuple[bytes, int]:
    buf = io.BytesIO()
    pages = {"n": 0}

    def count(canvas, doc):
        pages["n"] = doc.page

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=11 * mm,
                            bottomMargin=10 * mm, title=f"{profile.get('full_name', '')} Resume", author=profile.get("full_name", ""))
    doc.build(_build_story(d, profile, summary, base), onFirstPage=count, onLaterPages=count)
    return buf.getvalue(), pages["n"]


def render_one_page(structured: Dict[str, Any], profile: Dict[str, Any], summary: str, keywords: List[str]) -> Tuple[bytes, Dict[str, Any]]:
    """Shrink detail progressively until the resume fits on one page."""
    attempts = [(5, 3, 10.0), (4, 3, 9.6), (4, 2, 9.3), (3, 2, 9.0), (3, 1, 8.8), (2, 1, 8.6)]
    pdf, d = b"", structured
    for bpr, projects, base in attempts:
        d = tailor(structured, keywords, bullets_per_role=bpr, max_projects=projects)
        pdf, n = _render(d, profile, summary, base)
        if n <= 1:
            return pdf, d
    return pdf, d  # best effort; still truthful, may be 2 pages for very long resumes


def generate_resume(job, master, profile: Dict[str, Any], years: float, matched: List[str], out_dir: Path,
                    day: Optional[date] = None) -> Dict[str, Any]:
    structured = master.structured or {}
    resume_skills = canonical_set(all_resume_skills(structured))
    keywords = [k for k in (matched or []) if k.lower() in resume_skills]  # ATS keywords = only genuine overlaps
    summary, source = tailored_summary(structured, master.raw_text, profile, years, keywords, job)
    pdf, used = render_one_page(structured, profile, summary, keywords)
    path = resume_path(out_dir, job.company, job.title, day)
    path.write_bytes(pdf)
    return {"path": path, "keywords": keywords, "summary_source": source, "summary": summary}
