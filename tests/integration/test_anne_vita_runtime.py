from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import pytest

from anne.agent.runtime import AnneAgent
from anne.core.decision_loop import DecisionLoop
from anne.memory.fractal_memory import FractalMemory
from anne.memory.local_memory import LocalMemory


class _UnusedModel:
    def ask(self, *_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("The integration test calls the guarded tool directly.")


@pytest.mark.skipif(
    not os.environ.get("VITA_ENGINE_PATH"),
    reason="Set VITA_ENGINE_PATH to run the cross-repository VITA integration test.",
)
def test_anne_guarded_tool_runs_real_vita_engine_and_preserves_review_boundary(
    tmp_path: Path,
) -> None:
    agent = AnneAgent(
        model=_UnusedModel(),  # type: ignore[arg-type]
        memory=LocalMemory(tmp_path / "interaction.db"),
        workspace=tmp_path,
        decision_loop=DecisionLoop(memory=FractalMemory(str(tmp_path / "decision.db"))),
        vita_engine_path=os.environ["VITA_ENGINE_PATH"],
    )
    request = {
        "request_id": "anne-vita-integration-001",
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

    response = agent._execute_tool("vita_engine_assess", {"request": request})

    assert response["ok"] is True
    result = response["result"]
    assert result["request_id"] == request["request_id"]
    assert result["operation"] == "solar_assess"
    assert result["human_review_required"] is True
    assert result["authorization"] == "NOT_GRANTED"

    import importlib

    contract_adapter = importlib.import_module("core.anne_contract_adapter")
    contract = result["contract"]
    calculation = contract["calculation"]
    assert calculation["input_hash"] == contract_adapter.sha256_json(calculation["input_snapshot"])
    assert calculation["result_hash"] == contract_adapter.sha256_json(calculation["result"])
    assert calculation["result"]["capacity_kw"] > 0
    assert calculation["result"]["annual_kwh"] > 0
    assert calculation["input_snapshot"]["panel_code"] == request["input"]["panel_code"]
    assert contract["source"]["module"] == "energy.solar.SolarEngine.calculate_ges"
    assert result["evaluation"]["authorization"] == "NOT_GRANTED"
    assert result["evaluation"]["engineering_approval"] is False

    tampered = copy.deepcopy(contract)
    tampered["calculation"]["result"]["annual_kwh"] += 1
    assert contract_adapter.evaluate_vita_contract(tampered)["status"] == "FAIL"
