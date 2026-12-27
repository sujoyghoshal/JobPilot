"""Daily automation pipeline: discover → dedupe → match → shortlist → contacts → resumes → emails → replies → reports."""
from __future__ import annotations

import threading
from pathlib import Path
import traceback
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from .. import settings_store
from ..automation_log import log_event
from ..config import get_settings
from ..database import session_scope
from ..models import AutomationRun, EmailMessage, GeneratedResume, HRContact, Job, JobMatch, MasterResume, utcnow
from ..sources.ats_boards import AshbyAdapter, GreenhouseAdapter, LeverAdapter
from ..sources.base import PoliteClient, RawJob, SourceBlocked
from ..sources.email_alerts import fetch_alert_jobs
from ..sources.web_sources import AdzunaAdapter, CareerPageAdapter, RSSAdapter
from . import email_agent
from .recruiter_discovery import RecruiterAgent
from .dedupe import canonical_url, find_duplicate, fingerprint
from .google_auth import GoogleNotConnected
from .locations import is_india
from .matching import best_match, pick_best_per_company, title_relevance
from .profile import candidate_facts, get_or_create_profile, is_priority_company, profile_dict
from .reports import build_rows, write_excel
from .resume_generator import generate_resume
from .skills import extract_skills
from .text import parse_experience, parse_salary_lpa, summarize_extractive

IST = ZoneInfo("Asia/Kolkata")
MAX_JOBS_UNLIMITED = 100000
_run_lock = threading.Lock()


def today_ist() -> date:
    return datetime.now(IST).date()


