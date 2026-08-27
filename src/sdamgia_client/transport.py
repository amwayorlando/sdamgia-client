"""Thread-safe rate limiter + HTTP transport with retry/backoff.

The transport is deliberately shared (one budget) and thread-safe so
parallel crawls stay polite to sdamgia."""

from __future__ import annotations

import logging
import threading
import time

import httpx

logger = logging.getLogger("sdamgia_client")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "sdamgia-client/0.1.0"
)
DEFAULT_TIMEOUT = 25.0
DEFAULT_RETRIES = 3


class SdamgiaError(Exception):
    """Transport / parse-level failure."""


class RateLimiter:
    """Min-interval rate limiter. Thread-safe so parallel workers share one
    polite budget."""

    def __init__(self, rps: float) -> None:
        self.min_interval = 1.0 / rps if rps > 0 else 0.0
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delta = self._last + self.min_interval - now
            if delta > 0:
                time.sleep(delta)
            self._last = time.monotonic()


class SyncTransport:
    """Rate-limited httpx client with retry/backoff.

    - 429 honors Retry-After, then exponential backoff
    - 5xx retried with backoff
    - timeouts / connection errors retried with backoff
    - a dead gateway fails fast (~10-30s) instead of hanging forever
    """

    def __init__(
        self,
        rps: float = 2.5,
        retries: int = DEFAULT_RETRIES,
        timeout: float = DEFAULT_TIMEOUT,
        user_agent: str = DEFAULT_USER_AGENT,
        proxy: str | None = None,
    ) -> None:
        self._limiter = RateLimiter(rps)
        self._retries = retries
        kwargs = {}
        if proxy:
            kwargs["proxy"] = proxy
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            },
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            **kwargs,
        )

    def _backoff(self, attempt: int) -> float:
        return min(2**attempt * 0.5, 30.0)

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(self._retries):
            self._limiter.wait()
            try:
                r = self._client.get(url, params=params)
                if r.status_code == 429:
                    ra = r.headers.get("Retry-After")
                    secs = int(ra) if ra and ra.isdigit() else self._backoff(attempt)
                    if attempt < self._retries - 1:
                        time.sleep(secs)
                        continue
                    raise SdamgiaError(
                        f"rate limited after {self._retries} tries: {url}")
                if r.status_code >= 500:
                    if attempt < self._retries - 1:
                        time.sleep(self._backoff(attempt))
                        continue
                r.raise_for_status()
                return r
            except httpx.HTTPStatusError as e:
                raise SdamgiaError(f"HTTP {e.response.status_code}: {url}") from e
            except (httpx.TimeoutException, httpx.RequestError) as e:
                last = e
                if attempt < self._retries - 1:
                    time.sleep(self._backoff(attempt))
                    continue
        raise SdamgiaError(f"request failed after {self._retries} tries: {last}")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SyncTransport":
        return self

    def __exit__(self, *args) -> None:
        self.close()
