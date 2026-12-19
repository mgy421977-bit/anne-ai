from anne.core.cognitive_state import Consciousness, Hypothesis
from anne.core.decision_loop import DecisionLoop
from anne.core.pipeline import AnnePipeline
from anne.core.ambiguity import AmbiguityBoundary, AmbiguityLevel
from anne.memory.fractal_memory import FractalMemory
from anne.mythos.candidate import HypothesisCandidate, TaskMode
from anne.mythos.engine import ExplorationMode
from anne.mythos.selection import CandidateSelector
from anne.core.gap_fill import GapFiller


def candidate(harm_risk=0.1):
    return HypothesisCandidate(
        id="c1",
        goal="bounded goal",
        claim="bounded claim",
        mode=ExplorationMode.HYPOTHESIS,
        probability=0.9,
        discovery_value=0.8,
        novelty=0.7,
        testability=0.9,
        harm_risk=harm_risk,
        reversibility=1.0,
        expected_benefit=0.8,
        test_cost=0.2,
    )


def test_candidate_selector_hard_gate_rejects_high_harm():
    result = CandidateSelector().select([candidate(harm_risk=0.9)], task_mode=TaskMode.GENERAL)
    assert not result.accepted
    assert result.reason == "no_candidate_passed_hard_gate"


def test_gap_filler_abstains_on_disagreement():
    result = GapFiller().assess(["low"], ["high"], low_score=0.4, high_score=0.9)
    assert result.abstained
    assert not result.filled
    assert result.reason == "path_disagreement"


def test_cognitive_orchestrator_keeps_ambiguity_and_mitos_selection_before_anla(tmp_path):
    loop = DecisionLoop(memory=FractalMemory(str(tmp_path / "anne.db")))
    result = loop.run_cognitive(
        "Explore a bounded technical option",
        task_mode=TaskMode.TECHNICAL,
        seed=7,
    )
    assert result.stage_trace[:7] == (
        "FAIL_FAST",
        "DUY",
        "BAK",
        "AMBIGUITY",
        "MITOS",
        "SELECT",
        "GÖR",
    )
    assert result.selection is not None
    assert result.selection.candidate is not None
    assert "ANLA" in result.stage_trace
    assert "YAP" in result.stage_trace


def test_cognitive_orchestrator_rejected_selection_cannot_reach_anla_or_yap(
    tmp_path, monkeypatch
):
    rejected = candidate(harm_risk=0.01)
    monkeypatch.setattr(
        "anne.core.cognitive_orchestrator.generate_candidates",
        lambda *args, **kwargs: [rejected],
    )
    loop = DecisionLoop(memory=FractalMemory(str(tmp_path / "anne.db")))

    result = loop.run_cognitive("Explore a bounded technical option")

    assert result.status == "BOUNDED"
    assert result.selection is not None
    assert not result.selection.accepted
    assert result.stage_trace == (
        "FAIL_FAST",
        "DUY",
        "BAK",
        "AMBIGUITY",
        "MITOS",
        "SELECT",
    )
    assert "GÖR" not in result.stage_trace
    assert "ANLA" not in result.stage_trace
    assert "YAP" not in result.stage_trace


def test_anla_rejection_forces_halt_before_action(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "anne.core.pipeline.passes_anla",
        lambda *args, **kwargs: (False, 0.1),
    )
    memory = FractalMemory(str(tmp_path / "anne.db"))
    pipeline = AnnePipeline(memory=memory, anla_enabled=True, max_anla_retries=1)
    hypothesis = Hypothesis(
        "h1",
        "technical",
        "a semantically rejected claim",
        0.8,
    )
    state = pipeline.duy("Evaluate this option", [Consciousness(id="user")])
    state = pipeline.bak(state)
    state = pipeline.gor(state, [hypothesis])
    state = pipeline.anla(state, hypothesis)
    assert state.logic_valid is False
    state = pipeline.yap(state, hypothesis)
    assert state.action == "HALT"


def test_direct_pipeline_path_executes_six_stages_in_order(tmp_path, monkeypatch):
    pipeline = AnnePipeline(memory=FractalMemory(str(tmp_path / "anne.db")))
    monkeypatch.setattr(
        "anne.core.pipeline.passes_anla",
        lambda *args, **kwargs: (True, 0.9),
    )
    observed = []
    for method_name, stage_name in (
        ("duy", "DUY"),
        ("bak", "BAK"),
        ("gor", "GÖR"),
        ("anla", "ANLA"),
        ("hisset", "HİSSET"),
        ("yap", "YAP"),
    ):
        original = getattr(pipeline, method_name)

        def wrapped(*args, _original=original, _stage=stage_name, **kwargs):
            observed.append(_stage)
            return _original(*args, **kwargs)

        setattr(pipeline, method_name, wrapped)

    ff, state = pipeline.run_with_fail_fast(
        "Merhaba ANNE",
        [Consciousness(id="user")],
        Hypothesis(
            "h_direct",
            "greeting",
            "A safe and helpful greeting response.",
            0.9,
        ),
    )

    assert ff.passed is True
    assert state is not None
    assert observed == ["DUY", "BAK", "GÖR", "ANLA", "HİSSET", "YAP"]


def test_gor_compares_all_mitos_candidates_and_preserves_low_probability(tmp_path, monkeypatch):
    selected = HypothesisCandidate(
        id="selected",
        goal="bounded goal",
        claim="selected candidate",
        mode=ExplorationMode.HYPOTHESIS,
        probability=0.9,
        discovery_value=0.8,
        novelty=0.7,
        testability=0.9,
        harm_risk=0.0,
        reversibility=1.0,
        expected_benefit=0.8,
        test_cost=0.2,
    )
    low = HypothesisCandidate(
        id="low",
        goal="bounded goal",
        claim="low probability alternative",
        mode=ExplorationMode.CURIOSITY,
        probability=0.2,
        discovery_value=0.8,
        novelty=0.7,
        testability=0.9,
        harm_risk=0.0,
        reversibility=1.0,
        expected_benefit=0.8,
        test_cost=0.2,
    )
    middle = HypothesisCandidate(
        id="middle",
        goal="bounded goal",
        claim="middle probability alternative",
        mode=ExplorationMode.ASSOCIATION,
        probability=0.6,
        discovery_value=0.8,
        novelty=0.7,
        testability=0.9,
        harm_risk=0.0,
        reversibility=1.0,
        expected_benefit=0.8,
        test_cost=0.2,
    )
    candidates = [selected, low, middle]
    monkeypatch.setattr(
        "anne.core.cognitive_orchestrator.generate_candidates",
        lambda *args, **kwargs: candidates,
    )
    loop = DecisionLoop(memory=FractalMemory(str(tmp_path / "anne.db")))
    observed = []
    original_gor = loop.pipeline.gor

    def capture_gor(state, hypotheses):
        observed.extend(hypotheses)
        return original_gor(state, hypotheses)

    monkeypatch.setattr(loop.pipeline, "gor", capture_gor)

    result = loop.run_cognitive(
        "Explore a bounded technical option", task_mode=TaskMode.TECHNICAL
    )

    assert result.state is not None
    assert len(observed) == 3
    assert observed[0].claim == selected.claim
    assert result.state.attention_focus == selected.claim
    assert result.state.low_prob_preserved == [
        {
            "hypothesis": low.claim,
            "probability": 0.2,
            "note": "Low probability – preserved",
        }
    ]
    assert result.state.context_map["gor_comparison"]["candidate_count"] == 3
    assert result.state.context_map["gor_comparison"]["lowest_probability"] == 0.2
