import json
from dataclasses import FrozenInstanceError

import pytest

from anne.canonical_trace import CanonicalTrace


def test_schema_version_matches_contract() -> None:
    assert CanonicalTrace().schema_version == "1.2"


def test_to_dict_and_to_json_are_deterministic() -> None:
    trace = CanonicalTrace(
        cycle_id="cycle-1",
        intent={"query": "İstanbul"},
        stage_trace=("research", "verify"),
        evidence=({"source": "a", "support": "supports"},),
    )

    first_dict = trace.to_dict()
    second_dict = trace.to_dict()
    first_json = trace.to_json()
    second_json = trace.to_json()

    assert first_dict == second_dict
    assert first_json == second_json
    assert json.loads(first_json) == first_dict
    assert "İstanbul" in first_json
    assert first_json.index('"agency"') < first_json.index('"cycle_id"')


def test_trace_is_immutable() -> None:
    trace = CanonicalTrace(cycle_id="cycle-1")

    with pytest.raises(FrozenInstanceError):
        trace.status = "VERIFIED"  # type: ignore[misc]


def test_optional_defaults_are_compatible_and_fail_closed() -> None:
    trace = CanonicalTrace()
    payload = trace.to_dict()

    assert payload["lineage"] == []
    assert payload["re_evaluation"] == []
    assert payload["agency"] == {
        "allowed": False,
        "authorization": "DENIED",
        "human_review_required": True,
    }
    assert payload["decision"]["action"] == "REVIEW"
    assert payload["decision"]["verdict"] == "UNKNOWN"



def test_legacy_adapter_uses_cycle_trace_runtime_contract() -> None:
    trace = CanonicalTrace(
        cycle_id="legacy-cycle",
        status="BOUNDED",
        stage_trace=("DUY", "ANLA"),
        evidence=({"source": "official"},),
        re_evaluation=({"action": "RESEARCH"},),
        provenance=({"source_id": "S1"},),
    )

    runtime = trace.to_cycle_trace()
    payload = trace.to_dict()

    assert runtime.schema_version == "1.3"
    assert runtime.evidence[0]["source"] == "official"
    assert runtime.re_evaluation["records"][0]["action"] == "RESEARCH"
    assert payload["schema_version"] == "1.2"
    assert payload["re_evaluation"] == [{"action": "RESEARCH"}]
    assert payload["provenance"] == [{"source_id": "S1"}]
    assert "memory" not in payload
    assert "language" not in payload


def test_legacy_adapter_rejects_invalid_runtime_identity() -> None:
    trace = CanonicalTrace()
    with pytest.raises(ValueError, match="cycle_id"):
        trace.to_cycle_trace()
