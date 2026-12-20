"""Immutable, reviewable artifacts for the bounded improvement loop."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

from anne.canonical_trace import CanonicalTrace


class ImprovementStage(StrEnum):
    """Ordered stages of a bounded improvement proposal."""

    RESEARCH = "RESEARCH"
    EVIDENCE = "EVIDENCE"
    VERIFY = "VERIFY"
    SYNTHESIZE = "SYNTHESIZE"
    PATCH = "PATCH"
    TEST = "TEST"
    REVIEW = "REVIEW"
    PR = "PR"


_STAGE_ORDER = tuple(ImprovementStage)


def _plain(value: Any) -> Any:
    if isinstance(value, CanonicalTrace):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    return value


@dataclass(frozen=True)
class ImprovementProposal:
    """A bounded proposal that can only reach PR/APPROVED with human direction."""

    trace: str | CanonicalTrace
    evidence_summary: Mapping[str, Any] = field(default_factory=dict)
    test_summary: Mapping[str, Any] = field(default_factory=dict)
    stage: ImprovementStage = ImprovementStage.RESEARCH
    status: str = "PROPOSED"
    target_branch: str = "feature"
    explicit_human_approval: bool = False
    human_directive_id: str | None = None

    def __post_init__(self) -> None:
        stage = ImprovementStage(self.stage)
        object.__setattr__(self, "stage", stage)
        if self.target_branch.casefold() in {"main", "master"}:
            raise ValueError("Protected branches cannot be improvement targets.")
        if self.status not in {"PROPOSED", "APPROVED"}:
            raise ValueError("Unsupported improvement proposal status.")
        if self.status == "APPROVED" and stage is not ImprovementStage.PR:
            raise ValueError("Only a PR-stage proposal can be APPROVED.")
        if (
            stage is ImprovementStage.PR or self.status == "APPROVED"
        ) and not self._human_gate_open:
            raise ValueError(
                "PR and APPROVED states require explicit human approval and directive."
            )

    @property
    def _human_gate_open(self) -> bool:
        return self.explicit_human_approval and bool(self.human_directive_id)

    def advance_to(
        self,
        stage: ImprovementStage,
        *,
        explicit_human_approval: bool | None = None,
        human_directive_id: str | None = None,
    ) -> ImprovementProposal:
        """Advance exactly one stage, requiring human approval at PR."""
        target = ImprovementStage(stage)
        current_index = _STAGE_ORDER.index(self.stage)
        if _STAGE_ORDER.index(target) != current_index + 1:
            raise ValueError("Improvement stages must advance in order.")
        approval = (
            self.explicit_human_approval
            if explicit_human_approval is None
            else explicit_human_approval
        )
        directive = (
            self.human_directive_id
            if human_directive_id is None
            else human_directive_id
        )
        return replace(
            self,
            stage=target,
            explicit_human_approval=approval,
            human_directive_id=directive,
        )

    def approve(
        self,
        *,
        explicit_human_approval: bool,
        human_directive_id: str,
    ) -> ImprovementProposal:
        """Record explicit human approval for a proposal already at PR."""
        if self.stage is not ImprovementStage.PR:
            raise ValueError("Only a PR-stage proposal can be APPROVED.")
        return replace(
            self,
            status="APPROVED",
            explicit_human_approval=explicit_human_approval,
            human_directive_id=human_directive_id,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic, JSON-compatible artifact representation."""
        return {
            "evidence_summary": _plain(self.evidence_summary),
            "explicit_human_approval": self.explicit_human_approval,
            "human_directive_id": self.human_directive_id,
            "stage": self.stage.value,
            "status": self.status,
            "target_branch": self.target_branch,
            "test_summary": _plain(self.test_summary),
            "trace": _plain(self.trace),
        }

    def to_json(self) -> str:
        """Serialize the artifact deterministically without escaping Unicode."""
        return json.dumps(
            self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
