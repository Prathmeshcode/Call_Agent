"""
middleware.py — Production Middleware

Three layers of protection wired into main_live.py:

1. RateLimiter
   - Per-IP sliding-window rate limiting for HTTP endpoints
   - Per-phone-number call rate limiting (prevent call flooding)
   - Configurable limits via env vars
   - Returns HTTP 429 with Retry-After header

2. CircuitBreaker
   - Wraps OpenAI and DB calls
   - States: CLOSED (normal) → OPEN (failing) → HALF-OPEN (testing)
   - Auto-recovers after a cooldown window
   - Prevents cascade failures when a dependency is down

3. RequestLogger middleware
   - Logs every HTTP request with method, path, status, latency
   - Skips health-check noise
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from enum import Enum
from typing import Callable, Dict, Deque

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# 1. RATE LIMITER
# ══════════════════════════════════════════════════════════════════════════════

class RateLimiter:
    """
    Sliding-window in-memory rate limiter.

    Two independent buckets:
      • HTTP requests   — keyed by client IP
      • Outbound calls  — keyed by destination phone number

    Usage:
        limiter = RateLimiter()

        # In an HTTP handler:
        ok, info = limiter.check_http(request)
        if not ok:
            return JSONResponse({"error": "Too many requests"}, 429,
                                headers={"Retry-After": str(info["retry_after"])})

        # Before making an outbound call:
        ok, info = limiter.check_call(to_number)
        if not ok:
            return JSONResponse({"error": "Call rate limit exceeded"}, 429)
    """

    def __init__(
        self,
        # HTTP: max requests per IP per window
        http_max:    int   = int(__import__("os").getenv("RATE_HTTP_MAX",    "60")),
        http_window: int   = int(__import__("os").getenv("RATE_HTTP_WINDOW", "60")),
        # Outbound calls: max calls per destination phone number per window
        call_max:    int   = int(__import__("os").getenv("RATE_CALL_MAX",    "3")),
        call_window: int   = int(__import__("os").getenv("RATE_CALL_WINDOW", "3600")),
    ):
        self._http_max    = http_max
        self._http_window = http_window
        self._call_max    = call_max
        self._call_window = call_window

        # {key: deque of timestamps}
        self._http_hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._call_hits: Dict[str, Deque[float]] = defaultdict(deque)

        logger.info(
            "RateLimiter: HTTP %d/%ds  |  Call %d/%ds",
            http_max, http_window, call_max, call_window,
        )

    # ── Internal sliding-window check ─────────────────────────────────────────

    def _check(
        self,
        store: Dict[str, Deque[float]],
        key: str,
        max_hits: int,
        window: int,
    ) -> tuple[bool, dict]:
        now = time.monotonic()
        dq  = store[key]

        # Evict timestamps outside the window
        while dq and dq[0] < now - window:
            dq.popleft()

        if len(dq) >= max_hits:
            oldest      = dq[0]
            retry_after = int(window - (now - oldest)) + 1
            return False, {
                "limit":       max_hits,
                "window":      window,
                "current":     len(dq),
                "retry_after": retry_after,
            }

        dq.append(now)
        return True, {
            "limit":     max_hits,
            "window":    window,
            "remaining": max_hits - len(dq),
        }

    # ── Public API ─────────────────────────────────────────────────────────────

    def check_http(self, request: Request) -> tuple[bool, dict]:
        """Check HTTP rate limit for the request's client IP."""
        ip = (
            request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or request.headers.get("x-real-ip", "")
            or (request.client.host if request.client else "unknown")
        )
        return self._check(self._http_hits, ip, self._http_max, self._http_window)

    def check_call(self, to_number: str) -> tuple[bool, dict]:
        """Check outbound call rate limit for a destination phone number."""
        return self._check(self._call_hits, to_number, self._call_max, self._call_window)

    def stats(self) -> dict:
        """Return current state (useful for /health endpoint)."""
        return {
            "http_tracked_ips":    len(self._http_hits),
            "call_tracked_numbers": len(self._call_hits),
            "http_limit":          f"{self._http_max}/{self._http_window}s",
            "call_limit":          f"{self._call_max}/{self._call_window}s",
        }


