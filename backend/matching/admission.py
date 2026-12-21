"""Single-process rate limiting & bounded CPU inference admission control (Phase 4.15).

Thread-safe within one Django process for local development and single-worker pilot use.
NOT shared across multi-worker processes or multi-host deployments; production deployment
must replace this with shared external rate limiting/admission or set an approved policy.
"""
from __future__ import annotations

import ipaddress
import math
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Iterator

from django.conf import settings


class MatchingAdmissionError(RuntimeError):
    """Base error for rate-limit, capacity, or runtime-policy enforcement."""

    def __init__(
        self,
        failure_code: str,
        message: str,
        *,
        status_code: int,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.failure_code = failure_code
        self.status_code = status_code
        self.retry_after = retry_after


def ensure_single_process_limits_permitted() -> None:
    """Block unsafe production activation when only single-process in-memory throttling is active."""
    if not getattr(settings, "MATCHING_ALLOW_SINGLE_PROCESS_LIMITS", False):
        raise MatchingAdmissionError(
            "matching_unavailable",
            "Matching search requires shared multi-worker rate limiting before production activation.",
            status_code=503,
        )


def extract_client_ip(request) -> str:
    """Resolve client IP from REMOTE_ADDR without trusting arbitrary X-Forwarded-For headers."""
    meta = getattr(request, "META", {}) or {}
    trusted_proxies = int(getattr(settings, "MATCHING_TRUSTED_PROXY_COUNT", 0) or 0)
    if trusted_proxies > 0:
        xff = str(meta.get("HTTP_X_FORWARDED_FOR", "") or "")
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            idx = max(0, len(parts) - trusted_proxies)
            candidate = parts[idx]
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                pass
    remote = str(meta.get("REMOTE_ADDR", "") or "unknown").strip()
    return remote or "unknown"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed on account + IP."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def consume(
        self,
        *,
        user_id: int | str,
        client_ip: str,
        now: float | None = None,
    ) -> None:
        per_account = max(1, int(getattr(settings, "MATCHING_RATE_LIMIT_PER_ACCOUNT", 5)))
        per_ip = max(1, int(getattr(settings, "MATCHING_RATE_LIMIT_PER_IP", 20)))
        window = max(1, int(getattr(settings, "MATCHING_RATE_LIMIT_WINDOW_SECONDS", 60)))

        ts = time.monotonic() if now is None else float(now)
        cutoff = ts - float(window)
        acct_key = f"acct:{user_id}"
        ip_key = f"ip:{client_ip}"

        with self._lock:
            for key, limit in ((acct_key, per_account), (ip_key, per_ip)):
                bucket = self._buckets.get(key)
                if bucket is None:
                    bucket = deque()
                    self._buckets[key] = bucket
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) >= limit:
                    oldest = bucket[0]
                    retry_after = max(1, int(math.ceil(oldest + float(window) - ts)))
                    raise MatchingAdmissionError(
                        "search_rate_limited",
                        "Search rate limit exceeded. Please wait before trying again.",
                        status_code=429,
                        retry_after=retry_after,
                    )

            # Only consume both buckets once both checks pass.
            self._buckets[acct_key].append(ts)
            self._buckets[ip_key].append(ts)


class InferenceAdmissionGate:
    """Bounded CPU concurrency controller defaulting to immediate rejection (no deep queue)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._in_flight = 0

    def reset(self) -> None:
        with self._cond:
            self._in_flight = 0
            self._cond.notify_all()

    @property
    def in_flight_count(self) -> int:
        with self._cond:
            return self._in_flight

    @contextmanager
    def acquire(self) -> Iterator[None]:
        max_slots = max(1, int(getattr(settings, "MATCHING_MAX_CONCURRENT_INFERENCE", 1)))
        queue_timeout = float(getattr(settings, "MATCHING_INFERENCE_QUEUE_TIMEOUT_SECONDS", 0.0) or 0.0)
        deadline = time.monotonic() + max(0.0, queue_timeout)

        acquired = False
        with self._cond:
            while self._in_flight >= max_slots:
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    raise MatchingAdmissionError(
                        "inference_capacity_exceeded",
                        "The matching engine is currently busy. Please retry shortly.",
                        status_code=429,
                        retry_after=2,
                    )
                self._cond.wait(timeout=remaining)
            self._in_flight += 1
            acquired = True

        try:
            yield
        finally:
            if acquired:
                with self._cond:
                    self._in_flight = max(0, self._in_flight - 1)
                    self._cond.notify()


_RATE_LIMITER = SlidingWindowRateLimiter()
_ADMISSION_GATE = InferenceAdmissionGate()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _RATE_LIMITER


def get_admission_gate() -> InferenceAdmissionGate:
    return _ADMISSION_GATE


def reset_admission_state() -> None:
    """Reset in-memory single-process throttles and slots (for isolated tests only)."""
    _RATE_LIMITER.reset()
    _ADMISSION_GATE.reset()
