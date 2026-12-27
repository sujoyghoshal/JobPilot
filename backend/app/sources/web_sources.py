"""Adzuna (authorized API, free tier), official career pages (schema.org JobPosting JSON-LD), RSS feeds."""
from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Iterable, List

from bs4 import BeautifulSoup

from ..config import get_settings
from ..services.text import html_to_text, inr_annual_to_lpa
from .base import RawJob, SourceAdapter, parse_iso


class AdzunaAdapter(SourceAdapter):
    """https://developer.adzuna.com/: requires a free ADZUNA_APP_ID / ADZUNA_APP_KEY."""
    name = "adzuna"

    def __init__(self, client, queries: List[str]):
        super().__init__(client)
        self.queries = queries

    def fetch(self) -> List[RawJob]:
        s = get_settings()
        if not (s.adzuna_app_id and s.adzuna_app_key):
            return []
        jobs: List[RawJob] = []
        for q in self.queries:
            r = self.http.get("https://api.adzuna.com/v1/api/jobs/in/search/1", params={
                "app_id": s.adzuna_app_id, "app_key": s.adzuna_app_key, "what": q, "max_days_old": 1,
                "results_per_page": 50, "content-type": "application/json", "sort_by": "date"})
            for j in r.json().get("results", []):
                predicted = str(j.get("salary_is_predicted", "0")) == "1"
                smin = None if predicted else inr_annual_to_lpa(j.get("salary_min"))
                smax = None if predicted else inr_annual_to_lpa(j.get("salary_max"))
                jobs.append(RawJob(
                    source=self.name, external_id=str(j["id"]), company=(j.get("company") or {}).get("display_name", "Unknown"),
                    title=j.get("title", ""), job_url=j.get("redirect_url", ""), apply_url=j.get("redirect_url"),
                    location=(j.get("location") or {}).get("display_name"), employment_type=j.get("contract_time"),
                    description=html_to_text(j.get("description", "")), description_complete=False,
                    posted_at=parse_iso(j.get("created")), posted_at_source="published",
                    salary_min_lpa=smin, salary_max_lpa=smax,
                    salary_text=(f"₹{smin}–{smax} LPA (stated)" if smin or smax else None),
                    raw={"query": q, "salary_is_predicted": predicted},
                ))
        return jobs


def _iter_jsonld(obj: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(obj, list):
        for o in obj:
            yield from _iter_jsonld(o)
    elif isinstance(obj, dict):
        t = obj.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            yield obj
        for key in ("@graph", "itemListElement", "item"):
            if key in obj:
                yield from _iter_jsonld(obj[key])


def _jsonld_location(jl: Dict[str, Any]) -> str:
    locs = jl.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    out = []
    for l in locs:
        addr = (l or {}).get("address") or {}
        if isinstance(addr, dict):
            out.append(", ".join(x for x in [addr.get("addressLocality"), addr.get("addressRegion"),
                                              addr.get("addressCountry") if isinstance(addr.get("addressCountry"), str) else
                                              (addr.get("addressCountry") or {}).get("name")] if x))
    if jl.get("jobLocationType") == "TELECOMMUTE":
        out.append("Remote")
    return "; ".join(o for o in out if o)


def parse_jobposting_jsonld(html: str, page_url: str, source: str = "careers") -> List[RawJob]:
    soup = BeautifulSoup(html, "html.parser")
    jobs: List[RawJob] = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for jl in _iter_jsonld(data):
            org = jl.get("hiringOrganization") or {}
            company = org.get("name") if isinstance(org, dict) else str(org)
            ident = jl.get("identifier")
            ext = (ident.get("value") if isinstance(ident, dict) else ident) or jl.get("url") or \
                hashlib.sha1((jl.get("title", "") + page_url).encode()).hexdigest()[:16]
            sal = jl.get("baseSalary") or {}
            smin = smax = None
            if isinstance(sal, dict) and (sal.get("currency") or "").upper() == "INR":
                v = sal.get("value") or {}
                unit = (v.get("unitText") or "YEAR").upper()
                if unit == "YEAR":
                    smin, smax = inr_annual_to_lpa(v.get("minValue")), inr_annual_to_lpa(v.get("maxValue") or v.get("value"))
            jobs.append(RawJob(
                source=source, external_id=str(ext), company=company or "Unknown", title=jl.get("title", ""),
                job_url=jl.get("url") or page_url, apply_url=jl.get("url") or page_url, location=_jsonld_location(jl) or None,
                employment_type=jl.get("employmentType") if isinstance(jl.get("employmentType"), str) else
                ", ".join(jl.get("employmentType") or []) or None,
                description=html_to_text(jl.get("description", "")), posted_at=parse_iso(jl.get("datePosted")),
                posted_at_source="published" if jl.get("datePosted") else "unknown",
                salary_min_lpa=smin, salary_max_lpa=smax,
                salary_text=(f"₹{smin}–{smax} LPA" if smin or smax else None), raw={"page": page_url},
            ))
    return jobs


class CareerPageAdapter(SourceAdapter):
    """Official career pages that publish schema.org JobPosting JSON-LD. robots.txt is honoured."""
    name = "careers"

    def __init__(self, client, urls: List[str]):
        super().__init__(client)
        self.urls = urls

    def fetch(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        for url in self.urls:
            r = self.http.get(url, check_robots=True)
            jobs.extend(parse_jobposting_jsonld(r.text, url))
        return jobs


class RSSAdapter(SourceAdapter):
    """Generic RSS 2.0 / Atom job feeds you are permitted to consume."""
    name = "rss"

    def __init__(self, client, feeds: List[Dict[str, str]]):
        super().__init__(client)
        self.feeds = feeds  # [{"url": ..., "company": optional}]

    def fetch(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        for feed in self.feeds:
            url = feed["url"] if isinstance(feed, dict) else feed
            company = feed.get("company") if isinstance(feed, dict) else None
            root = ET.fromstring(self.http.get(url, check_robots=True).content)
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for it in items:
                def g(tag, it=it):
                    el = it.find(tag)
                    if el is None:  # Elements without children are falsy, so compare to None explicitly
                        el = it.find("{http://www.w3.org/2005/Atom}" + tag)
                    return (el.text or "").strip() if el is not None and el.text else ""
                link = g("link")
                if not link:
                    el = it.find("{http://www.w3.org/2005/Atom}link")
                    link = el.get("href", "") if el is not None else ""
                pub = g("pubDate") or g("published") or g("updated")
                posted = None
                if pub:
                    try:
                        posted = parsedate_to_datetime(pub).replace(tzinfo=None)
                    except (TypeError, ValueError):
                        posted = parse_iso(pub)
                title = g("title")
                jobs.append(RawJob(
                    source=self.name, external_id=g("guid") or g("id") or link, company=company or g("author") or "Unknown",
                    title=title, job_url=link, apply_url=link,
                    description=html_to_text(g("description") or g("summary") or g("content")),
                    description_complete=False, posted_at=posted, posted_at_source="published" if posted else "unknown",
                    raw={"feed": url},
                ))
        return jobs
