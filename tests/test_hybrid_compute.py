from __future__ import annotations

import hashlib
import json

import pytest

from anne.compute import HybridComputeRouter, PrivacyLevel, TaskProfile


def test_simple_work_stays_local() -> None:
    profile = TaskProfile("summarize", estimated_tokens=500, estimated_memory_gb=1)
    decision = HybridComputeRouter().route(profile)
    assert decision.target.value == "local"
    assert not decision.redaction_required


def test_large_work_routes_to_kaggle() -> None:
    profile = TaskProfile("embed-large-corpus", estimated_tokens=9_000, estimated_memory_gb=24)
    decision = HybridComputeRouter().route(profile)
    assert decision.target.value == "kaggle_tpu"
    assert decision.redaction_required


def test_sensitive_work_never_routes_to_kaggle() -> None:
    profile = TaskProfile(
        "analyze-contract", estimated_memory_gb=32, privacy_level=PrivacyLevel.SENSITIVE
    )
    assert HybridComputeRouter().route(profile).target.value == "local"


def test_kaggle_package_redacts_and_is_deterministic() -> None:
    profile = TaskProfile("train", requires_training=True, privacy_level=PrivacyLevel.PUBLIC)
    first = HybridComputeRouter.create_kaggle_package(
        profile, {"token": "ghp_abcdefghijklmnopqrstuvwxyz", "b": 2, "a": 1}
    )
    second = HybridComputeRouter.create_kaggle_package(
        profile, {"a": 1, "b": 2, "token": "ghp_abcdefghijklmnopqrstuvwxyz"}
    )
    assert first.job_id == second.job_id
    assert first.to_json() == second.to_json()
    assert "ghp_abcdefghijklmnopqrstuvwxyz" not in first.to_json()


def test_kaggle_result_requires_matching_input() -> None:
    profile = TaskProfile("simulate", requires_tpu=True, privacy_level=PrivacyLevel.PUBLIC)
    package = HybridComputeRouter.create_kaggle_package(profile, {"seed": 7})
    result = HybridComputeRouter.inspect_kaggle_result(
        package, {"value": 42}, package.input_sha256
    )
    assert result.input_matched
    assert result.output_hashed
    assert result.verified is False
    expected_output = json.dumps(
        {"value": 42}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert result.output_sha256 == hashlib.sha256(
        expected_output.encode("utf-8")
    ).hexdigest()
    # Legacy API remains available but cannot certify an untrusted worker.
    legacy = HybridComputeRouter.verify_kaggle_result(
        package, {"value": 42}, package.input_sha256
    )
    assert legacy.verified is False
    with pytest.raises(ValueError):
        HybridComputeRouter.inspect_kaggle_result(package, {"value": 42}, "wrong")


def test_local_execution_rejects_tpu_work() -> None:
    profile = TaskProfile("train", requires_tpu=True)
    with pytest.raises(RuntimeError):
        HybridComputeRouter.execute_local(profile, {}, lambda _task, _payload: None)
