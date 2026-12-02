"""Shared provider plumbing: error taxonomy, bounded retries with backoff, hosted-inference policy."""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import TypeVar
from collections.abc import Callable

import httpx

logger = logging.getLogger("RepoReader.providers")

T = TypeVar("T")


class ProviderError(Exception):
    """A model-provider failure. `kind` drives retry/fallback decisions; `message` is safe to show users."""

    RETRYABLE = {"rate_limited", "timeout", "unavailable", "network"}

    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        return self.kind in self.RETRYABLE


class HostedInferenceBlocked(ProviderError):
    def __init__(self, what: str, url: str):
        super().__init__(
            "policy",
            f"{what} at {url} is a hosted service, but ALLOW_HOSTED_INFERENCE is false. "
            "Repository code is never sent to hosted providers unless this is explicitly enabled.",
        )


def enforce_hosted_policy(allowed: bool, hosted: bool, what: str, url: str) -> None:
    if hosted and not allowed:
        raise HostedInferenceBlocked(what, url)


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    value = resp.headers.get("retry-after")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def classify_http_error(resp: httpx.Response, provider: str) -> ProviderError:
    status = resp.status_code
    if status in (401, 403):
        return ProviderError("auth", f"{provider} rejected the API key (HTTP {status}). Check NVIDIA_API_KEY.", status)
    if status in (404, 410):
        return ProviderError("not_found", f"{provider}: model or endpoint not available (HTTP {status}).", status)
    if status == 429:
        return ProviderError("rate_limited", f"{provider} rate limit reached. Try again shortly.", status,
                             _retry_after_seconds(resp))
    if status == 422 and "content safety" in resp.text.lower():
        # NVIDIA hosted endpoints screen inputs and reject the whole request; observed on ordinary source code.
        return ProviderError("content_filtered", f"{provider} rejected the input (content safety screening).", status)
    if status in (400, 413, 422):
        # Do not echo the provider body verbatim: it can include the request (i.e. repository code).
        return ProviderError("bad_request", f"{provider} rejected the request (HTTP {status}).", status)
    if status >= 500:
        return ProviderError("unavailable", f"{provider} is temporarily unavailable (HTTP {status}).", status)
    return ProviderError("unknown", f"{provider} returned HTTP {status}.", status)


def classify_exception(exc: Exception, provider: str) -> ProviderError:
    if isinstance(exc, ProviderError):
        return exc
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError("timeout", f"{provider} timed out.")
    if isinstance(exc, (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)):
        return ProviderError("network", f"Could not reach {provider} (network error).")
    return ProviderError("unknown", f"{provider} call failed ({type(exc).__name__}).")


@dataclass
class RetryPolicy:
    max_attempts: int = 3            # total attempts, never unbounded
    base_delay_s: float = 0.8
    max_delay_s: float = 8.0
    max_retry_after_s: float = 20.0  # honour Retry-After, but never wait longer than this

    def delay(self, attempt: int, err: ProviderError) -> float:
        if err.retry_after is not None:
            return min(err.retry_after, self.max_retry_after_s)
        backoff = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
        return backoff * (0.5 + random.random() / 2)  # noqa: S311 - jitter, not crypto


def with_retries(fn: Callable[[], T], provider: str, policy: RetryPolicy,
                 sleep: Callable[[float], None] | None = None) -> T:
    """Run fn with bounded retries for transient failures (429/5xx/timeout/network)."""
    last: ProviderError | None = None
    for attempt in range(1, policy.max_attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classified below
            err = classify_exception(exc, provider)
            last = err
            if not err.retryable or attempt == policy.max_attempts:
                raise err from exc
            wait = policy.delay(attempt, err)
            logger.warning("%s: %s (attempt %d/%d), retrying in %.1fs", provider, err.kind, attempt,
                           policy.max_attempts, wait)
            (sleep or time.sleep)(wait)
    assert last is not None
    raise last


class CircuitBreaker:
    """Skip a provider for `cooldown_s` after `threshold` consecutive failures, so a dead endpoint does not
    add its full timeout to every request while the fallback is serving."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self.clock = clock
        self.failures = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if self.clock() - self.opened_at >= self.cooldown_s:
            self.opened_at = None      # half-open: let one request through
            self.failures = self.threshold - 1
            return True
        return False

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = self.clock()


_NATIVE_PKGS = ("sklearn", "scipy")  # where a blocked .pyd leaves partially-imported packages


def _is_native_load_block(exc: BaseException) -> bool:
    text = str(exc)
    return isinstance(exc, (ImportError, OSError)) and (
        "Application Control" in text or "DLL load failed" in text or "WinError 4551" in text)


def load_native_model(fn: Callable[[], T], what: str, attempts: int = 4) -> T:
    """Load a local model whose import chain pulls in native extensions (torch, sklearn, ...).

    Windows Smart App Control blocks an unsigned .pyd/.dll the first time it is loaded ("An Application
    Control policy has blocked this file") and allows it once its cloud check finishes. A failed import
    can leave half-initialised packages behind, so between attempts those are purged and the load retried
    instead of failing the whole indexing job. A block that persists becomes a user-readable ProviderError.
    """
    import sys

    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except (ImportError, OSError) as exc:
            if not _is_native_load_block(exc):
                raise
            logger.warning("%s: native library blocked while loading (attempt %d/%d): %s",
                           what, attempt, attempts, str(exc).splitlines()[0][:200])
            if attempt == attempts:
                raise ProviderError(
                    "unavailable",
                    f"Could not load the local {what}: Windows blocked a native library ({type(exc).__name__}). "
                    "This usually clears after Windows finishes checking the file - retry in a minute.",
                ) from exc
            for name in [m for m in sys.modules if m.split(".")[0] in _NATIVE_PKGS]:
                sys.modules.pop(name, None)
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")
