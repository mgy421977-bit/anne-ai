from __future__ import annotations

import hashlib

import pytest

from anne.integrations.vita_contract import (
    ContractError,
    build_vita_contract,
    build_vita_cycle_trace,
    evaluate_vita_contract,
    sha256_json,
)


def make_contract() -> dict:
    return build_vita_contract(
        input_snapshot={
            "location": "Izmir",
            "roof_area_m2": 120.0,
            "daily_consumption_kwh": 45.0,
            "panel_code": "PANEL-A",
            "inverter_code": "INV-A",
        },
        result={
            "status": "CALCULATED",
            "pv_capacity_kwp": 12.0,
            "annual_production_kwh": 17400.0,
            "requires_engineering_review": False,
        },
        engine_version="0.1.0",
        git_commit="abc123",
        catalog_version="catalog-2026-01",
        assumptions=["specific_yield=1450 kWh/kWp/year"],
        warnings=[],
        provenance=["customer-input:invoice-001", "catalog:catalog-2026-01"],
    )


def test_same_input_produces_same_contract_and_evaluation() -> None:
    first = make_contract()
    second = make_contract()
    assert first == second
    assert evaluate_vita_contract(first) == evaluate_vita_contract(second)
    assert evaluate_vita_contract(first)["status"] == "PASS"


def test_tampered_result_is_rejected() -> None:
    payload = make_contract()
    payload["calculation"]["result"]["pv_capacity_kwp"] = 99.0
    report = evaluate_vita_contract(payload)
    assert report["status"] == "FAIL"
    assert "RESULT_HASH_MISMATCH" in {item["code"] for item in report["findings"]}


def test_preliminary_estimate_is_never_engineering_approved() -> None:
    payload = make_contract()
    payload["calculation"]["result"]["status"] = "PRELIMINARY_ESTIMATE"
    payload["calculation"]["result"]["requires_engineering_review"] = True
    payload["calculation"]["result_hash"] = sha256_json(
        payload["calculation"]["result"]
    )
    payload["calculation"]["calculation_id"] = hashlib.sha256(
        f'{payload["calculation"]["input_hash"]}:{payload["calculation"]["result_hash"]}'.encode("ascii")
    ).hexdigest()
    report = evaluate_vita_contract(payload)
    assert report["status"] == "REVIEW"
    assert report["engineering_approval"] is False
    assert "PRELIMINARY_RESULT" in {item["code"] for item in report["findings"]}


def test_missing_source_metadata_requires_review() -> None:
    payload = build_vita_contract(
        input_snapshot={"roof_area_m2": 120},
        result={"status": "CALCULATED"},
        engine_version=None,
        git_commit=None,
        catalog_version=None,
        assumptions=["yield is assumed"],
        provenance=["user-input"],
    )
    report = evaluate_vita_contract(payload)
    assert report["status"] == "REVIEW"
    assert "ENGINE_COMMIT_MISSING" in {item["code"] for item in report["findings"]}


def test_invalid_non_finite_json_is_rejected() -> None:
    with pytest.raises(ContractError):
        build_vita_contract(
            input_snapshot={"roof_area_m2": float("nan")},
            result={"status": "CALCULATED"},
            engine_version="1",
            git_commit="abc",
            catalog_version="1",
        )


def test_report_never_grants_action_authority() -> None:
    report = evaluate_vita_contract(make_contract())
    assert report["authorization"] == "NOT_GRANTED"
    assert report["engineering_approval"] is False



def test_evaluation_is_written_to_existing_cycle_trace_without_claiming_verification() -> None:
    payload = make_contract()
    report = evaluate_vita_contract(payload)
    trace = build_vita_cycle_trace(payload, report)
    assert trace.cycle_id == payload["calculation"]["calculation_id"]
    assert trace.verification["status"] == "UNVERIFIED"
    assert trace.decision["engineering_approval"] is False
    assert trace.agency["decision"] == "NOT_GRANTED"
    assert "DETERMINISTIC_VALIDATION" in trace.stage_trace
