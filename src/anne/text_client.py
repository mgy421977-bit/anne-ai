"""Text-first ANNE client for computers and future mobile frontends."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from anne.learning.evidence import EvidenceItem
from anne.learning.web_research import WebResearcher
from anne.memory.fractal_memory import FractalMemoryEngine


class TextThinker(Protocol):
    def think(self, text: str) -> str: ...


class ResearchConsentStore:
    """Small local opt-in store for the user's MİTOS internet preference."""

    def __init__(self, path: str | Path = "anne_preferences.json") -> None:
        self.path = Path(path)

    def is_allowed(self) -> bool:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return False
        return bool(data.get("mitos_internet_research_allowed", False))

    def set_allowed(self, allowed: bool) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(
                {"mitos_internet_research_allowed": allowed},
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)


@dataclass
class TextResponse:
    """User-facing response plus optional research provenance."""

    text: str
    researched: bool = False
    sources: tuple[str, ...] = ()
    confirmation_required: bool = False
    consent_request: bool = False
    deep_research: bool = False
    memory_record_id: str | None = None
    memory_tier: str | None = None


@dataclass
class MitosTextThinker:
    """Route text locally and use a persisted opt-in for MİTOS research."""

    local_thinker: TextThinker
    researcher: WebResearcher | None = None
    consent_store: ResearchConsentStore | None = None
    memory: FractalMemoryEngine | None = None

    _RESEARCH_MARKERS = (
        "öğren",
        "literatür",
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
        if self.consent_store is None:
            self.consent_store = ResearchConsentStore()

    @classmethod
    def needs_research(cls, text: str) -> bool:
        lowered = text.casefold()
        return any(marker in lowered for marker in cls._RESEARCH_MARKERS)

    @classmethod
    def is_learning_request(cls, text: str) -> bool:
        lowered = text.casefold()
        return "öğren" in lowered or "literatür" in lowered

    def has_research_consent(self) -> bool:
        assert self.consent_store is not None
        return self.consent_store.is_allowed()

    def grant_research_consent(self) -> None:
        assert self.consent_store is not None
        self.consent_store.set_allowed(True)

    def revoke_research_consent(self) -> None:
        assert self.consent_store is not None
        self.consent_store.set_allowed(False)

    def _store_research(
        self, question: str, answer: str, evidence: Sequence[EvidenceItem]
    ) -> str | None:
        if self.memory is None or not evidence:
            return None
        memory_evidence = []
        evidence_payload = []
        for item in evidence:
            source = str(getattr(item, "source", "web"))
            claim = str(getattr(item, "claim", ""))
            provenance = str(getattr(item, "provenance", ""))
            retrieved_at = str(getattr(item, "retrieved_at", "")) or datetime.now(UTC).isoformat()
            confidence = float(getattr(item, "confidence", 0.0))
            source_id = hashlib.sha256(f"{provenance}|{claim}".encode()).hexdigest()[:24]
            memory_evidence.append(
                {
                    "source_id": source_id,
                    "source_type": "SECONDARY_WEB",
                    "independence_group": provenance.split("/")[2]
                    if "://" in provenance
                    else source,
                    "evidence_kind": "WEB_RESEARCH",
                    "confidence": confidence,
                    "provenance": provenance or source,
                    "retrieved_at": retrieved_at,
                }
            )
            evidence_payload.append({"source": source, "claim": claim, "provenance": provenance})
        return self.memory.ingest_l3(
            "web_research",
            hashlib.sha256(question.strip().casefold().encode()).hexdigest()[:32],
            {"question": question, "answer": answer, "evidence": evidence_payload},
            memory_evidence,
        )

    @staticmethod
    def _research_key(question: str) -> str:
        return hashlib.sha256(question.strip().casefold().encode()).hexdigest()[:32]

    def _cached_response(self, question: str) -> TextResponse | None:
        if self.memory is None:
            return None
        result = self.memory.query_fractal("web_research", self._research_key(question))
        if not result.records or not result.freshness or result.conflicts:
            return None
        record = result.records[0]
        payload = record.get("payload", {})
        answer = str(payload.get("answer", "")).strip()
        if not answer:
            return None
        evidence = payload.get("evidence", [])
        sources = tuple(
            str(item.get("provenance", ""))
            for item in evidence
            if isinstance(item, dict) and item.get("provenance")
        )
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources[:3]) if sources else ""
        )
        return TextResponse(
            f"{answer}{source_text}\n\n[Önceki FHM L3 araştırmasından]",
            researched=True,
            sources=sources[:3],
            deep_research=self.is_learning_request(question),
            memory_record_id=str(record["record_id"]),
        )

    def respond(self, text: str, *, research_approved: bool = False) -> TextResponse:
        if not self.has_research_consent() and not research_approved:
            message = (
                "Bu istek konu hakkındaki kapsamlı literatür araştırmasını gerektiriyor. "
                "MİTOS’un izinli internet araştırmasını başlatmamı onaylıyor musunuz?"
                if self.is_learning_request(text)
                else "MİTOS araştırması için internet kullanımını onaylıyor musunuz?"
            )
            return TextResponse(
                message,
                confirmation_required=True,
                consent_request=True,
                deep_research=self.is_learning_request(text),
            )
        if research_approved:
            self.grant_research_consent()
        if not self.needs_research(text):
            return TextResponse(self.local_thinker.think(text))
        cached = self._cached_response(text)
        if cached is not None:
            return cached
        assert self.researcher is not None
        evidence = self.researcher.research(text)
        answer = self.researcher.answer(text, evidence)
        if not answer:
            return TextResponse(
                "Güvenilir bir web kanıtı bulamadım; bu soruyu kesin yanıtlamıyorum.",
                researched=True,
                deep_research=self.is_learning_request(text),
            )
        record_id = self._store_research(text, answer, evidence)
        memory_tier = None
        if record_id is not None and self.memory is not None:
            self.memory.evaluate_promotion_l2(record_id)
            memory_tier = self.memory._row(record_id)["memory_tier"]
        sources = tuple(item.provenance for item in evidence[:3] if item.provenance)
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources) if sources else ""
        )
        return TextResponse(
            f"{answer}{source_text}",
            True,
            sources,
            deep_research=self.is_learning_request(text),
            memory_record_id=record_id,
            memory_tier=memory_tier,
        )

    def think(self, text: str) -> str:
        """Compatibility method for text UI adapters."""
        return self.respond(text).text


__all__ = ["MitosTextThinker", "ResearchConsentStore", "TextResponse", "TextThinker"]