class Pipeline:
    def __init__(self, trigger: str, dry_run: bool = False, force: bool = False):
        self.trigger = trigger
        self.dry_run = dry_run or get_settings().dry_run
        self.force = force
        self.run_id: Optional[int] = None
        self.stats: Dict[str, Any] = {"discovered": 0, "new_jobs": 0, "duplicates": 0, "filtered_old": 0,
                                      "filtered_location": 0, "matched": 0, "shortlisted": 0, "contacts_found": 0,
                                      "contacts_not_found": 0, "resumes": 0, "drafts": 0, "sent": 0, "send_blocked": 0,
                                      "replies": 0, "failed_tasks": 0, "sources": {}}
        self._gmail = None
        self._gmail_checked = False
        self._in_step = False
        self._pending_logs: List[tuple] = []

    # ------------------------------------------------------------------ helpers
    def log(self, step: str, msg: str, level: str = "INFO", **details) -> None:
        # While a step's transaction is open, SQLite would block a second writer, so buffer the
        # log rows and flush them once the step has committed (or rolled back).
        if self._in_step:
            self._pending_logs.append((step, msg, level, details or None))
        else:
            log_event(step, msg, level, self.run_id, details or None)

    def _flush_logs(self) -> None:
        pending, self._pending_logs = self._pending_logs, []
        for step, msg, level, details in pending:
            log_event(step, msg, level, self.run_id, details)

    def fail(self, step: str, exc: Exception) -> None:
        self.stats["failed_tasks"] += 1
        self.log(step, f"{type(exc).__name__}: {exc}", "ERROR", trace=traceback.format_exc()[-3000:])

    def gmail(self, db: Session):
        if not self._gmail_checked:
            self._gmail_checked = True
            try:
                from .gmail_service import GmailClient
                self._gmail = GmailClient(db)
            except GoogleNotConnected as exc:
                self.log("gmail", str(exc), "WARNING")
            except Exception as exc:
                self.fail("gmail", exc)
        return self._gmail

    # ------------------------------------------------------------------ entry
    def run(self) -> Dict[str, Any]:
        if not _run_lock.acquire(blocking=False):
            return {"status": "skipped", "reason": "A run is already in progress"}
        try:
            return self._run()
        finally:
            _run_lock.release()

    def _run(self) -> Dict[str, Any]:
        with session_scope() as db:
            cfg = settings_store.get_all(db)
            if cfg["automation_paused"] and self.trigger != "manual":
                return {"status": "skipped", "reason": "Automation is paused"}
            stale = utcnow() - timedelta(hours=3)
            running = db.query(AutomationRun).filter(AutomationRun.status == "running", AutomationRun.started_at > stale).first()
            if running:
                return {"status": "skipped", "reason": f"Run #{running.id} is still running"}
            if self.trigger in ("scheduler", "n8n") and not self.force:
                done = db.query(AutomationRun).filter(AutomationRun.run_date == today_ist(),
                                                      AutomationRun.status.in_(["success", "partial"]),
                                                      AutomationRun.trigger.in_(["scheduler", "n8n"])).first()
                if done:
                    return {"status": "skipped", "reason": f"Already ran today (run #{done.id})"}
            self.dry_run = self.dry_run or bool(cfg.get("dry_run"))
            run = AutomationRun(trigger=self.trigger, run_date=today_ist(), dry_run=self.dry_run)
            db.add(run)
            db.flush()
            self.run_id = run.id
        self.log("run", f"Run started (trigger={self.trigger}, dry_run={self.dry_run})")

        if self.trigger == "scheduler" and not self.dry_run:
            self._open_linkedin_tabs()
        steps = [("hr_list", self.step_hr_list), ("hiring_posts", self.step_hiring_posts), ("discovery", self.step_discovery), ("matching", self.step_matching), ("shortlist", self.step_shortlist),
                 ("contacts", self.step_contacts), ("resumes", self.step_resumes), ("emails", self.step_emails),
                 ("replies", self.step_replies), ("reports", self.step_reports)]
        fatal = None
        for name, fn in steps:
            self._in_step = True
            try:
                with session_scope() as db:
                    fn(db)
            except Exception as exc:  # isolate failures per step
                self.fail(name, exc)
                if name == "discovery":
                    fatal = exc
            finally:
                self._in_step = False
                self._flush_logs()
        status = "failed" if fatal else ("partial" if self.stats["failed_tasks"] else "success")
        with session_scope() as db:
            run = db.get(AutomationRun, self.run_id)
            run.status, run.finished_at, run.stats = status, utcnow(), self.stats
            run.error = str(fatal) if fatal else None
        self.log("run", f"Run finished: {status}", **{k: v for k, v in self.stats.items() if k != "sources"})
        self._send_summary(status)
        return {"status": status, "run_id": self.run_id, "stats": self.stats}

    def _open_linkedin_tabs(self) -> None:
        try:
            with session_scope() as db:
                cfg = settings_store.get(db, "linkedin_tabs") or {}
            if not cfg.get("enabled", True):
                return
            from .linkedin_tabs import open_in_chrome, search_urls
            urls = search_urls(cfg.get("post_queries") or None, cfg.get("job_query") or None)
            where = open_in_chrome(urls)
            self.log("linkedin", f"Opened {len(urls)} LinkedIn searches (posts + jobs, past 24 h, India) in {where}. "
                                 "Use the 'Send hiring posts to JobPilot' bookmark on posts with an HR email.")
        except Exception as exc:
            self.log("linkedin", f"Could not open LinkedIn tabs: {exc}", "WARNING")

    def _send_summary(self, status: str) -> None:
        """Email a colourful summary to the user's OWN Gmail. Hourly scans only email when something happened."""
        if self.dry_run:
            return
        try:
            with session_scope() as db:
                cfg = settings_store.get(db, "summary_email") or {}
                if not cfg.get("enabled", True):
                    return
                quiet = self.trigger == "scheduler_scan" and not (self.stats.get("new_jobs") or self.stats.get("sent")
                                                                   or self.stats.get("replies"))
                if quiet or self.trigger == "retry":
                    return
                gm = self.gmail(db)
                if gm is None:
                    return
                from .summary_email import build
                run = db.get(AutomationRun, self.run_id)
                prof = get_or_create_profile(db)
                me = gm.svc.users().getProfile(userId="me").execute()["emailAddress"]
                msg = build(db, self.run_id, run.started_at, status, self.stats, (prof.full_name or "").split(" ")[0])
                r = gm.send(me, msg["subject"], msg["text"], html=msg["html"])
            self.log("summary", f"Summary email sent to your Gmail ({me}), Gmail id {r.get('id')}")
        except Exception as exc:
            self.log("summary", f"Summary email not sent: {str(exc)[:200]}", "WARNING")

    # ------------------------------------------------------------------ steps
    def step_hr_list(self, db: Session) -> None:
        """Your own HR list: data/hr_lists/HR.txt. Missing or empty → 'Empty, skipped'."""
        from .hr_list import check_watched_file, inbox_path, process_hr_list
        if not self.dry_run:
            gm0 = self.gmail(db)
            # Run Now (manual) always re-checks Hr.txt; new entries only, already-sent ones are skipped.
            out0 = check_watched_file(db, gm0, log=lambda m, lvl="INFO": self.log("hr_list", m, lvl),
                                      force=self.trigger == "manual")
            if out0:
                self.stats["hr_list"] = out0["imported"]
                self.stats["sent"] = self.stats.get("sent", 0) + out0["sent"]
            if gm0 is not None:
                self._send_waiting_hr_list_emails(db, gm0)
        path = inbox_path()
        text = path.read_text(errors="replace") if path.exists() else ""
        if not text.strip() or self.dry_run:
            if self.dry_run:
                self.log("hr_list", "HR list: dry run, not processed")
            return
        gm = self.gmail(db)
        out = process_hr_list(db, text, gm, send_now=False, log=lambda m, lvl="INFO": self.log("hr_list", m, lvl))
        arch = path.parent / "processed"
        arch.mkdir(parents=True, exist_ok=True)
        path.rename(arch / f"HR_{utcnow():%Y%m%d_%H%M%S}.txt")
        self.stats["hr_list"] = out["imported"]
        self.stats["sent"] = self.stats.get("sent", 0) + out["sent"]
        self.log("hr_list", f"HR list: {out['imported']} of {out['total']} entries imported, {out['sent']} emails sent "
                            "(sent automatically only when Auto-Send is on)")

    def _send_waiting_hr_list_emails(self, db: Session, gm) -> None:
        """Hr.txt emails that were saved as drafts (e.g. daily limit reached yesterday) are sent now, within the limit.
        You approved these by putting them in your own Hr.txt list."""
        if not (settings_store.get(db, "hr_list") or {}).get("send_on_file_change", True):
            return
        waiting = (db.query(EmailMessage).join(HRContact, EmailMessage.contact_id == HRContact.id)
                   .filter(EmailMessage.status.in_(["draft_created", "pending_review"]),
                           HRContact.notes.like("%your HR list file%")).order_by(EmailMessage.id).all())
        sent = 0
        for msg in waiting:
            try:
                email_agent.send(db, msg, gm, dry_run=False, approved_by_user=True)
                db.commit()
                sent += msg.status == "sent"
            except email_agent.EmailBlocked as exc:
                self.log("hr_list", f"Waiting Hr.txt emails: stopped ({exc})", "WARNING")
                break
        if waiting:
            self.stats["sent"] = self.stats.get("sent", 0) + sent
            self.log("hr_list", f"Waiting Hr.txt emails: {sent} of {len(waiting)} sent")

    def step_hiring_posts(self, db: Session) -> None:
        """Priority source: hiring posts with an HR email that LinkedIn emailed to your Gmail.
        Each one gets a match, a tailored resume and an email (auto-sent only if Auto-Send is authorized)."""
        gm = self.gmail(db)
        if gm is None:
            self.log("hiring_posts", "Gmail not connected: cannot read LinkedIn post emails", "WARNING")
            return
        from ..sources.linkedin_post_emails import fetch_post_emails
        from .post_import import ImportError_, import_post
        cfg = settings_store.get_all(db)
        cap = cfg.get("max_jobs_per_day") or MAX_JOBS_UNLIMITED
        used = db.query(Job).filter(Job.discovered_date == today_ist(), Job.source == "linkedin_post").count()
        posts = fetch_post_emails(gm, lambda lvl, m: self.log("hiring_posts", m, lvl),
                                  days=max(1, int((cfg.get("posting_window_hours") or 24) / 24)))
        imported = sent = 0
        for p in posts:
            if used + imported >= cap:
                self.log("hiring_posts", f"Daily limit of {cap} reached", "WARNING")
                break
            try:
                with db.begin_nested():
                    out = import_post(db, p["text"], p["url"] or None, None, None, None, gm if not self.dry_run else None)
                imported += 1
                sent += out.get("email_status") == "sent"
                self.stats["new_jobs"] = self.stats.get("new_jobs", 0) + 1
                self.log("hiring_posts", f"{out['company']} · {out['title']} · HR {', '.join(out['contacts']) or '-'} · "
                                         f"email {out.get('email_status') or 'not created'}")
            except ImportError_ as exc:
                self.log("hiring_posts", f"Skipped post: {exc}", "INFO")
            except Exception as exc:
                self.log("hiring_posts", f"Post failed: {str(exc)[:200]}", "WARNING")
        self.stats["hiring_posts"] = imported
        self.stats["sent"] = self.stats.get("sent", 0) + sent
        self.log("hiring_posts", f"{imported} hiring posts imported from LinkedIn emails, {sent} emails sent")

    def collect_raw_jobs(self, db: Session) -> List[RawJob]:
        cfg = settings_store.get(db, "sources")
        if cfg.get("linkedin_only"):
            # LinkedIn mode: jobs come ONLY from LinkedIn job-alert emails in the user's own Gmail.
            # linkedin.com itself is never fetched (its robots.txt disallows bots; no login automation).
            gm = self.gmail(db)
            if not gm:
                self.log("discovery", "LinkedIn-only mode needs Gmail connected (Settings → Connect Google). "
                                      "No jobs fetched.", "WARNING")
                return []
            try:
                days = int(settings_store.get(db, "fallback_window_days") or 1)
                got = fetch_alert_jobs(gm, {"linkedin": True}, lambda k, m: self.log("discovery", f"{k} alerts: {m}"), days=days)
            except Exception as exc:
                self.fail("discovery:linkedin_alerts", exc)
                return []
            self.stats["sources"]["linkedin_alerts"] = len(got)
            if not got:
                self.log("discovery", "No LinkedIn job-alert emails in the last 24h. Create alerts on LinkedIn "
                                      "(Jobs → Set alert, India, Past 24 hours, daily) so they arrive in Gmail.", "WARNING")
            return got
        http = PoliteClient(min_interval=1.0)
        adapters = [
            GreenhouseAdapter(http, cfg.get("greenhouse_boards", [])),
            LeverAdapter(http, cfg.get("lever_companies", [])),
            AshbyAdapter(http, cfg.get("ashby_boards", [])),
            CareerPageAdapter(http, cfg.get("career_pages", [])),
            RSSAdapter(http, cfg.get("rss_feeds", [])),
        ]
        if (cfg.get("adzuna") or {}).get("enabled"):
            adapters.append(AdzunaAdapter(http, cfg["adzuna"].get("queries", [])))
        raw: List[RawJob] = []
        for ad in adapters:
            try:
                got = ad.fetch()
                raw.extend(got)
                self.stats["sources"][ad.name] = len(got)
                if got:
                    self.log("discovery", f"{ad.name}: {len(got)} postings fetched")
                for w in ad.warnings:
                    self.log("discovery", w, "WARNING")
            except SourceBlocked as exc:
                self.log("discovery", f"{ad.name}: {exc}", "WARNING")
            except Exception as exc:
                self.fail(f"discovery:{ad.name}", exc)
        http.close()
        alerts = cfg.get("gmail_alerts") or {}
        if any(alerts.values()):
            gm = self.gmail(db)
            if gm:
                try:
                    got = fetch_alert_jobs(gm, alerts, lambda k, m: self.log("discovery", f"{k} alerts: {m}"))
                    raw.extend(got)
                    self.stats["sources"]["gmail_alerts"] = len(got)
                except Exception as exc:
                    self.fail("discovery:gmail_alerts", exc)
        return raw

    def step_discovery(self, db: Session) -> None:
        raw = self.collect_raw_jobs(db)
        self.stats["discovered"] = len(raw)
        window = timedelta(hours=settings_store.get(db, "posting_window_hours") or 24)
        fallback_days = int(settings_store.get(db, "fallback_window_days") or 0)
        now = utcnow()
        cutoff = now - max(window, timedelta(days=fallback_days))
        prof = get_or_create_profile(db)
        today = today_ist()
        limit = int(settings_store.get(db, "max_jobs_per_day") or 0) or MAX_JOBS_UNLIMITED  # 0 = no limit
        # Only jobs from the sources used now count toward today's limit (e.g. LinkedIn alerts in LinkedIn-only mode).
        srcs = {rj.source for rj in raw} | ({"linkedin_post"} if any(r.source == "linkedin_alert" for r in raw) else set())
        already = (db.query(Job).filter(Job.discovered_date == today, Job.is_demo.is_(False), Job.source.in_(srcs)).count()
                   if srcs else 0)
        budget = max(0, limit - already)
        candidates = []
        seen_keys = set()
        for rj in raw:
            if not rj.title or not rj.job_url:
                continue
            # "updated" timestamps are not publish dates: those jobs are accepted only if new to us.
            if rj.posted_at and rj.posted_at_source in ("published", "alert_received") and rj.posted_at < cutoff:
                self.stats["filtered_old"] += 1
                continue
            if is_india(rj.location) is False:
                self.stats["filtered_location"] += 1
                continue
            canon, fp = canonical_url(rj.job_url), fingerprint(rj.company, rj.title)
            if canon in seen_keys or fp in seen_keys or find_duplicate(db, rj.source, rj.external_id, canon, fp):
                self.stats["duplicates"] += 1
                continue
            seen_keys.update({canon, fp})
            candidates.append((rj, canon, fp))
        # Daily cap: newest first (≤24 h, then ≤48 h, then older up to fallback_window_days);
        # inside each age band the best fit first (title relevance, ~2-year experience fit, priority company).
        roles = prof.target_roles or []

        def band(rj):
            if roles and title_relevance(rj.title, roles) < 0.5:
                return 3  # unrelated titles (HR, marketing…) only fill leftover slots
            age = now - rj.posted_at if rj.posted_at else timedelta(0)
            return 0 if age <= window else 1 if age <= 2 * window else 2
        candidates.sort(key=lambda t: (band(t[0]), -self._rank_raw(t[0], prof)))
        kept = candidates[:budget]
        bands = [sum(1 for t in kept if band(t[0]) == b) for b in (0, 1, 2, 3)]
        if kept:
            self.log("discovery", f"Kept {len(kept)} new jobs: {bands[0]} from last 24 h, {bands[1]} from 24-48 h, "
                                  f"{bands[2]} older (up to {fallback_days} days), {bands[3]} with less related titles")
        if len(candidates) > budget:
            self.stats["over_daily_cap"] = len(candidates) - budget
            self.log("discovery", f"Daily job limit {limit}: kept the best {budget}, skipped {len(candidates) - budget}")
        for rj, canon, fp in candidates[:budget]:
            text = f"{rj.title}\n{rj.description}"
            lo, hi, exp_text = parse_experience(text)
            smin, smax, sal_text = rj.salary_min_lpa, rj.salary_max_lpa, rj.salary_text
            if smin is None and smax is None:
                smin, smax, parsed = parse_salary_lpa(rj.description)
                sal_text = sal_text or parsed
            job = Job(source=rj.source, external_id=rj.external_id[:200], company=rj.company[:200], title=rj.title[:300],
                      location=rj.location, employment_type=rj.employment_type, experience_text=exp_text,
                      exp_min=lo, exp_max=hi, required_skills=extract_skills(text), description=rj.description,
                      description_complete=rj.description_complete, summary=summarize_extractive(rj.description),
                      salary_text=sal_text, salary_min_lpa=smin, salary_max_lpa=smax, posted_at=rj.posted_at,
                      posted_at_source=rj.posted_at_source if rj.posted_at else "unknown", job_url=rj.job_url,
                      apply_url=rj.apply_url, canonical_url=canon, fingerprint=fp,
                      is_mnc=is_priority_company(rj.company, prof.priority_companies), discovered_date=today, raw=rj.raw)
            db.add(job)
            db.flush()
            self.stats["new_jobs"] += 1
        self.log("discovery", f"{self.stats['new_jobs']} new jobs stored; {self.stats['duplicates']} duplicates, "
                              f"{self.stats['filtered_old']} older than window, {self.stats['filtered_location']} outside India")

    @staticmethod
    def _rank_raw(rj: RawJob, prof) -> float:
        rel = title_relevance(rj.title, prof.target_roles or [])
        lo, hi, _ = parse_experience(f"{rj.title}\n{rj.description}")
        if lo is None:
            exp = 0.5
        elif lo <= 2 and (hi is None or hi >= 1):
            exp = 1.0  # 2+, 1-3, 2-3 style requirements
        elif lo <= 3:
            exp = 0.4
        else:
            exp = 0.0
        mnc = 1.0 if is_priority_company(rj.company, prof.priority_companies) else 0.0
        return rel * 0.5 + exp * 0.35 + mnc * 0.15

    def step_matching(self, db: Session) -> None:
        resumes = [{"id": r.id, "structured": r.structured, "track": r.track}
                   for r in db.query(MasterResume).filter_by(is_active=True).all()]
        if not resumes:
            self.log("matching", "No active master resume uploaded; matching skipped", "WARNING")
            return
        facts = candidate_facts(db)
        jobs = db.query(Job).outerjoin(JobMatch).filter(JobMatch.id.is_(None)).all()
        for job in jobs:
            res = best_match({c.name: getattr(job, c.name) for c in job.__table__.columns}, resumes, facts)
            db.add(JobMatch(job_id=job.id, master_resume_id=res.resume_id, score=res.score, breakdown=res.breakdown,
                            matched_skills=res.matched_skills, missing_skills=res.missing_skills, concerns=res.concerns,
                            reasons=res.reasons, rejected=res.rejected, rejection_reason=res.rejection_reason))
            self.stats["matched"] += 1
        self.log("matching", f"Scored {self.stats['matched']} jobs against {len(resumes)} master resume(s)")

    def step_shortlist(self, db: Session) -> None:
        cfg = settings_store.get_all(db)
        threshold = cfg["match_threshold"]
        technical = cfg.get("shortlist_mode") == "technical"
        q = db.query(Job, JobMatch).join(JobMatch).filter(Job.discovered_date == today_ist(), JobMatch.rejected.is_(False))
        if technical:
            # Any technical role (non-technical, senior and non-India jobs are already rejected by matching)
            # whose stated minimum experience is within your target range.
            prof = get_or_create_profile(db)
            max_exp = prof.target_exp_max or 3
            q = q.filter((Job.exp_min.is_(None)) | (Job.exp_min <= max_exp))
        else:
            q = q.filter(JobMatch.score >= threshold)
        rows = q.all()
        min_sal = cfg.get("min_salary_lpa") or 0
        if min_sal:
            low = [j for j, _ in rows if j.salary_max_lpa is not None and j.salary_max_lpa < min_sal]
            for j in low:
                j.match.shortlisted, j.match.shortlist_note = False, f"Disclosed salary below {min_sal} LPA"
            rows = [(j, m) for j, m in rows if j not in low]
        items = [{"company": j.company, "score": m.score, "is_mnc": int(j.is_mnc), "job": j, "match": m} for j, m in rows]
        chosen = pick_best_per_company(items)[: (cfg["max_shortlist_per_day"] or MAX_JOBS_UNLIMITED)]
        chosen_ids = {c["job"].id for c in chosen}
        for it in items:
            m = it["match"]
            if it["job"].id in chosen_ids:
                m.shortlisted, m.shortlist_note = True, None
            elif not m.shortlisted:
                m.shortlist_note = "Another role at this company scored higher today"
        self.stats["shortlisted"] = len(chosen)
        rule = "all technical roles that fit your experience" if technical else f"≥{threshold}%"
        self.log("shortlist", f"{len(chosen)} jobs shortlisted ({rule}, best role per company)")

    def _todays_shortlist(self, db: Session) -> List[Job]:
        return (db.query(Job).join(JobMatch).filter(Job.discovered_date == today_ist(), JobMatch.shortlisted.is_(True),
                                                     Job.is_demo.is_(False)).all())

    def _set_state(self, job: Job, step: str, status: str, error: Optional[str] = None, **extra) -> None:
        st = dict(job.pipeline_state or {})
        st[step] = {"status": status, "error": (error or None) and str(error)[:500], "at": utcnow().isoformat(), **extra}
        job.pipeline_state = st

    def contacts_for_job(self, db: Session, job: Job, agent: RecruiterAgent) -> bool:
        """Discover recruiters for one job. Returns True if at least one email was found. Never raises."""
        try:
            found = agent.discover(job)
        except Exception as exc:  # one failed lookup must not stop the run
            self._set_state(job, "contacts", "failed", exc)
            self.fail("contacts", exc)
            return False
        for c in list(job.contacts):
            if c.email is None:
                db.delete(c)  # replace an old "not found" marker
        if not found:
            db.add(HRContact(job_id=job.id, company=job.company, email=None, verification_status="not_found",
                             source_url=job.apply_url or job.job_url, provider=",".join(p.name for p in agent.providers) or None,
                             notes="HR_EMAIL_NOT_FOUND. Apply on LinkedIn using the job link (Manual application queue)."))
            self._set_state(job, "contacts", "not_found")
            return False
        have = {c.email for c in job.contacts if c.email}
        for r in found:
            if r.email in have:
                continue
            db.add(HRContact(job_id=job.id, company=job.company, email=r.email, name=r.name, designation=r.designation,
                             profile_url=r.profile_url, source_url=r.source_url, verification_status=r.verification_status,
                             notes=r.notes, provider=r.provider, company_domain=r.company_domain, confidence=r.confidence,
                             verification_detail=r.verification_detail,
                             verified_at=utcnow() if r.verification_status == "verified" else None))
        self._set_state(job, "contacts", "done", provider=found[0].provider, verified=found[0].verification_status == "verified")
        return True

    def step_contacts(self, db: Session) -> None:
        agent = RecruiterAgent(db, log=lambda m, lvl="INFO": self.log("contacts", m, lvl))
        if not agent.providers:
            self.log("contacts", "No HR email provider configured (Hunter / Apollo / Snov): only emails published "
                                 "in posts can be found. See Integration Health.", "WARNING")
        verified = 0
        for job in self._todays_shortlist(db):
            done = (job.pipeline_state or {}).get("contacts", {}).get("status")
            if any(c.email for c in job.contacts) or done == "not_found":
                continue  # already processed: don't repeat successful lookups
            if self.contacts_for_job(db, job, agent):
                self.stats["contacts_found"] += 1
                verified += any(c.verification_status == "verified" for c in job.contacts)
            else:
                self.stats["contacts_not_found"] += 1
        self.stats["verified_contacts"] = verified
        self.log("contacts", f"Contacts found for {self.stats['contacts_found']} jobs ({verified} verified); "
                             f"HR_EMAIL_NOT_FOUND for {self.stats['contacts_not_found']}")

    def resume_for_job(self, db: Session, job: Job, prof=None, facts=None) -> bool:
        if db.query(GeneratedResume).filter_by(job_id=job.id).first():
            return True
        master = db.get(MasterResume, job.match.master_resume_id) if job.match and job.match.master_resume_id else None
        if master is None:
            self._set_state(job, "resume", "failed", "No master resume matched this job")
            return False
        try:
            prof = prof or profile_dict(db)
            facts = facts or candidate_facts(db)
            res = generate_resume(job, master, prof, facts.years, job.match.matched_skills, get_settings().resumes_dir, today_ist())
            db.add(GeneratedResume(job_id=job.id, master_resume_id=master.id, file_path=str(res["path"]),
                                   keywords_used=res["keywords"], summary_source=res["summary_source"]))
            self._set_state(job, "resume", "done", file=Path(res["path"]).name)
            return True
        except Exception as exc:
            self._set_state(job, "resume", "failed", exc)
            self.fail("resumes", exc)
            return False

    def step_resumes(self, db: Session) -> None:
        prof, facts = profile_dict(db), candidate_facts(db)
        for job in self._todays_shortlist(db):
            if db.query(GeneratedResume).filter_by(job_id=job.id).first():
                continue
            if self.resume_for_job(db, job, prof, facts):
                self.stats["resumes"] += 1
        self.log("resumes", f"{self.stats['resumes']} tailored resumes generated")

    def email_for_job(self, db: Session, job: Job, gm) -> Optional[str]:
        """Prepare → auto-send (if authorized and eligible) or Gmail draft. Returns the resulting status."""
        contact = next((c for c in sorted(job.contacts, key=lambda c: c.verification_status != "verified") if c.email), None)
        if contact is None:
            return None
        resume = db.query(GeneratedResume).filter_by(job_id=job.id).order_by(GeneratedResume.id.desc()).first()
        existing = (db.query(EmailMessage).filter_by(job_id=job.id, to_email=contact.email)
                    .filter(EmailMessage.status.in_(["pending_review", "failed"])).first())
        try:
            msg = existing or email_agent.prepare_email(db, job, contact, resume)
        except email_agent.EmailBlocked as exc:
            self.log("emails", f"{job.company} / {job.title}: {exc}", "INFO")
            return None
        if self.dry_run or gm is None:
            self.log("emails", f"Email prepared for review (no Gmail draft{' – dry run' if self.dry_run else ''}): {job.company}")
            self._set_state(job, "email", "prepared")
            return msg.status
        if email_agent.qualifies_for_auto_send(db, msg) is None:
            try:
                email_agent.send(db, msg, gm, self.dry_run, approved_by_user=False)
                if msg.status == "sent":
                    self.stats["sent"] += 1
                    self._set_state(job, "email", "sent", gmail_id=msg.gmail_message_id)
                    self.log("emails", f"Auto-sent to {msg.to_email} for {job.company} (Gmail id {msg.gmail_message_id})")
                    return "sent"
                self._set_state(job, "email", "failed", msg.error)
                self.log("emails", f"Send failed for {job.company}: {msg.error}", "ERROR")
                self.stats["failed_tasks"] += 1
                self.stats["emails_failed"] = self.stats.get("emails_failed", 0) + 1
                halted = settings_store.get(db, "email").get("sending_halted")
                if halted:
                    self.log("emails", f"SAFETY STOP: sending paused ({halted['reason']}). "
                                       "Remaining emails stay as drafts until you press Resume.", "ERROR")
            except email_agent.EmailBlocked as exc:
                self.stats["send_blocked"] += 1
                self.log("emails", f"Auto-send blocked for {job.company}: {exc}; creating draft instead", "WARNING")
        if msg.status in ("pending_review", "failed"):
            email_agent.create_draft(db, msg, gm, self.dry_run)
        if msg.status == "draft_created":
            self.stats["drafts"] += 1
            self._set_state(job, "email", "draft_created")
        elif msg.error:
            self._set_state(job, "email", "failed", msg.error)
            self.log("emails", msg.error, "ERROR")
        return msg.status

    def step_emails(self, db: Session) -> None:
        gm = None if self.dry_run else self.gmail(db)
        if gm is not None:
            n = email_agent.reconcile_stuck_sends(db, gm)
            if n:
                self.log("emails", f"Reconciled {n} email(s) interrupted while sending (checked Gmail Sent folder)", "WARNING")
        for job in self._todays_shortlist(db):
            self.email_for_job(db, job, gm)
        self.log("emails", f"{self.stats['drafts']} Gmail drafts created, {self.stats['sent']} emails sent")

    def step_replies(self, db: Session) -> None:
        if self.dry_run:
            return
        gm = self.gmail(db)
        if gm is None:
            return
        from .reply_tracker import track_replies
        res = track_replies(db, gm)
        self.stats["replies"] = res["new_replies"]
        self.log("replies", f"{res['new_replies']} new replies, {res['updated_applications']} applications updated")

    def step_reports(self, db: Session) -> None:
        day = today_ist()
        rows = build_rows(db, start=day, end=day)
        path = write_excel(rows, get_settings().exports_dir / f"JobPilot_{day.isoformat()}.xlsx", f"JobPilot AI – {day}")
        self.log("reports", f"Excel report written: {path.name} ({len(rows)} rows)")
        if settings_store.get(db, "reports").get("google_sheets_enabled") and not self.dry_run:
            from .sheets_service import sync_daily_sheet
            try:
                res = sync_daily_sheet(db, rows, day)
                self.log("reports", f"Google Sheet updated: {res['url']}")
            except GoogleNotConnected as exc:
                self.log("reports", str(exc), "WARNING")


def run_pipeline(trigger: str = "manual", dry_run: bool = False, force: bool = False) -> Dict[str, Any]:
    return Pipeline(trigger, dry_run=dry_run, force=force).run()


def run_in_background(trigger: str = "manual", dry_run: bool = False, force: bool = False) -> None:
    threading.Thread(target=run_pipeline, args=(trigger, dry_run, force), daemon=True, name="jobpilot-run").start()
