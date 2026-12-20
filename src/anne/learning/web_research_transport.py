"""Bounded transport policies for public-web research.

These primitives describe cache, retry, and backoff decisions without deciding
whether retrieved content is true, fresh, independent, or authoritative.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
import urllib.parse
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class CacheDisposition(StrEnum):
    """Whether a cached response may be reused."""

    MISS = "miss"
    HIT = "hit"
    EXPIRED = "expired"


class RetryDisposition(StrEnum):
    """Whether a failed retrieval may be attempted again."""

    RETRY = "retry"
    STOP = "stop"


@dataclass(frozen=True)
class CachePolicy:
    """Explicit bounded cache policy."""

    ttl_seconds: float = 60.0
    max_entries: int = 64

    def __post_init__(self) -> None:
        if self.ttl_seconds < 0:
            raise ValueError("ttl_seconds must be non-negative")
        if self.max_entries < 1:
            raise ValueError("max_entries must be positive")


@dataclass(frozen=True)
class RetryPolicy:
    """Explicit bounded retry/backoff policy."""

    max_attempts: int = 3
    initial_delay_seconds: float = 0.5
    max_delay_seconds: float = 4.0
    backoff_multiplier: float = 2.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if self.initial_delay_seconds < 0:
            raise ValueError("initial_delay_seconds must be non-negative")
        if self.max_delay_seconds < self.initial_delay_seconds:
            raise ValueError("max_delay_seconds must cover initial delay")
        if self.backoff_multiplier < 1:
            raise ValueError("backoff_multiplier must be at least 1")

    def delay_for_retry(self, attempt: int) -> float:
        """Return bounded delay before the next attempt."""
        if attempt < 1:
            raise ValueError("attempt must be positive")
        delay = self.initial_delay_seconds * (
            self.backoff_multiplier ** (attempt - 1)
        )
        return min(self.max_delay_seconds, delay)

    def disposition(self, attempt: int) -> RetryDisposition:
        """Return whether another attempt remains within the policy."""
        if attempt < 1:
            raise ValueError("attempt must be positive")
        return (
            RetryDisposition.RETRY
            if attempt < self.max_attempts
            else RetryDisposition.STOP
        )

    def as_dict(self) -> dict[str, float | int]:
        return {
            "max_attempts": self.max_attempts,
            "initial_delay_seconds": self.initial_delay_seconds,
            "max_delay_seconds": self.max_delay_seconds,
            "backoff_multiplier": self.backoff_multiplier,
        }


@dataclass(frozen=True)
class CacheDecision:
    """Observable cache decision; it carries no factual authority."""

    disposition: CacheDisposition
    age_seconds: float | None
    policy: CachePolicy

    def as_dict(self) -> dict[str, object]:
        return {
            "disposition": self.disposition.value,
            "age_seconds": self.age_seconds,
            "ttl_seconds": self.policy.ttl_seconds,
            "max_entries": self.policy.max_entries,
        }


@dataclass(frozen=True)
class TransportResult:
    """Retrieved payload plus bounded transport metadata."""

    content: str
    retrieved_at: str
    attempts: int
    cache: CacheDecision

    def as_dict(self) -> dict[str, object]:
        return {
            "retrieved_at": self.retrieved_at,
            "attempts": self.attempts,
            "cache": self.cache.as_dict(),
        }


@dataclass(frozen=True)
class _CacheEntry:
    content: str
    retrieved_at: datetime


class WebResearchTransport:
    """Bounded, provider-independent retrieval adapter."""

    def __init__(
        self,
        *,
        fetcher: Callable[[str], str] | None = None,
        cache_policy: CachePolicy | None = None,
        retry_policy: RetryPolicy | None = None,
        clock: Callable[[], datetime] | None = None,
        sleeper: Callable[[float], None] | None = None,
        timeout_seconds: float = 8.0,
        max_response_bytes: int = 2 * 1024 * 1024,
        max_redirects: int = 3,
        max_url_chars: int = 8192,
    ) -> None:
        self._uses_default_fetcher = fetcher is None
        self.fetcher = fetcher or self._default_fetcher
        self.cache_policy = cache_policy or CachePolicy()
        self.retry_policy = retry_policy or RetryPolicy()
        self.clock = clock or (lambda: datetime.now(UTC))
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive")
        if max_redirects < 0:
            raise ValueError("max_redirects must be non-negative")
        if max_url_chars < 1:
            raise ValueError("max_url_chars must be positive")
        self.sleeper = sleeper or time.sleep
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.max_redirects = max_redirects
        self.max_url_chars = max_url_chars
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()

    @staticmethod
    def _resolve_public_addresses(host: str, port: int) -> list[str]:
        """Resolve a host and reject every non-public destination address."""
        try:
            literal = ipaddress.ip_address(host)
            addresses = [literal]
        except ValueError:
            try:
                records = socket.getaddrinfo(
                    host, port, type=socket.SOCK_STREAM
                )
            except socket.gaierror as exc:
                raise OSError(f"DNS resolution failed for {host}") from exc
            addresses = []
            for record in records:
                raw_address = str(record[4][0]).split("%", 1)[0]
                try:
                    address = ipaddress.ip_address(raw_address)
                except ValueError as exc:
                    raise OSError("DNS returned an invalid IP address") from exc
                if address not in addresses:
                    addresses.append(address)

        if not addresses:
            raise OSError(f"no addresses found for {host}")
        if any(not address.is_global for address in addresses):
            raise ValueError("web research destination must resolve only to public IPs")
        return [address.compressed for address in addresses]

    @staticmethod
    def _validated_url(url: str) -> tuple[str, str, int, str]:
        """Validate URL syntax and restrict outbound requests to standard web ports."""
        try:
            parsed = urllib.parse.urlsplit(url)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("invalid web research URL") from exc
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"}:
            raise ValueError("web research supports only HTTP and HTTPS")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("web research URLs must not contain credentials")
        if not parsed.hostname:
            raise ValueError("web research URL must include a hostname")
        host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        default_port = 443 if scheme == "https" else 80
        actual_port = default_port if port is None else port
        if actual_port != default_port:
            raise ValueError("web research permits only standard HTTP(S) ports")
        target = urllib.parse.urlunsplit(
            ("", "", parsed.path or "/", parsed.query, "")
        )
        return scheme, host, actual_port, target

    def _open_pinned(
        self,
        scheme: str,
        host: str,
        address: str,
        port: int,
        timeout_seconds: float,
    ) -> http.client.HTTPConnection:
        """Open a pinned-IP connection while retaining the TLS server name."""
        if scheme == "https":
            class PinnedHTTPSConnection(http.client.HTTPSConnection):
                def __init__(
                    self,
                    hostname: str,
                    destination_ip: str,
                    destination_port: int,
                    timeout: float,
                ) -> None:
                    context = ssl.create_default_context()
                    super().__init__(
                        host=hostname,
                        port=destination_port,
                        timeout=timeout,
                        context=context,
                    )
                    self.destination_ip = destination_ip
                    self.ssl_context = context

                def connect(self) -> None:
                    sock = socket.create_connection(
                        (self.destination_ip, self.port), self.timeout
                    )
                    self.sock = self.ssl_context.wrap_socket(
                        sock, server_hostname=self.host
                    )

            return PinnedHTTPSConnection(host, address, port, timeout_seconds)

        class PinnedHTTPConnection(http.client.HTTPConnection):
            def __init__(
                self,
                hostname: str,
                destination_ip: str,
                destination_port: int,
                timeout: float,
            ) -> None:
                super().__init__(host=hostname, port=destination_port, timeout=timeout)
                self.destination_ip = destination_ip

            def connect(self) -> None:
                self.sock = socket.create_connection(
                    (self.destination_ip, self.port), self.timeout
                )

        return PinnedHTTPConnection(host, address, port, timeout_seconds)

    def _default_fetcher(self, url: str, *, deadline: float | None = None) -> str:
        """Fetch public HTTP(S) content with DNS pinning and strict byte limits."""
        if len(url) > self.max_url_chars:
            raise ValueError("web research URL exceeds configured character limit")
        current_url = url
        deadline = deadline if deadline is not None else time.monotonic() + self.timeout_seconds
        for redirect_count in range(self.max_redirects + 1):
            scheme, host, port, target = self._validated_url(current_url)
            addresses = self._resolve_public_addresses(host, port)
            connection: http.client.HTTPConnection | None = None
            last_error: OSError | None = None
            response: http.client.HTTPResponse | None = None
            for address in addresses:
                try:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("web research total timeout exceeded")
                    connection = self._open_pinned(
                        scheme, host, address, port, remaining
                    )
                    connection.request(
                        "GET",
                        target,
                        headers={
                            "User-Agent": "ANNE-AI/0.3 (+generic-public-web-research)",
                            "Accept": "text/html,application/json,application/xhtml+xml,"
                            "application/xml,text/plain;q=0.9,*/*;q=0.1",
                            "Accept-Encoding": "identity",
                            "Connection": "close",
                        },
                    )
                    response = connection.getresponse()
                    break
                except OSError as exc:
                    last_error = exc
                    if connection is not None:
                        connection.close()
                    connection = None
            if response is None or connection is None:
                raise last_error or OSError("unable to connect to public destination")

            try:
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise OSError("redirect response did not include Location")
                    if redirect_count >= self.max_redirects:
                        raise OSError("web research redirect limit exceeded")
                    current_url = urllib.parse.urljoin(current_url, location)
                    continue
                if response.status < 200 or response.status >= 300:
                    raise OSError(f"web research returned HTTP {response.status}")

                content_type = response.getheader("Content-Type", "")
                media_type = content_type.split(";", 1)[0].strip().lower()
                allowed_types = {
                    "application/json",
                    "application/xhtml+xml",
                    "application/xml",
                    "application/rss+xml",
                    "application/atom+xml",
                    "application/problem+json",
                    "application/ld+json",
                    "text/xml",
                    "text/plain",
                }
                if media_type and not (
                    media_type.startswith("text/") or media_type in allowed_types
                ):
                    raise ValueError(f"unsupported web response content type: {media_type}")
                content_encoding = response.getheader("Content-Encoding", "identity")
                if content_encoding.lower() not in {"", "identity"}:
                    raise ValueError("compressed web responses are not accepted")

                content_length = response.getheader("Content-Length")
                if content_length:
                    try:
                        declared_length = int(content_length)
                    except ValueError as exc:
                        raise ValueError("invalid Content-Length header") from exc
                    if declared_length < 0 or declared_length > self.max_response_bytes:
                        raise ValueError("web response exceeds configured byte limit")

                chunks: list[bytes] = []
                total = 0
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("web research total timeout exceeded")
                    if connection.sock is not None:
                        connection.sock.settimeout(remaining)
                    chunk = response.read(
                        min(64 * 1024, self.max_response_bytes + 1 - total)
                    )
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_response_bytes:
                        raise ValueError("web response exceeds configured byte limit")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                charset = response.headers.get_content_charset() or "utf-8"
                try:
                    return raw.decode(charset, errors="replace")
                except LookupError:
                    return raw.decode("utf-8", errors="replace")
            finally:
                connection.close()

        raise OSError("web research redirect limit exceeded")

    def _cache_decision(
        self, entry: _CacheEntry | None, now: datetime
    ) -> CacheDecision:
        if entry is None:
            return CacheDecision(CacheDisposition.MISS, None, self.cache_policy)
        age = (now - entry.retrieved_at).total_seconds()
        if age < self.cache_policy.ttl_seconds:
            return CacheDecision(CacheDisposition.HIT, age, self.cache_policy)
        return CacheDecision(CacheDisposition.EXPIRED, age, self.cache_policy)

    def _store(self, url: str, content: str, retrieved_at: datetime) -> None:
        self._cache[url] = _CacheEntry(content, retrieved_at)
        self._cache.move_to_end(url)
        while len(self._cache) > self.cache_policy.max_entries:
            self._cache.popitem(last=False)

    def fetch(self, url: str) -> TransportResult:
        """Fetch a URL with bounded cache reuse and retry behavior."""
        if not url.strip():
            raise ValueError("url must not be empty")
        if len(url) > self.max_url_chars:
            raise ValueError("web research URL exceeds configured character limit")

        now = self.clock()
        entry = self._cache.get(url)
        decision = self._cache_decision(entry, now)
        if entry is not None and decision.disposition is CacheDisposition.HIT:
            self._cache.move_to_end(url)
            return TransportResult(
                content=entry.content,
                retrieved_at=entry.retrieved_at.isoformat(),
                attempts=0,
                cache=decision,
            )

        last_error: Exception | None = None
        deadline = time.monotonic() + self.timeout_seconds
        for attempt in range(1, self.retry_policy.max_attempts + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("web research total timeout exceeded") from last_error
            try:
                content = (
                    self._default_fetcher(url, deadline=deadline)
                    if self._uses_default_fetcher
                    else self.fetcher(url)
                )
                retrieved_at = self.clock()
                self._store(url, content, retrieved_at)
                return TransportResult(
                    content=content,
                    retrieved_at=retrieved_at.isoformat(),
                    attempts=attempt,
                    cache=decision,
                )
            except Exception as exc:
                last_error = exc
                if isinstance(exc, (ValueError, TypeError)) or (
                    self.retry_policy.disposition(attempt) is RetryDisposition.STOP
                ):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("web research total timeout exceeded") from exc
                self.sleeper(min(self.retry_policy.delay_for_retry(attempt), remaining))

        assert last_error is not None
        raise last_error


__all__ = [
    "CacheDecision",
    "CacheDisposition",
    "CachePolicy",
    "RetryDisposition",
    "RetryPolicy",
    "TransportResult",
    "WebResearchTransport",
]
