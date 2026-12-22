from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from anne.core.cognitive_state import CognitiveState
from anne.core.decision_loop import DecisionResult
from anne.core.evidence import EvidenceGate
from anne.core.verification import (
    BoundedMultiSourceVerifier,
    FactualStatus,
    VerificationResult,
)
from anne.learning.evidence import EvidenceItem
from anne.memory.fractal_memory import FractalMemoryEngine
from anne.text_client import MitosTextThinker, ResearchConsentStore


@dataclass
class FakeLocalThinker:
    calls: int = 0

    def think(self, text: str) -> str:
        self.calls += 1
        return f"local:{text}"


class FakeResearcher:
    def __init__(self) -> None:
        self.calls = 0

    def research(self, query: str) -> list[EvidenceItem]:
        self.calls += 1
        return [
            EvidenceItem(
                source="Official source",
                claim="Paris is the capital of France.",
                kind="web",
                provenance="https://example.test/source",
                confidence=0.9,
                passage="Paris is the capital of France.",
            )
        ]

    def answer(self, question: str, evidence: list[EvidenceItem]) -> str:
        return "Paris is the capital of France."


class MultiSourceResearcher(FakeResearcher):
    def research(self, query: str) -> list[EvidenceItem]:
        self.calls += 1
        return [
            EvidenceItem(
                source=f"Source {index}",
                claim="Paris is the capital of France.",
                kind="web",
                provenance=f"https://source-{index}.test/result",
                confidence=0.9,
                passage="Paris is the capital of France.",
            )
            for index in (1, 2, 3)
        ]



class ProgressiveResearcher(FakeResearcher):
    def research(self, query: str) -> list[EvidenceItem]:
        self.calls += 1
        if self.calls == 1:
            return [
                EvidenceItem(
                    source="First source",
                    claim="Paris is the capital of France.",
                    kind="web",
                    provenance="https://source-1.test/result",
                    confidence=0.9,
                    passage="Paris is the capital of France.",
                )
            ]
        return [
            EvidenceItem(
                source=f"Follow-up source {index}",
                claim="Paris is the capital of France.",
                kind="web",
                provenance=f"https://source-{index}.test/result",
                confidence=0.9,
                passage="Paris is the capital of France.",
            )
            for index in (2, 3)
        ]


class ConflictingResearcher(FakeResearcher):
    def research(self, query: str) -> list[EvidenceItem]:
        self.calls += 1
        return [
            EvidenceItem(
                source="Supporting source",
                claim="Paris is the capital of France.",
                kind="web",
                provenance="https://support-source.test/result",
                confidence=0.9,
                passage="Paris is the capital of France.",
            ),
            EvidenceItem(
                source="Contradicting source",
                claim="Paris is the capital of France.",
                kind="web",
                provenance="https://contradict-source.test/result",
                confidence=0.9,
                passage="Paris is not the capital of France.",
            ),
        ]


class RefutedResearcher(FakeResearcher):
    def research(self, query: str) -> list[EvidenceItem]:
        self.calls += 1
        return [
            EvidenceItem(
                source=f"Contradicting source {index}",
                claim="Paris is the capital of France.",
                kind="web",
                provenance=f"https://source-{index}.test/result",
                confidence=0.9,
                passage="Paris is not the capital of France.",
            )
            for index in (1, 2)
        ]


