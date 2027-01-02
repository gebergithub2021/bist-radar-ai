"""Process-wide request policy for low-volume public KAP access."""

import logging
import math
from collections import OrderedDict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic, sleep

import requests

logger = logging.getLogger(__name__)

MIN_INTERVAL = 2.0
COOLDOWN = 600.0
DISCLOSURE_TTL = 900.0
MEMBER_TTL = 86400.0
MAX_CACHE_BYTES = 32 * 1024 * 1024
MAX_CACHE_ENTRIES = 128


class KapRequestPolicy:
    """Serialize upstream calls, reuse fresh responses and respect backoff."""

    def __init__(self, *, clock=monotonic, sleeper=sleep):
        self._clock = clock
        self._sleep = sleeper
        self._lock = Lock()
        self._next_request = 0.0
        self._blocked_until = 0.0
        self._cache = OrderedDict()
        self._cache_bytes = 0

    def _retry_after(self, value: str | None) -> float:
        if not value:
            return COOLDOWN
        try:
            seconds = float(value)
        except (ValueError, OverflowError):
            try:
                seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                return COOLDOWN
        return max(COOLDOWN, seconds) if math.isfinite(seconds) else COOLDOWN

    def _remove(self, key):
        _, _, size = self._cache.pop(key)
        self._cache_bytes -= size

    def request(self, key, ttl: float, send):
        """Reuse only HTTP 200 responses; never retry an upstream error."""
        with self._lock:
            now = self._clock()
            for existing in list(self._cache):
                if self._cache[existing][0] <= now:
                    self._remove(existing)

            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key][1]

            if now < self._blocked_until:
                raise RuntimeError("KAP rate limit cooldown is active.")

            delay = self._next_request - now
            if delay > 0:
                self._sleep(delay)

            self._next_request = self._clock() + MIN_INTERVAL

            try:
                response = send()
            except requests.RequestException as exc:
                self._blocked_until = self._clock() + COOLDOWN
                logger.warning("KAP transport failure: type=%s", type(exc).__name__)
                raise RuntimeError("KAP transport unavailable.") from exc

            if response.status_code in (403, 429) or 500 <= response.status_code <= 599:
                cooldown = self._retry_after(response.headers.get("Retry-After"))
                self._blocked_until = self._clock() + cooldown
                logger.warning("KAP access suspended: status=%s", response.status_code)
                raise RuntimeError("KAP rate limit or access cooldown is active.")

            if response.status_code != 200:
                logger.warning("KAP request failed: status=%s", response.status_code)
                raise RuntimeError("KAP HTTP request failed.")

            size = len(response.content)
            if ttl > 0 and size <= MAX_CACHE_BYTES:
                while self._cache and (
                    len(self._cache) >= MAX_CACHE_ENTRIES
                    or self._cache_bytes + size > MAX_CACHE_BYTES
                ):
                    self._remove(next(iter(self._cache)))
                self._cache[key] = (self._clock() + ttl, response, size)
                self._cache_bytes += size

            return response


# Shared by disclosure POSTs and financial GETs in one server process.
kap_request_policy = KapRequestPolicy()


class KapCachedSession(requests.Session):
    """Public, unauthenticated KAP GETs used by the API financial provider."""

    def get(self, url, **kwargs):
        ttl = MEMBER_TTL if url == "https://www.kap.org.tr/tr/bist-sirketler" else DISCLOSURE_TTL
        kwargs["timeout"] = 10
        kwargs["allow_redirects"] = False
        # This session is dedicated to public KAP endpoints. Never cache
        # personalized or credential-bearing requests.
        return kap_request_policy.request(
            ("GET", url), ttl, lambda: super(KapCachedSession, self).get(url, **kwargs)
        )
