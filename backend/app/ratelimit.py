"""Simple in-memory sliding-window rate limiter (single-process personal deployment)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import get_settings


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/"):
            s = get_settings()
            ip = request.client.host if request.client else "unknown"
            is_login = path.endswith("/auth/login")
            limit = s.login_rate_limit_per_minute if is_login else s.rate_limit_per_minute
            if not limiter.allow(f"{'login' if is_login else 'api'}:{ip}", limit):
                return JSONResponse({"detail": "Rate limit exceeded. Try again shortly."}, status_code=429)
        return await call_next(request)
