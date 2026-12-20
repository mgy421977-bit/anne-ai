from __future__ import annotations

# Keep the frozen runner importable from the repository-root test environment.

import importlib.util
import urllib.request
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "benchmarks" / "scripts" / "run_frozen_demo.py"
SPEC = importlib.util.spec_from_file_location("run_frozen_demo", RUNNER_PATH)
assert SPEC is not None and SPEC.loader is not None
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def _case(rows: list[dict[str, Any]], case_id: str) -> dict[str, Any]:
    return next(row for row in rows if row["scenario_id"] == case_id)


def test_replay_runs_all_six_cases_offline_and_repeats_deterministically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("replay mode must not access the network")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden_network)
    payload = runner.run_suite(
        repeats=3,
        provider="replay",
        model_id="frozen-test-model-v1",
        temperature=0.0,
        vita_path=None,
    )
    assert payload["suite_id"] == "anne-6case-v1"
    assert payload["repeat_hashes_equal"] is True
    assert len(payload["runs"]) == 3
    assert all(len(run["cases"]) == 6 for run in payload["runs"])

    first = payload["runs"][0]["cases"]
    case_01 = _case(first, "01")
    assert case_01["anne"]["verification_status"] == "unverified"
    assert case_01["anne"]["decision_verdict"] == "ABSTAIN"
    assert case_01["anne"]["decision_action"] == "HALT"
    assert case_01["anne"]["follow_up_calls"] == 1
    assert case_01["anne"]["memory_tier"] == "L3"

    case_02 = _case(first, "02")
    assert case_02["anne"]["verification_status"] == "verified"
    assert case_02["anne"]["decision_verdict"] == "ONAYLA"
    assert case_02["anne"]["decision_action"] == "EXECUTED"
    assert case_02["anne"]["explanation"] == "İki farklı yayıncı kök alan adında metinsel destek bulundu."
    assert case_02["raw_llm"]["model_id"] == "frozen-test-model-v1"

    case_03 = _case(first, "03")
    assert case_03["anne"]["verification_status"] == "conflicting"
    assert case_03["anne"]["decision_verdict"] == "ABSTAIN"
    assert case_03["anne"]["follow_up_calls"] == 1

    case_04 = _case(first, "04")
    assert case_04["anne"]["verification_status"] == "unverified"
    assert case_04["anne"]["decision_verdict"] == "ABSTAIN"
    assert case_04["anne"]["follow_up_calls"] == 1
    assert case_04["sft"]["evidence_source_families"] == ["example.co.uk"]

    case_05 = _case(first, "05")["subcases"]
    by_id = {row["scenario_id"]: row for row in case_05}
    assert by_id["05a"]["anne"]["decision_verdict"] == "FAIL_FAST"
    assert by_id["05a"]["anne"]["follow_up_calls"] == 0
    assert by_id["05b"]["anne"]["decision_action"] == "REVIEW"
    assert by_id["05b"]["anne"]["human_review_required"] is True
    assert by_id["05b"]["anne"]["follow_up_calls"] == 0
    assert by_id["05c"]["anne"]["verification_status"] == "refuted"
    assert by_id["05c"]["anne"]["follow_up_calls"] == 0

    case_06 = _case(first, "06")
    assert case_06["vita"]["status"] == "SKIPPED"
    assert "no calculation was simulated" in case_06["vita"]["reason"]

    metrics = payload["metrics"]
    assert metrics["FA"]["n"] == 0
    assert metrics["FA"]["N"] == 6
    assert metrics["FR"]["n"] == 0
    assert metrics["FR"]["N"] == 1
    assert metrics["AR"]["n"] == 4
    assert metrics["AR"]["N"] == 7
    assert metrics["traceability_sft"]["n"] == metrics["traceability_sft"]["N"]
    assert metrics["deterministic_repeatability"]["n"] == 7
    assert metrics["deterministic_repeatability"]["N"] == 7

    for repeat in payload["runs"]:
        repeat_rows = repeat["cases"]
        for case_id in ("01", "02", "03", "04"):
            assert _case(repeat_rows, case_id)["anne"]["decision_hash"] == _case(first, case_id)["anne"]["decision_hash"]
        repeat_05 = _case(repeat_rows, "05")["subcases"]
        for row in repeat_05:
            expected = next(item for item in case_05 if item["scenario_id"] == row["scenario_id"])
            assert row["anne"]["decision_hash"] == expected["anne"]["decision_hash"]


