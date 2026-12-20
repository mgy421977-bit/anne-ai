"""Immutable, provider-independent canonical cycle trace.

The model is intentionally observational. Its conservative defaults never grant
authorization or imply that an unverified result is safe to execute.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

_EMPTY: Mapping[str, Any] = MappingProxyType({})
_FAIL_CLOSED_AGENCY: Mapping[str, Any] = MappingProxyType(
    {
        "allowed": False,
        "human_review_required": True,
        "authorization": "DENIED",
    }
)
_FAIL_CLOSED_DECISION: Mapping[str, Any] = MappingProxyType(
    {
        "action": "REVIEW",
        "verdict": "UNKNOWN",
        "reason": "No explicit decision was recorded.",
    }
)


def _plain(value: Any) -> Any:
    """Convert nested immutable containers into JSON-compatible plain values."""
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


@dataclass(frozen=True)
class CanonicalTrace:
    """Versioned observation record for one bounded cognitive cycle."""

    cycle_id: str = ""
    status: str = "UNVERIFIED"
    schema_version: str = "1.2"
    parent_cycle_id: str | None = None
    lineage: tuple[str, ...] = ()
    retry_count: int = 0
    stage_trace: tuple[str, ...] = ()
    intent: Mapping[str, Any] = field(default_factory=lambda: _EMPTY)
    hypotheses: tuple[Mapping[str, Any], ...] = ()
    evidence: tuple[Mapping[str, Any], ...] = ()
    joint_inferences: tuple[Mapping[str, Any], ...] = ()
    derived_hypotheses: tuple[Mapping[str, Any], ...] = ()
    re_evaluation: tuple[Mapping[str, Any], ...] = ()
    verification: Mapping[str, Any] = field(default_factory=lambda: _EMPTY)
    decision: Mapping[str, Any] = field(default_factory=lambda: _FAIL_CLOSED_DECISION)
    agency: Mapping[str, Any] = field(default_factory=lambda: _FAIL_CLOSED_AGENCY)
    provenance: tuple[Mapping[str, Any], ...] = ()
    learning: Mapping[str, Any] = field(default_factory=lambda: _EMPTY)
    metrics: Mapping[str, Any] = field(default_factory=lambda: _EMPTY)
    errors: tuple[Mapping[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic, JSON-compatible representation."""
        return {
            "agency": _plain(self.agency),
            "cycle_id": self.cycle_id,
            "decision": _plain(self.decision),
            "derived_hypotheses": _plain(self.derived_hypotheses),
            "errors": _plain(self.errors),
            "evidence": _plain(self.evidence),
            "hypotheses": _plain(self.hypotheses),
            "intent": _plain(self.intent),
            "joint_inferences": _plain(self.joint_inferences),
            "learning": _plain(self.learning),
            "lineage": _plain(self.lineage),
            "metrics": _plain(self.metrics),
            "parent_cycle_id": self.parent_cycle_id,
            "provenance": _plain(self.provenance),
            "re_evaluation": _plain(self.re_evaluation),
            "retry_count": self.retry_count,
            "schema_version": self.schema_version,
            "stage_trace": _plain(self.stage_trace),
            "status": self.status,
            "verification": _plain(self.verification),
        }

    def to_json(self) -> str:
        """Serialize the trace deterministically without escaping Unicode."""
        return json.dumps(
            self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
