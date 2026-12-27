"""Gmail API wrapper: drafts, sending, searching. Sending is only ever called by email_agent,
which enforces mode, authorization, daily limits and de-duplication."""
from __future__ import annotations

import base64
import mimetypes
from email.message import EmailMessage as MimeMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from .google_auth import get_credentials


def _transient(exc: BaseException) -> bool:
    status = getattr(getattr(exc, "resp", None), "status", None)
    try:
        return int(status) in (429, 500, 502, 503, 504)
    except (TypeError, ValueError):
        return False


class GmailClient:
    def __init__(self, db: Session):
        from googleapiclient.discovery import build
        self.svc = build("gmail", "v1", credentials=get_credentials(db), cache_discovery=False)

    @staticmethod
    def build_mime(to: str, subject: str, body: str, sender: Optional[str] = None,
                   attachment: Optional[Path] = None, html: Optional[str] = None) -> Dict[str, str]:
        msg = MimeMessage()
        msg["To"] = to
        msg["Subject"] = subject
        if sender:
            msg["From"] = sender
        msg.set_content(body)
        if html:
            msg.add_alternative(html, subtype="html")
        if attachment:
            ctype = mimetypes.guess_type(attachment.name)[0] or "application/pdf"
            maintype, subtype = ctype.split("/", 1)
            msg.add_attachment(attachment.read_bytes(), maintype=maintype, subtype=subtype, filename=attachment.name)
        return {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}

    @retry(retry=retry_if_exception(_transient), stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30), reraise=True)
    def create_draft(self, to: str, subject: str, body: str, attachment: Optional[Path] = None) -> Dict[str, Any]:
        return self.svc.users().drafts().create(userId="me", body={"message": self.build_mime(to, subject, body, attachment=attachment)}).execute()

    @retry(retry=retry_if_exception(_transient), stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30), reraise=True)
    def send_draft(self, draft_id: str) -> Dict[str, Any]:
        return self.svc.users().drafts().send(userId="me", body={"id": draft_id}).execute()

    @retry(retry=retry_if_exception(_transient), stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30), reraise=True)
    def send(self, to: str, subject: str, body: str, attachment: Optional[Path] = None, html: Optional[str] = None) -> Dict[str, Any]:
        return self.svc.users().messages().send(userId="me", body=self.build_mime(to, subject, body, attachment=attachment, html=html)).execute()

    def get_message(self, msg_id: str, fmt: str = "full") -> Dict[str, Any]:
        return self.svc.users().messages().get(userId="me", id=msg_id, format=fmt).execute()

    def search(self, query: str, max_results: int = 100) -> List[str]:
        ids: List[str] = []
        req = self.svc.users().messages().list(userId="me", q=query, maxResults=min(max_results, 100))
        while req is not None and len(ids) < max_results:
            resp = req.execute()
            ids.extend(m["id"] for m in resp.get("messages", []))
            req = self.svc.users().messages().list_next(req, resp)
        return ids[:max_results]

    def delete_draft(self, draft_id: str) -> None:
        try:
            self.svc.users().drafts().delete(userId="me", id=draft_id).execute()
        except Exception:
            pass  # already sent or deleted by the user

    def draft_exists(self, draft_id: str) -> bool:
        try:
            self.svc.users().drafts().get(userId="me", id=draft_id, format="minimal").execute()
            return True
        except Exception:
            return False


def header(msg: Dict[str, Any], name: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def sender_email(msg: Dict[str, Any]) -> str:
    return parseaddr(header(msg, "From"))[1].lower()


def body_parts(msg: Dict[str, Any]) -> Dict[str, str]:
    """Return {'text': ..., 'html': ...} decoded from a full-format Gmail message."""
    out = {"text": "", "html": ""}

    def walk(part):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime in ("text/plain", "text/html"):
            decoded = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
            key = "text" if mime == "text/plain" else "html"
            out[key] += decoded
        for p in part.get("parts", []) or []:
            walk(p)

    walk(msg.get("payload", {}))
    return out
