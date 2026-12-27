"""Parse LinkedIn (and optionally Naukri / Indeed) job-alert emails already in your Gmail inbox.

JobPilot never logs in to LinkedIn and never fetches linkedin.com pages: LinkedIn's robots.txt
prohibits automated access. Everything here comes from alert emails LinkedIn sent you.

What an alert email gives us: LinkedIn job ID, title, company, location, sometimes a salary line or
"Easy Apply" / "Actively recruiting" badges. It does NOT give the full description or the exact
posting time, so jobs are stored with description_complete=False and posted_at = when the alert
arrived (posted_at_source="alert_received", shown as "date unverified")."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Callable, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from bs4 import BeautifulSoup

from ..services.text import clean_text, parse_salary_lpa
from .base import RawJob

ALERT_QUERIES = {
    "linkedin": "from:(jobalerts-noreply@linkedin.com OR jobs-listings@linkedin.com OR jobs-noreply@linkedin.com) newer_than:1d",
    "naukri": "from:(naukri.com) (job OR jobs) newer_than:1d",
    "indeed": "from:(indeed.com OR indeedmail.com) newer_than:1d",
}

_PATTERNS = {
    "linkedin": re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[\w-]*-)?(\d{8,12})"),
    "naukri": re.compile(r"naukri\.com/job-listings-[\w-]*?-(\d{9,15})"),
    "indeed": re.compile(r"indeed\.(?:co\.in|com)/(?:rc/clk|viewjob|pagead/clk)\?[^\s\"']*?\bjk=([0-9a-f]{16})"),
}
_CANON = {"linkedin": "https://www.linkedin.com/jobs/view/{id}", "naukri": None, "indeed": "https://in.indeed.com/viewjob?jk={id}"}

_NOISE = re.compile(
    r"^(view job|apply now|apply|view|see more jobs|see all jobs|easy apply|actively recruiting|promoted|new|"
    r"be an early applicant|[\d,]+ (?:applicants?|connections?|alumni|company alumni|school alumni).*|.*school alum.*|"
    r".*connections? works? here.*|this company is actively hiring|actively hiring|apply with resume.*|"
    r"your other saved jobs|now, take these next steps.*|view similar jobs.*|new jobs from your other alerts|"
    r"hi \w+,?|see all jobs.*|edit alert.*|.*is hiring for an? .* role.*|.*based on your alert.*|"
    r"top applicant|you(?:'re| are) a top applicant.*|.*matches your (?:job )?preferences.*|"
    r"your job alert.*|jobs? (?:similar|matching).*|unsubscribe.*|manage (?:alerts|job alerts).*|"
    r"this email was intended for.*|learn why we included this.*|©.*|linkedin.*|help.*|get the new linkedin app.*)$",
    re.I,
)
_BADGES = {
    "easy_apply": re.compile(r"\beasy apply\b", re.I),
    "actively_recruiting": re.compile(r"\bactively recruiting\b", re.I),
    "early_applicant": re.compile(r"\bearly applicant\b", re.I),
}
_SALARY_LINE = re.compile(r"(₹|\brs\.?\s*\d|\binr\b|\blpa\b|\blakhs?\b|/yr\b|per year|\$\s*\d)", re.I)


def _clean_url(href: str) -> str:
    href = unquote(href)
    parts = urlsplit(href)
    for key in ("url", "u", "dest", "redirect"):
        q = parse_qs(parts.query).get(key)
        if q and q[0].startswith("http"):
            return q[0]
    return href


def _block_lines(anchor) -> List[str]:
    """Text lines of the smallest enclosing block that looks like one job card."""
    block = anchor
    for _ in range(6):
        if block.parent is None:
            break
        block = block.parent
        lines = [l for l in (clean_text(x) for x in block.get_text("\n", strip=True).splitlines()) if l]
        if len(lines) >= 3 or len(" ".join(lines)) > 80:
            return lines[:12]
    return [l for l in (clean_text(x) for x in block.get_text("\n", strip=True).splitlines()) if l][:12]


def _company_location(lines: List[str], title: str):
    """LinkedIn cards show 'Company · Location' or Company and Location on separate lines."""
    useful = [l for l in lines if l != title and not _NOISE.match(l) and not _SALARY_LINE.search(l)]
    for l in useful:
        if " · " in l:
            company, _, location = l.partition(" · ")
            return company.strip(), location.strip() or None
    company = useful[0] if useful else "Unknown"
    location = useful[1] if len(useful) > 1 else None
    return company, location


def _make_job(kind: str, jid: str, title: str, lines: List[str], href: str,
              received_at: Optional[datetime], message_id: str) -> Optional[RawJob]:
    title = clean_text(title)
    if not title or _NOISE.match(title) or len(title) < 4:
        return None
    company, location = _company_location(lines, title)
    blob = " | ".join(lines)
    salary_line = next((l for l in lines if _SALARY_LINE.search(l)), None)
    smin, smax, stext = parse_salary_lpa(salary_line or "")
    canon = _CANON[kind].format(id=jid) if _CANON[kind] else href.split("?")[0]
    return RawJob(
        source=f"{kind}_alert", external_id=jid, company=company[:200], title=title[:300], job_url=canon,
        apply_url=canon, location=location, description=blob[:1500], description_complete=False,
        posted_at=received_at, posted_at_source="alert_received",
        salary_text=stext or (salary_line if salary_line and len(salary_line) < 80 else None),
        salary_min_lpa=smin, salary_max_lpa=smax,
        raw={"gmail_message_id": message_id, "badges": [b for b, rx in _BADGES.items() if rx.search(blob)]},
    )


def parse_alert_html(kind: str, html: str, received_at: Optional[datetime], message_id: str) -> List[RawJob]:
    soup = BeautifulSoup(html or "", "html.parser")
    pat = _PATTERNS[kind]
    found: Dict[str, RawJob] = {}
    for a in soup.find_all("a", href=True):
        href = _clean_url(a["href"])
        m = pat.search(href)
        if not m or m.group(1) in found:
            continue
        lines = _block_lines(a)
        title = clean_text(a.get_text(" ", strip=True))
        if not title or _NOISE.match(title) or len(title) < 4:
            # Logo / "View job" link: use the first meaningful line of the card instead.
            title = next((l for l in lines if not _NOISE.match(l)), "")
        job = _make_job(kind, m.group(1), title, lines, href, received_at, message_id)
        if job:
            found[m.group(1)] = job
    return list(found.values())


def parse_alert_text(kind: str, text: str, received_at: Optional[datetime], message_id: str) -> List[RawJob]:
    """Plain-text alerts: a few lines of title/company/location, then 'View job: <url>'."""
    pat = _PATTERNS[kind]
    lines = [clean_text(l) for l in (text or "").splitlines()]
    found: Dict[str, RawJob] = {}
    for i, line in enumerate(lines):
        m = pat.search(_clean_url(line))
        if not m:
            continue
        if _NOISE.match(line.split("http")[0].strip() or "x") and "http" in line and line.split("http")[0].strip():
            continue  # header link like "Jobs similar to X at Y https://..." — not a job card
        card: List[str] = []
        j = i - 1
        group_real = 0  # non-noise lines in the blank-separated group being read
        while j >= 0 and len(card) < 10:
            prev = lines[j]
            if "-----" in prev or "http" in prev or pat.search(prev):
                break  # card separator, a header link, or the previous card's link
            if not prev:
                if group_real >= 2:
                    break  # found the "title / company / location" block
                group_real = 0
            elif not prev.lower().startswith("view job"):
                card.insert(0, prev)
                if not _NOISE.match(prev):
                    group_real += 1
            j -= 1
        card = [l for l in card if not _NOISE.match(l)] + [l for l in card if _NOISE.match(l)]  # badges kept for blob
        if not card:
            continue
        job = _make_job(kind, m.group(1), card[0], card, line, received_at, message_id)
        if job and _quality(job) > _quality(found.get(m.group(1))):
            found[m.group(1)] = job
    return list(found.values())


def _quality(job: Optional[RawJob]) -> int:
    """The same job can appear twice in one email (a short highlight + the full card): keep the fuller one."""
    if job is None:
        return -1
    return int(bool(job.location)) + int(job.company not in ("Unknown", "")) + int(len(job.title) < 150)


def fetch_alert_jobs(gmail, enabled: Dict[str, bool], log: Callable[[str, str], None], days: int = 1) -> List[RawJob]:
    from ..services.gmail_service import body_parts
    jobs: List[RawJob] = []
    for kind, query in ALERT_QUERIES.items():
        if not enabled.get(kind):
            continue
        query = query.replace("newer_than:1d", f"newer_than:{max(1, int(days))}d")
        ids = gmail.search(query, max_results=60 * max(1, int(days)))
        n_before = len(jobs)
        best: Dict[str, RawJob] = {}
        for mid in ids:
            msg = gmail.get_message(mid)
            received = datetime.utcfromtimestamp(int(msg.get("internalDate", "0")) / 1000) if msg.get("internalDate") else None
            parts = body_parts(msg)
            # The plain-text part has clean "title / company / location" cards; HTML is the fallback.
            found = parse_alert_text(kind, parts["text"], received, mid) if parts["text"] else []
            if not found and parts["html"]:
                found = parse_alert_html(kind, parts["html"], received, mid)
            for jb in found:
                prev = best.get(jb.external_id)
                if prev is None or _quality(jb) > _quality(prev):
                    best[jb.external_id] = jb
        jobs.extend(best.values())
        log(kind, f"{len(ids)} alert emails scanned, {len(jobs) - n_before} unique jobs found")
    return jobs
