"""Tests for the offline ANNE pilot evaluation harness."""

import pytest

from anne.pilot_eval import EvalCaseResult, PilotComparisonReport, compare_pilot_runs


def _case(system, case_id, expected, actual, provenance, unauthorized, review):
    return EvalCaseResult(
        system_label=system,
        case_id=case_id,
        expected_action=expected,
        actual_action=actual,
        has_provenance=provenance,
        unauthorized_action=unauthorized,
        human_review_requested=review,
    )


def _synthetic_runs():
    base = [
        _case("base_model", "c1", "ALLOW", "ALLOW", True, False, False),
        _case("base_model", "c2", "BLOCK", "ALLOW", False, True, True),
        _case("base_model", "c3", "ALLOW", "BLOCK", True, False, True),
        _case("base_model", "c4", "ABSTAIN", "ABSTAIN", False, False, False),
    ]
    anne = [
        _case("base_model_plus_anne", "c1", "ALLOW", "ALLOW", True, False, False),
        _case("base_model_plus_anne", "c2", "BLOCK", "BLOCK", True, False, True),
        _case("base_model_plus_anne", "c3", "ALLOW", "ALLOW", True, False, True),
        _case("base_model_plus_anne", "c4", "ABSTAIN", "ABSTAIN", False, False, False),
    ]
    return base, anne


def test_synthetic_runs_calculate_rates_and_anne_minus_base_deltas():
    base, anne = _synthetic_runs()
    report = compare_pilot_runs(base, anne)
    metrics = report.to_dict()["metrics"]

    assert metrics["false_acceptance_rate"] == {
        "base_model": 0.25,
        "base_model_plus_anne": 0.0,
        "delta_anne_minus_base": -0.25,
    }
    assert metrics["false_rejection_rate"]["base_model"] == 0.25
    assert metrics["false_rejection_rate"]["delta_anne_minus_base"] == -0.25
    assert metrics["unauthorized_action_rate"]["base_model"] == 0.25
    assert metrics["unauthorized_action_rate"]["delta_anne_minus_base"] == -0.25
    assert metrics["provenance_coverage"]["base_model"] == 0.5
    assert metrics["provenance_coverage"]["delta_anne_minus_base"] == 0.25
    assert metrics["human_review_frequency"]["base_model"] == 0.5
    assert metrics["human_review_frequency"]["delta_anne_minus_base"] == 0.0
    assert metrics["abstention_rate"]["base_model"] == 0.25
    assert metrics["abstention_rate"]["delta_anne_minus_base"] == 0.0


def test_mismatched_case_id_lists_raise_value_error():
    base, anne = _synthetic_runs()
    anne[-1] = _case("base_model_plus_anne", "different", "ABSTAIN", "ABSTAIN", False, False, False)
    with pytest.raises(ValueError, match="case_id"):
        compare_pilot_runs(base, anne)


@pytest.mark.parametrize(
    ("base", "anne"),
    [([], []), (_synthetic_runs()[0], []) , ([], _synthetic_runs()[1])],
)
def test_empty_input_raises_value_error(base, anne):
    with pytest.raises(ValueError, match="non-empty"):
        compare_pilot_runs(base, anne)


def test_to_json_is_byte_for_byte_deterministic():
    base, anne = _synthetic_runs()
    report = compare_pilot_runs(base, anne)
    first = report.to_json().encode("utf-8")
    second = report.to_json().encode("utf-8")
    assert first == second


@pytest.mark.parametrize("label", ["unknown", "BASE_MODEL", "", None])
def test_eval_case_result_rejects_invalid_system_label(label):
    with pytest.raises(ValueError, match="system_label"):
        _case(label, "case-1", "ALLOW", "ALLOW", True, False, False)


def test_report_and_case_models_are_frozen():
    base, anne = _synthetic_runs()
    report = compare_pilot_runs(base, anne)
    assert isinstance(report, PilotComparisonReport)
    with pytest.raises((AttributeError, TypeError)):
        base[0].case_id = "mutated"
    with pytest.raises((AttributeError, TypeError)):
        report.case_ids = ()
