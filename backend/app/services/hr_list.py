"""Parse an HR list file (HR.txt) that you collected yourself:

    1. Job Title : Full Stack .NET Developer
       Company   : DCS Technosis
       Location  : Jaipur (Work From Office)
       Experience: 2-3 years
       HR Email  : hr@example.com, careers@example.com
       Post Link : https://lnkd.in/p/xxxx

Each entry becomes one job; its HR email is used exactly as written (never guessed).
"""
from __future__ import annotations

import re
from typing import Dict, List

from .contact_finder import FREE_MAIL
from .email_extract import EMAIL_RE, normalize

_ENTRY = re.compile(r"^\s*\d{1,3}[.)]\s+", re.M)
_FIELD = re.compile(r"^\s*(?:\d{1,3}[.)]\s+)?([A-Za-z][A-Za-z /&-]{1,25}?)\s*:\s*(.*)$")
_KEYS = {
    "job title": "title", "title": "title", "role": "title", "position": "title",
    "company": "company", "organisation": "company", "organization": "company",
    "location": "location", "experience": "experience", "exp": "experience",
    "hr email": "emails", "email": "emails", "emails": "emails", "hr mail": "emails", "mail": "emails",
    "post link": "link", "link": "link", "post": "link", "url": "link",
    "description": "description", "jd": "description", "domain": "skills", "job description": "description", "skills": "skills",
}
# Big employers never ask candidates to email a personal Gmail: such posts are usually scams.
BIG_MNC = re.compile(r"\b(hcl(?:tech)?|accenture|tcs|tata consultancy|infosys|wipro|cognizant|capgemini|tech mahindra|ibm|deloitte|"
                     r"amazon|google|microsoft|oracle|ey|ernst|kpmg|pwc|genpact|ltimindtree|mphasis|hexaware)\b", re.I)


def _clean_company(c: str) -> str:
    c = re.sub(r"\s*\((?:recruiter|[^)]*)\)\s*$", "", c or "").strip()     # "Nithminds Pvt Ltd (Gopi N)" → "Nithminds Pvt Ltd"
    return c.split(" / ")[0].strip()


def _key(company: str) -> str:
    c = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|technologies|technology|solutions|corporations?)\b|[^a-z0-9]", "",
               (company or "").lower())
    return c[:12]


_JSON_KEYS = {  # JSON field → line label used by the text parser
    "job_title": "Job Title", "title": "Job Title", "role": "Job Title", "domain": "Domain", "company": "Company",
    "location": "Location", "experience": "Experience", "hr_email": "HR Email", "hr_emails": "HR Email",
    "email": "HR Email", "emails": "HR Email", "post_link": "Post Link", "link": "Post Link", "url": "Post Link",
    "skills": "Skills", "description": "Description", "jd": "Description",
}


def json_to_text(raw: str) -> str:
    """Hr.json → the same numbered-block text, so both formats share one parser and the same rules."""
    import json
    data = json.loads(raw)
    jobs = data.get("jobs", data.get("Jobs", [])) if isinstance(data, dict) else data
    if not isinstance(jobs, list):
        raise ValueError("Hr.json must be a list of jobs or {\"jobs\": [...]}")
    blocks = []
    for i, j in enumerate(jobs, 1):
        if not isinstance(j, dict):
            continue
        j = {str(k).strip().lower().replace(" ", "_"): v for k, v in j.items()}
        lines = []
        for key, label in _JSON_KEYS.items():
            v = j.get(key)
            if v in (None, "", []) or any(l.startswith(label + " :") for l in lines):
                continue
            v = ", ".join(map(str, v)) if isinstance(v, list) else str(v)
            if key == "company" and j.get("hr_name"):
                v = f"{v} ({j['hr_name']})"
            lines.append(f"{label} : {' '.join(v.split())}")
        if lines:
            blocks.append(f"{i}. " + "\n   ".join(lines))
    return "\n\n".join(blocks)


