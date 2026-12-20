"""Pure adapter from approved improvement proposals to draft PR artifacts."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from anne.canonical_trace import CanonicalTrace
from anne.improvement_loop import ImprovementProposal, ImprovementStage


def _plain(value: Any) -> Any:
    """Convert supported trace and summary values to JSON-compatible data."""
    if isinstance(value, CanonicalTrace):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    return value


def _json_text(value: Any) -> str:
    """Serialize values in a stable, human-readable representation."""
    return json.dumps(
        _plain(value),
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    )


def _trace_id(trace: str | CanonicalTrace) -> str:
    identifier = trace if isinstance(trace, str) else trace.cycle_id
    if not identifier.strip():
        raise ValueError("A non-empty trace ID is required for a draft PR artifact.")
    return identifier


@dataclass(frozen=True)
class DraftPRArtifact:
    """Deterministic draft pull-request content; it never performs GitHub actions."""

    target_branch: str
    title: str
    body_markdown: str
    is_draft: bool = field(default=True, init=False)
    auto_merge: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if self.target_branch.strip().casefold() in {"main", "master"}:
            raise ValueError("Protected branches cannot be draft PR targets.")

    def to_dict(self) -> dict[str, Any]:
        """Return the complete draft PR payload as plain data."""
        return {
            "auto_merge": self.auto_merge,
            "body_markdown": self.body_markdown,
            "is_draft": self.is_draft,
            "target_branch": self.target_branch,
            "title": self.title,
        }

    def to_json(self) -> str:
        """Serialize the payload deterministically without escaping Unicode."""
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )


def build_draft_pr_artifact(
    proposal: ImprovementProposal,
    *,
    title: str | None = None,
) -> DraftPRArtifact:
    """Build a dry-run Draft PR artifact from a human-approved REVIEW proposal.

    This pure function creates content only. It does not create a branch, commit,
    pull request, or invoke any external service.
    """
    if proposal.stage is not ImprovementStage.REVIEW:
        raise ValueError("A proposal must be at REVIEW before draft PR preparation.")
    if not proposal.explicit_human_approval:
        raise ValueError("Explicit human approval is required.")
    if not proposal.human_directive_id or not proposal.human_directive_id.strip():
        raise ValueError("A non-empty human_directive_id is required.")

    target_branch = proposal.target_branch.strip()
    if target_branch.casefold() in {"main", "master"}:
        raise ValueError("Protected branches cannot be draft PR targets.")

    identifier = _trace_id(proposal.trace)
    artifact_title = title or f"ANNE improvement proposal: {identifier}"
    if not artifact_title.strip():
        raise ValueError("Draft PR title cannot be empty.")

    body = "\n".join(
        (
            "## Improvement proposal",
            "",
            f"- **Trace ID:** `{identifier}`",
            f"- **Target branch:** `{target_branch}`",
            f"- **Human directive:** `{proposal.human_directive_id}`",
            "- **Human approval:** Explicit approval recorded after REVIEW.",
            "",
            "## Evidence summary",
            "",
            "```json",
            _json_text(proposal.evidence_summary),
            "```",
            "",
            "## Test summary",
            "",
            "```json",
            _json_text(proposal.test_summary),
            "```",
            "",
            "> This artifact is a dry-run draft. No Git operation or pull request "
            "has been performed.",
            "> Automatic merge is disabled. A human must inspect and approve any "
            "subsequent action.",
        )
    )

    return DraftPRArtifact(
        target_branch=target_branch,
        title=artifact_title,
        body_markdown=body,
    )


__all__ = ["DraftPRArtifact", "build_draft_pr_artifact"]
