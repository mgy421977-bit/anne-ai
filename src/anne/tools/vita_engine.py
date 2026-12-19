"""Strict local bridge from ANNE to the pinned VITA Engine contract.

Only the SolarEngine calculation exposed by the current VITA main branch is
available here. Carbon, ETS and taxonomy operations are deliberately rejected
until their corresponding deterministic VITA adapters are merged and tested.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, cast


class VitaEngineTool:
    """Invoke the real local VITA SolarEngine and wrap its unchanged result."""

    name = "vita_engine_assess"

    _REQUEST_KEYS = {"request_id", "operation", "input"}
    _INPUT_KEYS = {
        "location",
        "roof_area_m2",
        "daily_consumption_kwh",
        "panel_code",
        "inverter_code",
        "specific_yield_kwh_per_kwp_year",
        "panel_area_m2",
        "capex_try_per_kw",
        "electricity_price_try_per_kwh",
        "self_consumption_kwh",
        "co2_factor_kg_per_kwh",
    }
    _REQUIRED_INPUTS = {
        "location",
        "roof_area_m2",
        "daily_consumption_kwh",
    }

    def __init__(self, engine_path: str | Path | None = None) -> None:
        configured = engine_path or os.environ.get("VITA_ENGINE_PATH")
        if not configured:
            raise RuntimeError("VITA_ENGINE_PATH must identify a trusted local VITA checkout.")
        self.root = Path(configured).expanduser().resolve()
        required = (
            self.root / "core" / "anne_contract_adapter.py",
            self.root / "energy" / "solar" / "solar_engine.py",
            self.root / "config.json",
        )
        missing = [str(path.relative_to(self.root)) for path in required if not path.is_file()]
        if missing:
            raise FileNotFoundError(
                "Configured VITA checkout is missing required files: " + ", ".join(missing)
            )

    def _ensure_checkout_imports(self) -> None:
        """Load only modules rooted in the explicitly configured VITA checkout."""
        for package_name in ("core", "energy"):
            loaded = sys.modules.get(package_name)
            if loaded is None:
                continue
            locations = list(getattr(loaded, "__path__", ()))
            module_file = getattr(loaded, "__file__", None)
            candidates = locations or ([module_file] if module_file else [])
            if candidates and not any(
                Path(str(candidate)).resolve().is_relative_to(self.root)
                for candidate in candidates
            ):
                raise RuntimeError(
                    f"Python package '{package_name}' is already loaded from outside "
                    "the configured VITA checkout."
                )
        root_text = str(self.root)
        if root_text in sys.path:
            sys.path.remove(root_text)
        sys.path.insert(0, root_text)

    def _engine_version(self) -> str | None:
        try:
            config = json.loads((self.root / "config.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        value = config.get("version") if isinstance(config, dict) else None
        return value if isinstance(value, str) and value.strip() else None

    def _git_commit(self) -> str | None:
        marker = self.root / ".git"
        git_dir = marker
        if marker.is_file():
            try:
                pointer = marker.read_text(encoding="utf-8").strip()
                if pointer.startswith("gitdir:"):
                    git_dir = (self.root / pointer.partition(":")[2].strip()).resolve()
                else:
                    return None
            except OSError:
                return None
        head_path = git_dir / "HEAD"
        try:
            head = head_path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if re.fullmatch(r"[0-9a-fA-F]{40}", head):
            return head.lower()
        if not head.startswith("ref:"):
            return None
        ref = head.partition(":")[2].strip()
        try:
            value = (git_dir / ref).read_text(encoding="utf-8").strip()
        except OSError:
            value = ""
            packed = git_dir / "packed-refs"
            try:
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line and not line.startswith(("#", "^")):
                        sha, name = line.split(" ", 1)
                        if name == ref:
                            value = sha
                            break
            except OSError:
                return None
        return value.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", value) else None

    def execute(self, request: dict[str, Any]) -> dict[str, Any]:
        """Run one allow-listed calculation and return a review-only contract."""
        if not isinstance(request, dict) or set(request) != self._REQUEST_KEYS:
            raise ValueError("VITA request must contain exactly request_id, operation and input.")
        request_id = request.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("request_id must be a non-empty string.")
        if request.get("operation") != "solar_assess":
            raise ValueError(
                "Unsupported VITA operation. Current stable integration supports only solar_assess."
            )
        raw_input = request.get("input")
        if not isinstance(raw_input, dict):
            raise ValueError("input must be an object.")
        unknown = set(raw_input) - self._INPUT_KEYS
        missing = self._REQUIRED_INPUTS - set(raw_input)
        if unknown:
            raise ValueError("Unsupported VITA input fields: " + ", ".join(sorted(unknown)))
        if missing:
            raise ValueError("Missing required VITA input fields: " + ", ".join(sorted(missing)))
        if not isinstance(raw_input.get("location"), str) or not raw_input["location"].strip():
            raise ValueError("location must be a non-empty string.")

        self._ensure_checkout_imports()
        solar_module = importlib.import_module("energy.solar.solar_engine")
        contract_module = importlib.import_module("core.anne_contract_adapter")
        solar_api = cast(Any, solar_module)
        solar_engine_type = getattr(solar_api, "SolarEngine", None)
        build_contract = getattr(contract_module, "build_vita_contract", None)
        evaluate_contract = getattr(contract_module, "evaluate_vita_contract", None)
        if (
            not callable(solar_engine_type)
            or not callable(build_contract)
            or not callable(evaluate_contract)
        ):
            raise RuntimeError(
                "Configured VITA checkout does not expose the required v1 contracts."
            )

        kwargs: dict[str, Any] = {
            "location": raw_input["location"],
            "roof_area_m2": raw_input["roof_area_m2"],
            "daily_consumption_kwh": raw_input["daily_consumption_kwh"],
            "panel_code": raw_input.get(
                "panel_code", solar_api.DEFAULT_PANEL_CODE
            ),
            "inverter_code": raw_input.get(
                "inverter_code", solar_api.DEFAULT_INVERTER_CODE
            ),
            "specific_yield_kwh_per_kwp_year": raw_input.get(
                "specific_yield_kwh_per_kwp_year", 1450
            ),
            "panel_area_m2": raw_input.get("panel_area_m2", 2.6),
            "capex_try_per_kw": raw_input.get("capex_try_per_kw"),
            "electricity_price_try_per_kwh": raw_input.get("electricity_price_try_per_kwh"),
            "self_consumption_kwh": raw_input.get("self_consumption_kwh"),
            "co2_factor_kg_per_kwh": raw_input.get("co2_factor_kg_per_kwh"),
        }

        engine = solar_engine_type()
        raw_result = cast(dict[str, Any], engine.calculate_ges(**kwargs))
        contract = build_contract(
            input_snapshot=kwargs,
            result=raw_result,
            engine_version=self._engine_version(),
            git_commit=self._git_commit(),
            catalog_version=None,
            module="energy.solar.SolarEngine.calculate_ges",
            assumptions=[
                f"specific_yield_kwh_per_kwp_year={kwargs['specific_yield_kwh_per_kwp_year']}",
                f"panel_area_m2={kwargs['panel_area_m2']}",
                "Preliminary rooftop screening; not a construction-ready design.",
            ],
            warnings=raw_result.get("warnings", []),
            provenance=[
                "user_input",
                f"vita_product_catalog:panel={kwargs['panel_code']}",
                f"vita_product_catalog:inverter={kwargs['inverter_code']}",
            ],
        )
        evaluation = evaluate_contract(contract)
        return {
            "request_id": request_id,
            "operation": "solar_assess",
            "contract": contract,
            "evaluation": evaluation,
            "human_review_required": True,
            "authorization": "NOT_GRANTED",
        }


__all__ = ["VitaEngineTool"]
