"""Versioned, provider-independent canonical cognitive cycle trace."""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

TRACE_SCHEMA_VERSION = "1.3"


@dataclass(frozen=True)
class CycleTrace:
    """Canonical inspectable record for one bounded ANNE cognitive cycle."""

    cycle_id: str
    status: str
    stage_trace: tuple[str, ...] = ()
    schema_version: str = TRACE_SCHEMA_VERSION
    parent_cycle_id: str | None = None
    stop_reason: str = ""
    retry_count: int = 0
    lineage: tuple[str, ...] = ()
    intent: Mapping[str, Any] = field(default_factory=dict)
    hypotheses: tuple[Mapping[str, Any], ...] = ()
    evidence: tuple[Mapping[str, Any], ...] = ()
    joint_inferences: tuple[Mapping[str, Any], ...] = ()
    derived_hypotheses: tuple[Mapping[str, Any], ...] = ()
    re_evaluation: Mapping[str, Any] = field(default_factory=dict)
    verification: Mapping[str, Any] = field(default_factory=dict)
    decision: Mapping[str, Any] = field(default_factory=dict)
    agency: Mapping[str, Any] = field(default_factory=dict)
    provenance: Mapping[str, Any] = field(default_factory=dict)
    memory: Mapping[str, Any] = field(default_factory=dict)
    learning: Mapping[str, Any] = field(default_factory=dict)
    language: Mapping[str, Any] = field(default_factory=dict)
    language_corroboration: Mapping[str, Any] = field(default_factory=dict)
    metrics: Mapping[str, Any] = field(default_factory=dict)
    errors: tuple[Mapping[str, Any], ...] = ()

    def __post_init__(self) -> None:
        for name in ("cycle_id", "status", "schema_version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if isinstance(self.retry_count, bool) or not isinstance(self.retry_count, int):
            raise ValueError("retry_count must be an integer")
        if self.retry_count < 0:
            raise ValueError("retry_count must be non-negative")
        if self.parent_cycle_id == self.cycle_id:
            raise ValueError("parent_cycle_id must differ from cycle_id")
        for name in (
            "intent", "re_evaluation", "verification", "decision", "agency",
            "provenance", "memory", "learning", "language",
            "language_corroboration", "metrics",
        ):
            if not isinstance(getattr(self, name), Mapping):
                raise ValueError(f"{name} must be a mapping")
        for name in (
            "stage_trace", "lineage", "hypotheses", "evidence",
            "joint_inferences", "derived_hypotheses", "errors",
        ):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise ValueError(f"{name} must be a tuple")
        if any(not isinstance(item, str) for item in self.stage_trace + self.lineage):
            raise ValueError("stage_trace and lineage entries must be strings")
        for name in ("hypotheses", "evidence", "joint_inferences", "derived_hypotheses", "errors"):
            if any(not isinstance(item, Mapping) for item in getattr(self, name)):
                raise ValueError(f"{name} entries must be mappings")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(
            self.as_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> CycleTrace:
        """Validate and restore a serialized canonical trace payload."""
        if not isinstance(payload, Mapping):
            raise TypeError("trace payload must be a mapping")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(payload) - allowed
        if unknown:
            raise ValueError(f"unknown trace fields: {', '.join(sorted(unknown))}")
        data = dict(payload)
        sequence_fields = (
            "stage_trace", "lineage", "hypotheses", "evidence",
            "joint_inferences", "derived_hypotheses", "errors",
        )
        for key in sequence_fields:
            value = data.get(key, ())
            if isinstance(value, (str, bytes)) or not isinstance(value, (tuple, list)):
                raise ValueError(f"{key} must be a list or tuple")
            data[key] = tuple(value)
        return cls(**data)


def trace_from_runtime(
    *,
    cycle_id: str,
    status: str,
    stage_trace: tuple[str, ...],
    stop_reason: str,
    retry_count: int,
    lineage: tuple[str, ...],
    output: Mapping[str, Any] | None = None,
    context: Mapping[str, Any] | None = None,
    learning_context: Mapping[str, Any] | None = None,
    strategy: str | None = None,
    language: Mapping[str, Any] | None = None,
    memory: Mapping[str, Any] | None = None,
) -> CycleTrace:
    """Copy explicit runtime observations without inferring truth or authority."""
    output = dict(output or {})
    context = dict(context or {})
    verification: dict[str, Any] = {
        key: context[key]
        for key in (
            "verification_status",
            "verification_sources",
            "verification_reason",
            "evidence_status",
            "evidence_verified",
        )
        if key in context
    }
    decision: dict[str, Any] = {
        key: output[key]
        for key in ("verdict", "action", "reason", "factual_status")
        if key in output
    }
    agency: dict[str, Any] = {
        key: output[key]
        for key in ("agency_decision", "agency_reason", "human_review_required")
        if key in output
    }
    intent: dict[str, Any] = {
        key: context[key]
        for key in ("intent", "intent_confidence", "ambiguity", "requires_evidence")
        if key in context
    }
    learning: dict[str, Any] = {}
    if learning_context is not None:
        learning["context"] = dict(learning_context)
    if strategy is not None and strategy.strip():
        learning["strategy"] = strategy
    return CycleTrace(
        cycle_id=cycle_id,
        parent_cycle_id=lineage[-2] if len(lineage) > 1 else None,
        status=status,
        stage_trace=stage_trace,
        stop_reason=stop_reason,
        retry_count=retry_count,
        lineage=lineage,
        intent=intent,
        joint_inferences=tuple(context.get("joint_inferences", ())),
        derived_hypotheses=tuple(context.get("derived_hypotheses", ())),
        re_evaluation=dict(context.get("re_evaluation", {})),
        verification=verification,
        decision=decision,
        agency=agency,
        memory=dict(memory or {}),
        learning=learning,
        language=dict(language or {}),
    )


__all__ = ["TRACE_SCHEMA_VERSION", "CycleTrace", "trace_from_runtime"]
