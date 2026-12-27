"""Colourful "JobPilot AI" run summary emailed to the user's OWN Gmail address after a run."""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..models import EmailMessage, HRContact, Job, JobMatch

IST = ZoneInfo("Asia/Kolkata")

TILES = [  # key, label, colour
    ("new_jobs", "New LinkedIn jobs", "#2563eb"), ("shortlisted", "Technical fits", "#059669"),
    ("contacts_found", "Recruiters found", "#0891b2"), ("verified_contacts", "Verified HR emails", "#16a34a"),
    ("contacts_not_found", "HR email not found", "#64748b"), ("resumes", "Resumes created", "#7c3aed"),
    ("drafts", "Drafts for review", "#d97706"), ("sent", "Emails sent to HR", "#db2777"),
    ("emails_failed", "Emails failed", "#dc2626"), ("replies", "Recruiter replies", "#ea580c"),
]


def _ist(dt) -> str:
    if not dt:
        return ""
    from datetime import timezone
    return dt.replace(tzinfo=timezone.utc).astimezone(IST).strftime("%d %b, %I:%M %p")


def build(db: Session, run_id: int, started_at, status: str, stats: Dict[str, Any], name: str) -> Dict[str, str]:
    sent = (db.query(EmailMessage, Job, HRContact).join(Job, Job.id == EmailMessage.job_id)
            .outerjoin(HRContact, HRContact.id == EmailMessage.contact_id)
            .filter(EmailMessage.status == "sent", EmailMessage.sent_at >= started_at - timedelta(seconds=5))
            .order_by(EmailMessage.sent_at).all())
    today = datetime.now(IST).date()
    week = today - timedelta(days=7)
    # Top picks: jobs from the last 7 days that match your CV 80% or more
    top = (db.query(Job, JobMatch).join(JobMatch).filter(Job.discovered_date >= week, JobMatch.rejected.is_(False),
                                                         JobMatch.score >= 80)
           .order_by(JobMatch.score.desc()).limit(15).all())
    top_is_80 = bool(top)
    if not top:
        top = (db.query(Job, JobMatch).join(JobMatch).filter(Job.discovered_date >= week, JobMatch.rejected.is_(False))
               .order_by(JobMatch.score.desc()).limit(5).all())
    total_sent_today = (db.query(EmailMessage).filter(EmailMessage.status == "sent",
                                                     EmailMessage.sent_at >= datetime.utcnow() - timedelta(hours=24)).count())
    ok = status == "success"
    head_col = "#059669" if ok else "#d97706" if status == "partial" else "#dc2626"
    when = datetime.now(IST).strftime("%A, %d %B %Y · %I:%M %p IST")

    tiles = "".join(
        f'<td style="padding:6px;width:20%"><div style="background:{c};border-radius:12px;padding:12px 8px;text-align:center;color:#fff">'
        f'<div style="font-size:26px;font-weight:700;line-height:1">{int(stats.get(k) or 0)}</div>'
        f'<div style="font-size:11px;margin-top:4px;opacity:.95">{escape(lbl)}</div></div></td>'
        + ("</tr><tr>" if i == 4 else "")
        for i, (k, lbl, c) in enumerate(TILES))

    th = 'style="background:#0f172a;color:#fff;padding:8px;font-size:12px;text-align:left"'
    def td(v, extra=""):
        return f'<td style="padding:8px;font-size:12px;border-bottom:1px solid #e2e8f0;{extra}">{v}</td>'

    def score_badge(s):
        col = "#16a34a" if s >= 80 else "#2563eb" if s >= 65 else "#d97706"
        return f'<span style="background:{col};color:#fff;border-radius:999px;padding:2px 8px;font-weight:700">{s:.0f}%</span>'

    if sent:
        rows = "".join(
            f'<tr style="background:{"#fdf2f8" if i % 2 else "#fff"}">' + td(i + 1)
            + td(f'<b style="color:#7c3aed">{escape((c.name if c and c.name else "Hiring Team"))}</b>')
            + td(f"<b>{escape(j.company)}</b>")
            + td(f'<span style="background:#dbeafe;color:#1e40af;border-radius:6px;padding:2px 6px">{escape(j.title)}</span>')
            + td(f'<a href="mailto:{escape(e.to_email)}" style="color:#db2777">{escape(e.to_email)}</a>')
            + td(score_badge(j.match.score) if j.match else "—")
            + td(escape(e.attachment_filename or "—")) + td(_ist(e.sent_at))
            + "</tr>" for i, (e, j, c) in enumerate(sent))
        sent_tbl = (f'<table width="100%" cellspacing="0" style="border-collapse:collapse;border-radius:10px;overflow:hidden">'
                    f'<tr><th {th}>#</th><th {th}>HR name</th><th {th}>Company</th><th {th}>Job role</th><th {th}>HR email</th>'
                    f'<th {th}>Match</th><th {th}>Resume</th><th {th}>Sent</th></tr>{rows}</table>')
    else:
        sent_tbl = ('<div style="background:#f1f5f9;border-radius:10px;padding:14px;font-size:13px;color:#475569">'
                    'No emails were sent to HR in this run. ' + (
                        "No verified HR emails were found — add an HR email provider key (Hunter / Apollo / Snov) "
                        "or use <b>Import HR Post</b> for posts that show an email." if not stats.get("contacts_found") else
                        "Drafts are waiting in Email Manager (Review Mode).") + '</div>')

    def hr_cell(job):
        c = next((c for c in job.contacts if c.email), None)
        if c:
            col = "#16a34a" if c.verification_status == "verified" else "#d97706"
            return f'<span style="color:{col};font-weight:600">{escape(c.email)}</span>'
        return '<span style="color:#94a3b8">Not found</span>'

    top_rows = "".join(
        f'<tr style="background:{"#eff6ff" if i % 2 else "#fff"}">' + td(i + 1) + td(f"<b>{escape(j.company)}</b>")
        + td(escape(j.title)) + td(escape(j.location or "—")) + td(score_badge(m.score)) + td(hr_cell(j))
        + td(f'<a href="{escape(j.job_url)}" style="background:#0a66c2;color:#fff;border-radius:6px;padding:3px 8px;text-decoration:none">Open</a>')
        + "</tr>" for i, (j, m) in enumerate(top))
    top_tbl = (f'<table width="100%" cellspacing="0" style="border-collapse:collapse">'
               f'<tr><th {th}>#</th><th {th}>Company</th><th {th}>Role</th><th {th}>Location</th><th {th}>Match</th>'
               f'<th {th}>HR email</th><th {th}>LinkedIn</th></tr>{top_rows}</table>') if top else ""

    html = f"""<!doctype html><html><body style="margin:0;background:#eef2ff;font-family:Segoe UI,Arial,sans-serif">
<table width="100%" cellspacing="0" style="background:#eef2ff;padding:20px 0"><tr><td align="center">
<table width="680" cellspacing="0" style="background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,.08)">
<tr><td style="background:linear-gradient(135deg,#1e3a8a,#7c3aed,#db2777);background-color:#4338ca;padding:24px 28px;color:#fff">
  <div style="font-size:24px;font-weight:800">🤖 JobPilot AI</div>
  <div style="font-size:14px;opacity:.9;margin-top:4px">Hi {escape(name or 'there')}, your job automation run is complete.</div>
  <div style="margin-top:10px"><span style="background:{head_col};border-radius:999px;padding:4px 12px;font-size:12px;font-weight:700">
  {'✅ Completed successfully' if ok else '⚠️ Completed with issues' if status == 'partial' else '❌ Failed'}</span>
  <span style="font-size:12px;opacity:.85;margin-left:8px">{when} · {('Run #' + str(run_id)) if run_id else 'Your Hr.txt list'}</span></div>
</td></tr>
<tr><td style="padding:16px 22px"><table width="100%" cellspacing="0"><tr>{tiles}</tr></table>
  <div style="font-size:12px;color:#64748b;margin:6px 6px 0">Emails sent to HR in the last 24 hours: <b style="color:#db2777">{total_sent_today}</b></div></td></tr>
<tr><td style="padding:6px 28px"><div style="font-size:16px;font-weight:700;color:#db2777;margin:8px 0">📨 Emails sent to HR this run</div>{sent_tbl}</td></tr>
{f'<tr><td style="padding:14px 28px"><div style="font-size:16px;font-weight:700;color:#2563eb;margin:8px 0">🎯 {"Top picks · 80%+ match with your CV" if top_is_80 else "No job matched 80%+ yet · best matches"}</div>{top_tbl}</td></tr>' if top_tbl else ''}
<tr><td style="padding:18px 28px;background:#f8fafc;font-size:11px;color:#64748b">
  Sent by your own JobPilot AI to your own Gmail. Open the dashboard: <a href="http://localhost:5173">http://localhost:5173</a>.
  "Sent" means Gmail accepted the email (real message ID); bounces are tracked automatically.</td></tr>
</table></td></tr></table></body></html>"""

    text = (f"JobPilot AI – run #{run_id} {status}\n" + "\n".join(f"{lbl}: {int(stats.get(k) or 0)}" for k, lbl, _ in TILES)
            + "\n\nEmails sent:\n" + ("\n".join(f"- {j.company} / {j.title} → {e.to_email}" for e, j, _c in sent) or "none"))
    subject = (f"JobPilot AI · {int(stats.get('sent') or 0)} emails sent · {int(stats.get('new_jobs') or 0)} new jobs · "
               f"{datetime.now(IST).strftime('%d %b %I:%M %p')}")
    return {"subject": subject, "html": html, "text": text}
