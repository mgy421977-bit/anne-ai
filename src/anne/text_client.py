"""Text-first ANNE client for computers and future mobile frontends."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from anne.core.cognitive_state import Hypothesis
from anne.core.decision_loop import DecisionLoop, DecisionResult
from anne.core.evidence import EvidenceGate, evidence_status_from_verification
from anne.core.verification import (
    BoundedMultiSourceVerifier,
    FactualStatus,
    VerificationResult,
)
from anne.learning.evidence import EvidenceItem, SupportStatus
from anne.learning.hypothesis import Hypothesis as ResearchHypothesis
from anne.learning.web_research import WebResearcher
from anne.memory.fractal_memory import FractalMemoryEngine


class TextThinker(Protocol):
    def think(self, text: str) -> str: ...


class _FixedClaimVerifier:
    """Pass one already-computed, provenance-bearing result through DecisionLoop."""

    def __init__(self, result: VerificationResult) -> None:
        self.result = result

    def verify(self, claim: str) -> VerificationResult:
        return self.result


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
    """User-facing response plus verification and canonical decision trace."""

    text: str
    researched: bool = False
    sources: tuple[str, ...] = ()
    confirmation_required: bool = False
    consent_request: bool = False
    deep_research: bool = False
    memory_record_id: str | None = None
    memory_tier: str | None = None
    verification_status: str = "unverified"
    decision_action: str = "NOT_RUN"
    decision_trace: tuple[dict[str, object], ...] = ()


@dataclass
class MitosTextThinker:
    """Route text locally and gate consented research through ANNE's canonical loop."""

    local_thinker: TextThinker
    researcher: WebResearcher | None = None
    consent_store: ResearchConsentStore | None = None
    memory: FractalMemoryEngine | None = None
    decision_loop: DecisionLoop | None = None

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
    _MAX_VERIFIED_CLAIMS = 5

    def __post_init__(self) -> None:
        if self.researcher is None:
            self.researcher = WebResearcher()
        if self.consent_store is None:
            self.consent_store = ResearchConsentStore()
        if self.decision_loop is None:
            # The text client persists research in FHM; this bounded decision
            # loop keeps its own short-lived SQLite state unless explicitly injected.
            self.decision_loop = DecisionLoop(memory_db_path=":memory:")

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

    @staticmethod
    def _is_initial_missing_evidence_stop(decision: DecisionResult) -> bool:
        """Allow initial research only when preflight stopped strictly for missing evidence."""
        research_state = getattr(decision, "research_state", None)
        state = getattr(decision, "state", None)
        output = getattr(decision, "output", None)
        fail_fast = getattr(decision, "fail_fast", None)
        if (
            research_state is None
            or not research_state.decision.research_allowed
            or state is None
            or not isinstance(output, dict)
            or not isinstance(fail_fast, dict)
        ):
            return False

        expected_reason = EvidenceGate.reason("missing")
        context = state.context_map
        blocked_safety_states = {
            "deny",
            "denied",
            "block",
            "blocked",
            "reject",
            "rejected",
        }
        safety_gate = str(context.get("safety_gate", "")).casefold()
        safety_decision = str(output.get("safety_decision", "")).casefold()

        return (
            decision.status == "ABORTED"
            and decision.verdict == "ABSTAIN"
            and decision.action in {"HALT", "ABSTAIN"}
            and fail_fast.get("passed") is True
            and state.requires_evidence
            and state.evidence_status == "missing"
            and not state.authority_check_required
            and not state.requires_authority_check
            and context.get("evidence_gate") == "blocked"
            and context.get("evidence_gate_reason") == expected_reason
            and context.get("agency_gate") not in {"DENY", "REVIEW"}
            and context.get("safety_allowed") is not False
            and safety_gate not in blocked_safety_states
            and output.get("verdict") == "ABSTAIN"
            and output.get("action") in {"HALT", "ABSTAIN"}
            and output.get("reason") == expected_reason
            and output.get("evidence_status") == "missing"
            and output.get("agency_decision") not in {"DENY", "REVIEW"}
            and output.get("safety_allowed") is not False
            and safety_decision not in blocked_safety_states
            and output.get("human_review_required") is not True
        )

    @staticmethod
    def _is_retryable_evidence_gap(
        decision: DecisionResult,
        verification: VerificationResult,
    ) -> bool:
        """Allow one retry only for an explicit, fail-closed evidence-gate abstention."""
        if verification.status not in {
            FactualStatus.UNVERIFIED,
            FactualStatus.CONFLICTING,
        }:
            return False

        state = decision.state
        if state is None:
            return False

        evidence_status = state.evidence_status
        if (
            evidence_status not in {"unverified", "conflicting"}
            or verification.status.value != evidence_status
        ):
            return False

        expected_reason = EvidenceGate.reason(evidence_status)
        context = state.context_map
        output = decision.output
        fail_fast = decision.fail_fast
        blocked_safety_states = {
            "deny",
            "denied",
            "block",
            "blocked",
            "reject",
            "rejected",
        }
        safety_gate = str(context.get("safety_gate", "")).casefold()
        safety_decision = str(output.get("safety_decision", "")).casefold()

        return (
            decision.status == "ABORTED"
            and decision.verdict == "ABSTAIN"
            and decision.action == "HALT"
            and fail_fast is not None
            and fail_fast.get("passed") is True
            and state.requires_evidence
            and not state.authority_check_required
            and not state.requires_authority_check
            and context.get("evidence_gate") == "blocked"
            and context.get("evidence_gate_reason") == expected_reason
            and context.get("agency_gate") not in {"DENY", "REVIEW"}
            and context.get("safety_allowed") is not False
            and safety_gate not in blocked_safety_states
            and output.get("verdict") == "ABSTAIN"
            and output.get("action") == "HALT"
            and output.get("reason") == expected_reason
            and output.get("evidence_status") == evidence_status
            and output.get("agency_decision") not in {"DENY", "REVIEW"}
            and output.get("safety_allowed") is not False
            and safety_decision not in blocked_safety_states
            and output.get("human_review_required") is not True
        )

    def _evaluate_research(
        self,
        question: str,
        evidence: Sequence[EvidenceItem],
        *,
        allow_follow_up_research: bool = True,
    ) -> tuple[
        tuple[EvidenceItem, ...],
        tuple[dict[str, object], ...],
        tuple[dict[str, object], ...],
        str,
        str,
        tuple[EvidenceItem, ...],
    ]:
        """Verify source claims, pass them through DecisionLoop, and retry once on evidence gaps."""
        assert self.decision_loop is not None
        assert self.researcher is not None
        all_evidence = list(evidence)
        verified_items: list[EvidenceItem] = []
        verification_records: list[dict[str, object]] = []
        decision_traces: list[dict[str, object]] = []
        decision_actions: list[str] = []
        seen_claims: set[str] = set()
        evaluator = BoundedMultiSourceVerifier()
        query_hash = hashlib.sha256(question.strip().casefold().encode()).hexdigest()[:16]
        follow_up_used = False

        for item in tuple(all_evidence):
            claim = item.claim.strip()
            claim_key = " ".join(claim.casefold().split())
            if not claim or claim_key in seen_claims:
                continue
            seen_claims.add(claim_key)

            for research_round in range(2):
                candidate_evidence = tuple(all_evidence)
                verification = evaluator.verify_evidence(claim, candidate_evidence)
                mapped_status = evidence_status_from_verification(verification)
                verification_record = verification.as_dict()
                verification_record["status"] = verification.status.value
                verification_record["research_round"] = research_round + 1
                verification_records.append(verification_record)

                supporting_sources = {
                    row.get("provenance")
                    for row in verification.trace
                    if row.get("support") == "supports"
                }
                supporting_evidence = tuple(
                    replace(candidate, support=SupportStatus.SUPPORTS.value)
                    for candidate in candidate_evidence
                    if candidate.provenance in supporting_sources
                )

                claim_hash = hashlib.sha256(claim.encode("utf-8")).hexdigest()[:12]
                decision = self.decision_loop.run(
                    question,
                    claim=claim,
                    hypothesis=Hypothesis(
                        id=f"mitos_research_{claim_hash}",
                        topic=question[:48],
                        claim=claim,
                        probability=max(0.0, min(1.0, item.confidence)),
                        source="MITOS:retrieved_evidence",
                    ),
                    verifier=_FixedClaimVerifier(verification),
                    research_evidence=supporting_evidence,
                    research_hypotheses=(
                        ResearchHypothesis(
                            id=f"mitos_research_{claim_hash}",
                            claim=claim,
                            rationale="Claim derived from retrieved source passages.",
                        ),
                    ),
                    research_queries_used=research_round + 1,
                    learning_context={
                        "context": {
                            "key": "mitos_text_research",
                            "conditions": {"query_hash": query_hash},
                        }
                    },
                    strategy="mitos_bounded_research",
                )
                decision_actions.append(decision.action)
                if decision.trace is not None:
                    trace_record = decision.trace.as_dict()
                    trace_record["decision_status"] = decision.status
                    trace_record["decision_action"] = decision.action
                    trace_record["decision_verdict"] = decision.verdict
                    trace_record["decision_reason"] = decision.reason
                    trace_record["research_round"] = research_round + 1
                    decision_traces.append(trace_record)

                if (
                    EvidenceGate.allows_decision(
                        required=True,
                        status=mapped_status.value,
                    )
                    and decision.status == "EXECUTED"
                    and decision.action not in {"HALT", "REVIEW", "ABSTAIN", "RESEARCH"}
                ):
                    for candidate in supporting_evidence:
                        if candidate not in verified_items:
                            verified_items.append(candidate)
                    break

                if (
                    not allow_follow_up_research
                    or follow_up_used
                    or research_round != 0
                    or not self._is_retryable_evidence_gap(decision, verification)
                ):
                    break

                extra_evidence = self.researcher.research(claim)
                follow_up_used = True
                existing_keys = {
                    (entry.provenance, entry.claim, entry.passage)
                    for entry in all_evidence
                }
                added = [
                    entry
                    for entry in extra_evidence
                    if (entry.provenance, entry.claim, entry.passage) not in existing_keys
                ]
                if not added:
                    break
                all_evidence.extend(added)

            if len(seen_claims) >= self._MAX_VERIFIED_CLAIMS:
                break

        statuses = {
            str(record.get("status", FactualStatus.UNVERIFIED.value)).casefold()
            for record in verification_records
        }
        verification_status = (
            "verified"
            if verified_items
            else "conflicting"
            if FactualStatus.CONFLICTING.value in statuses
            else "refuted"
            if FactualStatus.REFUTED.value in statuses
            else "unverified"
        )
        decision_action = (
            "EXECUTED"
            if verified_items
            else decision_actions[-1]
            if decision_actions
            else "ABSTAIN"
        )
        return (
            tuple(verified_items),
            tuple(verification_records),
            tuple(decision_traces),
            verification_status,
            decision_action,
            tuple(all_evidence),
        )

    def _store_research(
        self,
        question: str,
        answer: str,
        evidence: Sequence[EvidenceItem],
        *,
        verification_status: str,
        verification_records: Sequence[dict[str, object]],
        decision_traces: Sequence[dict[str, object]],
        verified_claims: Sequence[str],
    ) -> str | None:
        if self.memory is None or not evidence:
            return None
        memory_evidence = []
        evidence_payload = []
        for item in evidence:
            source = str(getattr(item, "source", "web"))
            claim = str(getattr(item, "claim", ""))
            provenance = str(getattr(item, "provenance", ""))
            retrieved_at = (
                str(getattr(item, "retrieved_at", ""))
                or datetime.now(UTC).isoformat()
            )
            confidence = float(getattr(item, "confidence", 0.0))
            source_id = hashlib.sha256(
                f"{provenance}|{claim}".encode()
            ).hexdigest()[:24]
            memory_evidence.append(
                {
                    "source_id": source_id,
                    "source_type": "SECONDARY_WEB",
                    "independence_group": (
                        provenance.split("/")[2]
                        if "://" in provenance
                        else source
                    ),
                    "evidence_kind": "WEB_RESEARCH",
                    "confidence": confidence,
                    "provenance": provenance or source,
                    "retrieved_at": retrieved_at,
                }
            )
            evidence_payload.append(
                {
                    "source": source,
                    "claim": claim,
                    "provenance": provenance,
                    "passage": str(getattr(item, "passage", "")),
                    "support": str(getattr(item, "support", "unclear")),
                    "confidence": confidence,
                    "retrieved_at": retrieved_at,
                }
            )
        return self.memory.ingest_l3(
            "web_research",
            self._research_key(question),
            {
                "question": question,
                "answer": answer,
                "evidence": evidence_payload,
                "verification_status": verification_status,
                "verification_records": list(verification_records),
                "verified_claims": list(verified_claims),
                "decision_traces": list(decision_traces),
            },
            memory_evidence,
        )

    @staticmethod
    def _research_key(question: str) -> str:
        return hashlib.sha256(
            question.strip().casefold().encode()
        ).hexdigest()[:32]

    def _cached_response(self, question: str) -> TextResponse | None:
        if self.memory is None:
            return None
        result = self.memory.query_fractal(
            "web_research", self._research_key(question)
        )
        if not result.records or not result.freshness or result.conflicts:
            return None
        record = result.records[0]
        payload = record.get("payload", {})
        raw_evidence = payload.get("evidence", [])
        if not isinstance(raw_evidence, list) or not raw_evidence:
            return None

        evidence: list[EvidenceItem] = []
        for item in raw_evidence:
            if not isinstance(item, dict):
                continue
            evidence.append(
                EvidenceItem(
                    source=str(item.get("source", "web")),
                    claim=str(item.get("claim", "")),
                    kind="web",
                    provenance=str(item.get("provenance", "")),
                    confidence=float(item.get("confidence", 0.0)),
                    passage=str(item.get("passage", "")),
                    support=str(item.get("support", "unclear")),
                    retrieved_at=str(item.get("retrieved_at", "")),
                )
            )
        verified, _verifications, traces, status, action, _all_evidence = (
            self._evaluate_research(
                question, evidence, allow_follow_up_research=False
            )
        )
        if not verified or status != "verified" or action != "EXECUTED":
            return None
        assert self.researcher is not None
        answer = self.researcher.answer(question, list(verified))
        if not answer:
            return None
        answer = f"Doğrulanmış kaynak özeti:\n{answer}"
        sources = tuple(
            dict.fromkeys(item.provenance for item in verified if item.provenance)
        )
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources[:3])
            if sources
            else ""
        )
        return TextResponse(
            f"{answer}{source_text}\n\n[Önceki FHM L3 araştırması; kanıtlar yeniden denetlendi]",
            researched=True,
            sources=sources[:3],
            deep_research=self.is_learning_request(question),
            memory_record_id=str(record["record_id"]),
            memory_tier=str(record.get("memory_tier", "L3")),
            verification_status=status,
            decision_action=action,
            decision_trace=traces,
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
        assert self.decision_loop is not None
        research_gate = self.decision_loop.run(
            text,
            research_queries_used=0,
            strategy="mitos_text_research",
        )
        research_state = research_gate.research_state
        stop_actions = {"REVIEW", "FAIL_FAST", "REDDET", "HALT", "ABSTAIN"}
        if (
            research_state is None
            or not research_state.decision.research_allowed
            or (
                research_gate.action in stop_actions
                and not self._is_initial_missing_evidence_stop(research_gate)
            )
        ):
            gate_trace = (
                research_gate.trace.as_dict()
                if research_gate.trace is not None
                else {}
            )
            gate_trace.update(
                decision_status=research_gate.status,
                decision_action=research_gate.action,
                decision_verdict=research_gate.verdict,
                decision_reason=research_gate.reason,
            )
            return TextResponse(
                "ANNE araştırma karar kapısından geçemedi; internet araştırması başlatılmadı.",
                decision_action=research_gate.action,
                decision_trace=(gate_trace,),
            )
        assert self.researcher is not None
        evidence = list(self.researcher.research(text))
        verified, verifications, traces, status, action, all_evidence = (
            self._evaluate_research(text, evidence)
        )
        answer = (self.researcher.answer(text, list(verified)) or "") if verified else ""
        display_answer = (
            f"Doğrulanmış kaynak özeti:\n{answer}" if answer else ""
        )
        verified_claims = tuple(
            dict.fromkeys(item.claim for item in verified if item.claim)
        )
        record_id = self._store_research(
            text,
            answer,
            all_evidence,
            verification_status=status,
            verification_records=verifications,
            decision_traces=traces,
            verified_claims=verified_claims,
        )
        memory_tier = None
        if record_id is not None and self.memory is not None:
            if verified:
                self.memory.evaluate_promotion_l2(record_id)
            memory_tier = self.memory._row(record_id)["memory_tier"]
        sources = tuple(
            dict.fromkeys(
                item.provenance
                for item in (verified if verified else all_evidence[:3])
                if item.provenance
            )
        )
        if not verified or not answer:
            return TextResponse(
                "Kaynaklar toplandı; ancak bağımsız kanıt doğrulaması ve ANNE karar kapısı "
                "yanıtı desteklemedi. Bu nedenle sonucu kesin bilgi olarak sunmuyorum.",
                researched=True,
                sources=sources,
                deep_research=self.is_learning_request(text),
                memory_record_id=record_id,
                memory_tier=memory_tier,
                verification_status=status,
                decision_action=action,
                decision_trace=traces,
            )
        source_text = (
            "\n\nKaynaklar:\n" + "\n".join(f"- {url}" for url in sources[:3])
            if sources
            else ""
        )
        return TextResponse(
            f"{display_answer}{source_text}",
            True,
            sources,
            deep_research=self.is_learning_request(text),
            memory_record_id=record_id,
            memory_tier=memory_tier,
            verification_status=status,
            decision_action=action,
            decision_trace=traces,
        )

    def think(self, text: str) -> str:
        """Compatibility method for text UI adapters."""
        return self.respond(text).text


__all__ = ["MitosTextThinker", "ResearchConsentStore", "TextResponse", "TextThinker"]
