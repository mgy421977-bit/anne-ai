"""Voice-facing MİTOS research adapter for ANNE.

This adapter keeps microphone/TTS concerns separate from retrieval. A spoken
question that explicitly asks for current information or research is sent to the
existing bounded WebResearcher; ordinary conversation stays on the guarded
cognitive loop.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from anne.learning.web_research import WebResearcher


class TextThinker(Protocol):
    def think(self, text: str) -> str: ...


@dataclass
class MitosVoiceThinker:
    """Select ordinary cognition or bounded MİTOS web research per utterance."""

    local_thinker: TextThinker
    researcher: WebResearcher | None = None

    _RESEARCH_MARKERS = (
        "araştır",
        "güncel",
        "kaynak",
        "karşılaştır",
        "mevzuat",
        "2026",
        "latest",
        "research",
        "sources",
    )

    def __post_init__(self) -> None:
        if self.researcher is None:
            self.researcher = WebResearcher()

    @classmethod
    def needs_research(cls, text: str) -> bool:
        lowered = text.casefold()
        return any(marker in lowered for marker in cls._RESEARCH_MARKERS)

    def think(self, text: str) -> str:
        if not self.needs_research(text):
            return self.local_thinker.think(text)
        assert self.researcher is not None
        evidence = self.researcher.research(text)
        answer = self.researcher.answer(text, evidence)
        if not answer:
            return "Güvenilir bir web kanıtı bulamadım; bu soruyu kesin yanıtlamıyorum."
        sources = []
        for item in evidence[:3]:
            if item.provenance and item.provenance not in sources:
                sources.append(item.provenance)
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources)
            if sources
            else ""
        )
        return f"{answer}{source_text}"


__all__ = ["MitosVoiceThinker"]