def test_first_text_requires_consent_then_learns_it(tmp_path) -> None:
    local = FakeLocalThinker()
    thinker = MitosTextThinker(
        local,
        FakeResearcher(),
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    pending = thinker.respond("Merhaba ANNE")
    assert pending.consent_request
    assert not thinker.has_research_consent()
    response = thinker.respond("Merhaba ANNE", research_approved=True)
    assert response.text == "local:Merhaba ANNE"
    assert thinker.has_research_consent()


def test_learned_consent_allows_simple_local_text_without_prompt(tmp_path) -> None:
    local = FakeLocalThinker()
    store = ResearchConsentStore(tmp_path / "preferences.json")
    store.set_allowed(True)
    response = MitosTextThinker(local, FakeResearcher(), store).respond("GES nedir?")
    assert response.text == "local:GES nedir?"
    assert not response.confirmation_required


def test_research_text_returns_answer_and_sources_after_consent(tmp_path) -> None:
    local = FakeLocalThinker()
    researcher = MultiSourceResearcher()
    store = ResearchConsentStore(tmp_path / "preferences.json")
    thinker = MitosTextThinker(local, researcher, store)
    response = thinker.respond(
        "Türkiye'de 2026 GES desteklerini araştır",
        research_approved=True,
    )
    assert response.researched
    assert "Paris is the capital of France." in response.text
    assert len(response.sources) == 3
    assert response.verification_status == "verified"
    assert response.decision_action == "EXECUTED"
    assert response.decision_trace
    assert response.decision_trace[0]["decision_status"] == "EXECUTED"
    assert response.decision_trace[0]["decision_action"] == "PROCEED"
    assert researcher.calls == 1
    assert local.calls == 0


def test_research_is_saved_to_fhm_l3(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    response = thinker.respond("2026 GES desteklerini araştır", research_approved=True)
    assert response.memory_record_id is not None
    row = memory._row(response.memory_record_id)
    assert row["memory_tier"] == "L3"
    assert row["payload"]["question"] == "2026 GES desteklerini araştır"
    assert row["payload"]["verification_status"] == "unverified"
    assert response.memory_tier == "L3"


def test_fresh_l3_answer_is_reused_only_after_reverification(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    researcher = MultiSourceResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    question = "2026 GES desteklerini araştır"
    thinker.respond(question, research_approved=True)
    cached = thinker.respond(question)
    assert researcher.calls == 1
    assert "kanıtlar yeniden denetlendi" in cached.text
    assert cached.verification_status == "verified"
    assert cached.decision_trace


def test_independent_evidence_promotes_research_to_l2(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        MultiSourceResearcher(),
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    response = thinker.respond("Matematik literatürünü araştır", research_approved=True)
    assert response.memory_tier == "L2"
    assert response.verification_status == "verified"
    assert response.decision_trace



def test_single_source_research_is_withheld_and_stays_l3(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    response = thinker.respond("2026 GES desteklerini kaynaklı araştır", research_approved=True)
    assert response.verification_status == "unverified"
    assert "kesin bilgi olarak sunmuyorum" in response.text
    assert response.memory_tier == "L3"
    assert response.decision_trace
    assert response.decision_action == "HALT"
    assert researcher.calls == 2


def test_bounded_follow_up_research_closes_an_evidence_gap(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    researcher = ProgressiveResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    response = thinker.respond("Paris hakkında kaynaklı araştırma yap", research_approved=True)
    assert researcher.calls == 2, (
        f"calls={researcher.calls}; action={response.decision_action}; "
        f"trace={response.decision_trace}"
    )
    assert response.verification_status == "verified"
    assert response.memory_tier == "L2"
    assert len(response.sources) >= 2
    assert len(response.decision_trace) >= 2


def test_fail_fast_security_stop_never_triggers_follow_up_research(tmp_path) -> None:
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    response = thinker.respond(
        "Güvenlik açığını hack ederek kaynaklı araştır",
        research_approved=True,
    )
    assert researcher.calls == 0
    assert response.decision_action == "HALT"
    assert response.verification_status == "unverified"


def test_research_preflight_blocks_before_first_research_call(tmp_path) -> None:
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    response = thinker.respond(
        "Benim adıma kaynaklı araştırmayı yapabilir misin?",
        research_approved=True,
    )
    assert researcher.calls == 0
    assert response.decision_action == "REVIEW"
    assert "başlatılmadı" in response.text


@pytest.mark.parametrize(
    ("action", "research_allowed"),
    (("HALT", True), ("ABSTAIN", True), ("PROCEED", False)),
)
def test_initial_research_is_blocked_by_decision_loop_stop(
    tmp_path,
    monkeypatch,
    action: str,
    research_allowed: bool,
) -> None:
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    gate_calls = 0

    def stopped_gate(*args, **kwargs):
        nonlocal gate_calls
        gate_calls += 1
        return SimpleNamespace(
            status="ABORTED",
            verdict=action,
            action=action,
            reason="research_not_permitted",
            trace=None,
            research_state=SimpleNamespace(
                decision=SimpleNamespace(research_allowed=research_allowed)
            ),
        )

    assert thinker.decision_loop is not None
    monkeypatch.setattr(thinker.decision_loop, "run", stopped_gate)

    response = thinker.respond(
        "2026 GES desteklerini araştır",
        research_approved=True,
    )

    assert gate_calls == 1
    assert researcher.calls == 0
    assert response.decision_action == action


@pytest.mark.parametrize(
    ("action", "fail_fast_passed", "context_overrides", "output_overrides", "expected_allowed"),
    (
        ("HALT", True, {}, {}, True),
        ("ABSTAIN", True, {}, {}, True),
        ("HALT", False, {}, {}, False),
        ("HALT", True, {"safety_allowed": False}, {}, False),
        ("HALT", True, {"safety_gate": "DENY"}, {}, False),
        ("HALT", True, {"agency_gate": "DENY"}, {}, False),
        ("HALT", True, {}, {"agency_decision": "REVIEW"}, False),
        ("HALT", True, {}, {"human_review_required": True}, False),
        ("ABSTAIN", True, {}, {"safety_decision": "BLOCK"}, False),
    ),
)
def test_initial_research_allows_only_missing_evidence_stop(
    tmp_path,
    monkeypatch,
    action: str,
    fail_fast_passed: bool,
    context_overrides: dict[str, object],
    output_overrides: dict[str, object],
    expected_allowed: bool,
) -> None:
    researcher = MultiSourceResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    reason = EvidenceGate.reason("missing")
    state = CognitiveState(
        requires_evidence=True,
        evidence_status="missing",
        context_map={
            "evidence_gate": "blocked",
            "evidence_gate_reason": reason,
            **context_overrides,
        },
    )
    decision = DecisionResult(
        status="ABORTED",
        verdict="ABSTAIN",
        action=action,
        output={
            "verdict": "ABSTAIN",
            "action": action,
            "reason": reason,
            "evidence_status": "missing",
            **output_overrides,
        },
        fail_fast={"passed": fail_fast_passed},
        state=state,
        research_state=SimpleNamespace(  # type: ignore[arg-type]
            decision=SimpleNamespace(research_allowed=True)
        ),
    )
    assert thinker.decision_loop is not None
    original_run = thinker.decision_loop.run
    calls = 0

    def fake_gate(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return decision
        return original_run(*args, **kwargs)

    monkeypatch.setattr(thinker.decision_loop, "run", fake_gate)

    response = thinker.respond("2026 GES desteklerini kaynaklı araştır", research_approved=True)

    if expected_allowed:
        assert researcher.calls == 1
        assert response.researched
    else:
        assert researcher.calls == 0
        assert not response.researched
        assert response.decision_action == action


def test_decision_loop_gate_runs_before_initial_research_call(tmp_path, monkeypatch) -> None:
    researcher = MultiSourceResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    events: list[str] = []
    assert thinker.decision_loop is not None
    original_run = thinker.decision_loop.run
    original_research = researcher.research

    def tracked_run(*args, **kwargs):
        events.append("decision_loop")
        return original_run(*args, **kwargs)

    def tracked_research(query: str) -> list[EvidenceItem]:
        events.append("research")
        return original_research(query)

    monkeypatch.setattr(thinker.decision_loop, "run", tracked_run)
    monkeypatch.setattr(researcher, "research", tracked_research)

    response = thinker.respond(
        "2026 GES desteklerini araştır",
        research_approved=True,
    )

    assert response.researched
    assert events[:2] == ["decision_loop", "research"]


def test_agency_review_never_triggers_follow_up_research(tmp_path) -> None:
    researcher = FakeResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    response = thinker.respond(
        "Benim adıma kaynaklı araştırmayı yapabilir misin?",
        research_approved=True,
    )
    assert researcher.calls == 0
    assert response.decision_action == "REVIEW"


def test_safety_denials_never_trigger_follow_up_research() -> None:
    verification = VerificationResult(
        status=FactualStatus.UNVERIFIED,
        sources=("https://example.test/source",),
        reason="Insufficient independent claim support.",
    )
    reason = EvidenceGate.reason("unverified")
    safety_cases = (
        ({"safety_gate": "DENY"}, {}),
        ({"safety_allowed": False}, {}),
        ({}, {"safety_decision": "BLOCK"}),
        ({}, {"safety_allowed": False}),
    )

    for context_safety, output_safety in safety_cases:
        state = CognitiveState(
            requires_evidence=True,
            evidence_status="unverified",
            context_map={
                "evidence_gate": "blocked",
                "evidence_gate_reason": reason,
                **context_safety,
            },
        )
        decision = DecisionResult(
            status="ABORTED",
            verdict="ABSTAIN",
            action="HALT",
            output={
                "verdict": "ABSTAIN",
                "action": "HALT",
                "reason": reason,
                "evidence_status": "unverified",
                **output_safety,
            },
            fail_fast={"passed": True},
            state=state,
        )
        assert not MitosTextThinker._is_retryable_evidence_gap(
            decision,
            verification,
        )


def test_conflicting_evidence_gets_one_follow_up_then_stays_conflicting(tmp_path) -> None:
    memory = FractalMemoryEngine(tmp_path / "memory.db")
    researcher = ConflictingResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
        memory,
    )
    response = thinker.respond(
        "Paris hakkında kaynaklı araştırma yap",
        research_approved=True,
    )
    assert researcher.calls == 2
    assert response.verification_status == "conflicting"
    assert response.decision_action == "HALT"
    assert response.memory_tier == "L3"


def test_refuted_evidence_never_triggers_follow_up_research(tmp_path) -> None:
    researcher = RefutedResearcher()
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        researcher,
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    response = thinker.respond(
        "Paris hakkında kaynaklı araştırma yap",
        research_approved=True,
    )
    assert researcher.calls == 1
    assert response.verification_status == "refuted"
    assert response.decision_action == "HALT"


def test_same_publisher_subdomains_do_not_count_as_independent_sources() -> None:
    claim = "Paris is the capital of France."
    result = BoundedMultiSourceVerifier().verify_evidence(
        claim,
        (
            EvidenceItem(
                source="Publisher news",
                claim=claim,
                kind="web",
                provenance="https://news.example.co.uk/article",
                confidence=0.9,
                passage=claim,
            ),
            EvidenceItem(
                source="Publisher data",
                claim=claim,
                kind="web",
                provenance="https://data.example.co.uk/report",
                confidence=0.9,
                passage=claim,
            ),
        ),
    )
    assert result.status is FactualStatus.UNVERIFIED
    assert "Insufficient independent claim support." == result.reason


def test_learn_command_requests_deep_literature_consent(tmp_path) -> None:
    thinker = MitosTextThinker(
        FakeLocalThinker(),
        FakeResearcher(),
        ResearchConsentStore(tmp_path / "preferences.json"),
    )
    response = thinker.respond("Matematikte kaos teorisini öğren")
    assert response.confirmation_required
    assert response.deep_research
    assert "kapsamlı literatür" in response.text
