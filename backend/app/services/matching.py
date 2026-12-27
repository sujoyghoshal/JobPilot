"""Transparent, deterministic job ↔ resume match scoring.

Weights: technical skills 40, experience 25, role/domain 20, location 10, salary 5.
Every component records the reason it got its points."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from .locations import is_india, is_remote, matches_preferred
from .resume_parser import all_resume_skills
from .skills import canonical_set, detect_domain, extract_skills

WEIGHTS = {"technical_skills": 40, "experience": 25, "role_domain": 20, "location": 10, "salary": 5}
SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|lead)\b", re.I)
MANAGEMENT_TITLE = re.compile(r"\b(principal|staff|architect|manager|director|head|vp|vice president|chief|avp)\b", re.I)
ENGINEERING_TITLE = re.compile(r"\b(engineer|engineering|developer|programmer|sde|software|backend|back-end|full[- ]?stack|"
                               r"cloud|devops|sre|java|c\+\+|embedded|firmware|5g|telecom|protocol|technical analyst|"
                               r"application analyst|systems analyst)\b", re.I)
MIN_SKILL_DENOMINATOR = 5  # a posting naming only 1–2 skills cannot earn the full 40 points
_OPTIONAL_MARKER = re.compile(r"(good to have|nice to have|preferred qualifications|bonus points|added advantage|preferred skills|plus:)", re.I)
TRACK_DOMAIN = {"java_backend": {"java_backend", "fullstack", "cloud"}, "telecom_l2": {"telecom_l2"}, "general": set()}


@dataclass
class CandidateFacts:
    years: float
    target_roles: Sequence[str]
    preferred_locations: Sequence[str]
    accept_all_india: bool
    expected_ctc_lpa: float
    exp_min: float = 1.0
    exp_max: float = 3.0


@dataclass
class MatchResult:
    score: float
    breakdown: Dict[str, Any]
    matched_skills: List[str]
    missing_skills: List[str]
    concerns: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    rejected: bool = False
    rejection_reason: Optional[str] = None
    resume_id: Optional[int] = None


def split_required_optional(description: str):
    m = _OPTIONAL_MARKER.search(description or "")
    if not m:
        return description or "", ""
    return description[: m.start()], description[m.start():]


def _tokens(s: str) -> set:
    return {t for t in re.split(r"[^a-z0-9+#]+", s.lower()) if t and t not in {"and", "of", "the", "i", "ii", "iii", "-"}}


def title_relevance(title: str, target_roles: Sequence[str]) -> float:
    """0..1: best fraction of a target role's words present in the job title."""
    tt = _tokens(title)
    best = 0.0
    for role in target_roles:
        rt = _tokens(role)
        if rt:
            best = max(best, len(rt & tt) / len(rt))
    return best


