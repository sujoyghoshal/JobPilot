"""Public ATS job-board APIs: Greenhouse, Lever and Ashby. All three are documented public endpoints."""
from __future__ import annotations

import re
from typing import List

from ..services.text import html_to_text, inr_annual_to_lpa
from .base import RawJob, SourceAdapter, parse_iso


class GreenhouseAdapter(SourceAdapter):
    """https://developers.greenhouse.io/job-board.html: GET /v1/boards/{token}/jobs?content=true"""
    name = "greenhouse"

    def __init__(self, client, boards: List[str]):
        super().__init__(client)
        self.boards = boards

    def fetch(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        for token in self.boards:
            try:
                r = self.http.get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})
            except Exception as exc:
                if self.board_missing(token, exc):
                    continue
                raise
            try:
                company = self.http.get(f"https://boards-api.greenhouse.io/v1/boards/{token}").json().get("name") or token
                company = re.sub(r"\s*(job board|careers?|jobs)\s*$", "", company, flags=re.I) or token
            except Exception:
                company = token
            for j in r.json().get("jobs", []):
                published = parse_iso(j.get("first_published"))
                jobs.append(RawJob(
                    source=self.name, external_id=f"{token}:{j['id']}", company=company, title=j.get("title", ""),
                    job_url=j.get("absolute_url", ""), apply_url=j.get("absolute_url"),
                    location=(j.get("location") or {}).get("name"),
                    description=html_to_text(j.get("content", "")),
                    posted_at=published or parse_iso(j.get("updated_at")),
                    posted_at_source="published" if published else "updated",
                    raw={"board": token, "id": j.get("id"), "departments": [d.get("name") for d in j.get("departments", [])]},
                ))
        return jobs


class LeverAdapter(SourceAdapter):
    """https://github.com/lever/postings-api: GET /v0/postings/{site}?mode=json"""
    name = "lever"

    def __init__(self, client, companies: List[str]):
        super().__init__(client)
        self.companies = companies

    def fetch(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        for site in self.companies:
            try:
                r = self.http.get(f"https://api.lever.co/v0/postings/{site}", params={"mode": "json"})
            except Exception as exc:
                if self.board_missing(site, exc):
                    continue
                raise
            for j in r.json():
                cats = j.get("categories") or {}
                parts = [j.get("descriptionPlain") or html_to_text(j.get("description", ""))]
                for lst in j.get("lists", []):
                    parts.append(f"{lst.get('text', '')}\n{html_to_text(lst.get('content', ''))}")
                parts.append(j.get("additionalPlain") or "")
                sal = j.get("salaryRange") or {}
                smin = smax = None
                sal_text = None
                if sal and (sal.get("currency") or "").upper() == "INR":
                    smin, smax = inr_annual_to_lpa(sal.get("min")), inr_annual_to_lpa(sal.get("max"))
                    sal_text = f"INR {sal.get('min')}–{sal.get('max')} / {sal.get('interval', 'year')}"
                jobs.append(RawJob(
                    source=self.name, external_id=f"{site}:{j['id']}", company=site.replace("-", " ").title(),
                    title=j.get("text", ""), job_url=j.get("hostedUrl", ""), apply_url=j.get("applyUrl"),
                    location=cats.get("location") or ", ".join(cats.get("allLocations", []) or []) or None,
                    employment_type=cats.get("commitment"), description=html_to_text("\n".join(p for p in parts if p)),
                    posted_at=parse_iso(j.get("createdAt")), posted_at_source="published",
                    salary_text=sal_text, salary_min_lpa=smin, salary_max_lpa=smax,
                    raw={"site": site, "id": j.get("id"), "team": cats.get("team"), "workplaceType": j.get("workplaceType")},
                ))
        return jobs


class AshbyAdapter(SourceAdapter):
    """https://developers.ashbyhq.com/docs/public-job-posting-api"""
    name = "ashby"

    def __init__(self, client, boards: List[str]):
        super().__init__(client)
        self.boards = boards

    def fetch(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        for board in self.boards:
            try:
                r = self.http.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", params={"includeCompensation": "true"})
            except Exception as exc:
                if self.board_missing(board, exc):
                    continue
                raise
            for j in r.json().get("jobs", []):
                if j.get("isListed") is False:
                    continue
                comp = j.get("compensation") or {}
                jobs.append(RawJob(
                    source=self.name, external_id=f"{board}:{j.get('id') or j.get('jobUrl')}", company=board.replace("-", " ").title(),
                    title=j.get("title", ""), job_url=j.get("jobUrl", ""), apply_url=j.get("applyUrl"),
                    location=j.get("location") or (j.get("address") or {}).get("postalAddress", {}).get("addressLocality"),
                    employment_type=j.get("employmentType"),
                    description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
                    posted_at=parse_iso(j.get("publishedAt")), posted_at_source="published",
                    salary_text=comp.get("compensationTierSummary") or None,
                    raw={"board": board, "isRemote": j.get("isRemote"), "department": j.get("department")},
                ))
        return jobs
