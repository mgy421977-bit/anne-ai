"""Text-first ANNE client for computers and future mobile frontends."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from anne.learning.web_research import WebResearcher


class TextThinker(Protocol):
    def think(self, text: str) -> str: ...


@dataclass
class TextResponse:
    """User-facing response plus optional research provenance."""

    text: str
    researched: bool = False
    sources: tuple[str, ...] = ()
    confirmation_required: bool = False


@dataclass
class MitosTextThinker:
    """Route ordinary text locally and current/research questions to MİTOS."""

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

    def respond(self, text: str, *, research_approved: bool = False) -> TextResponse:
        if not self.needs_research(text):
            return TextResponse(self.local_thinker.think(text))
        if not research_approved:
            return TextResponse(
                "Bu soru güncel veya detaylı MİTOS araştırması gerektiriyor. "
                "İzinli web araştırmasını başlatmamı onaylıyor musunuz?",
                confirmation_required=True,
            )
        assert self.researcher is not None
        evidence = self.researcher.research(text)
        answer = self.researcher.answer(text, evidence)
        if not answer:
            return TextResponse(
                "Güvenilir bir web kanıtı bulamadım; bu soruyu kesin yanıtlamıyorum.",
                researched=True,
            )
        sources = tuple(item.provenance for item in evidence[:3] if item.provenance)
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources) if sources else ""
        )
        return TextResponse(f"{answer}{source_text}", True, sources)

    def think(self, text: str) -> str:
        """Compatibility method for text UI adapters."""
        return self.respond(text).text


__all__ = ["MitosTextThinker", "TextResponse", "TextThinker"]