def score_job(job: Dict[str, Any], resume: Dict[str, Any], c: CandidateFacts, resume_id: Optional[int] = None,
              track: str = "general") -> MatchResult:
    title = job.get("title") or ""
    desc = job.get("description") or ""
    concerns: List[str] = []
    reasons: List[str] = []
    breakdown: Dict[str, Any] = {}

    resume_skills = canonical_set(all_resume_skills(resume))

    # ---------- Technical skills (40) ----------
    if job.get("description_complete") is False:
        # Description not accessible (e.g. LinkedIn alert email). Judge skills from the title + alert card only,
        # at a 20% confidence discount; unknown is handled like an undisclosed salary (neutral), never guessed.
        known = extract_skills(f"{title}\n{desc}")
        matched = [s for s in known if s.lower() in resume_skills]
        missing_required = [s for s in known if s.lower() not in resume_skills]
        missing_optional = []
        if known:
            tech = round(WEIGHTS["technical_skills"] * 0.8 * len(matched) / len(known), 1)
            reasons.append(f"Skills (provisional): {len(matched)} of {len(known)} skills implied by the title/alert → {tech}/40")
        else:
            tech = WEIGHTS["technical_skills"] * 0.5
            reasons.append("Skills (provisional): none implied by the title → neutral 20/40")
        breakdown["provisional"] = True
        concerns.append("Full job description not accessible from the LinkedIn alert: score is provisional. "
                        "Paste the description to get a full score")
        breakdown["technical_skills"] = tech
        return _finish(job, title, resume_skills, c, track, tech, matched, missing_required, missing_optional,
                       concerns, reasons, breakdown, resume_id, known)
    req_text, opt_text = split_required_optional(desc)
    required = extract_skills(title + "\n" + req_text) or list(job.get("required_skills") or [])
    optional = [s for s in extract_skills(opt_text) if s not in required]
    matched = [s for s in required + optional if s.lower() in resume_skills]
    missing_required = [s for s in required if s.lower() not in resume_skills]
    missing_optional = [s for s in optional if s.lower() not in resume_skills]
    if required or optional:
        denom = len(required) + 0.5 * len(optional)
        num = len([s for s in required if s.lower() in resume_skills]) + 0.5 * len([s for s in optional if s.lower() in resume_skills])
        ratio = num / max(denom, MIN_SKILL_DENOMINATOR)
        tech = round(WEIGHTS["technical_skills"] * ratio, 1)
        reasons.append(f"Skills: matched {len(matched)} of {len(required) + len(optional)} detected skills "
                       f"({len(required)} required, {len(optional)} nice-to-have) → {tech}/40")
        if denom < MIN_SKILL_DENOMINATOR:
            concerns.append(f"Only {len(required) + len(optional)} skill(s) detected in posting; score capped accordingly")
    else:
        # Same as "1 of the minimum 5 skills matched", so less information never scores higher than more.
        tech = round(WEIGHTS["technical_skills"] / MIN_SKILL_DENOMINATOR, 1)
        concerns.append("No specific skills could be detected in the posting. Open the original posting to evaluate it")
        reasons.append(f"Skills: none detected in posting → {tech}/40")
    breakdown["technical_skills"] = tech
    return _finish(job, title, resume_skills, c, track, tech, matched, missing_required, missing_optional,
                   concerns, reasons, breakdown, resume_id, required + optional)


