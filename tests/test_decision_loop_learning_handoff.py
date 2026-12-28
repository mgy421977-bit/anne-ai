from anne.core.cognitive_orchestrator import OrchestrationResult
from anne.core.cognitive_state import CognitiveState
from anne.core.decision_loop import DecisionLoop
from anne.core.fail_fast import FailFastResult
from anne.learning.critic_loop import LoopDecision
from anne.learning.research_cognitive_loop import ResearchCognitiveLoop


class _StubOrchestrator:
    def __init__(self, verification_status: str = "VERIFIED") -> None:
        self.verification_status = verification_status

    def run(self, raw_input: str, **_: object) -> OrchestrationResult:
        state = CognitiveState(
            raw_input=raw_input,
            intent="answer",
            requires_evidence=True,
            context_map={
                "intent": "answer",
                "requires_evidence": True,
                "verification_status": self.verification_status,
                "verification_sources": (
                    ("synthetic-source",)
                    if self.verification_status == "VERIFIED"
                    else ()
                ),
            },
            action="REVIEW",
            output={
                "verdict": "REVIEW",
                "action": "REVIEW",
                "reason": "fresh evidence required",
            },
        )
        return OrchestrationResult(
            status="BOUNDED",
            fail_fast=FailFastResult(True, "ok"),
            state=state,
            selection=None,
            stage_trace=("FAIL_FAST", "DUY", "BAK"),
            reason="evidence_gap",
            stop_reason="evidence_gap",
        )


class _StubCriticLoop:
    def decide(self, *_: object, **__: object) -> LoopDecision:
        return LoopDecision(
            action="REVIEW",
            reason="synthetic baseline decision",
            research_allowed=True,
        )


def _loop(tmp_path) -> DecisionLoop:
    loop = DecisionLoop(memory_db_path=str(tmp_path / "anne.db"))
    loop.orchestrator = _StubOrchestrator()
    loop.research_loop.critic_loop = _StubCriticLoop()
    return loop


def test_decision_loop_reuses_learning_in_same_explicit_context(tmp_path) -> None:
    loop = _loop(tmp_path)

    first = loop.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )
    second = loop.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )

    assert first.research_state is not None
    assert second.research_state is not None
    adaptation = second.research_state.adaptive_learning
    assert adaptation is not None
    assert adaptation.strategy.action == "CHANGE"
    assert adaptation.strategy.strategy == "seek_fresh_independent_evidence"
    assert second.research_state.decision.action == "RESEARCH"
    assert second.research_state.decision.research_allowed is True


def test_decision_loop_does_not_transfer_learning_across_context(tmp_path) -> None:
    loop = _loop(tmp_path)

    loop.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )
    isolated = loop.run(
        "research question",
        learning_context={"key": "task-b", "conditions": {"mode": "research"}},
        strategy="research",
    )

    assert isolated.research_state is not None
    adaptation = isolated.research_state.adaptive_learning
    assert adaptation is not None
    assert adaptation.strategy.action == "KEEP"
    assert adaptation.strategy.strategy == "research"
    assert isolated.research_state.decision.action == "REVIEW"


def test_decision_loop_exposes_learned_research_handoff_contract(tmp_path) -> None:
    loop = _loop(tmp_path)

    loop.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )
    second = loop.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )

    assert second.research_state is not None
    adaptive = second.research_state.adaptive_learning
    assert adaptive is not None
    assert adaptive.strategy.action == "CHANGE"
    assert adaptive.strategy.strategy == "seek_fresh_independent_evidence"

    questions = ResearchCognitiveLoop.next_research_questions(second.research_state)
    assert questions
    assert second.trace is not None
    assert second.trace.learning["strategy_adaptation"]["strategy"] == "seek_fresh_independent_evidence"
    assert second.research_state.decision.action == "RESEARCH"
    assert second.research_state.decision.research_allowed is True
    assert second.output["research_questions"] == list(questions)

