from __future__ import annotations

from dataclasses import dataclass

from anne.learning.evidence import EvidenceItem
from anne.text_client import MitosTextThinker


@dataclass
class FakeLocalThinker:
    calls: int = 0

    def think(self, text: str) -> str:
        self.calls += 1
        return f"local:{text}"


class FakeResearcher:
    def research(self, query: str) -> list[EvidenceItem]:
        return [
            EvidenceItem(
                source="Official source",
                claim="Verified current result",
                kind="web",
                provenance="https://example.test/source",
                confidence=0.9,
            )
        ]

    def answer(self, question: str, evidence: list[EvidenceItem]) -> str:
        return "Verified current result"


def test_plain_text_stays_local() -> None:
    local = FakeLocalThinker()
    response = MitosTextThinker(local, FakeResearcher()).respond("Merhaba ANNE")
    assert response.text == "local:Merhaba ANNE"
    assert not response.researched
    assert local.calls == 1


def test_research_text_returns_answer_and_sources() -> None:
    local = FakeLocalThinker()
    thinker = MitosTextThinker(local, FakeResearcher())
    pending = thinker.respond("2026 güncel GES desteklerini araştır")
    assert pending.confirmation_required
    response = thinker.respond(
        "2026 güncel GES desteklerini araştır",
        research_approved=True,
    )
    assert response.researched
    assert "Verified current result" in response.text
    assert response.sources == ("https://example.test/source",)
    assert local.calls == 0
