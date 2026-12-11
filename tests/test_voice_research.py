from __future__ import annotations

from dataclasses import dataclass

from anne.learning.evidence import EvidenceItem
from anne.voice_research import MitosVoiceThinker


@dataclass
class LocalThinker:
    calls: int = 0

    def think(self, text: str) -> str:
        self.calls += 1
        return f"local:{text}"


class FakeResearcher:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def research(self, query: str) -> list[EvidenceItem]:
        self.queries.append(query)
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
        assert question and evidence
        return "Verified current result"


def test_ordinary_voice_question_uses_local_thinker() -> None:
    local = LocalThinker()
    researcher = FakeResearcher()
    thinker = MitosVoiceThinker(local, researcher)
    assert thinker.think("Merhaba ANNE") == "local:Merhaba ANNE"
    assert local.calls == 1
    assert researcher.queries == []


def test_current_question_uses_mitos_and_returns_sources() -> None:
    local = LocalThinker()
    researcher = FakeResearcher()
    thinker = MitosVoiceThinker(local, researcher)
    result = thinker.think("2026 güncel GES desteklerini araştır")
    assert "Verified current result" in result
    assert "https://example.test/source" in result
    assert researcher.queries == ["2026 güncel GES desteklerini araştır"]
    assert local.calls == 0