def test_decision_loop_reuses_persisted_learning_after_fresh_runtime(tmp_path) -> None:
    """CGL-01: exact-context experience survives a fresh DecisionLoop instance."""
    db_path = tmp_path / "anne.db"
    context = {"key": "cgl-01", "conditions": {"mode": "research", "fixture": "evidence_gap"}}

    first_runtime = DecisionLoop(memory_db_path=str(db_path))
    first_runtime.orchestrator = _StubOrchestrator()
    first_runtime.research_loop.critic_loop = _StubCriticLoop()
    first = first_runtime.run(
        "research question",
        learning_context=context,
        strategy="research",
    )

    assert first.research_state is not None
    assert first.research_state.adaptive_learning is not None
    first_experience = first.research_state.adaptive_learning.experience
    assert first_experience.context_key == "cgl-01"

    # Simulate process restart: no in-process history or object is reused.
    second_runtime = DecisionLoop(memory_db_path=str(db_path))
    second_runtime.orchestrator = _StubOrchestrator()
    second_runtime.research_loop.critic_loop = _StubCriticLoop()
    second = second_runtime.run(
        "research question",
        learning_context=context,
        strategy="research",
    )

    assert second.research_state is not None
    adaptation = second.research_state.adaptive_learning
    assert adaptation is not None
    assert adaptation.strategy.action == "CHANGE"
    assert adaptation.strategy.strategy == "seek_fresh_independent_evidence"
    assert adaptation.experience.safe_to_reuse is False
    assert second.research_state.decision.action == "RESEARCH"


def test_decision_loop_persisted_learning_beats_retrieval_disabled_control(tmp_path, monkeypatch) -> None:
    """CGL-01 paired control: only the retrieval-enabled arm adapts."""
    context = {
        "key": "cgl-01-paired",
        "conditions": {"mode": "research", "fixture": "evidence_gap"},
    }
    outcomes = {}

    for arm in ("retrieval_enabled", "retrieval_disabled"):
        db_path = tmp_path / f"{arm}.db"
        seed_runtime = DecisionLoop(memory_db_path=str(db_path))
        seed_runtime.orchestrator = _StubOrchestrator()
        seed_runtime.research_loop.critic_loop = _StubCriticLoop()
        seed_runtime.run(
            "research question",
            learning_context=context,
            strategy="research",
        )

        # Fresh instance: neither arm can rely on in-process experience history.
        runtime = DecisionLoop(memory_db_path=str(db_path))
        runtime.orchestrator = _StubOrchestrator()
        runtime.research_loop.critic_loop = _StubCriticLoop()
        if arm == "retrieval_disabled":
            monkeypatch.setattr(
                runtime.memory,
                "get_experience_observations",
                lambda **_: (),
            )

        result = runtime.run(
            "research question",
            learning_context=context,
            strategy="research",
        )
        assert result.research_state is not None
        assert result.research_state.adaptive_learning is not None
        outcomes[arm] = result.research_state

    enabled = outcomes["retrieval_enabled"]
    disabled = outcomes["retrieval_disabled"]
    assert enabled.adaptive_learning.strategy.action == "CHANGE"
    assert enabled.adaptive_learning.strategy.strategy == "seek_fresh_independent_evidence"
    assert enabled.decision.action == "RESEARCH"
    assert disabled.adaptive_learning.strategy.action == "KEEP"
    assert disabled.adaptive_learning.strategy.strategy == "research"
    assert disabled.decision.action == "REVIEW"


def test_decision_loop_persisted_learning_remains_isolated_after_restart(tmp_path) -> None:
    """A fresh runtime must not import another explicit context's experience."""
    db_path = tmp_path / "anne.db"
    first_runtime = DecisionLoop(memory_db_path=str(db_path))
    first_runtime.orchestrator = _StubOrchestrator()
    first_runtime.research_loop.critic_loop = _StubCriticLoop()
    first_runtime.run(
        "research question",
        learning_context={"key": "task-a", "conditions": {"mode": "research"}},
        strategy="research",
    )

    unrelated_runtime = DecisionLoop(memory_db_path=str(db_path))
    unrelated_runtime.orchestrator = _StubOrchestrator()
    unrelated_runtime.research_loop.critic_loop = _StubCriticLoop()
    unrelated = unrelated_runtime.run(
        "research question",
        learning_context={"key": "task-b", "conditions": {"mode": "research"}},
        strategy="research",
    )

    assert unrelated.research_state is not None
    adaptation = unrelated.research_state.adaptive_learning
    assert adaptation is not None
    assert adaptation.strategy.action == "KEEP"
    assert adaptation.strategy.strategy == "research"
    assert unrelated.research_state.decision.action == "REVIEW"

