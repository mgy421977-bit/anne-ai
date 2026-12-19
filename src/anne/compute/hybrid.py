"""Prototype hybrid compute routing for local devices and Kaggle TPU workers.

The Kaggle path is intentionally an offline job-package adapter: it never assumes
that a notebook is running, and it never promotes a remote result into memory.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from anne.safety.policy import redact_data


class ComputeTarget(StrEnum):
    LOCAL = "local"
    KAGGLE_TPU = "kaggle_tpu"


class PrivacyLevel(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    SENSITIVE = "sensitive"


@dataclass(frozen=True)
class TaskProfile:
    """Deterministic resource and privacy facts used by the router."""

    task: str
    estimated_tokens: int = 0
    estimated_memory_gb: float = 0.0
    requires_training: bool = False
    requires_tpu: bool = False
    privacy_level: PrivacyLevel = PrivacyLevel.INTERNAL

    def validate(self) -> None:
        if not self.task.strip():
            raise ValueError("task is required")
        if self.estimated_tokens < 0 or self.estimated_memory_gb < 0:
            raise ValueError("resource estimates cannot be negative")


@dataclass(frozen=True)
class RouteDecision:
    target: ComputeTarget
    reason: str
    redaction_required: bool


@dataclass(frozen=True)
class KaggleJobPackage:
    """Portable, redacted input package for a user-started Kaggle notebook."""

    job_id: str
    task: str
    profile: TaskProfile
    payload: dict[str, Any]
    input_sha256: str
    protocol: str = "ANNE-KAGGLE-JOB"
    protocol_version: str = "1.0"

    def as_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "protocol_version": self.protocol_version,
            "job_id": self.job_id,
            "task": self.task,
            "profile": {
                "estimated_tokens": self.profile.estimated_tokens,
                "estimated_memory_gb": self.profile.estimated_memory_gb,
                "requires_training": self.profile.requires_training,
                "requires_tpu": self.profile.requires_tpu,
                "privacy_level": self.profile.privacy_level.value,
            },
            "payload": self.payload,
            "input_sha256": self.input_sha256,
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class KaggleResult:
    """Untrusted worker output with local hash and input-correlation metadata.

    A matching input hash is not worker authentication, output correctness,
    reproducibility, or remote execution attestation.
    """

    job_id: str
    output: Any
    input_sha256: str
    output_sha256: str
    input_matched: bool = True
    output_hashed: bool = True

    @property
    def verified(self) -> bool:
        """Compatibility field: remote worker results are never verified here."""
        return False


class LocalHandler(Protocol):
    def __call__(self, task: str, payload: dict[str, Any]) -> Any: ...


class HybridComputeRouter:
    """Route small/private work locally and large tensor work to Kaggle packages."""

    def route(self, profile: TaskProfile) -> RouteDecision:
        profile.validate()
        if profile.privacy_level == PrivacyLevel.SENSITIVE:
            return RouteDecision(ComputeTarget.LOCAL, "sensitive data stays on device", False)
        if (
            profile.requires_tpu
            or profile.requires_training
            or profile.estimated_memory_gb >= 16
            or profile.estimated_tokens > 8_000
        ):
            return RouteDecision(
                ComputeTarget.KAGGLE_TPU, "workload exceeds local prototype limits", True
            )
        return RouteDecision(ComputeTarget.LOCAL, "workload fits local device", False)

    @staticmethod
    def create_kaggle_package(profile: TaskProfile, payload: dict[str, Any]) -> KaggleJobPackage:
        profile.validate()
        clean_payload = redact_data(payload)
        canonical = json.dumps(
            clean_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        input_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        job_id = (
            f"job_{hashlib.sha256((profile.task + ':' + input_sha256).encode()).hexdigest()[:24]}"
        )
        return KaggleJobPackage(job_id, profile.task, profile, clean_payload, input_sha256)

    @staticmethod
    def execute_local(profile: TaskProfile, payload: dict[str, Any], handler: LocalHandler) -> Any:
        decision = HybridComputeRouter().route(profile)
        if decision.target != ComputeTarget.LOCAL:
            raise RuntimeError("task is routed to Kaggle TPU, not local execution")
        return handler(profile.task, redact_data(payload))

    @staticmethod
    def inspect_kaggle_result(
        package: KaggleJobPackage, output: Any, input_sha256: str
    ) -> KaggleResult:
        """Check input-hash correlation and hash output without trusting the worker."""
        if input_sha256 != package.input_sha256:
            raise ValueError("Kaggle result does not match the submitted input")
        canonical = json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        output_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return KaggleResult(
            package.job_id,
            output,
            input_sha256,
            output_sha256,
            input_matched=True,
            output_hashed=True,
        )

    @staticmethod
    def verify_kaggle_result(
        package: KaggleJobPackage, output: Any, input_sha256: str
    ) -> KaggleResult:
        """Deprecated compatibility alias; does not authenticate or verify output."""
        return HybridComputeRouter.inspect_kaggle_result(package, output, input_sha256)


__all__ = [
    "ComputeTarget",
    "HybridComputeRouter",
    "KaggleJobPackage",
    "KaggleResult",
    "LocalHandler",
    "PrivacyLevel",
    "RouteDecision",
    "TaskProfile",
]
