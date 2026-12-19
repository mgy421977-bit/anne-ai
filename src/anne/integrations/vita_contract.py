"""Deterministic intake and integrity checks for VITA Engine results.

This module deliberately does not recalculate engineering outputs or certify
site suitability. It validates the transfer envelope and preserves VITA's
original result and preliminary status.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from anne.core.trace import CycleTrace

CONTRACT_SCHEMA_VERSION = "1.0"
RULESET_VERSION = "1.0"
SOURCE_SYSTEM = "VITA_ENGINE"
VALID_STATUSES = frozenset({"PASS", "FAIL", "REVIEW", "INSUFFICIENT_DATA"})


class ContractError(ValueError):
    """Raised when a VITA result cannot be represented as a JSON contract."""


def _json_copy(value: Any) -> Any:
    try:
        return json.loads(
            json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
        )
    except (TypeError, ValueError) as exc:
        raise ContractError(f"Payload is not finite JSON data: {exc}") from exc


def canonical_json(value: Any) -> str:
    """Return stable JSON bytes-as-text for hashing and reproducibility."""
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ContractError(f"Value cannot be canonically serialized: {exc}") from exc


def sha256_json(value: Any) -> str:
    """Hash a JSON-compatible value using canonical UTF-8 JSON."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def build_vita_contract(
    *,
    input_snapshot: Mapping[str, Any],
    result: Mapping[str, Any],
    engine_version: str | None,
    git_commit: str | None,
    catalog_version: str | None,
    assumptions: list[Any] | tuple[Any, ...] = (),
    warnings: list[Any] | tuple[Any, ...] = (),
    provenance: list[Any] | tuple[Any, ...] = (),
    source_module: str = "energy.solar.SolarEngine.calculate_ges",
) -> dict[str, Any]:
    """Build an immutable-by-convention, reproducible VITA intake envelope.

    Runtime timestamps are intentionally excluded from the canonical contract.
    Callers should store operational timestamps beside, not inside, this payload.
    """
    if not isinstance(input_snapshot, Mapping) or not input_snapshot:
        raise ContractError("input_snapshot must be a non-empty mapping")
    if not isinstance(result, Mapping) or not result:
        raise ContractError("result must be a non-empty mapping")

    inputs = _json_copy(dict(input_snapshot))
    output = _json_copy(dict(result))
    assumptions_copy = _json_copy(list(assumptions))
    warnings_copy = _json_copy(list(warnings))
    provenance_copy = _json_copy(list(provenance))

    input_hash = sha256_json(inputs)
    result_hash = sha256_json(output)
    calculation_id = hashlib.sha256(
        f"{input_hash}:{result_hash}".encode("ascii")
    ).hexdigest()

    return {
        "contract_schema_version": CONTRACT_SCHEMA_VERSION,
        "source": {
            "system": SOURCE_SYSTEM,
            "module": source_module,
            "engine_version": engine_version,
            "git_commit": git_commit,
            "catalog_version": catalog_version,
        },
        "calculation": {
            "calculation_id": calculation_id,
            "input_snapshot": inputs,
            "input_hash": input_hash,
            "result": output,
            "result_hash": result_hash,
        },
        "context": {
            "assumptions": assumptions_copy,
            "warnings": warnings_copy,
            "provenance": provenance_copy,
        },
        "evaluation": {
            "ruleset_version": RULESET_VERSION,
            "status": "PENDING",
            "findings": [],
        },
    }