def parse_hr_list(text: str) -> List[Dict]:
    if (text or "").lstrip()[:1] in ("[", "{"):
        text = json_to_text(text)
    text = normalize(text or "")
    starts = [m.start() for m in _ENTRY.finditer(text)] or [0]
    blocks = [text[a:b] for a, b in zip(starts, starts[1:] + [len(text)])]
    out, seen = [], set()
    for raw in blocks:
        e: Dict = {"raw": raw.strip(), "emails": [], "description": ""}
        last = None
        for line in raw.splitlines():
            m = _FIELD.match(line)
            k = _KEYS.get(m.group(1).strip().lower()) if m else None
            if k:
                val = m.group(2).strip()
                if k == "emails":
                    e["emails"] += [x.lower().strip(".") for x in EMAIL_RE.findall(val)]
                else:
                    e[k] = (e.get(k, "") + " " + val).strip() if k in ("description", "skills") else val
                last = k
            elif last in ("description", "skills") and line.strip() and not set(line.strip()) <= set("-=_"):
                e[last] += " " + line.strip()
        if not e.get("title"):
            continue
        if re.fullmatch(r"(not stated|n/?a|none|-|remote\?)", (e.get("location") or "").strip(), re.I):
            e["location"] = None
        e["company_raw"] = e.get("company", "")
        pm = re.search(r"\(([^)]+)\)\s*$", e["company_raw"])
        e["hr_name"] = pm.group(1).strip() if pm and not re.search(r"recruiter|others|hr\b", pm.group(1), re.I) else None
        e["company"] = _clean_company(e.get("company", "")) or None
        link = (e.get("link") or "").strip()
        e["link"] = link if link.startswith(("https://lnkd.in/", "https://www.linkedin.com/", "https://linkedin.com/")) else None
        if not e["emails"]:
            e["skip"] = "no HR email in this entry"
        elif BIG_MNC.search(e["company_raw"]) and all(x.split("@")[1] in FREE_MAIL for x in e["emails"]):
            e["skip"] = "big company asking for a personal Gmail/Outlook address: likely a job scam"
        else:
            dup = (_key(e["company"]), tuple(sorted(e["emails"])))
            dup2 = tuple(sorted(e["emails"]))
            if dup in seen or dup2 in seen:
                e["skip"] = "duplicate / repost of an earlier entry in this file"
            seen.update({dup, dup2})
        out.append(e)
    return out


