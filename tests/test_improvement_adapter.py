import json

import pytest

from anne.canonical_trace import CanonicalTrace
from anne.improvement_adapter import (
    DraftPRArtifact,
    build_draft_pr_artifact,
)
from anne.improvement_loop import ImprovementProposal, ImprovementStage


def _approved_review_proposal(
    *,
    target_branch: str = "feature/issue-50",
) -> ImprovementProposal:
    return ImprovementProposal(
        trace=CanonicalTrace(cycle_id="cycle-50"),
        evidence_summary={"sources": 2, "özet": "kanıt"},
        test_summary={"passed": 4, "failed": 0},
        stage=ImprovementStage.REVIEW,
        target_branch=target_branch,
        explicit_human_approval=True,
        human_directive_id="directive-50",
    )


def test_approved_review_proposal_builds_deterministic_draft_payload() -> None:
    proposal = _approved_review_proposal()

    artifact = build_draft_pr_artifact(proposal)

    assert isinstance(artifact, DraftPRArtifact)
    assert artifact.target_branch == "feature/issue-50"
    assert artifact.title == "ANNE improvement proposal: cycle-50"
    assert artifact.is_draft is True
    assert artifact.auto_merge is False
    assert "cycle-50" in artifact.body_markdown
    assert '"sources": 2' in artifact.body_markdown
    assert '"passed": 4' in artifact.body_markdown
    assert "directive-50" in artifact.body_markdown
    assert "Explicit approval recorded after REVIEW" in artifact.body_markdown
    assert "Automatic merge is disabled" in artifact.body_markdown
    assert artifact.to_dict()["is_draft"] is True
    assert artifact.to_dict()["auto_merge"] is False


def test_unapproved_proposal_fails_closed() -> None:
    proposal = ImprovementProposal(
        trace="cycle-50",
        stage=ImprovementStage.REVIEW,
        target_branch="feature/issue-50",
        explicit_human_approval=False,
        human_directive_id="directive-50",
    )

    with pytest.raises(ValueError, match="Explicit human approval"):
        build_draft_pr_artifact(proposal)


def test_missing_human_directive_fails_closed() -> None:
    proposal = ImprovementProposal(
        trace="cycle-50",
        stage=ImprovementStage.REVIEW,
        target_branch="feature/issue-50",
        explicit_human_approval=True,
    )

    with pytest.raises(ValueError, match="human_directive_id"):
        build_draft_pr_artifact(proposal)


@pytest.mark.parametrize("branch", ["main", "master", "MAIN", "Master"])
def test_protected_target_branches_are_rejected(branch: str) -> None:
    with pytest.raises(ValueError, match="Protected branches"):
        _approved_review_proposal(target_branch=branch)


def test_to_json_is_deterministic_and_preserves_unicode() -> None:
    artifact = build_draft_pr_artifact(_approved_review_proposal())

    first = artifact.to_json()
    second = artifact.to_json()

    assert first == second
    assert json.loads(first) == artifact.to_dict()
    assert "kanıt" in first
    assert '"auto_merge":false' in first
    assert '"is_draft":true' in first
