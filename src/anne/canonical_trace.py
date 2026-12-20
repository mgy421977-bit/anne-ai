"""Backward-compatible adapter for the canonical CycleTrace contract.

CycleTrace (schema 1.3) is the sole runtime trace model. This adapter keeps
the historical CanonicalTrace 1.2 constructor and serialized field layout for
existing consumers while delegating normalization and JSON encoding to it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from anne.core.trace import TRACE_SCHEMA_VERSION, CycleTrace

_EMPTY: Mapping[str, Any] = MappingProxyType({})
_FAIL_CLOSED_AGENCY: Mapping[str, Any] = MappingProxyType(
    {"allowed": False, "human_review_required": True, "authorization": "DENIED"}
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
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    return value


@dataclass(frozen=True)
class CanonicalTrace:
    """Compatibility view of the v1.2 trace; runtime truth lives in CycleTrace."""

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

    def to_cycle_trace(self) -> CycleTrace:
        """Adapt legacy fields to the single v1.3 runtime contract."""
        if not self.cycle_id.strip():
            raise ValueError("cycle_id must not be empty for CycleTrace")
        return CycleTrace(
            cycle_id=self.cycle_id,
            status=self.status,
            schema_version=TRACE_SCHEMA_VERSION,
            parent_cycle_id=self.parent_cycle_id,
            lineage=self.lineage,
            retry_count=self.retry_count,
            stage_trace=self.stage_trace,
            intent=_plain(self.intent),
            hypotheses=tuple(_plain(item) for item in self.hypotheses),
            evidence=tuple(_plain(item) for item in self.evidence),
            joint_inferences=tuple(_plain(item) for item in self.joint_inferences),
            derived_hypotheses=tuple(_plain(item) for item in self.derived_hypotheses),
            re_evaluation={"records": _plain(self.re_evaluation)} if self.re_evaluation else {},
            verification=_plain(self.verification),
            decision=_plain(self.decision),
            agency=_plain(self.agency),
            provenance={"records": _plain(self.provenance)} if self.provenance else {},
            learning=_plain(self.learning),
            metrics=_plain(self.metrics),
            errors=tuple(_plain(item) for item in self.errors),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the historical v1.2 payload without changing consumer shape."""
        if not self.cycle_id.strip():
            # Preserve the legacy empty/default object; it is not a valid runtime trace.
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
        runtime_payload = self.to_cycle_trace().as_dict()
        # Keep the exact historical v1.2 key set and list-shaped fields.
        keys = (
            "agency", "cycle_id", "decision", "derived_hypotheses", "errors",
            "evidence", "hypotheses", "intent", "joint_inferences", "learning",
            "lineage", "metrics", "parent_cycle_id", "provenance",
            "re_evaluation", "retry_count", "schema_version", "stage_trace",
            "status", "verification",
        )
        payload = {key: _plain(runtime_payload[key]) for key in keys}
        payload["schema_version"] = self.schema_version
        payload["re_evaluation"] = _plain(self.re_evaluation)
        payload["provenance"] = _plain(self.provenance)
        return payload

    def to_json(self) -> str:
        """Serialize the compatibility payload deterministically."""
        return json.dumps(
            self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )


__all__ = ["CanonicalTrace"]