def test_decision_loop_learning_is_reproducible_across_fresh_runtime_replicates(
    tmp_path,
) -> None:
    """Repeated isolated replicas must produce the same bounded handoff."""
    observed = []
    for replicate in range(5):
        db_path = tmp_path / f"replicate-{replicate}.db"
        context = {
            "key": "cgl-reproducibility",
            "conditions": {
                "mode": "research",
                "fixture": "evidence_gap",
                "replicate": replicate,
            },
        }
        seed_runtime = DecisionLoop(memory_db_path=str(db_path))
        seed_runtime.orchestrator = _StubOrchestrator(verification_status="UNVERIFIED")
        seed_runtime.research_loop.critic_loop = _StubCriticLoop()
        seed = seed_runtime.run(
            "research question", learning_context=context, strategy="research"
        )

        runtime = DecisionLoop(memory_db_path=str(db_path))
        runtime.orchestrator = _StubOrchestrator(verification_status="UNVERIFIED")
        runtime.research_loop.critic_loop = _StubCriticLoop()
        result = runtime.run(
            "research question", learning_context=context, strategy="research"
        )

        assert seed.research_state is not None
        assert result.research_state is not None
        assert result.research_state.adaptive_learning is not None
        adaptive = result.research_state.adaptive_learning
        assert adaptive.experience.factual_status == "UNVERIFIED"
        assert adaptive.experience.safe_to_reuse is False
        assert result.as_dict()["factual_status"] == "unverified"
        assert result.status != "EXECUTED"
        assert result.action == "REVIEW"
        observed.append(
            (
                adaptive.strategy.action,
                adaptive.strategy.strategy,
                result.research_state.decision.action,
            )
        )

    assert observed == [
        ("CHANGE", "seek_fresh_independent_evidence", "RESEARCH")
    ] * 5


def test_decision_loop_does_not_transfer_to_related_but_different_conditions_after_restart(
    tmp_path,
) -> None:
    """Same task key with changed conditions is not an exact-context match."""
    db_path = tmp_path / "anne.db"
    source_runtime = DecisionLoop(memory_db_path=str(db_path))
    source_runtime.orchestrator = _StubOrchestrator(verification_status="UNVERIFIED")
    source_runtime.research_loop.critic_loop = _StubCriticLoop()
    source_runtime.run(
        "research question",
        learning_context={
            "key": "transfer-check",
            "conditions": {"mode": "research", "source_count": 1, "freshness": "stale"},
        },
        strategy="research",
    )

    transfer_runtime = DecisionLoop(memory_db_path=str(db_path))
    transfer_runtime.orchestrator = _StubOrchestrator(verification_status="UNVERIFIED")
    transfer_runtime.research_loop.critic_loop = _StubCriticLoop()
    transfer = transfer_runtime.run(
        "research question",
        learning_context={
            "key": "transfer-check",
            "conditions": {"mode": "research", "source_count": 2, "freshness": "current"},
        },
        strategy="research",
    )

    assert transfer.research_state is not None
    adaptation = transfer.research_state.adaptive_learning
    assert adaptation is not None
    assert adaptation.strategy.action == "KEEP"
    assert adaptation.strategy.strategy == "research"
    assert adaptation.experience.factual_status == "UNVERIFIED"
    assert adaptation.experience.safe_to_reuse is False
    assert transfer.research_state.decision.action == "RESEARCH"
    assert transfer.status != "EXECUTED"