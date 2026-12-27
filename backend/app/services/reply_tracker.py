"""Monitor Gmail for replies to sent applications and update application records."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict

from sqlalchemy.orm import Session

from ..models import Application, EmailMessage, HRContact, Interview, Job, ReplyEvent, utcnow
from .gmail_service import body_parts, header, sender_email
from .reply_classifier import classify, next_status
from .text import clean_text, html_to_text


def track_replies(db: Session, gmail, days: int = 30) -> Dict[str, int]:
    stats = {"checked": 0, "new_replies": 0, "updated_applications": 0, "bounced": 0, "no_response": 0}
    since = utcnow() - timedelta(days=days)
    sent = db.query(EmailMessage).filter(EmailMessage.status == "sent", EmailMessage.sent_at >= since).all()
    threads = {m.gmail_thread_id: m for m in sent if m.gmail_thread_id}
    by_sender = {m.to_email.lower(): m for m in sent}
    by_domain = {m.to_email.split("@")[1].lower(): m for m in sent}
    if not sent:
        stats["no_response"] = mark_no_response(db)
        return stats

    ids = set()
    # 1) Replies in the threads we started. 2) New mail from recipients or their company domains.
    for tid in list(threads)[:200]:
        try:
            t = gmail.svc.users().threads().get(userId="me", id=tid, format="minimal").execute()
            ids.update(m["id"] for m in t.get("messages", []))
        except Exception:
            continue
    domains = " OR ".join(sorted(by_domain)[:40])
    if domains:
        ids.update(gmail.search(f"from:({domains}) newer_than:{days}d -in:sent", max_results=200))

    sent_ids = {m.gmail_message_id for m in sent}
    stats["bounced"] = _detect_bounces(db, gmail, sent, days)
    for mid in ids:
        if mid in sent_ids or db.query(ReplyEvent).filter_by(gmail_message_id=mid).first():
            continue
        msg = gmail.get_message(mid)
        if "SENT" in (msg.get("labelIds") or []):
            continue
        stats["checked"] += 1
        frm = sender_email(msg)
        origin = threads.get(msg.get("threadId")) or by_sender.get(frm) or by_domain.get(frm.split("@")[-1])
        if not origin or origin.status == "bounced":
            continue
        parts = body_parts(msg)
        body = clean_text(parts["text"] or html_to_text(parts["html"]), max_chars=6000)
        subject = header(msg, "Subject")
        category, conf = classify(subject, body)
        received = datetime.utcfromtimestamp(int(msg.get("internalDate", "0")) / 1000) if msg.get("internalDate") else None
        app = db.query(Application).filter_by(job_id=origin.job_id).first()
        if app is None:
            app = Application(job_id=origin.job_id, status="emailed")
            db.add(app)
            db.flush()
        ev = ReplyEvent(application_id=app.id, gmail_message_id=mid, gmail_thread_id=msg.get("threadId"),
                        from_email=frm, subject=subject[:500], snippet=(msg.get("snippet") or body[:300]),
                        category=category, confidence=conf, received_at=received)
        db.add(ev)
        db.flush()
        stats["new_replies"] += 1
        new = next_status(app.status, category)
        if new != app.status:
            app.status = new
            stats["updated_applications"] += 1
        app.recruiter_response = f"{category.replace('_', ' ').title()}: {subject}"[:1000]
        if category == "interview_invitation":
            db.add(Interview(application_id=app.id, round_name="Interview (from email)", status="invited",
                             notes=f"Auto-created from email: {subject}", source_reply_id=ev.id))
        if category == "follow_up_required":
            app.follow_up_date = utcnow().date()
    stats["no_response"] = mark_no_response(db)
    db.flush()
    return stats


def _detect_bounces(db: Session, gmail, sent, days: int) -> int:
    """Delivery-failure notices (mailer-daemon) that name one of our recipients mark that email as bounced."""
    by_addr = {m.to_email.lower(): m for m in sent}
    n = 0
    for mid in gmail.search(f"from:(mailer-daemon OR postmaster) newer_than:{days}d", max_results=50):
        msg = gmail.get_message(mid)
        parts = body_parts(msg)
        text = (parts["text"] or html_to_text(parts["html"]) or "").lower()
        for addr, em in by_addr.items():
            if em.status == "sent" and addr in text:
                em.status, em.error = "bounced", "Delivery failed (bounce notice from the mail server)"
                if em.contact_id:
                    c = db.get(HRContact, em.contact_id)
                    if c:
                        c.verification_status = "bounced"
                n += 1
    return n


def mark_no_response(db: Session) -> int:
    """Emailed applications with no reply after the follow-up date become `no_response`."""
    today = utcnow().date()
    n = 0
    for app in db.query(Application).filter(Application.status == "emailed", Application.follow_up_date.isnot(None),
                                            Application.follow_up_date < today).all():
        if not app.replies:
            app.status = "no_response"
            n += 1
    return n
