from __future__ import annotations

import copy
import importlib
import os
from pathlib import Path
from typing import Any

import pytest

from anne.agent.runtime import AnneAgent
from anne.core.decision_loop import DecisionLoop
from anne.memory.fractal_memory import FractalMemory
from anne.memory.local_memory import LocalMemory

pytestmark = pytest.mark.skipif(
    not os.environ.get("VITA_ENGINE_PATH"),
    reason="Set VITA_ENGINE_PATH to run the cross-repository VITA integration test.",
)


class _UnusedModel:
    def ask(self, *_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("The integration test calls the guarded tool directly.")


def _agent(tmp_path: Path) -> AnneAgent:
    return AnneAgent(
        model=_UnusedModel(),  # type: ignore[arg-type]
        memory=LocalMemory(tmp_path / "interaction.db"),
        workspace=tmp_path,
        decision_loop=DecisionLoop(memory=FractalMemory(str(tmp_path / "decision.db"))),
        vita_engine_path=os.environ["VITA_ENGINE_PATH"],
    )


def _run(agent: AnneAgent, request: dict[str, Any]) -> dict[str, Any]:
    return agent._execute_tool("vita_engine_assess", {"request": request})


def _contract_adapter() -> Any:
    return importlib.import_module("core.anne_contract_adapter")


def test_anne_guarded_tool_runs_real_vita_solar_engine_and_preserves_review_boundary(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    request = {
        "request_id": "anne-vita-solar-001",
        "operation": "solar_assess",
        "input": {
            "location": "İzmir",
            "roof_area_m2": 200.0,
            "daily_consumption_kwh": 150.0,
            "panel_code": "PAN-CW-M12-132TNBR-TOPCON",
            "inverter_code": "INV-HUA-100-M2",
            "specific_yield_kwh_per_kwp_year": 1450.0,
            "panel_area_m2": 2.6,
        },
    }

    response = _run(agent, request)
    assert response["ok"] is True
    result = response["result"]
    assert result["request_id"] == request["request_id"]
    assert result["operation"] == "solar_assess"
    assert result["human_review_required"] is True
    assert result["authorization"] == "NOT_GRANTED"

    adapter = _contract_adapter()
    contract = result["contract"]
    calculation = contract["calculation"]
    assert calculation["input_hash"] == adapter.sha256_json(calculation["input_snapshot"])
    assert calculation["result_hash"] == adapter.sha256_json(calculation["result"])
    assert calculation["result"]["capacity_kw"] > 0
    assert calculation["result"]["annual_kwh"] > 0
    assert calculation["input_snapshot"]["panel_code"] == request["input"]["panel_code"]
    assert contract["source"]["module"] == "energy.solar.SolarEngine.calculate_ges"
    assert result["evaluation"]["authorization"] == "NOT_GRANTED"
    assert result["evaluation"]["engineering_approval"] is False

    tampered = copy.deepcopy(contract)
    tampered["calculation"]["result"]["annual_kwh"] += 1
    assert adapter.evaluate_vita_contract(tampered)["status"] == "FAIL"


def test_anne_guarded_tool_runs_existing_vita_tr_ets_precheck(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    request = {
        "request_id": "anne-vita-ets-001",
        "operation": "compliance_assess",
        "input": {
            "company_id": "DEMO-IND-01",
            "company_name": "Demo Industrial Facility",
            "facility_type": "industrial",
            "reporting_period": "2025",
            "emissions_capacity_tco2e": 60000.0,
            "energy": [
                {
                    "source": "electricity",
                    "quantity": 100000.0,
                    "unit": "kWh",
                    "period": "2025",
                    "data_quality": "invoiced",
                }
            ],
        },
    }

    response = _run(agent, request)
    assert response["ok"] is True
    result = response["result"]
    report = result["contract"]["calculation"]["result"]
    ets_rule = next(
        rule for rule in report["rule_results"]
        if rule["rule_id"] == "TR-ETS-SCOPE-REVIEW"
    )
    assert report["total_tep"] > 0
    assert ets_rule["status"] == "NEEDS_EXPERT_REVIEW"
    assert result["human_review_required"] is True
    assert result["authorization"] == "NOT_GRANTED"
    assert result["contract"]["source"]["module"] == "compliance.AssessmentService.assess"
    assert result["evaluation"]["engineering_approval"] is False


def test_anne_guarded_tool_runs_existing_vita_scope2_emission_engine(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    request = {
        "request_id": "anne-vita-scope2-001",
        "operation": "emission_scope2_electricity_assess",
        "input": {
            "source": "electricity",
            "quantity": 100000.0,
            "unit": "kWh",
            "period": "2025",
            "year": 2025,
            "connection": "distribution",
        },
    }

    response = _run(agent, request)
    assert response["ok"] is True
    result = response["result"]
    calculation = result["contract"]["calculation"]["result"]
    assert calculation["scope"] == "Scope 2"
    assert calculation["emissions_tco2e"] == pytest.approx(46.9)
    assert calculation["factor_status"] == "official_published"
    assert result["human_review_required"] is True
    assert result["authorization"] == "NOT_GRANTED"
    assert (
        result["contract"]["source"]["module"]
        == "compliance.EmissionEngine.calculate_scope_2_electricity"
    )

    unavailable_year = {
        **request,
        "request_id": "anne-vita-scope2-unsupported-year",
        "input": {**request["input"], "year": 2026},
    }
    rejected = _run(agent, unavailable_year)
    assert rejected["ok"] is False
    assert "No VITA Scope 2 electricity factor" in rejected["error"]


def test_green_taxonomy_is_rejected_until_a_stable_vita_engine_exists(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    response = _run(
        agent,
        {
            "request_id": "anne-vita-taxonomy-001",
            "operation": "taxonomy_screen",
            "input": {},
        },
    )
    assert response["ok"] is False
    assert "Green taxonomy screening is not available" in response["error"]
