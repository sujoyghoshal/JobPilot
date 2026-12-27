"""Common types and a polite HTTP client for job source adapters.

Rules every adapter follows:
  * Only public, documented endpoints, or pages that robots.txt allows.
  * Never bypass CAPTCHA, login walls or rate limits. HTTP 401/403/429 stops that source for the run.
  * Missing data stays None: adapters never fill in guesses."""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib import robotparser
from urllib.parse import urlsplit

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from ..config import get_settings


class SourceBlocked(Exception):
    """The source refused us (auth, CAPTCHA, rate limit). Do not retry in this run."""


@dataclass
class RawJob:
    source: str
    external_id: str
    company: str
    title: str
    job_url: str
    location: Optional[str] = None
    employment_type: Optional[str] = None
    description: str = ""
    description_complete: bool = True
    posted_at: Optional[datetime] = None
    posted_at_source: str = "unknown"  # published | updated | alert_received | unknown
    apply_url: Optional[str] = None
    salary_text: Optional[str] = None
    salary_min_lpa: Optional[float] = None
    salary_max_lpa: Optional[float] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, SourceBlocked):
        return False
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return isinstance(exc, (httpx.TransportError, httpx.TimeoutException))


class PoliteClient:
    """httpx wrapper: per-host minimum delay, retries on transient errors, robots.txt."""

    def __init__(self, min_interval: float = 1.0, timeout: float = 30.0):
        self.min_interval = min_interval
        self._last: Dict[str, float] = {}
        self._robots: Dict[str, robotparser.RobotFileParser] = {}
        self._lock = threading.Lock()
        self.client = httpx.Client(timeout=timeout, follow_redirects=True,
                                   headers={"User-Agent": get_settings().http_user_agent,
                                            "Accept": "application/json, text/html;q=0.9"})

    def _throttle(self, host: str) -> None:
        with self._lock:
            wait = self.min_interval - (time.monotonic() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()

    def allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                r = self.client.get(base + "/robots.txt", timeout=10)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])
            self._robots[base] = rp
        return self._robots[base].can_fetch(get_settings().http_user_agent, url)

    @retry(retry=retry_if_exception(_retryable), stop=stop_after_attempt(3),
           wait=wait_exponential(multiplier=1, min=2, max=20), reraise=True)
    def get(self, url: str, check_robots: bool = False, **kwargs) -> httpx.Response:
        if check_robots and not self.allowed_by_robots(url):
            raise SourceBlocked(f"robots.txt disallows {url}")
        self._throttle(urlsplit(url).netloc)
        r = self.client.get(url, **kwargs)
        if r.status_code in (401, 403, 429):
            raise SourceBlocked(f"{url} returned HTTP {r.status_code}; skipping source for this run")
        r.raise_for_status()
        return r

    def close(self) -> None:
        self.client.close()


class SourceAdapter:
    name = "base"

    def __init__(self, client: PoliteClient):
        self.http = client
        self.warnings: List[str] = []

    def board_missing(self, board: str, exc: Exception) -> bool:
        """Record a 404 for one board/company so the rest of the source keeps going."""
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
            self.warnings.append(f"{self.name}: board '{board}' not found (check the token in Settings)")
            return True
        return False

    def fetch(self) -> List[RawJob]:  # pragma: no cover - interface
        raise NotImplementedError


def parse_iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, (int, float)):
        ts = value / 1000 if value > 1e11 else value
        return datetime.utcfromtimestamp(ts)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo:
            from datetime import timezone
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None
