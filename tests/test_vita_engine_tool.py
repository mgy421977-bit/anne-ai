from __future__ import annotations

from pathlib import Path

import pytest

from anne.tools.vita_engine import VitaEngineTool


def make_checkout(root: Path) -> Path:
    (root / "core").mkdir()
    (root / "energy" / "solar").mkdir(parents=True)
    (root / "compliance").mkdir()
    (root / "core" / "anne_contract_adapter.py").write_text("", encoding="utf-8")
    (root / "energy" / "solar" / "solar_engine.py").write_text("", encoding="utf-8")
    (root / "compliance" / "assessment_service.py").write_text("", encoding="utf-8")
    (root / "compliance" / "emission_engine.py").write_text("", encoding="utf-8")
    (root / "config.json").write_text('{"version":"test"}', encoding="utf-8")
    return root


def test_vita_tool_requires_a_complete_local_checkout(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="required files"):
        VitaEngineTool(tmp_path)


def test_vita_tool_rejects_non_allowlisted_operation_before_import(tmp_path: Path) -> None:
    tool = VitaEngineTool(make_checkout(tmp_path))
    with pytest.raises(ValueError, match="Supported operations"):
        tool.execute(
            {
                "request_id": "test-1",
                "operation": "taxonomy_screen",
                "input": {},
            }
        )


def test_vita_tool_rejects_unknown_request_and_input_fields(tmp_path: Path) -> None:
    tool = VitaEngineTool(make_checkout(tmp_path))
    with pytest.raises(ValueError, match="exactly request_id"):
        tool.execute(
            {
                "request_id": "test-2",
                "operation": "solar_assess",
                "input": {},
                "extra": True,
            }
        )
    with pytest.raises(ValueError, match="Unsupported VITA input fields"):
        tool.execute(
            {
                "request_id": "test-3",
                "operation": "solar_assess",
                "input": {
                    "location": "İzmir",
                    "roof_area_m2": 100,
                    "daily_consumption_kwh": 50,
                    "arbitrary_python": "not allowed",
                },
            }
        )


def test_vita_tool_requires_explicit_engine_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VITA_ENGINE_PATH", raising=False)
    # The bridge itself has no implicit checkout discovery or download behaviour.
    with pytest.raises(RuntimeError, match="VITA_ENGINE_PATH"):
        VitaEngineTool()