def entry_text(e: Dict) -> str:
    """The job text used for matching, the tailored resume and the email."""
    lines = [f"Hiring: {e['title']}", f"Company: {e.get('company') or ''}"]
    if e.get("location"):
        lines.append(f"Location: {e['location']}")
    if e.get("experience"):
        lines.append(f"Experience: {e['experience']}")
    if e.get("skills"):
        lines.append(f"Skills: {e['skills']}")
    if e.get("description"):
        lines.append(e["description"])
    lines.append(f"Interested candidates can send their resume to {', '.join(e['emails'])}")
    if e.get("link"):
        lines.append(f"LinkedIn post: {e['link']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------- processing
def inbox_path():
    """Drop a file here (or upload it on the Import HR Post page); the next run processes it."""
    from ..config import get_settings
    return get_settings().data_dir / "hr_lists" / "HR.txt"


import threading

_LOCK = threading.Lock()   # watcher, upload and daily run never process a list at the same time (SQLite: one writer)


def process_hr_list(db, text: str, gmail, send_now: bool, log=lambda m, lvl="INFO": None) -> Dict:
    """One job, tailored resume and email per entry. send_now=True means you approved sending this list."""
    with _LOCK:
        return _process(db, text, gmail, send_now, log)


def _process(db, text: str, gmail, send_now: bool, log) -> Dict:
    from .post_import import ImportError_, import_post
    if not (text or "").strip():
        log("HR list: Empty, skipped")
        return {"empty": True, "total": 0, "imported": 0, "sent": 0, "results": []}
    entries = parse_hr_list(text)
    if not entries:
        log("HR list: no entries found (expected '1. Job Title : …' blocks), skipped", "WARNING")
        return {"empty": True, "total": 0, "imported": 0, "sent": 0, "results": []}
    results, imported, sent = [], 0, 0
    db.commit()   # end any open read snapshot: each entry below is its own short write transaction
    for e in entries:
        base = {"title": e["title"], "company": e.get("company"), "emails": e["emails"]}
        if e.get("skip"):
            results.append({**base, "ok": False, "skipped": e["skip"]})
            log(f"HR list: skipped {e.get('company')} · {e['title']}: {e['skip']}")
            continue
        try:
            out = import_post(db, entry_text(e), e.get("link"), e["title"], e.get("company") or e["title"],
                              e.get("location"), gmail, send_now=send_now, source_note="your HR list file",
                              trusted_list=True)
            if e.get("hr_name"):
                from ..models import HRContact
                for hc in db.query(HRContact).filter(HRContact.job_id == out["job_id"], HRContact.name.is_(None)).all():
                    hc.name = e["hr_name"][:200]
            db.commit()
            imported += 1
            sent += out.get("email_status") == "sent"
            results.append({**base, "ok": True, **out})
            log(f"HR list: {out['company']} · {out['title']} → {', '.join(out['contacts']) or 'no email'} · "
                f"email {out.get('email_status') or 'not created'}" + (f" ({'; '.join(out['notes'])})" if out["notes"] else ""))
        except ImportError_ as exc:
            db.rollback()
            results.append({**base, "ok": False, "skipped": str(exc)})
            log(f"HR list: skipped {e.get('company')} · {e['title']}: {exc}")
        except Exception as exc:
            db.rollback()
            results.append({**base, "ok": False, "error": str(exc)[:200]})
            log(f"HR list: failed {e.get('company')} · {e['title']}: {str(exc)[:200]}", "WARNING")
    db.commit()
    return {"empty": False, "total": len(entries), "imported": imported, "sent": sent, "results": results}


# ---------------------------------------------------------------------------- watched file ~/JobPilot/Hr.txt
def watched_files():
    """Edit and save one of these: JobPilot processes new entries within ~2 minutes. Hr.json is preferred."""
    from ..config import get_settings
    root = get_settings().data_dir.parent
    return [root / "Hr.json", root / "Hr.txt"]


def watched_file():
    files = watched_files()
    return next((f for f in files if f.exists()), files[0])


def check_watched_file(db, gmail, log=lambda m, lvl="INFO": None, force: bool = False):
    out = None
    for f in [f for f in watched_files() if f.exists()]:
        r = _check_one(db, gmail, f, log, force)
        if r is not None:
            out = r if out is None else {**r, "imported": out["imported"] + r["imported"], "sent": out["sent"] + r["sent"],
                                         "total": out["total"] + r["total"], "results": out["results"] + r["results"]}
    return out


def _check_one(db, gmail, p, log, force):
    """Process Hr.txt when its content changed since last time. Entries already in JobPilot are skipped,
    so only the NEW entries you add get a resume and an email."""
    import hashlib
    from datetime import datetime
    from .. import settings_store
    if not p.exists():
        return None
    text = p.read_text(errors="replace")
    digest = hashlib.sha1(text.encode()).hexdigest()
    key = "_hr_file" if p.name == "Hr.txt" else f"_hr_file_{p.stem.lower()}"
    state = settings_store.get(db, key) or {}
    if state.get("hash") == digest and not force:
        return None
    if not text.strip():
        log(f"{p.name}: Empty, skipped")
        settings_store.set_value(db, key, {"hash": digest, "at": datetime.utcnow().isoformat(), "empty": True})
        db.commit()
        return {"empty": True, "total": 0, "imported": 0, "sent": 0, "results": []}
    cfg = settings_store.get(db, "hr_list") or {}
    send = bool(cfg.get("send_on_file_change", True)) and gmail is not None
    log(f"{p.name} changed: processing ({'emails will be sent' if send else 'drafts only'})")
    started = datetime.utcnow()
    out = process_hr_list(db, text, gmail, send_now=send, log=log)
    try:
        send_admin_summary(db, gmail, started, out, p.name)
        if out["imported"]:
            log(f"{p.name}: summary email sent to your Gmail")
    except Exception as exc:
        log(f"{p.name}: summary email not sent: {str(exc)[:150]}", "WARNING")
    settings_store.set_value(db, key, {"hash": digest, "at": datetime.utcnow().isoformat(), "file": p.name,
                                              "imported": out["imported"], "sent": out["sent"], "total": out["total"]})
    db.commit()
    log(f"{p.name}: {out['imported']} new of {out['total']} entries, {out['sent']} emails sent")
    return out


def send_admin_summary(db, gmail, started_at, out: Dict, label: str = "Hr.txt") -> None:
    """Colourful summary to your own Gmail after an Hr.txt run: HR emails sent + top picks (80%+ match)."""
    if gmail is None or not out or not (out.get("imported") or out.get("sent")):
        return
    from .. import settings_store
    if not (settings_store.get(db, "summary_email") or {}).get("enabled", True):
        return
    from .profile import get_or_create_profile
    from .summary_email import build
    stats = {"new_jobs": out.get("imported", 0), "sent": out.get("sent", 0), "resumes": out.get("imported", 0),
             "contacts_found": out.get("imported", 0)}
    prof = get_or_create_profile(db)
    me = gmail.svc.users().getProfile(userId="me").execute()["emailAddress"]
    msg = build(db, 0, started_at, "success", stats, (prof.full_name or "").split(" ")[0])
    gmail.send(me, f"{label} · " + msg["subject"], msg["text"], html=msg["html"])
