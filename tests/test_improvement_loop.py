import json

import pytest

from anne.improvement_loop import ImprovementProposal, ImprovementStage


def _advance_to_review() -> ImprovementProposal:
    proposal = ImprovementProposal(trace="trace-1")
    for stage in (
        ImprovementStage.EVIDENCE,
        ImprovementStage.VERIFY,
        ImprovementStage.SYNTHESIZE,
        ImprovementStage.PATCH,
        ImprovementStage.TEST,
        ImprovementStage.REVIEW,
    ):
        proposal = proposal.advance_to(stage)
    return proposal


def test_valid_stage_sequence_reaches_review_then_pr_with_human_gate() -> None:
    proposal = _advance_to_review()
    assert proposal.stage is ImprovementStage.REVIEW

    proposal = proposal.advance_to(
        ImprovementStage.PR,
        explicit_human_approval=True,
        human_directive_id="directive-50",
    )
    assert proposal.stage is ImprovementStage.PR
    assert proposal.status == "PROPOSED"

    approved = proposal.approve(
        explicit_human_approval=True,
        human_directive_id="directive-50",
    )
    assert approved.status == "APPROVED"


def test_pr_and_approved_require_explicit_human_gate() -> None:
    proposal = _advance_to_review()

    with pytest.raises(ValueError, match="human approval"):
        proposal.advance_to(ImprovementStage.PR)

    with pytest.raises(ValueError, match="human approval"):
        ImprovementProposal(
            trace="trace-1",
            stage=ImprovementStage.PR,
            status="APPROVED",
        )


def test_main_and_master_are_rejected_as_target_branches() -> None:
    for branch in ("main", "master"):
        with pytest.raises(ValueError, match="Protected branches"):
            ImprovementProposal(trace="trace-1", target_branch=branch)


def test_serialization_is_deterministic() -> None:
    proposal = ImprovementProposal(
        trace="trace-1",
        evidence_summary={"sources": 2, "özet": "kanıt"},
        test_summary={"passed": 4},
    )

    first = proposal.to_json()
    second = proposal.to_json()

    assert first == second
    assert json.loads(first) == proposal.to_dict()
    assert "kanıt" in first