def _finish(job, title, resume_skills, c, track, tech, matched, missing_required, missing_optional,
            concerns, reasons, breakdown, resume_id, job_skills) -> "MatchResult":
    # ---------- Experience (25) ----------
    lo, hi = job.get("exp_min"), job.get("exp_max")
    y = c.years
    if lo is None:
        exp = 18.75
        concerns.append("Required experience not stated in posting")
        reasons.append("Experience: not stated, 18.75/25 awarded")
    elif lo <= y + 0.5 and (hi is None or y <= hi + 1):
        exp = 25.0
        reasons.append(f"Experience: requires {_fmt_range(lo, hi)}, you have {y} yrs → 25/25")
    elif lo > y + 0.5:
        gap = lo - y
        exp = 15.0 if gap <= 1 else 6.0 if gap <= 2 else 0.0
        concerns.append(f"Requires {_fmt_range(lo, hi)}; you have {y} years")
        reasons.append(f"Experience: {gap:.1f} yrs short → {exp}/25")
    else:
        exp = 18.0
        concerns.append(f"You may be over-qualified ({y} yrs vs {_fmt_range(lo, hi)})")
        reasons.append(f"Experience: above stated range → 18/25")
    breakdown["experience"] = exp

    # ---------- Role & domain (20) ----------
    tr = title_relevance(title, c.target_roles)
    role_pts = round(12 * tr, 1)
    job_domain = detect_domain(job_skills)
    if job_domain != "general" and job_domain in TRACK_DOMAIN.get(track, set()) | {detect_domain(resume_skills_titlecase(resume_skills))}:
        dom_pts = 8.0
    elif job_domain == "general":
        dom_pts = 4.0
    else:
        dom_pts = 2.0
    role = role_pts + dom_pts
    reasons.append(f"Role: title similarity {int(tr * 100)}% ({role_pts}/12), domain '{job_domain}' ({dom_pts}/8)")
    breakdown["role_domain"] = role

    # ---------- Location (10) ----------
    loc = job.get("location")
    india = is_india(loc)
    if matches_preferred(loc, c.preferred_locations):
        loc_pts = 10.0
        reasons.append(f"Location: preferred city ({loc}) → 10/10")
    elif is_remote(loc) and india is not False:
        loc_pts = 9.0
        reasons.append("Location: remote (India) → 9/10")
    elif india and c.accept_all_india:
        loc_pts = 7.0
        reasons.append(f"Location: other Indian city ({loc}) → 7/10")
    elif india is None:
        loc_pts = 5.0
        concerns.append("Job location unclear")
        reasons.append("Location: unknown → 5/10")
    else:
        loc_pts = 0.0
        reasons.append(f"Location: outside preferences ({loc}) → 0/10")
    breakdown["location"] = loc_pts

    # ---------- Salary (5) ----------
    smin, smax = job.get("salary_min_lpa"), job.get("salary_max_lpa")
    top = smax if smax is not None else smin
    if top is None:
        sal = 2.5
        breakdown["salary_unknown"] = True
        reasons.append("Salary: not disclosed → neutral 2.5/5 (not estimated)")
    elif top >= c.expected_ctc_lpa:
        sal = 5.0
        reasons.append(f"Salary: up to {top} LPA meets expectation ({c.expected_ctc_lpa} LPA) → 5/5")
    elif top >= 0.85 * c.expected_ctc_lpa:
        sal = 2.0
        concerns.append(f"Salary ({top} LPA) slightly below expectation")
        reasons.append("Salary: slightly below expectation → 2/5")
    else:
        sal = 0.0
        concerns.append(f"Salary ({top} LPA) below expectation of {c.expected_ctc_lpa} LPA")
        reasons.append("Salary: below expectation → 0/5")
    breakdown["salary"] = sal

    total = round(min(100.0, tech + exp + role + loc_pts + sal), 1)
    breakdown["weights"] = WEIGHTS

    # ---------- Hard rejections ----------
    rejected, why = False, None
    if lo is not None and lo >= max(5.0, y + 2.5):
        rejected, why = True, f"Senior role: requires {_fmt_range(lo, hi)}"
    elif MANAGEMENT_TITLE.search(title):
        rejected, why = True, f"Management/senior title '{title}'"
    elif tr < 0.34 and not ENGINEERING_TITLE.search(title):
        rejected, why = True, f"Title '{title}' is not related to your target roles"
    elif SENIOR_TITLE.search(title) and (lo is None or lo > y + 1):
        rejected, why = True, f"Senior-level title '{title}'"
    elif india is False:
        rejected, why = True, f"Location outside India ({loc})"

    return MatchResult(score=total, breakdown=breakdown, matched_skills=matched,
                       missing_skills=missing_required + missing_optional, concerns=concerns, reasons=reasons,
                       rejected=rejected, rejection_reason=why, resume_id=resume_id)


def resume_skills_titlecase(lower_set: set) -> set:
    from .skills import SKILL_ALIASES
    return {k for k in SKILL_ALIASES if k.lower() in lower_set}


def _fmt_range(lo, hi) -> str:
    if hi is None:
        return f"{lo:g}+ yrs"
    return f"{lo:g}-{hi:g} yrs"


def best_match(job: Dict[str, Any], resumes: Sequence[Dict[str, Any]], c: CandidateFacts) -> Optional[MatchResult]:
    """Score against every master resume and keep the best one."""
    best: Optional[MatchResult] = None
    for r in resumes:
        res = score_job(job, r["structured"], c, resume_id=r.get("id"), track=r.get("track", "general"))
        if best is None or res.score > best.score:
            best = res
    return best


def pick_best_per_company(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """items: [{'company':..., 'score':..., ...}] → highest score per company (case-insensitive)."""
    best: Dict[str, Dict[str, Any]] = {}
    for it in items:
        key = re.sub(r"\W+", "", (it["company"] or "").lower())
        if key not in best or it["score"] > best[key]["score"]:
            best[key] = it
    return sorted(best.values(), key=lambda x: (-x.get("is_mnc", 0), -x["score"]))
