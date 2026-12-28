from anne.learning.context_fingerprint import ExplicitContextFingerprint
from anne.learning.contextual_strategy import (
    ContextualStrategySelector,
    StrategyContext,
)
from anne.learning.experience_learning import Experience


def _experience(
    cycle_id: str,
    strategy: str,
    outcome: str,
    failure_class: str,
    context_key: str = "test_context",
    conditions: tuple[tuple[str, str], ...] = (("mode", "test"),),
) -> Experience:
    return Experience(
        source_cycle_id=cycle_id,
        outcome=outcome,
        failure_class=failure_class,
        strategy=strategy,
        lesson="observed",
        safe_to_reuse=False,
        factual_status="UNVERIFIED",
        context_key=context_key,
        context_conditions=conditions,
    )


def test_selector_prefers_observed_success_in_same_failure_context() -> None:
    experiences = (
        _experience("a1", "research", "FAILURE", "evidence_gap"),
        _experience(
            "a2",
            "recheck_independent_evidence",
            "SUCCESS",
            "evidence_gap",
        ),
        _experience(
            "a3",
            "recheck_independent_evidence",
            "SUCCESS",
            "evidence_gap",
        ),
        _experience("a4", "research", "FAILURE", "evidence_gap"),
    )

    result = ContextualStrategySelector().select(
        StrategyContext("evidence_gap", "test_context", (("mode", "test"),)),
        experiences,
        ("research", "recheck_independent_evidence"),
    )

    assert result.strategy == "recheck_independent_evidence"
    assert result.selected_by_observation is True
    assert result.candidates[0].strategy == "recheck_independent_evidence"
    assert result.candidates[0].successes == 2


def test_selector_does_not_transfer_results_across_failure_contexts() -> None:
    experiences = (
        _experience("a1", "research", "FAILURE", "evidence_gap"),
        _experience("a2", "research", "SUCCESS", "semantic"),
    )

    result = ContextualStrategySelector().select(
        StrategyContext("evidence_gap", "test_context", (("mode", "test"),)),
        experiences,
        ("research", "recheck_independent_evidence"),
    )

    assert result.strategy == "research"
    assert result.candidates[0].failures == 1
    assert result.candidates[0].successes == 0


def test_selector_requires_exact_context_key_and_conditions() -> None:
    experiences = (
        _experience(
            "a1",
            "research",
            "FAILURE",
            "evidence_gap",
            "web_research",
            (("source_count", "1"), ("freshness", "stale")),
        ),
        _experience(
            "a2",
            "recheck_independent_evidence",
            "SUCCESS",
            "evidence_gap",
            "web_research",
            (("source_count", "2"), ("freshness", "current")),
        ),
    )

    result = ContextualStrategySelector().select(
        StrategyContext(
            "evidence_gap",
            "web_research",
            (("freshness", "current"), ("source_count", "2")),
        ),
        experiences,
        ("research", "recheck_independent_evidence"),
    )

    assert result.strategy == "recheck_independent_evidence"
    assert result.candidates[0].successes == 1
    assert result.candidates[0].observations == 1


def test_selector_does_not_transfer_same_failure_class_across_conditions() -> None:
    experiences = (
        _experience(
            "a1",
            "research",
            "SUCCESS",
            "evidence_gap",
            "web_research",
            (("source_count", "1"),),
        ),
    )

    result = ContextualStrategySelector().select(
        StrategyContext(
            "evidence_gap",
            "web_research",
            (("source_count", "2"),),
        ),
        experiences,
        ("research",),
    )

    assert result.selected_by_observation is False
    assert result.reason == "no_observed_candidate_for_exact_context"


def test_selector_is_deterministic_when_rates_tie() -> None:
    experiences = (
        _experience("a1", "research", "SUCCESS", "factual"),
        _experience("a2", "alternative", "SUCCESS", "factual"),
    )

    result = ContextualStrategySelector().select(
        StrategyContext("factual", "test_context", (("mode", "test"),)),
        experiences,
        ("research", "alternative"),
    )

    assert result.strategy == "research"


def test_selector_does_not_invent_missing_strategy() -> None:
    result = ContextualStrategySelector().select(
        StrategyContext("logical", "test_context", (("mode", "test"),)),
        (),
        ("research",),
    )

    assert result.strategy == "research"
    assert result.selected_by_observation is False


