"""End-to-end tests for the Issue #50 bounded improvement artifact chain."""

from dataclasses import replace

import pytest

from anne.canonical_trace import CanonicalTrace
from anne.improvement_adapter import DraftPRArtifact, build_draft_pr_artifact
from anne.improvement_loop import ImprovementProposal, ImprovementStage


def _proposal_through_review(
    *,
    target_branch: str = "feature/issue-50-e2e",
) -> ImprovementProposal:
    trace = CanonicalTrace(cycle_id="issue-50-e2e-trace-001")
    proposal = ImprovementProposal(
        trace=trace,
        evidence_summary={"evidence_count": 2, "source": "e2e-fixture"},
        test_summary={"passed": 3, "failed": 0},
        target_branch=target_branch,
    )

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


def test_happy_path_builds_deterministic_draft_pr_end_to_end() -> None:
    reviewed = _proposal_through_review()
    approved = replace(
        reviewed,
        explicit_human_approval=True,
        human_directive_id="human-directive-issue-50-001",
    )

    first = build_draft_pr_artifact(approved)
    second = build_draft_pr_artifact(approved)

    assert isinstance(first, DraftPRArtifact)
    assert first == second
    assert first.is_draft is True
    assert first.auto_merge is False
    assert first.target_branch == "feature/issue-50-e2e"

    trace_id = "issue-50-e2e-trace-001"
    directive_id = "human-directive-issue-50-001"
    first_json = first.to_json()
    second_json = second.to_json()

    assert trace_id in first.body_markdown
    assert directive_id in first.body_markdown
    assert trace_id in first_json
    assert directive_id in first_json
    assert first_json.encode("utf-8") == second_json.encode("utf-8")
    assert first.to_dict()["is_draft"] is True
    assert first.to_dict()["auto_merge"] is False


@pytest.mark.parametrize(
    ("explicit_human_approval", "human_directive_id"),
    [
        (False, "human-directive-issue-50-001"),
        (True, None),
        (True, ""),
    ],
)
def test_fail_closed_without_complete_human_approval(
    explicit_human_approval: bool,
    human_directive_id: str | None,
) -> None:
    reviewed = _proposal_through_review()
    proposal = replace(
        reviewed,
        explicit_human_approval=explicit_human_approval,
        human_directive_id=human_directive_id,
    )

    with pytest.raises(ValueError):
        build_draft_pr_artifact(proposal)


@pytest.mark.parametrize("target_branch", ["main", "master"])
def test_protected_branches_are_rejected_before_artifact_creation(
    target_branch: str,
) -> None:
    with pytest.raises(ValueError, match="Protected branches"):
        _proposal_through_review(target_branch=target_branch)
