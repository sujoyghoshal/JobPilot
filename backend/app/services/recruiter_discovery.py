"""Recruiter Discovery Agent: find a relevant, professional recruiter email for a job, with provider fallback.

Order: emails published in the job/post text → Hunter.io Domain Search → Apollo.io People Search (+ match)
→ Snov.io Domain Emails. Every candidate email is then checked with Hunter's Email Verifier when a key is
configured. Rules:
  * never guess / pattern-generate an address; only addresses a provider found published, or that the
    recruiter wrote in the post;
  * only HR / recruiting / talent-acquisition people;
  * `verified` means a verification provider confirmed the mailbox (MX / domain match alone is NOT enough);
  * a provider that errors or runs out of quota is skipped for the rest of the run (fallback to the next);
  * results are cached per company so one company costs at most one lookup per cache period.
Only `verified` contacts are eligible for automatic sending (see email_agent.qualifies_for_auto_send).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

import httpx

from .. import settings_store
from ..config import get_settings
from .contact_finder import FREE_MAIL, HR_POSITION, company_domain_hint, extract_contacts

UA = {"User-Agent": "JobPilotAI/1.0 (personal job search)"}
QUOTA_CODES = (401, 402, 403, 429)


@dataclass
class Recruiter:
    email: str
    name: Optional[str] = None
    designation: Optional[str] = None
    profile_url: Optional[str] = None
    source_url: Optional[str] = None
    provider: str = "posting"
    company_domain: Optional[str] = None
    confidence: Optional[int] = None
    verification_status: str = "unverified"  # verified | domain_match | unverified
    verification_detail: Optional[str] = None
    notes: str = ""
    relevance: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)


class ProviderError(Exception):
    def __init__(self, msg: str, quota: bool = False):
        super().__init__(msg)
        self.quota = quota


def _redact(text: str, *secrets: Optional[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return re.sub(r"(api_key|access_token|client_secret)=[^&\s]+", r"\1=***", text)


def _request(method: str, url: str, secrets=(), **kw) -> Dict[str, Any]:
    try:
        r = httpx.request(method, url, timeout=25, headers={**UA, **kw.pop("headers", {})}, **kw)
    except httpx.HTTPError as exc:
        raise ProviderError(_redact(f"{type(exc).__name__}: {exc}", *secrets))
    if r.status_code in QUOTA_CODES:
        raise ProviderError(f"HTTP {r.status_code}: {_redact(r.text[:200], *secrets)}", quota=True)
    if r.status_code >= 400:
        raise ProviderError(f"HTTP {r.status_code}: {_redact(r.text[:200], *secrets)}")
    try:
        return r.json()
    except ValueError:
        raise ProviderError("Provider returned non-JSON")


def _relevance(position: str, job) -> int:
    p = (position or "").lower()
    score = 0
    if HR_POSITION.search(p):
        score += 50
    if re.search(r"technical|tech|engineering|it\b|software", p):
        score += 20  # tech recruiters fit engineering roles
    if re.search(r"campus|university|graduate|early career", p):
        score += 5
    city = (job.location or "").split(",")[0].strip().lower()
    if city and city in p:
        score += 10
    if re.search(r"head|director|vp|chief", p):
        score -= 10  # prefer working recruiters over executives
    return score


# ---------------------------------------------------------------- providers
class Hunter:
    name = "hunter"

    def __init__(self, key: str):
        self.key = key

    def account(self) -> Dict[str, Any]:
        d = _request("GET", "https://api.hunter.io/v2/account", (self.key,), params={"api_key": self.key}).get("data") or {}
        req = (d.get("requests") or {}).get("searches") or {}
        ver = (d.get("requests") or {}).get("verifications") or {}
        return {"plan": d.get("plan_name"), "searches_used": req.get("used"), "searches_available": req.get("available"),
                "verifications_used": ver.get("used"), "verifications_available": ver.get("available")}

    def find(self, job, domain: Optional[str]) -> (Optional[str], List[Recruiter]):
        params = {"department": "hr", "type": "personal", "limit": 10, "api_key": self.key}
        params.update({"domain": domain} if domain else {"company": job.company})
        d = _request("GET", "https://api.hunter.io/v2/domain-search", (self.key,), params=params).get("data") or {}
        dom = d.get("domain") or domain
        out = []
        for e in d.get("emails") or []:
            email = (e.get("value") or "").lower()
            sources = [s.get("uri") for s in (e.get("sources") or []) if s.get("uri")]
            pos = e.get("position") or ""
            if not email or not sources or email.split("@")[-1] in FREE_MAIL:
                continue  # no public source = pattern guess → never used
            if e.get("department") != "hr" and not HR_POSITION.search(pos):
                continue
            ver = ((e.get("verification") or {}).get("status") or "").lower()
            if ver == "invalid":
                continue
            out.append(Recruiter(
                email=email, name=" ".join(x for x in [e.get("first_name"), e.get("last_name")] if x) or None,
                designation=pos or "HR / Talent Acquisition", profile_url=e.get("linkedin"), source_url=sources[0],
                provider="hunter", company_domain=dom, confidence=e.get("confidence"),
                verification_status="verified" if ver == "valid" else "domain_match",
                verification_detail=f"hunter domain-search: {ver or 'unknown'}", relevance=_relevance(pos, job),
                notes=f"Company recruiter found published on {len(sources)} page(s) (Hunter.io). "
                      "Not necessarily the person who posted this job."))
        return dom, out

    def verify(self, email: str) -> (str, str):
        d = _request("GET", "https://api.hunter.io/v2/email-verifier", (self.key,),
                     params={"email": email, "api_key": self.key}).get("data") or {}
        status, score = (d.get("status") or "unknown").lower(), d.get("score")
        detail = f"hunter verifier: {status}" + (f" (score {score})" if score is not None else "")
        if status == "valid":
            return "verified", detail
        if status in ("invalid", "disposable"):
            return "invalid", detail
        return "domain_match", detail  # accept_all / webmail / unknown: mailbox not confirmed


class Apollo:
    name = "apollo"
    TITLES = ["recruiter", "talent acquisition", "technical recruiter", "hr", "human resources", "talent partner"]

    def __init__(self, key: str):
        self.key = key
        self.h = {"X-Api-Key": key, "Content-Type": "application/json", "Cache-Control": "no-cache"}

    def account(self) -> Dict[str, Any]:
        _request("GET", "https://api.apollo.io/v1/auth/health", (self.key,), headers=self.h)
        return {}

    def find(self, job, domain: Optional[str]) -> (Optional[str], List[Recruiter]):
        body: Dict[str, Any] = {"person_titles": self.TITLES, "person_locations": ["India"], "per_page": 10, "page": 1}
        if domain:
            body["q_organization_domains_list"] = [domain]
        else:
            body["q_organization_name"] = job.company
        d = _request("POST", "https://api.apollo.io/api/v1/mixed_people/search", (self.key,), headers=self.h, json=body)
        people = sorted(d.get("people") or [], key=lambda p: -_relevance(p.get("title") or "", job))[:3]
        out, dom = [], domain
        for p in people:
            if not HR_POSITION.search(p.get("title") or ""):
                continue
            # Revealing the email uses an Apollo credit: only for the top 3 relevant people.
            m = _request("POST", "https://api.apollo.io/api/v1/people/match", (self.key,), headers=self.h,
                         json={"id": p.get("id"), "reveal_personal_emails": False}).get("person") or {}
            email = (m.get("email") or "").lower()
            if not email or "email_not_unlocked" in email or email.split("@")[-1] in FREE_MAIL:
                continue
            dom = dom or ((m.get("organization") or {}).get("primary_domain"))
            st = (m.get("email_status") or "").lower()
            out.append(Recruiter(
                email=email, name=m.get("name"), designation=m.get("title"), profile_url=m.get("linkedin_url"),
                source_url="https://app.apollo.io", provider="apollo", company_domain=dom,
                confidence=90 if st == "verified" else 50,
                verification_status="verified" if st == "verified" else "domain_match",
                verification_detail=f"apollo email_status: {st or 'unknown'}", relevance=_relevance(m.get("title") or "", job),
                notes="Company recruiter from Apollo.io. Not necessarily the person who posted this job."))
        return dom, out

    def verify(self, email):
        raise ProviderError("Apollo does not offer standalone verification")


class Snov:
    name = "snov"

    def __init__(self, client_id: str, client_secret: str):
        self.cid, self.secret = client_id, client_secret
        self._token = None

    def token(self) -> str:
        if not self._token:
            d = _request("POST", "https://api.snov.io/v1/oauth/access_token", (self.secret,),
                         data={"grant_type": "client_credentials", "client_id": self.cid, "client_secret": self.secret})
            self._token = d.get("access_token")
            if not self._token:
                raise ProviderError("Snov.io did not return an access token", quota=True)
        return self._token

    def account(self) -> Dict[str, Any]:
        d = _request("GET", "https://api.snov.io/v1/get-balance", (self.secret,), params={"access_token": self.token()})
        return {"balance": (d.get("data") or {}).get("balance")}

    def find(self, job, domain: Optional[str]) -> (Optional[str], List[Recruiter]):
        if not domain:
            return None, []  # Snov domain search needs the company domain
        tok = self.token()
        d = _request("POST", "https://api.snov.io/v2/domain-emails-with-info", (self.secret, tok),
                     data={"access_token": tok, "domain": domain, "type": "personal", "limit": 50})
        rows = d.get("emails") or d.get("data") or []
        out = []
        for e in rows:
            email = (e.get("email") or "").lower()
            pos = e.get("position") or ""
            if not email or not HR_POSITION.search(pos) or email.split("@")[-1] in FREE_MAIL:
                continue
            st = (e.get("status") or e.get("emailStatus") or "").lower()
            out.append(Recruiter(
                email=email, name=" ".join(x for x in [e.get("firstName"), e.get("lastName")] if x) or None,
                designation=pos, profile_url=e.get("sourcePage") if "linkedin.com" in (e.get("sourcePage") or "") else None,
                source_url=e.get("sourcePage") or "https://snov.io", provider="snov", company_domain=domain,
                verification_status="verified" if st in ("valid", "verified") else "domain_match",
                verification_detail=f"snov status: {st or 'unknown'}", relevance=_relevance(pos, job),
                notes="Company recruiter from Snov.io. Not necessarily the person who posted this job."))
        return domain, out

    def verify(self, email):
        raise ProviderError("Snov verification is asynchronous; not used inline")


def configured_providers() -> List[Any]:
    s = get_settings()
    out = []
    if s.hunter_api_key:
        out.append(Hunter(s.hunter_api_key))
    if s.apollo_api_key:
        out.append(Apollo(s.apollo_api_key))
    if s.snov_client_id and s.snov_client_secret:
        out.append(Snov(s.snov_client_id, s.snov_client_secret))
    return out


# ---------------------------------------------------------------- integration status
def record_status(db, name: str, ok: bool, error: Optional[str] = None, quota: Optional[dict] = None) -> None:
    st = settings_store.get(db, "_integration_status") or {}
    cur = st.get(name) or {}
    now = datetime.utcnow().isoformat()
    if ok:
        cur.update({"last_ok": now, "last_error": None})
    else:
        cur.update({"last_error": (error or "")[:300], "last_error_at": now})
    if quota:
        cur["quota"] = quota
    st[name] = cur
    settings_store.set_value(db, "_integration_status", st)


# ---------------------------------------------------------------- agent
class RecruiterAgent:
    def __init__(self, db, log: Callable[[str, str], None] = lambda m, lvl="INFO": None, providers=None):
        self.db = db
        self.log = log
        self.providers = configured_providers() if providers is None else providers
        self.disabled: Dict[str, str] = {}
        cfg = settings_store.get(db, "contacts") or {}
        self.cache_days = int(cfg.get("cache_days") or 30)

    def _verifier(self):
        return next((p for p in self.providers if p.name == "hunter" and "hunter" not in self.disabled), None)

    def verify(self, r: Recruiter) -> Recruiter:
        if r.verification_status == "verified":
            return r
        v = self._verifier()
        if not v:
            r.verification_detail = r.verification_detail or "not verified (no verification provider configured)"
            return r
        try:
            status, detail = v.verify(r.email)
            record_status(self.db, "hunter", True)
        except ProviderError as exc:
            if exc.quota:
                self.disabled["hunter"] = str(exc)
            record_status(self.db, "hunter", False, str(exc))
            return r
        r.verification_detail = detail
        r.verification_status = status
        return r

    def discover(self, job) -> List[Recruiter]:
        found: List[Recruiter] = []
        # 1) Addresses published in the job / post text itself.
        hint = company_domain_hint(job.job_url, job.apply_url)
        for c in extract_contacts(job.description or "", job.job_url, job.company, hint, check_mx=True,
                                  allow_free_mail=job.source == "linkedin_post"):
            if c.verification_status == "invalid_domain":
                continue
            found.append(Recruiter(email=c.email, name=c.name, designation=c.designation, profile_url=c.profile_url,
                                   source_url=c.source_url, provider="pasted_post" if job.source == "linkedin_post" else "posting",
                                   company_domain=c.email.split("@")[-1], verification_status="domain_match"
                                   if c.verification_status in ("verified", "domain_match") else "unverified",
                                   verification_detail="published in the posting", relevance=60, notes=c.notes))
        # 2) Authorized providers, with cache and fallback.
        if not found:
            found = self._from_providers(job)
        # 3) Verify mailboxes (free-mail addresses from a recruiter's own post stay unverified: review manually).
        out = []
        for r in found:
            if r.email.split("@")[-1] not in FREE_MAIL:
                r = self.verify(r)
            if r.verification_status != "invalid":
                out.append(r)
        out.sort(key=lambda r: (r.verification_status != "verified", -r.relevance, -(r.confidence or 0)))
        return out[:3]

    def _from_providers(self, job) -> List[Recruiter]:
        key = job.company.strip().lower()
        cache = settings_store.get(self.db, "_recruiter_cache") or {}
        hit = cache.get(key)
        if hit and datetime.fromisoformat(hit["at"]) > datetime.utcnow() - timedelta(days=self.cache_days):
            return [Recruiter(**r) for r in hit["contacts"]]
        domain = None
        tried = []
        for p in self.providers:
            if p.name in self.disabled:
                continue
            tried.append(p.name)
            try:
                domain, got = p.find(job, domain)
                record_status(self.db, p.name, True)
            except ProviderError as exc:
                record_status(self.db, p.name, False, str(exc))
                self.log(f"{p.name} lookup for {job.company} failed: {exc}", "WARNING")
                if exc.quota:
                    self.disabled[p.name] = str(exc)
                    self.log(f"{p.name} disabled for this run (quota/auth). Falling back to the next provider.", "WARNING")
                continue
            if got:
                cache[key] = {"at": datetime.utcnow().isoformat(), "contacts": [asdict(r) for r in got]}
                settings_store.set_value(self.db, "_recruiter_cache", cache)
                return got
        if tried and not self.disabled.keys() >= set(tried):
            # Remember "nothing found" too, so we don't spend credits on the same company every hour.
            cache[key] = {"at": datetime.utcnow().isoformat(), "contacts": []}
            settings_store.set_value(self.db, "_recruiter_cache", cache)
        return []