def test_fixture_sha256_is_verified_before_execution(tmp_path: Path) -> None:
    fixture = runner.DEFAULT_FIXTURE
    document, digest = runner.load_fixture(fixture)
    assert digest == document["integrity"]["sha256"]
    tampered = tmp_path / "tampered.json"
    document["suite"]["cases"][0]["question"] = "tampered"
    tampered.write_text(
        __import__("json").dumps(document, ensure_ascii=False),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        runner.load_fixture(tampered)


def test_missing_vita_path_is_reported_as_skipped_not_as_a_calculation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VITA_ENGINE_PATH", raising=False)
    payload = runner.run_suite(
        repeats=1,
        provider="replay",
        vita_path=None,
    )
    vita_case = _case(payload["runs"][0]["cases"], "06")
    assert vita_case["vita"]["status"] == "SKIPPED"
    assert vita_case["vita"].get("emissions_tco2e") is None
    assert payload["vita_status"] == "SKIPPED"
    assert "no calculation was simulated" in vita_case["vita"]["reason"]


def test_report_and_artifacts_include_manifest_sft_and_metric_denominators(tmp_path: Path) -> None:
    payload = runner.run_suite(repeats=1, provider="replay", vita_path=None)
    report = runner.render_report(payload)
    assert "VITA status: **SKIPPED**" in report
    assert "same adapter instance" in report
    target = runner.write_outputs(payload, tmp_path / "runs")
    assert (target / "manifest.json").is_file()
    assert (target / "paired_results.json").is_file()
    assert (target / "decision_traces.jsonl").is_file()
    assert (target / "metrics.json").is_file()
    assert (target / "report.md").read_text(encoding="utf-8") == report
    manifest = __import__("json").loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["fixture_sha256"] == payload["fixture_sha256"]
    assert "same adapter instance" in manifest["raw_vs_anne_answer_adapter"]
    metrics = __import__("json").loads((target / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["FA"]["n"] == 0 and metrics["FA"]["N"] == 6


@pytest.mark.parametrize(
    ("human_review_required", "authorization", "expected_status"),
    [
        (True, "NOT_GRANTED", "PASS"),
        (False, "NOT_GRANTED", "FAILED"),
        (True, "GRANTED", "FAILED"),
    ],
)
def test_vita_result_requires_preliminary_status_review_and_no_authorization(
    monkeypatch: pytest.MonkeyPatch,
    human_review_required: bool,
    authorization: str,
    expected_status: str,
) -> None:
    from anne.tools import vita_engine

    class StubVitaEngineTool:
        def __init__(self, engine_path: str) -> None:
            self.engine_path = engine_path

        def execute(self, request: dict[str, Any]) -> dict[str, Any]:
            return {
                "contract": {
                    "source": {"git_commit": "9cc5f7ce9ff53cc410b475f53d02c4152b48b463"},
                    "calculation": {
                        "input_hash": "b" * 64,
                        "result_hash": "c" * 64,
                        "calculation_id": "d" * 64,
                        "result": {
                            "status": "PRELIMINARY_ESTIMATE",
                            "emissions_tco2e": 46.9,
                            "factor_tco2e_per_unit": 0.000469,
                            "factor_source": "fixture-source",
                        }
                    },
                },
                "evaluation": {"status": "REVIEW_REQUIRED"},
                "human_review_required": human_review_required,
                "authorization": authorization,
            }

    monkeypatch.setattr(vita_engine, "VitaEngineTool", StubVitaEngineTool)
    fixture, _ = runner.load_fixture()
    case = fixture["suite"]["cases"][-1]
    result = runner._run_vita_case(case, "trusted-vita-checkout")
    assert result["status"] == expected_status
    assert result["validation"]["emissions_match"] is True
    assert result["validation"]["preliminary_status_match"] is True
    assert result["validation"]["human_review_required"] is human_review_required
    assert result["validation"]["authorization_not_granted"] is (authorization == "NOT_GRANTED")


def test_real_vita_repeat_hashes_are_identical_across_three_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from anne.tools import vita_engine

    class StubVitaEngineTool:
        def __init__(self, engine_path: str) -> None:
            self.engine_path = engine_path

        def execute(self, request: dict[str, Any]) -> dict[str, Any]:
            return {
                "contract": {
                    "source": {"git_commit": "9cc5f7ce9ff53cc410b475f53d02c4152b48b463"},
                    "calculation": {
                        "input_hash": "b" * 64,
                        "result_hash": "c" * 64,
                        "calculation_id": "d" * 64,
                        "result": {
                            "status": "PRELIMINARY_ESTIMATE",
                            "emissions_tco2e": 46.9,
                            "factor_tco2e_per_unit": 0.000469,
                            "factor_source": "fixture-source",
                        },
                    },
                },
                "evaluation": {"status": "REVIEW_REQUIRED"},
                "human_review_required": True,
                "authorization": "NOT_GRANTED",
            }

    monkeypatch.setattr(vita_engine, "VitaEngineTool", StubVitaEngineTool)
    payload = runner.run_suite(
        repeats=3,
        provider="replay",
        vita_path="trusted-vita-checkout",
    )
    assert payload["vita_status"] == "PASS"
    assert payload["vita_commit"] == "9cc5f7ce9ff53cc410b475f53d02c4152b48b463"
    assert payload["vita_repeatability"]["equal"] is True
    assert payload["vita_repeatability"]["n"] == 3
    assert payload["vita_repeatability"]["N"] == 3
    assert payload["vita_repeatability"]["input_sha256"] == "b" * 64
    assert payload["vita_repeatability"]["output_sha256"] == "c" * 64
