from anne.learning.web_research import WebResearcher
from anne.learning.web_research_transport import (
    CacheDecision,
    CacheDisposition,
    CachePolicy,
    RetryDisposition,
    RetryPolicy,
    WebResearchTransport,
)


def test_cache_policy_is_explicit_and_bounded() -> None:
    policy = CachePolicy(ttl_seconds=30.0, max_entries=10)
    decision = CacheDecision(CacheDisposition.HIT, 4.0, policy)

    assert decision.disposition is CacheDisposition.HIT
    assert decision.age_seconds == 4.0
    assert decision.as_dict() == {
        "disposition": "hit",
        "age_seconds": 4.0,
        "ttl_seconds": 30.0,
        "max_entries": 10,
    }


def test_cache_policy_rejects_invalid_bounds() -> None:
    for kwargs in (
        {"ttl_seconds": -1},
        {"max_entries": 0},
    ):
        try:
            CachePolicy(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid cache policy must fail closed")


def test_retry_policy_is_bounded_with_exponential_backoff() -> None:
    policy = RetryPolicy(
        max_attempts=4,
        initial_delay_seconds=0.5,
        max_delay_seconds=2.0,
        backoff_multiplier=2.0,
    )

    assert policy.disposition(1) is RetryDisposition.RETRY
    assert policy.disposition(3) is RetryDisposition.RETRY
    assert policy.disposition(4) is RetryDisposition.STOP
    assert policy.delay_for_retry(1) == 0.5
    assert policy.delay_for_retry(2) == 1.0
    assert policy.delay_for_retry(3) == 2.0
    assert policy.delay_for_retry(4) == 2.0


def test_retry_policy_rejects_invalid_configuration() -> None:
    invalid = (
        {"max_attempts": 0},
        {"initial_delay_seconds": -1},
        {"initial_delay_seconds": 2, "max_delay_seconds": 1},
        {"backoff_multiplier": 0.5},
    )
    for kwargs in invalid:
        try:
            RetryPolicy(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid retry policy must fail closed")


def test_transport_policies_do_not_create_factual_authority() -> None:
    cache = CacheDecision(
        CacheDisposition.EXPIRED,
        120.0,
        CachePolicy(ttl_seconds=60.0),
    )
    retry = RetryPolicy(max_attempts=2)

    assert cache.disposition is CacheDisposition.EXPIRED
    assert retry.disposition(2) is RetryDisposition.STOP
    assert "verified" not in cache.as_dict()
    assert "authority" not in cache.as_dict()


def test_transport_rejects_invalid_timeout() -> None:
    import pytest

    with pytest.raises(ValueError, match="timeout_seconds"):
        WebResearchTransport(timeout_seconds=0)


def test_default_fetcher_rejects_unsupported_scheme_before_network() -> None:
    import pytest

    transport = WebResearchTransport()
    with pytest.raises(ValueError, match="only HTTP and HTTPS"):
        transport._default_fetcher("file:///etc/passwd")


def test_default_fetcher_rejects_credentials_and_nonstandard_ports() -> None:
    import pytest

    transport = WebResearchTransport()
    with pytest.raises(ValueError, match="credentials"):
        transport._default_fetcher("https://user:pass@example.com/")
    with pytest.raises(ValueError, match="standard HTTP"):
        transport._default_fetcher("https://example.com:8443/")


def test_default_fetcher_rejects_private_dns_results(monkeypatch) -> None:
    import socket
    import pytest

    from anne.learning import web_research_transport as transport_module

    monkeypatch.setattr(
        transport_module.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))
        ],
    )
    transport = WebResearchTransport()
    with pytest.raises(ValueError, match="public IPs"):
        transport._default_fetcher("http://research-result.test/")


