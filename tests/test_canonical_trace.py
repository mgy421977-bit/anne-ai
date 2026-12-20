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