# ══════════════════════════════════════════════════════════════════════════════
# 2. CIRCUIT BREAKER
# ══════════════════════════════════════════════════════════════════════════════

class CBState(Enum):
    CLOSED    = "closed"      # Normal — requests pass through
    OPEN      = "open"        # Failing — requests rejected immediately
    HALF_OPEN = "half_open"   # Testing — one probe request allowed


class CircuitBreaker:
    """
    Standard circuit breaker wrapping an async callable.

    States
    ------
    CLOSED → normal operation; failures are counted.
    OPEN   → dependency is down; calls fail fast without executing.
             After `recovery_timeout` seconds, transitions to HALF_OPEN.
    HALF_OPEN → one probe call is allowed.
             If it succeeds → CLOSED.
             If it fails    → back to OPEN.

    Usage:
        cb = CircuitBreaker("openai", failure_threshold=5, recovery_timeout=60)

        result = await cb.call(my_async_fn, arg1, arg2)
        # Raises CircuitOpenError if the circuit is OPEN.

    Example with fallback:
        try:
            result = await cb.call(fetch_user, phone)
        except CircuitOpenError:
            result = {"error": "Service temporarily unavailable"}
    """

    def __init__(
        self,
        name:             str,
        failure_threshold: int   = int(__import__("os").getenv("CB_FAILURE_THRESHOLD", "5")),
        recovery_timeout:  float = float(__import__("os").getenv("CB_RECOVERY_TIMEOUT", "60")),
        success_threshold: int   = 2,   # probes needed to fully close after half-open
    ):
        self.name               = name
        self._failure_threshold = failure_threshold
        self._recovery_timeout  = recovery_timeout
        self._success_threshold = success_threshold

        self._state:          CBState = CBState.CLOSED
        self._failure_count:  int     = 0
        self._success_count:  int     = 0
        self._opened_at:      float   = 0.0
        self._lock:           asyncio.Lock = asyncio.Lock()

        logger.info(
            "CircuitBreaker[%s]: threshold=%d  recovery=%ds",
            name, failure_threshold, int(recovery_timeout),
        )

    # ── State transitions ──────────────────────────────────────────────────────

    def _trip(self) -> None:
        self._state       = CBState.OPEN
        self._opened_at   = time.monotonic()
        self._failure_count = 0
        logger.warning("🔴 CircuitBreaker[%s] OPENED", self.name)

    def _close(self) -> None:
        self._state         = CBState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        logger.info("🟢 CircuitBreaker[%s] CLOSED (recovered)", self.name)

    def _half_open(self) -> None:
        self._state         = CBState.HALF_OPEN
        self._success_count = 0
        logger.info("🟡 CircuitBreaker[%s] HALF-OPEN (probing)", self.name)

    # ── Main entry point ───────────────────────────────────────────────────────

    async def call(self, fn: Callable, *args, **kwargs):
        """
        Execute *fn* with circuit breaker protection.

        Raises:
            CircuitOpenError  if the circuit is currently OPEN
            (original exception) if the call itself fails
        """
        async with self._lock:
            if self._state == CBState.OPEN:
                elapsed = time.monotonic() - self._opened_at
                if elapsed >= self._recovery_timeout:
                    self._half_open()
                else:
                    raise CircuitOpenError(
                        self.name,
                        retry_in=int(self._recovery_timeout - elapsed),
                    )

        try:
            result = await fn(*args, **kwargs)
            async with self._lock:
                if self._state == CBState.HALF_OPEN:
                    self._success_count += 1
                    if self._success_count >= self._success_threshold:
                        self._close()
                elif self._state == CBState.CLOSED:
                    # Reset failure count on any success
                    self._failure_count = 0
            return result

        except CircuitOpenError:
            raise

        except Exception as exc:
            async with self._lock:
                self._failure_count += 1
                logger.warning(
                    "CircuitBreaker[%s] failure %d/%d: %s",
                    self.name, self._failure_count, self._failure_threshold, exc,
                )
                if self._failure_count >= self._failure_threshold:
                    self._trip()
                elif self._state == CBState.HALF_OPEN:
                    # Any failure in half-open → back to open
                    self._trip()
            raise

    async def record_success(self) -> None:
        """Manually record a successful invocation of the dependency."""
        async with self._lock:
            if self._state == CBState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self._success_threshold:
                    self._close()
            elif self._state == CBState.CLOSED:
                self._failure_count = 0

    async def record_failure(self, exc: Exception) -> None:
        """Manually record a failed invocation of the dependency."""
        async with self._lock:
            self._failure_count += 1
            logger.warning(
                "CircuitBreaker[%s] failure %d/%d: %s",
                self.name, self._failure_count, self._failure_threshold, exc,
            )
            if self._failure_count >= self._failure_threshold:
                self._trip()
            elif self._state == CBState.HALF_OPEN:
                self._trip()

    # ── Introspection ──────────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        return self._state.value

    def is_open(self) -> bool:
        return self._state == CBState.OPEN

    def stats(self) -> dict:
        return {
            "name":            self.name,
            "state":           self._state.value,
            "failure_count":   self._failure_count,
            "failure_threshold": self._failure_threshold,
            "opened_at":       self._opened_at or None,
            "recovery_timeout": self._recovery_timeout,
        }


