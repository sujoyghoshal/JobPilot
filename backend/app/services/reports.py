"""Report rows shared by the Excel export and Google Sheets."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, selectinload

from ..models import EmailMessage, GeneratedResume, Job, JobMatch

COLUMNS = [
    ("S.No", 6), ("Date", 12), ("Company", 22), ("Job Title", 30), ("Location", 20), ("Required Experience", 14),
    ("Salary", 16), ("Match %", 9), ("JD Summary", 50), ("HR Name", 18), ("HR Email", 28), ("Verification", 15),
    ("LinkedIn Job URL", 40), ("Resume File", 36), ("Email Subject", 40), ("Email Status", 15),
    ("Sent Date/Time", 17), ("Application Status", 18), ("Recruiter Reply", 30), ("Interview Status", 16),
]
NOT_FOUND = "HR Email Not Found"

STATUS_COLORS = {
    "offer": "C6EFCE", "interview": "BDD7EE", "assessment": "DDEBF7", "applied": "E2EFDA", "emailed": "E2EFDA", "no_response": "EDEDED", "acknowledged": "FFF2CC",
    "recruiter_response": "FCE4D6", "follow_up_required": "FFE699", "rejected": "F8CBAD", "not_applied": "EDEDED",
}
EMAIL_COLORS = {"sent": "C6EFCE", "draft_created": "FFF2CC", "pending_review": "FCE4D6", "failed": "F8CBAD", "bounced": "F8CBAD",
                "not_started": "EDEDED"}


def _ist(dt) -> str:
    if not dt:
        return ""
    from datetime import timezone
    from zoneinfo import ZoneInfo
    return dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M IST")


def build_rows(db: Session, start: Optional[date] = None, end: Optional[date] = None, shortlisted_only: bool = True,
               include_demo: bool = False) -> List[Dict[str, Any]]:
    q = db.query(Job).options(selectinload(Job.match), selectinload(Job.contacts), selectinload(Job.application))
    if start:
        q = q.filter(Job.discovered_date >= start)
    if end:
        q = q.filter(Job.discovered_date <= end)
    if not include_demo:
        q = q.filter(Job.is_demo.is_(False))
    if shortlisted_only:
        q = q.join(JobMatch).filter(JobMatch.shortlisted.is_(True))
    rows = []
    for i, job in enumerate(q.order_by(Job.discovered_date.desc(), Job.id.desc()).all(), start=1):
        m, app = job.match, job.application
        contact = sorted(job.contacts, key=lambda c: c.verification_status != "verified")[0] if job.contacts else None
        resume = db.query(GeneratedResume).filter_by(job_id=job.id).order_by(GeneratedResume.id.desc()).first()
        email = db.query(EmailMessage).filter_by(job_id=job.id).order_by(EmailMessage.id.desc()).first()
        if job.salary_text:
            salary = job.salary_text
        elif job.salary_min_lpa or job.salary_max_lpa:
            salary = f"{job.salary_min_lpa or ''}–{job.salary_max_lpa or ''} LPA"
        else:
            salary = "Not disclosed"
        ivs = sorted(app.interviews, key=lambda x: x.id) if app else []
        sent_at = email.sent_at if email and email.sent_at else None
        rows.append({
            "S.No": i,
            "Date": job.discovered_date.isoformat(),
            "Company": job.company + (" [DEMO]" if job.is_demo else ""),
            "Job Title": job.title,
            "Location": job.location or "Not specified",
            "Required Experience": job.experience_text or "Not stated",
            "Salary": salary,
            "Match %": round(m.score, 1) if m else None,
            "JD Summary": (job.summary or "")[:500] or ("" if job.description_complete else "Full JD not accessible from alert"),
            "HR Name": (contact.name or "") if contact and contact.email else "",
            "HR Email": contact.email if contact and contact.email else NOT_FOUND,
            "Verification": contact.verification_status if contact else "not_found",
            "LinkedIn Job URL": job.job_url,
            "Resume File": Path(resume.file_path).name if resume else "",
            "Email Subject": email.subject if email else "",
            "Email Status": email.status if email else "not_started",
            "Sent Date/Time": _ist(sent_at),
            "Application Status": app.status if app else "not_applied",
            "Recruiter Reply": (app.recruiter_response or "") if app else "",
            "Interview Status": f"{ivs[-1].round_name}: {ivs[-1].status}" if ivs else "",
        })
    return rows


def write_excel(rows: List[Dict[str, Any]], path: Path, title: str = "JobPilot AI Report") -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Applications"
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    thin = Side(style="thin", color="D9D9D9")
    for col, (name, width) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=col, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[1].height = 32
    for r, row in enumerate(rows, start=2):
        for col, (name, _w) in enumerate(COLUMNS, start=1):
            val = row.get(name)
            c = ws.cell(row=r, column=col, value=val)
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            c.alignment = Alignment(vertical="top", wrap_text=name in ("JD Summary", "Email Subject", "Recruiter Reply"))
            if name == "LinkedIn Job URL" and val:
                c.hyperlink = val
                c.font = Font(color="0563C1", underline="single")
            if name == "Application Status" and val in STATUS_COLORS:
                c.fill = PatternFill("solid", fgColor=STATUS_COLORS[val])
            if name == "Email Status" and val in EMAIL_COLORS:
                c.fill = PatternFill("solid", fgColor=EMAIL_COLORS[val])
            if name == "HR Email" and val == NOT_FOUND:
                c.font = Font(italic=True, color="9C5700")
        if r % 2 == 0:
            for col in (1, 2, 3, 4, 5):
                ws.cell(row=r, column=col).fill = PatternFill("solid", fgColor="F7F9FC")
    last = max(2, len(rows) + 1)
    ref = f"A1:{get_column_letter(len(COLUMNS))}{last}"
    ws.auto_filter.ref = ref
    ws.freeze_panes = "C2"
    score_col = get_column_letter([n for n, _ in COLUMNS].index("Match %") + 1)
    ws.conditional_formatting.add(f"{score_col}2:{score_col}{last}",
                                  ColorScaleRule(start_type="num", start_value=60, start_color="F8696B",
                                                 mid_type="num", mid_value=80, mid_color="FFEB84",
                                                 end_type="num", end_value=100, end_color="63BE7B"))
    ws.conditional_formatting.add(f"{score_col}2:{score_col}{last}",
                                  CellIsRule(operator="greaterThanOrEqual", formula=["90"], font=Font(bold=True)))
    ver_col = get_column_letter([n for n, _ in COLUMNS].index("Verification") + 1)
    ws.conditional_formatting.add(f"{ver_col}2:{ver_col}{last}",
                                  FormulaRule(formula=[f'{ver_col}2="verified"'], fill=PatternFill("solid", fgColor="C6EFCE")))

    # Summary sheet
    s = wb.create_sheet("Summary")
    s["A1"] = title
    s["A1"].font = Font(bold=True, size=14, color="1F3A5F")
    stats = [("Total shortlisted", len(rows)),
             ("HR contacts found", sum(1 for r in rows if r["HR Email"] != NOT_FOUND)),
             ("Resumes generated", sum(1 for r in rows if r["Resume File"])),
             ("Emails sent", sum(1 for r in rows if r["Email Status"] == "sent")),
             ("No response yet", sum(1 for r in rows if r["Application Status"] == "no_response")),
             ("Interviews", sum(1 for r in rows if r["Application Status"] == "interview")),
             ("Offers", sum(1 for r in rows if r["Application Status"] == "offer"))]
    for i, (k, v) in enumerate(stats, start=3):
        s.cell(row=i, column=1, value=k).font = Font(bold=True)
        s.cell(row=i, column=2, value=v)
    s.column_dimensions["A"].width = 24
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
