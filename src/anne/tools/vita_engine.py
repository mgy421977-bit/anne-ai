"""Strict local bridge from ANNE to the existing VITA Engine contracts.

No VITA module or service is added. This bridge exposes only deterministic
operations already present in the pinned VITA main snapshot.
"""
from __future__ import annotations

import importlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, cast


class VitaEngineTool:
    """Invoke allow-listed local VITA calculations and wrap their raw results."""

    name = "vita_engine_assess"

    _REQUEST_KEYS = {"request_id", "operation", "input"}
    _OPERATIONS = {
        "solar_assess",
        "compliance_assess",
        "emission_scope2_electricity_assess",
    }

    def __init__(self, engine_path: str | Path | None = None) -> None:
        configured = engine_path or os.environ.get("VITA_ENGINE_PATH")
        if not configured:
            raise RuntimeError("VITA_ENGINE_PATH must identify a trusted local VITA checkout.")
        self.root = Path(configured).expanduser().resolve()
        required = (
            self.root / "core" / "anne_contract_adapter.py",
            self.root / "energy" / "solar" / "solar_engine.py",
            self.root / "compliance" / "assessment_service.py",
            self.root / "compliance" / "emission_engine.py",
            self.root / "config.json",
        )
        missing = [str(path.relative_to(self.root)) for path in required if not path.is_file()]
        if missing:
            raise FileNotFoundError(
                "Configured VITA checkout is missing required files: " + ", ".join(missing)
            )

    def _ensure_checkout_imports(self) -> None:
        """Load only modules rooted in the explicitly configured VITA checkout."""
        for package_name in ("core", "energy", "compliance"):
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

    def _module(self, name: str) -> Any:
        self._ensure_checkout_imports()
        return importlib.import_module(name)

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
        try:
            head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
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
            try:
                packed = (git_dir / "packed-refs").read_text(encoding="utf-8")
                for line in packed.splitlines():
                    if line and not line.startswith(("#", "^")):
                        sha, name = line.split(" ", 1)
                        if name == ref:
                            value = sha
                            break
            except OSError:
                return None
        return value.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", value) else None

    @staticmethod
    def _validate_fields(
        payload: Any,
        *,
        allowed: set[str],
        required: set[str],
        label: str = "input",
    ) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError(f"{label} must be an object.")
        unknown = set(payload) - allowed
        missing = required - set(payload)
        if unknown:
            raise ValueError(f"Unsupported {label} fields: " + ", ".join(sorted(unknown)))
        if missing:
            raise ValueError(f"Missing required {label} fields: " + ", ".join(sorted(missing)))
        return payload

    @staticmethod
    def _nonempty_string(value: Any, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string.")
        return value

    @staticmethod
    def _finite_number(
        value: Any,
        field: str,
        *,
        optional: bool = False,
        nonnegative: bool = True,
    ) -> float | int | None:
        if optional and value is None:
            return None
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
        ):
            raise ValueError(f"{field} must be a finite number.")
        if nonnegative and value < 0:
            raise ValueError(f"{field} must not be negative.")
        return value

    @staticmethod
    def _string_tuple(value: Any, field: str) -> tuple[str, ...]:
        if not isinstance(value, (list, tuple)) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            raise ValueError(f"{field} must be an array of non-empty strings.")
        return tuple(value)

    def _wrap_contract(
        self,
        *,
        request_id: str,
        operation: str,
        input_snapshot: dict[str, Any],
        result: dict[str, Any],
        module: str,
        assumptions: list[str],
        warnings: list[str],
        provenance: list[Any],
    ) -> dict[str, Any]:
        adapter = self._module("core.anne_contract_adapter")
        build_contract = getattr(adapter, "build_vita_contract", None)
        evaluate_contract = getattr(adapter, "evaluate_vita_contract", None)
        if not callable(build_contract) or not callable(evaluate_contract):
            raise RuntimeError("Configured VITA checkout does not expose the required v1 contract.")
        contract = build_contract(
            input_snapshot=input_snapshot,
            result=result,
            engine_version=self._engine_version(),
            git_commit=self._git_commit(),
            catalog_version=None,
            module=module,
            assumptions=assumptions,
            warnings=warnings,
            provenance=provenance,
        )
        return {
            "request_id": request_id,
            "operation": operation,
            "contract": contract,
            "evaluation": evaluate_contract(contract),
            "human_review_required": True,
            "authorization": "NOT_GRANTED",
        }

    def execute(self, request: dict[str, Any]) -> dict[str, Any]:
        """Run one allow-listed calculation and return a review-only contract."""
        if not isinstance(request, dict) or set(request) != self._REQUEST_KEYS:
            raise ValueError("VITA request must contain exactly request_id, operation and input.")
        request_id = request.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("request_id must be a non-empty string.")
        operation = request.get("operation")
        if not isinstance(operation, str) or operation not in self._OPERATIONS:
            raise ValueError(
                "Unsupported VITA operation. Supported operations: "
                + ", ".join(sorted(self._OPERATIONS))
                + ". Green taxonomy screening is not available in the pinned VITA main snapshot."
            )
        raw_input = request.get("input")
        if operation == "solar_assess":
            return self._solar_assess(request_id, raw_input)
        if operation == "compliance_assess":
            return self._compliance_assess(request_id, raw_input)
        return self._emission_scope2_assess(request_id, raw_input)

    def _solar_assess(self, request_id: str, raw_input: Any) -> dict[str, Any]:
        values = self._validate_fields(
            raw_input,
            allowed={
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
            },
            required={"location", "roof_area_m2", "daily_consumption_kwh"},
        )
        if not isinstance(values["location"], str) or not values["location"].strip():
            raise ValueError("location must be a non-empty string.")
        solar_module = self._module("energy.solar.solar_engine")
        solar_api = cast(Any, solar_module)
        solar_engine_type = getattr(solar_api, "SolarEngine", None)
        if not callable(solar_engine_type):
            raise RuntimeError("Configured VITA checkout does not expose SolarEngine.")
        kwargs: dict[str, Any] = {
            "location": values["location"],
            "roof_area_m2": values["roof_area_m2"],
            "daily_consumption_kwh": values["daily_consumption_kwh"],
            "panel_code": values.get("panel_code", solar_api.DEFAULT_PANEL_CODE),
            "inverter_code": values.get("inverter_code", solar_api.DEFAULT_INVERTER_CODE),
            "specific_yield_kwh_per_kwp_year": values.get(
                "specific_yield_kwh_per_kwp_year", 1450
            ),
            "panel_area_m2": values.get("panel_area_m2", 2.6),
            "capex_try_per_kw": values.get("capex_try_per_kw"),
            "electricity_price_try_per_kwh": values.get("electricity_price_try_per_kwh"),
            "self_consumption_kwh": values.get("self_consumption_kwh"),
            "co2_factor_kg_per_kwh": values.get("co2_factor_kg_per_kwh"),
        }
        raw_result = cast(dict[str, Any], solar_engine_type().calculate_ges(**kwargs))
        return self._wrap_contract(
            request_id=request_id,
            operation="solar_assess",
            input_snapshot=kwargs,
            result=raw_result,
            module="energy.solar.SolarEngine.calculate_ges",
            assumptions=[
                f"specific_yield_kwh_per_kwp_year={kwargs['specific_yield_kwh_per_kwp_year']}",
                f"panel_area_m2={kwargs['panel_area_m2']}",
                "Preliminary rooftop screening; not a construction-ready design.",
            ],
            warnings=list(raw_result.get("warnings", [])),
            provenance=[
                "user_input",
                f"vita_product_catalog:panel={kwargs['panel_code']}",
                f"vita_product_catalog:inverter={kwargs['inverter_code']}",
            ],
        )

    def _compliance_assess(self, request_id: str, raw_input: Any) -> dict[str, Any]:
        values = self._validate_fields(
            raw_input,
            allowed={
                "company_id",
                "company_name",
                "facility_type",
                "reporting_period",
                "energy",
                "annual_floor_area_m2",
                "installed_power_mw",
                "active_business_count",
                "annual_emissions_tco2e",
                "emissions_capacity_tco2e",
            },
            required={
                "company_id",
                "company_name",
                "facility_type",
                "reporting_period",
                "energy",
            },
        )
        facility_type = values["facility_type"]
        if not isinstance(facility_type, str) or facility_type not in {
            "industrial",
            "public_building",
            "commercial_building",
            "power_plant",
            "osb",
            "other",
        }:
            raise ValueError("facility_type is not supported by the VITA compliance model.")
        company_id = self._nonempty_string(values["company_id"], "company_id")
        company_name = self._nonempty_string(values["company_name"], "company_name")
        reporting_period = values["reporting_period"]
        if (
            not isinstance(reporting_period, str)
            or len(reporting_period) != 4
            or not reporting_period.isdigit()
        ):
            raise ValueError("reporting_period must be a four-digit year.")
        energy_rows = values["energy"]
        if not isinstance(energy_rows, list) or not energy_rows:
            raise ValueError("energy must be a non-empty array of energy records.")

        models = self._module("compliance.models")
        service_module = self._module("compliance.assessment_service")
        energy_type = models.EnergyConsumption
        company_type = models.CompanyProfile
        energy_allowed = {
            "source",
            "quantity",
            "unit",
            "period",
            "facility_id",
            "evidence_ids",
            "data_quality",
            "lower_heating_value_mj_per_unit",
            "note",
        }
        energy_required = {"source", "quantity", "unit", "period"}
        energy_items = []
        energy_snapshot = []
        for index, row in enumerate(energy_rows):
            item = self._validate_fields(
                row,
                allowed=energy_allowed,
                required=energy_required,
                label=f"energy[{index}]",
            )
            data_quality = item.get("data_quality", "invoiced")
            if not isinstance(data_quality, str) or data_quality not in {
                "measured",
                "invoiced",
                "estimated",
                "missing",
            }:
                raise ValueError(f"energy[{index}].data_quality is not supported.")
            facility_id = item.get("facility_id", "")
            note = item.get("note", "")
            if not isinstance(facility_id, str) or not isinstance(note, str):
                raise ValueError(f"energy[{index}] facility_id and note must be strings.")
            normalized = {
                "source": self._nonempty_string(item["source"], f"energy[{index}].source"),
                "quantity": self._finite_number(item["quantity"], f"energy[{index}].quantity"),
                "unit": self._nonempty_string(item["unit"], f"energy[{index}].unit"),
                "period": self._nonempty_string(item["period"], f"energy[{index}].period"),
                "facility_id": facility_id,
                "evidence_ids": self._string_tuple(
                    item.get("evidence_ids", ()), f"energy[{index}].evidence_ids"
                ),
                "data_quality": data_quality,
                "lower_heating_value_mj_per_unit": self._finite_number(
                    item.get("lower_heating_value_mj_per_unit"),
                    f"energy[{index}].lower_heating_value_mj_per_unit",
                    optional=True,
                ),
                "note": note,
            }
            energy_items.append(energy_type(**normalized))
            energy_snapshot.append(normalized)

        numeric_company_fields = {
            field: self._finite_number(values.get(field), field, optional=True)
            for field in (
                "annual_floor_area_m2",
                "installed_power_mw",
                "annual_emissions_tco2e",
                "emissions_capacity_tco2e",
            )
        }
        active_business_count = values.get("active_business_count")
        if active_business_count is not None and (
            isinstance(active_business_count, bool)
            or not isinstance(active_business_count, int)
            or active_business_count < 0
        ):
            raise ValueError("active_business_count must be a non-negative integer.")
        company_kwargs = {
            "company_id": company_id,
            "name": company_name,
            "facility_type": facility_type,
            **numeric_company_fields,
            "active_business_count": active_business_count,
            "energy": tuple(energy_items),
        }
        company = company_type(**company_kwargs)
        report = service_module.AssessmentService().assess(company, reporting_period)
        report_result = report.to_dict()
        result = {"status": "PRELIMINARY_ESTIMATE", **report_result}
        rule_results = report_result.get("rule_results", [])
        warnings = [
            warning
            for rule in rule_results
            for warning in rule.get("warnings", [])
        ]
        warnings.append(
            "TR ETS output is a preliminary pre-check, not a legal scope or permit decision."
        )
        if report.has_unknowns:
            warnings.append("One or more compliance rules remain UNKNOWN or require expert review.")
        provenance = list(
            dict.fromkeys(
                rule.get("source_url")
                for rule in rule_results
                if rule.get("source_url")
            )
        )
        return self._wrap_contract(
            request_id=request_id,
            operation="compliance_assess",
            input_snapshot={
                "company": {
                    **{
                        key: value
                        for key, value in company_kwargs.items()
                        if key != "energy"
                    },
                    "energy": energy_snapshot,
                },
                "reporting_period": reporting_period,
            },
            result=result,
            module="compliance.AssessmentService.assess",
            assumptions=[
                "Compliance rules are preliminary screening rules and require legal/expert review.",
                "TR ETS pre-check uses the user-supplied emissions_capacity_tco2e; "
                "this operation does not calculate that capacity.",
                "Energy quantities, periods, units and data-quality labels "
                "must be independently checked.",
            ],
            warnings=warnings,
            provenance=provenance,
        )

    def _emission_scope2_assess(self, request_id: str, raw_input: Any) -> dict[str, Any]:
        values = self._validate_fields(
            raw_input,
            allowed={
                "source",
                "quantity",
                "unit",
                "period",
                "year",
                "connection",
                "facility_id",
                "evidence_ids",
                "data_quality",
                "note",
            },
            required={"source", "quantity", "unit", "period", "year"},
        )
        year = values["year"]
        if isinstance(year, bool) or not isinstance(year, int):
            raise ValueError("year must be an integer.")
        connection = values.get("connection", "distribution")
        if not isinstance(connection, str) or connection not in {
            "distribution",
            "transmission",
        }:
            raise ValueError("connection must be distribution or transmission.")
        models = self._module("compliance.models")
        emission_module = self._module("compliance.emission_engine")
        energy_type = models.EnergyConsumption
        engine_type = emission_module.EmissionEngine
        data_quality = values.get("data_quality", "invoiced")
        if not isinstance(data_quality, str) or data_quality not in {
            "measured",
            "invoiced",
            "estimated",
            "missing",
        }:
            raise ValueError("data_quality is not supported.")
        facility_id = values.get("facility_id", "")
        note = values.get("note", "")
        if not isinstance(facility_id, str) or not isinstance(note, str):
            raise ValueError("facility_id and note must be strings.")
        normalized = {
            "source": self._nonempty_string(values["source"], "source"),
            "quantity": self._finite_number(values["quantity"], "quantity"),
            "unit": self._nonempty_string(values["unit"], "unit"),
            "period": self._nonempty_string(values["period"], "period"),
            "facility_id": facility_id,
            "evidence_ids": self._string_tuple(values.get("evidence_ids", ()), "evidence_ids"),
            "data_quality": data_quality,
            "note": note,
        }
        energy_item = energy_type(**normalized)
        engine = engine_type()
        factor_key = (f"electricity_{connection}", "kwh", year)
        factor = engine.factors.get(factor_key)
        if factor is None:
            raise ValueError(
                f"No VITA Scope 2 electricity factor is available for {year}/{connection}."
            )
        emissions = engine.calculate_scope_2_electricity(
            energy_item,
            year,
            connection=connection,
        )
        result = {
            "status": "PRELIMINARY_ESTIMATE",
            "scope": "Scope 2",
            "emissions_tco2e": emissions,
            "source": energy_item.source,
            "quantity": energy_item.quantity,
            "unit": energy_item.unit,
            "year": year,
            "connection": connection,
            "factor_tco2e_per_unit": factor.factor_tco2e_per_unit,
            "factor_unit": factor.unit,
            "factor_status": factor.status,
            "factor_source": factor.source_url,
        }
        return self._wrap_contract(
            request_id=request_id,
            operation="emission_scope2_electricity_assess",
            input_snapshot={**normalized, "year": year, "connection": connection},
            result=result,
            module="compliance.EmissionEngine.calculate_scope_2_electricity",
            assumptions=[
                "Scope 2 electricity estimate uses the VITA factor matching "
                "the requested year and grid connection.",
                "Factor applicability and reporting boundary must be "
                "confirmed before regulatory reporting.",
            ],
            warnings=[
                "Preliminary emissions estimate; verify factor version, grid boundary "
                "and source data before reporting."
            ],
            provenance=[factor.source_url],
        )


__all__ = ["VitaEngineTool"]