class CircuitOpenError(Exception):
    """Raised when a call is rejected because the circuit is OPEN."""

    def __init__(self, name: str, retry_in: int = 60):
        self.name     = name
        self.retry_in = retry_in
        super().__init__(f"Circuit '{name}' is OPEN. Retry in {retry_in}s.")


# ══════════════════════════════════════════════════════════════════════════════
# 3. REQUEST LOGGER MIDDLEWARE
# ══════════════════════════════════════════════════════════════════════════════

class RequestLoggerMiddleware(BaseHTTPMiddleware):
    """
    Log every HTTP request: method, path, status, latency.

    Skips /health and /api/metrics to avoid log noise.
    """

    SKIP_PATHS = {"/health", "/api/metrics/summary", "/api/metrics/daily"}

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        t0       = time.monotonic()
        response = await call_next(request)
        elapsed  = int((time.monotonic() - t0) * 1000)

        logger.info(
            "%s %s → %d  (%dms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed,
        )
        return response


# ══════════════════════════════════════════════════════════════════════════════
# 4. RETRY HELPER  (for tool calls / HTTP requests)
# ══════════════════════════════════════════════════════════════════════════════

async def retry_async(
    fn:          Callable,
    *args,
    max_attempts: int   = 3,
    base_delay:   float = 0.5,   # seconds, doubles each retry
    exceptions:   tuple = (Exception,),
    label:        str   = "",
    **kwargs,
):
    """
    Retry an async callable with exponential back-off.

    Usage:
        result = await retry_async(
            fetch_user, "+1234567890",
            max_attempts=3, label="get_user_details"
        )
    """
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await fn(*args, **kwargs)
        except exceptions as exc:
            last_exc = exc
            if attempt == max_attempts:
                break
            delay = base_delay * (2 ** (attempt - 1))
            logger.warning(
                "retry_async[%s] attempt %d/%d failed (%s) — retrying in %.1fs",
                label or fn.__name__, attempt, max_attempts, exc, delay,
            )
            await asyncio.sleep(delay)

    logger.error(
        "retry_async[%s] all %d attempts failed: %s",
        label or fn.__name__, max_attempts, last_exc,
    )
    raise last_exc