def evaluate_vita_contract(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate envelope integrity and conservative readiness deterministically.

    PASS means only that the envelope is complete and internally consistent.
    It is not engineering approval, independent evidence verification, or
    authorization to execute an external action.
    """
    findings: list[dict[str, str]] = []

    def finding(code: str, severity: str, message: str) -> None:
        findings.append({"code": code, "severity": severity, "message": message})

    if not isinstance(payload, Mapping):
        return {
            "status": "FAIL",
            "ruleset_version": RULESET_VERSION,
            "findings": [{"code": "INVALID_CONTRACT", "severity": "ERROR",
                          "message": "Contract must be a mapping."}],
            "engineering_approval": False,
            "authorization": "NOT_GRANTED",
        }

    try:
        contract = _json_copy(dict(payload))
    except ContractError as exc:
        finding("NON_JSON_PAYLOAD", "ERROR", str(exc))
        contract = {}

    if not contract:
        finding("EMPTY_CONTRACT", "ERROR", "Contract is empty or not valid JSON.")
        status = "FAIL"
    else:
        required_sections = ("source", "calculation", "context")
        missing_sections = [key for key in required_sections
                            if not isinstance(contract.get(key), Mapping)]
        if missing_sections:
            finding("MISSING_SECTION", "ERROR",
                    "Missing or invalid sections: " + ", ".join(missing_sections))
            status = "FAIL"
        else:
            source = contract["source"]
            calculation = contract["calculation"]
            context = contract["context"]
            if source.get("system") != SOURCE_SYSTEM:
                finding("UNEXPECTED_SOURCE", "ERROR",
                        "Source system must be VITA_ENGINE.")
            input_snapshot = calculation.get("input_snapshot")
            if not isinstance(input_snapshot, Mapping) or not input_snapshot:
                finding(
                    "INPUT_SNAPSHOT_MISSING",
                    "ERROR",
                    "A non-empty input snapshot is required.",
                )
            if not isinstance(calculation.get("result"), Mapping) or not calculation.get("result"):
                finding("RESULT_MISSING", "ERROR",
                        "A non-empty original VITA result is required.")

            if not any(item["severity"] == "ERROR" for item in findings):
                expected_input_hash = sha256_json(calculation["input_snapshot"])
                expected_result_hash = sha256_json(calculation["result"])
                if calculation.get("input_hash") != expected_input_hash:
                    finding("INPUT_HASH_MISMATCH", "ERROR",
                            "Input snapshot hash does not match its contents.")
                if calculation.get("result_hash") != expected_result_hash:
                    finding("RESULT_HASH_MISMATCH", "ERROR",
                            "Result hash does not match the original result.")
                expected_id = hashlib.sha256(
                    f"{expected_input_hash}:{expected_result_hash}".encode("ascii")
                ).hexdigest()
                if calculation.get("calculation_id") != expected_id:
                    finding("CALCULATION_ID_MISMATCH", "ERROR",
                            "Calculation ID does not match input and result hashes.")

            if not source.get("engine_version"):
                finding("ENGINE_VERSION_MISSING", "WARNING",
                        "VITA engine version is not recorded.")
            if not source.get("git_commit"):
                finding("ENGINE_COMMIT_MISSING", "WARNING",
                        "VITA source commit is not recorded.")
            if not source.get("catalog_version"):
                finding("CATALOG_VERSION_MISSING", "WARNING",
                        "Product catalog version is not recorded.")

            warnings = context.get("warnings", [])
            if not isinstance(warnings, list):
                finding("WARNINGS_INVALID", "ERROR",
                        "Warnings must be a list.")
            elif warnings:
                finding("VITA_WARNINGS_PRESENT", "WARNING",
                        "Original VITA warnings are preserved and require review.")

            assumptions = context.get("assumptions", [])
            if not isinstance(assumptions, list):
                finding("ASSUMPTIONS_INVALID", "ERROR",
                        "Assumptions must be a list.")
            elif not assumptions:
                finding("ASSUMPTIONS_NOT_RECORDED", "WARNING",
                        "No explicit assumptions were recorded.")

            provenance = context.get("provenance", [])
            if not isinstance(provenance, list) or not provenance:
                finding("PROVENANCE_MISSING", "WARNING",
                        "No provenance references were recorded.")

            result = calculation.get("result", {})
            result_status = str(result.get("status", "")).upper()
            if result_status == "PRELIMINARY_ESTIMATE":
                finding(
                    "PRELIMINARY_RESULT",
                    "WARNING",
                    "VITA marks this result as preliminary; "
                    "it cannot be certified as final design.",
                )
            elif not result_status:
                finding("RESULT_STATUS_MISSING", "WARNING",
                        "Original VITA result has no explicit status.")

            if result.get("requires_engineering_review") is True:
                finding("ENGINEERING_REVIEW_REQUIRED", "WARNING",
                        "VITA explicitly requires engineering review.")

            has_error = any(item["severity"] == "ERROR" for item in findings)
            has_warning = any(item["severity"] == "WARNING" for item in findings)
            if has_error:
                status = "FAIL"
            elif has_warning:
                status = "REVIEW"
            elif not calculation.get("input_snapshot") or not calculation.get("result"):
                status = "INSUFFICIENT_DATA"
            else:
                status = "PASS"

    return {
        "status": status,
        "ruleset_version": RULESET_VERSION,
        "findings": findings,
        "engineering_approval": False,
        "authorization": "NOT_GRANTED",
    }


def build_vita_cycle_trace(
    payload: Mapping[str, Any],
    evaluation: Mapping[str, Any] | None = None,
) -> CycleTrace:
    """Record a VITA evaluation in ANNE's existing canonical CycleTrace."""
    report = dict(evaluation or evaluate_vita_contract(payload))
    calculation = payload.get("calculation", {})
    source = payload.get("source", {})
    context = payload.get("context", {})
    if not isinstance(calculation, Mapping):
        calculation = {}
    if not isinstance(source, Mapping):
        source = {}
    if not isinstance(context, Mapping):
        context = {}

    calculation_id = calculation.get("calculation_id")
    if not isinstance(calculation_id, str) or not calculation_id.strip():
        calculation_id = sha256_json(dict(payload))

    provenance = context.get("provenance", [])
    if not isinstance(provenance, list):
        provenance = []

    return CycleTrace(
        cycle_id=calculation_id,
        status=str(report.get("status", "FAIL")),
        stage_trace=("VITA_INTAKE", "DETERMINISTIC_VALIDATION"),
        verification={
            "status": "UNVERIFIED",
            "reason": "VITA provenance references are not independent evidence verification.",
            "source_system": source.get("system"),
        },
        decision={
            "status": report.get("status", "FAIL"),
            "findings": tuple(report.get("findings", [])),
            "engineering_approval": False,
            "authorization": "NOT_GRANTED",
        },
        agency={
            "decision": "NOT_GRANTED",
            "human_approval_required": True,
        },
        provenance={
            "source": dict(source),
            "input_hash": calculation.get("input_hash"),
            "result_hash": calculation.get("result_hash"),
            "references": tuple(provenance),
        },
    )


__all__ = [
    "CONTRACT_SCHEMA_VERSION",
    "RULESET_VERSION",
    "SOURCE_SYSTEM",
    "VALID_STATUSES",
    "ContractError",
    "canonical_json",
    "sha256_json",
    "build_vita_contract",
    "evaluate_vita_contract",
    "build_vita_cycle_trace",
]
