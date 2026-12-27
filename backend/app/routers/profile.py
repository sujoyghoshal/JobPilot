"""Candidate profile, master resumes and generated resumes."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import GeneratedResume, Job, JobMatch, MasterResume
from ..security import require_admin
from ..serializers import generated_resume_out, master_resume_out
from ..services.experience import describe_experience, total_experience_years
from ..services.profile import get_or_create_profile, profile_dict
from ..services.resume_generator import generate_resume
from ..services.resume_parser import extract_text, parse_resume
from ..services.profile import candidate_facts

router = APIRouter(prefix="/api", tags=["profile"], dependencies=[Depends(require_admin)])
MAX_UPLOAD = 5 * 1024 * 1024


class EmploymentIn(BaseModel):
    company: str
    title: str = ""
    start: str
    end: Optional[str] = None
    exclude: bool = False


class ProfileIn(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None
    current_company: Optional[str] = None
    current_designation: Optional[str] = None
    employment_history: Optional[List[EmploymentIn]] = None
    target_exp_min: Optional[float] = Field(None, ge=0, le=30)
    target_exp_max: Optional[float] = Field(None, ge=0, le=30)
    expected_ctc_lpa: Optional[float] = Field(None, ge=0, le=500)
    accept_all_india: Optional[bool] = None
    preferred_locations: Optional[List[str]] = None
    notice_period_days: Optional[int] = Field(None, ge=0, le=365)
    target_roles: Optional[List[str]] = None
    priority_companies: Optional[List[str]] = None


@router.get("/profile")
def get_profile(db: Session = Depends(get_db)):
    d = profile_dict(db)
    db.commit()
    d["experience_label"] = describe_experience(d["experience_years"])
    d.pop("updated_at", None)
    return d


@router.put("/profile")
def update_profile(body: ProfileIn, db: Session = Depends(get_db)):
    p = get_or_create_profile(db)
    data = body.model_dump(exclude_unset=True)
    if "employment_history" in data:
        try:
            total_experience_years(data["employment_history"])
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return get_profile(db)


# ---------------- Master resumes ----------------

@router.get("/master-resumes")
def list_master(db: Session = Depends(get_db)):
    return [master_resume_out(r) for r in db.query(MasterResume).order_by(MasterResume.id).all()]


@router.post("/master-resumes")
async def upload_master(file: UploadFile = File(...), name: str = Form(...), track: str = Form("general"),
                        db: Session = Depends(get_db)):
    if track not in ("java_backend", "telecom_l2", "general"):
        raise HTTPException(422, "track must be java_backend, telecom_l2 or general")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (max 5 MB)")
    try:
        text = extract_text(file.filename or "", data)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if len(text) < 200:
        raise HTTPException(422, "Could not extract enough text. If the PDF is scanned, upload a DOCX/TXT version.")
    safe = Path(file.filename or "resume").name.replace(" ", "_")
    dest = get_settings().uploads_dir / f"{track}_{safe}"
    dest.write_bytes(data)
    r = MasterResume(name=name, track=track, original_filename=safe, file_path=str(dest), raw_text=text,
                     structured=parse_resume(text))
    db.add(r)
    db.commit()
    return master_resume_out(r, full=True)


@router.get("/master-resumes/{rid}")
def get_master(rid: int, db: Session = Depends(get_db)):
    r = db.get(MasterResume, rid) or _404()
    return master_resume_out(r, full=True)


class MasterUpdate(BaseModel):
    name: Optional[str] = None
    track: Optional[str] = None
    is_active: Optional[bool] = None
    structured: Optional[Dict[str, Any]] = None


@router.put("/master-resumes/{rid}")
def update_master(rid: int, body: MasterUpdate, db: Session = Depends(get_db)):
    r = db.get(MasterResume, rid) or _404()
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(r, k, v)
    if body.structured is not None:
        # Matching uses the structured data, so invalidate scores of jobs not yet acted on.
        db.query(JobMatch).filter(JobMatch.shortlisted.is_(False)).delete()
    db.commit()
    return master_resume_out(r, full=True)


@router.post("/master-resumes/{rid}/reparse")
def reparse_master(rid: int, db: Session = Depends(get_db)):
    r = db.get(MasterResume, rid) or _404()
    r.structured = parse_resume(r.raw_text)
    db.commit()
    return master_resume_out(r, full=True)


@router.delete("/master-resumes/{rid}")
def delete_master(rid: int, db: Session = Depends(get_db)):
    r = db.get(MasterResume, rid) or _404()
    db.delete(r)
    db.commit()
    return {"ok": True}


# ---------------- Generated resumes ----------------

@router.get("/resumes")
def list_generated(db: Session = Depends(get_db)):
    rows = db.query(GeneratedResume, Job).join(Job, Job.id == GeneratedResume.job_id).order_by(GeneratedResume.id.desc()).limit(500).all()
    return [generated_resume_out(g, j) for g, j in rows]


@router.post("/jobs/{job_id}/resume")
def generate_for_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id) or _404()
    if not job.match or not job.match.master_resume_id:
        raise HTTPException(409, "Job has not been matched against a master resume yet")
    master = db.get(MasterResume, job.match.master_resume_id) or _404()
    facts = candidate_facts(db)
    res = generate_resume(job, master, profile_dict(db), facts.years, job.match.matched_skills, get_settings().resumes_dir)
    g = GeneratedResume(job_id=job.id, master_resume_id=master.id, file_path=str(res["path"]),
                        keywords_used=res["keywords"], summary_source=res["summary_source"])
    db.add(g)
    db.commit()
    return generated_resume_out(g, job)


@router.get("/resumes/{gid}/file")
def download_generated(gid: int, inline: bool = False, db: Session = Depends(get_db)):
    g = db.get(GeneratedResume, gid) or _404()
    path = Path(g.file_path).resolve()
    if not str(path).startswith(str(get_settings().resumes_dir.resolve())) or not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="application/pdf", filename=path.name,
                        content_disposition_type="inline" if inline else "attachment")


def _404():
    raise HTTPException(404, "Not found")
