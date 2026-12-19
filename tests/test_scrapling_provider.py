from __future__ import annotations

from datetime import datetime, timezone

from anne.learning.evidence import EvidenceItem
from anne.learning.web_providers import ProviderLimits, ScraplingProvider
from anne.learning.web_research_transport import WebResearchTransport


def test_scrapling_provider_uses_hardened_transport_and_bounded_text() -> None:
    calls: list[str] = []
    stamp = datetime(2026, 12, 19, tzinfo=timezone.utc).isoformat()

    def fetch(url: str) -> str:
        calls.append(url)
        return "<html><script>ignore me</script><body>Main evidence text.</body></html>"

    provider = ScraplingProvider(
        limits=ProviderLimits(
            timeout_seconds=3, max_claim_chars=40, max_passage_chars=20
        ),
        transport=WebResearchTransport(fetcher=fetch, clock=lambda: datetime(2026, 12, 19, tzinfo=timezone.utc)),
    )

    items = provider.research("https://example.test/source")

    assert len(items) == 1
    assert isinstance(items[0], EvidenceItem)
    assert items[0].claim == "Main evidence text."
    assert items[0].passage == "Main evidence text."
    assert items[0].provenance == "https://example.test/source"
    assert items[0].retrieved_at == stamp
    assert calls == ["https://example.test/source"]


def test_scrapling_provider_fails_closed_on_transport_error() -> None:
    provider = ScraplingProvider(
        transport=WebResearchTransport(
            fetcher=lambda _url: (_ for _ in ()).throw(OSError("blocked"))
        )
    )

    assert provider.research("https://example.test/unavailable") == ()


def test_scrapling_provider_rejects_non_url_queries() -> None:
    provider = ScraplingProvider(
        transport=WebResearchTransport(fetcher=lambda _: "unused")
    )

    assert provider.research("not-a-url") == ()