def test_selector_bounds_candidates_and_history() -> None:
    experiences = tuple(
        _experience(
            f"cycle-{index}",
            "research",
            "SUCCESS",
            "evidence_gap",
        )
        for index in range(4)
    )

    result = ContextualStrategySelector(
        max_experiences=2,
        max_candidates=1,
    ).select(
        StrategyContext("evidence_gap", "test_context", (("mode", "test"),)),
        experiences,
        ("research", "alternative"),
    )

    assert result.candidates[0].observations == 2
    assert result.candidates[0].source_cycle_ids == ("cycle-2", "cycle-3")


def test_experience_learner_uses_only_explicit_trace_context() -> None:
    from anne.core.trace import CycleTrace
    from anne.learning.experience_learning import ExperienceLearner

    trace = CycleTrace(
        cycle_id="c1",
        status="FAILED",
        stop_reason="evidence_gap",
        learning={
            "context": {
                "key": "web_research",
                "conditions": {
                    "source_count": 2,
                    "freshness": "current",
                },
            }
        },
    )
    experience = ExperienceLearner().from_trace(trace, strategy="research")
    assert experience.context_key == "web_research"
    assert experience.context_conditions == (
        ("freshness", "current"),
        ("source_count", "2"),
    )


def test_experience_learner_does_not_invent_context() -> None:
    from anne.core.trace import CycleTrace
    from anne.learning.experience_learning import ExperienceLearner

    trace = CycleTrace(
        cycle_id="c2",
        status="FAILED",
        stop_reason="evidence_gap",
    )
    experience = ExperienceLearner().from_trace(trace, strategy="research")
    assert experience.context_key == ""
    assert experience.context_conditions == ()


def test_context_fingerprint_rejects_unbounded_condition_input() -> None:
    result = ExplicitContextFingerprint.from_context(
        {"conditions": {str(index): index for index in range(20)}},
        max_conditions=4,
    )
    assert len(result.conditions) == 4


def test_conflicting_failure_classes_force_strategy_abstention() -> None:
    from anne.learning.strategy_adaptation import StrategyAdapter

    experiences = (
        _experience("conflict-a", "research", "FAILURE", "evidence_gap"),
        _experience("conflict-b", "research", "FAILURE", "semantic"),
    )

    decision = StrategyAdapter().adapt(
        "research",
        experiences,
        context_key="test_context",
        context_conditions=(("mode", "test"),),
    )

    assert decision.action == "ABSTAIN"
    assert decision.strategy == "reassess_without_assuming_cause"
    assert decision.reason == "repeated_failures_have_different_causes"


def test_mixed_success_and_failure_remain_visible_as_conflicting_evidence() -> None:
    experiences = (
        _experience("mixed-success", "research", "SUCCESS", "evidence_gap"),
        _experience("mixed-failure", "research", "FAILURE", "evidence_gap"),
    )

    result = ContextualStrategySelector().select(
        StrategyContext("evidence_gap", "test_context", (("mode", "test"),)),
        experiences,
        ("research",),
    )

    assert result.selected_by_observation is True
    assert result.candidates[0].observations == 2
    assert result.candidates[0].successes == 1
    assert result.candidates[0].failures == 1
    assert result.candidates[0].success_rate == 0.5


def test_unverified_success_is_currently_counted_by_contextual_selector() -> None:
    from dataclasses import replace

    unverified_success = replace(
        _experience("unverified-success", "research", "SUCCESS", "evidence_gap"),
        factual_status="UNVERIFIED",
        safe_to_reuse=False,
    )

    result = ContextualStrategySelector().select(
        StrategyContext("evidence_gap", "test_context", (("mode", "test"),)),
        (unverified_success,),
        ("research",),
    )

    # Characterization test: this exposes a safety gap, not desired policy.
    # The selector currently scores outcomes without filtering evidence status.
    assert result.selected_by_observation is True
    assert result.candidates[0].successes == 1
    assert unverified_success.factual_status == "UNVERIFIED"
    assert unverified_success.safe_to_reuse is False


def test_related_context_is_not_automatically_transferred() -> None:
    related_success = _experience(
        "related-success",
        "recheck_independent_evidence",
        "SUCCESS",
        "evidence_gap",
        "web_research",
        (("source_count", "1"), ("freshness", "stale")),
    )

    result = ContextualStrategySelector().select(
        StrategyContext(
            "evidence_gap",
            "web_research",
            (("source_count", "2"), ("freshness", "current")),
        ),
        (related_success,),
        ("research", "recheck_independent_evidence"),
    )

    assert result.selected_by_observation is False
    assert result.strategy == "research"
    assert result.reason == "no_observed_candidate_for_exact_context"