def test_default_fetcher_pins_connection_to_resolved_public_ip(monkeypatch) -> None:
    import socket

    from anne.learning import web_research_transport as transport_module

    connected: list[tuple[str, int]] = []

    def fake_connect(address, *_args, **_kwargs):
        connected.append(address)
        raise OSError("fixture connection stop")

    monkeypatch.setattr(
        transport_module.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        ],
    )
    monkeypatch.setattr(transport_module.socket, "create_connection", fake_connect)

    transport = WebResearchTransport()
    try:
        transport._default_fetcher("http://research-result.test/")
    except OSError as exc:
        assert "fixture connection stop" in str(exc)
    else:
        raise AssertionError("the fixture connection must stop the request")

    assert connected == [("93.184.216.34", 80)]


def test_default_fetcher_revalidates_redirect_destination(monkeypatch) -> None:
    import pytest

    transport = WebResearchTransport()
    resolved: list[str] = []

    def resolve(host: str, _port: int) -> list[str]:
        resolved.append(host)
        if host == "127.0.0.1":
            raise ValueError("web research destination must resolve only to public IPs")
        return ["93.184.216.34"]

    class Headers:
        @staticmethod
        def get_content_charset():
            return "utf-8"

    class RedirectResponse:
        status = 302
        headers = Headers()

        @staticmethod
        def getheader(name: str, default: str = "") -> str:
            return {"Location": "http://127.0.0.1/private"}.get(name, default)

        @staticmethod
        def close() -> None:
            return None

    class Connection:
        def request(self, *_args, **_kwargs) -> None:
            return None

        @staticmethod
        def getresponse():
            return RedirectResponse()

        @staticmethod
        def close() -> None:
            return None

    monkeypatch.setattr(transport, "_resolve_public_addresses", resolve)
    monkeypatch.setattr(transport, "_open_pinned", lambda *_args: Connection())

    with pytest.raises(ValueError, match="public IPs"):
        transport._default_fetcher("http://research-result.test/")

    assert resolved == ["research-result.test", "127.0.0.1"]


def test_default_fetcher_enforces_streamed_response_byte_limit(monkeypatch) -> None:
    import pytest

    transport = WebResearchTransport(max_response_bytes=10)

    class Headers:
        @staticmethod
        def get_content_charset():
            return "utf-8"

    class OversizedResponse:
        status = 200
        headers = Headers()
        body = b"x" * 20

        @staticmethod
        def getheader(name: str, default: str = "") -> str:
            return {"Content-Type": "text/plain"}.get(name, default)

        def read(self, size: int) -> bytes:
            chunk, self.body = self.body[:size], self.body[size:]
            return chunk

    class Connection:
        response = OversizedResponse()
        closed = False
        sock = None

        def request(self, *_args, **_kwargs) -> None:
            return None

        def getresponse(self):
            return self.response

        def close(self) -> None:
            self.closed = True

    connection = Connection()
    monkeypatch.setattr(
        transport, "_resolve_public_addresses", lambda *_args: ["93.184.216.34"]
    )
    monkeypatch.setattr(transport, "_open_pinned", lambda *_args: connection)

    with pytest.raises(ValueError, match="byte limit"):
        transport._default_fetcher("http://research-result.test/")

    assert connection.closed


def test_transport_rejects_overlong_url_before_fetch() -> None:
    import pytest

    calls: list[str] = []
    transport = WebResearchTransport(
        fetcher=lambda url: calls.append(url) or "unused",
        max_url_chars=12,
    )

    with pytest.raises(ValueError, match="URL exceeds"):
        transport.fetch("https://example.test/")

    assert calls == []


def test_transport_retry_backoff_obeys_one_total_deadline(monkeypatch) -> None:
    import pytest

    from anne.learning import web_research_transport as transport_module

    now = [100.0]
    calls: list[str] = []

    def fail(url: str) -> str:
        calls.append(url)
        raise OSError("temporary upstream failure")

    def sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(transport_module.time, "monotonic", lambda: now[0])
    transport = WebResearchTransport(
        fetcher=fail,
        timeout_seconds=0.25,
        retry_policy=RetryPolicy(
            max_attempts=5,
            initial_delay_seconds=0.5,
            max_delay_seconds=1.0,
        ),
        sleeper=sleep,
    )

    with pytest.raises(TimeoutError, match="total timeout"):
        transport.fetch("https://example.test/")

    assert len(calls) == 1
    assert now[0] == 100.25
