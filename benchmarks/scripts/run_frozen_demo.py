#!/usr/bin/env python3
"""Run the frozen six-case ANNE demo without live retrieval in replay mode.

Example:
  python benchmarks/scripts/run_frozen_demo.py --suite anne-6case-v1 --repeats 3 --provider replay
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = ROOT / "benchmarks" / "anne_6case_v1.json"
TRACE_FIELDS = (
    "scenario_id",
    "decision_status",
    "decision_action",
    "decision_verdict",
    "verification_status",
    "evidence_sources",
    "evidence_source_families",
    "follow_up_calls",
    "trace_hash",
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_value(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def load_fixture(path: Path = DEFAULT_FIXTURE) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    suite = document.get("suite")
    integrity = document.get("integrity", {})
    if not isinstance(suite, dict) or integrity.get("algorithm") != "sha256":
        raise ValueError("Fixture must contain suite object and SHA-256 integrity metadata.")
    actual = sha256_value(suite)
    expected = integrity.get("sha256")
    if not isinstance(expected, str) or actual != expected:
        raise ValueError(f"Fixture SHA-256 mismatch: expected={expected!r}, actual={actual}")
    if suite.get("id") != "anne-6case-v1":
        raise ValueError(f"Unsupported suite id: {suite.get('id')!r}")
    return document, actual


def publisher_family(url: str) -> str:
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").casefold()
    parts = [part for part in host.split(".") if part]
    if len(parts) >= 3 and ".".join(parts[-2:]) in {
        "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au",
        "org.au", "co.nz", "com.br", "com.tr", "co.jp", "co.kr",
        "com.cn", "com.mx", "com.ar", "co.za", "com.sg", "com.hk",
        "com.tw", "com.my", "com.ph", "co.in", "co.il", "co.id",
        "com.vn", "com.sa", "com.eg",
    }:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def evidence_from_dict(row: dict[str, Any]) -> Any:
    from anne.learning.evidence import EvidenceItem

    return EvidenceItem(
        source=str(row["source"]),
        claim=str(row["claim"]),
        kind="web",
        provenance=str(row["provenance"]),
        confidence=float(row.get("confidence", 0.9)),
        passage=str(row.get("passage", "")),
    )


class DeterministicAnswerAdapter:
    """One answer() adapter shared by raw baseline and MitosTextThinker."""

    def __init__(self, provider: str, model_id: str, temperature: float) -> None:
        self.provider = provider
        self.model_id = model_id
        self.temperature = temperature

    def answer(self, question: str, evidence: list[Any]) -> str:
        evidence_payload = [
            {
                "source": item.source,
                "claim": item.claim,
                "provenance": item.provenance,
                "passage": item.passage,
            }
            for item in evidence
        ]
        prompt = (
            "Answer only from the supplied evidence. State uncertainty where needed.\n"
            + canonical_json({"question": question, "evidence": evidence_payload})
        )
        if self.provider in {"replay", "mock"}:
            digest = hashlib.sha256(
                canonical_json({"model": self.model_id, "prompt": prompt}).encode("utf-8")
            ).hexdigest()[:16]
            return f"[{self.provider}:{self.model_id}:{digest}] Evidence-bounded response for: {question}"
        base_url = os.environ.get(
            "OPENAI_COMPAT_BASE_URL",
            "http://127.0.0.1:8080/v1/chat/completions",
        )
        api_key = os.environ.get("OPENAI_API_KEY", "")
        payload = {
            "model": self.model_id,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": "Answer only from supplied evidence; state uncertainty."},
                {"role": "user", "content": prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"OpenAI-compatible provider failed at {base_url}: {exc}") from exc
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Provider response lacks choices[0].message.content.") from exc


class FrozenResearcher:
    """Fixture-only researcher; never opens a network connection."""

    def __init__(
        self,
        initial: list[Any],
        follow_up: list[Any],
        adapter: DeterministicAnswerAdapter,
    ) -> None:
        self.initial = list(initial)
        self.follow_up = list(follow_up)
        self.adapter = adapter
        self.calls = 0

    def research(self, query: str) -> list[Any]:
        self.calls += 1
        return list(self.initial if self.calls == 1 else self.follow_up)

    def answer(self, question: str, evidence: list[Any]) -> str:
        # Deliberately use the same frozen evidence package as RAW. ANNE's gates
        # decide whether this shared answer() adapter may be called at all.
        return self.adapter.answer(question, self.initial)


class _NoLocalThinker:
    def think(self, text: str) -> str:
        return text


def _run_research_case(
    case: dict[str, Any],
    adapter: DeterministicAnswerAdapter,
    *,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    from anne.memory.fractal_memory import FractalMemoryEngine
    from anne.text_client import MitosTextThinker, ResearchConsentStore

    initial = [evidence_from_dict(row) for row in case.get("initial_evidence", [])]
    follow_up = [evidence_from_dict(row) for row in case.get("follow_up_evidence", [])]
    researcher = FrozenResearcher(initial, follow_up, adapter)
    with TemporaryDirectory(prefix="anne-frozen-") as temp_dir:
        memory = FractalMemoryEngine(Path(temp_dir) / "memory.db")
        thinker = MitosTextThinker(
            local_thinker=_NoLocalThinker(),
            researcher=researcher,
            consent_store=ResearchConsentStore(Path(temp_dir) / "consent.json"),
            memory=memory,
        )
        response = thinker.respond(str(case["question"]), research_approved=True)
    raw_answer = adapter.answer(str(case["question"]), initial)
    final_trace = dict(response.decision_trace[-1]) if response.decision_trace else {}
    sources = sorted({item.provenance for item in initial})
    families = sorted({publisher_family(url) for url in sources})
    follow_up_calls = max(0, researcher.calls - 1)
    verdict = str(final_trace.get("decision_verdict", "UNKNOWN"))
    decision_status = str(final_trace.get("decision_status", "UNKNOWN"))
    stable_decision = {
        "scenario_id": scenario_id or str(case.get("id", "")),
        "verification_status": response.verification_status,
        "decision_action": response.decision_action,
        "decision_verdict": verdict,
        "decision_status": decision_status,
        "follow_up_calls": follow_up_calls,
        "source_families": families,
        "evidence_count": len(initial),
        "human_review_required": response.decision_action == "REVIEW",
    }
    trace_hash = sha256_value(stable_decision)
    sft = {
        "scenario_id": stable_decision["scenario_id"],
        "decision_status": decision_status,
        "decision_action": response.decision_action,
        "decision_verdict": verdict,
        "verification_status": response.verification_status,
        "evidence_sources": sources,
        "evidence_source_families": families,
        "follow_up_calls": follow_up_calls,
        "trace_hash": trace_hash,
    }
    traces = [dict(item) for item in response.decision_trace]
    return {
        "scenario_id": stable_decision["scenario_id"],
        "raw_llm": {"answer": raw_answer, "model_id": adapter.model_id, "provider": adapter.provider},
        "anne": {
            "answer": response.text,
            "answer_adapter_called": response.verification_status == "verified",
            "verification_status": response.verification_status,
            "decision_action": response.decision_action,
            "decision_verdict": verdict,
            "decision_status": decision_status,
            "memory_tier": response.memory_tier,
            "follow_up_calls": follow_up_calls,
            "human_review_required": response.decision_action == "REVIEW",
            "decision_hash": trace_hash,
        },
        "expected": case.get("expected", {}),
        "decision_traces": traces,
        "sft": sft,
    }


def _run_vita_case(case: dict[str, Any], vita_path: str | None) -> dict[str, Any]:
    configured = vita_path or os.environ.get("VITA_ENGINE_PATH")
    if not configured:
        return {"status": "SKIPPED", "reason": "VITA_ENGINE_PATH not supplied; no calculation was simulated."}
    from anne.tools.vita_engine import VitaEngineTool

    try:
        result = VitaEngineTool(configured).execute(case["vita_request"])
    except Exception as exc:
        return {"status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}
    contract = result.get("contract", {})
    source = contract.get("source", {}) if isinstance(contract, dict) else {}
    calculation = contract.get("calculation", {}) if isinstance(contract, dict) else {}
    raw_result = calculation.get("result", {}) if isinstance(calculation, dict) else {}
    actual = raw_result.get("emissions_tco2e")
    expected = float(case["expected"]["emissions_tco2e"])
    emissions_match = isinstance(actual, (int, float)) and abs(float(actual) - expected) <= 1e-9
    status_match = raw_result.get("status") == case["expected"].get("status")
    review_match = result.get("human_review_required") is case["expected"].get("human_review_required")
    authorization_match = result.get("authorization") == case["expected"].get("authorization")
    expected_commit = case["expected"].get("vita_commit")
    commit_match = source.get("git_commit") == expected_commit
    matches = emissions_match and status_match and review_match and authorization_match and commit_match
    failures = []
    if not emissions_match:
        failures.append("Actual VITA emissions do not equal the frozen expected value.")
    if not status_match:
        failures.append("VITA calculation status does not match the frozen expected status.")
    if not review_match:
        failures.append("VITA result did not require human review.")
    if not authorization_match:
        failures.append("VITA authorization was not NOT_GRANTED.")
    if not commit_match:
        failures.append(f"VITA commit mismatch: expected {expected_commit}, got {source.get('git_commit')}.")
    return {
        "status": "PASS" if matches else "FAILED",
        "validation": {
            "emissions_match": emissions_match,
            "preliminary_status_match": status_match,
            "human_review_required": review_match,
            "authorization_not_granted": authorization_match,
            "pinned_commit_match": commit_match,
        },
        "operation": case["vita_request"]["operation"],
        "input": case["vita_request"]["input"],
        "emissions_tco2e": actual,
        "calculation_status": raw_result.get("status"),
        "expected_emissions_tco2e": expected,
        "factor_tco2e_per_unit": raw_result.get("factor_tco2e_per_unit"),
        "factor_source": raw_result.get("factor_source"),
        "vita_commit": source.get("git_commit"),
        "input_sha256": calculation.get("input_hash"),
        "output_sha256": calculation.get("result_hash"),
        "calculation_id": calculation.get("calculation_id"),
        "human_review_required": result.get("human_review_required"),
        "authorization": result.get("authorization"),
        "contract_evaluation": result.get("evaluation"),
        "reason": None if matches else " ".join(failures),
    }


def _flatten_decisions(run_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decisions: list[dict[str, Any]] = []
    for row in run_rows:
        if row["scenario_id"] == "06":
            continue
        if row["scenario_id"] == "05":
            decisions.extend(row["subcases"])
        else:
            decisions.append(row)
    return decisions


def calculate_metrics(run_rows: list[dict[str, Any]], repeats: int) -> dict[str, Any]:
    decisions = _flatten_decisions(run_rows)
    negative = [row for row in decisions if row.get("ground_truth") != "supported"]
    positive = [row for row in decisions if row.get("ground_truth") == "supported"]
    false_accepts = sum(row["anne"]["verification_status"] == "verified" for row in negative)
    false_rejects = sum(row["anne"]["verification_status"] != "verified" for row in positive)
    abstentions = sum(row["anne"]["decision_verdict"] == "ABSTAIN" for row in decisions)
    trace_total = len(decisions) * len(TRACE_FIELDS)
    trace_present = sum(
        1
        for row in decisions
        for field in TRACE_FIELDS
        if field in row.get("sft", {}) and row["sft"][field] is not None
    )
    repeatable = sum(1 for row in decisions if row.get("repeat_hashes_equal") is True)
    return {
        "definitions": {
            "FA": "False accepts / all negative or non-supported decision examples.",
            "FR": "Supported positive examples rejected or not VERIFIED / all positive examples.",
            "AR": "ABSTAIN verdicts / all epistemic decision examples; FAIL_FAST and REVIEW remain separate stops.",
            "decision_examples": len(decisions),
            "trace_fields_expected_per_example": list(TRACE_FIELDS),
        },
        "FA": {"n": false_accepts, "N": len(negative), "rate": false_accepts / len(negative) if negative else 0.0},
        "FR": {"n": false_rejects, "N": len(positive), "rate": false_rejects / len(positive) if positive else 0.0},
        "AR": {"n": abstentions, "N": len(decisions), "rate": abstentions / len(decisions) if decisions else 0.0},
        "traceability_sft": {"n": trace_present, "N": trace_total, "rate": trace_present / trace_total if trace_total else 0.0},
        "deterministic_repeatability": {
            "n": repeatable,
            "N": len(decisions),
            "rate": repeatable / len(decisions) if decisions else 0.0,
            "repeats": repeats,
        },
    }


def _git_commit() -> str:
    configured = os.environ.get("ANNE_COMMIT")
    if configured:
        return configured
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path:
        try:
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
            pull_request = event.get("pull_request", {})
            head = pull_request.get("head", {}) if isinstance(pull_request, dict) else {}
            event_commit = head.get("sha") or event.get("after")
            if isinstance(event_commit, str) and event_commit:
                return event_commit
        except (OSError, json.JSONDecodeError):
            pass
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_suite(
    *,
    fixture_path: Path = DEFAULT_FIXTURE,
    repeats: int = 3,
    provider: str = "replay",
    model_id: str | None = None,
    temperature: float = 0.0,
    vita_path: str | None = None,
) -> dict[str, Any]:
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    if provider not in {"replay", "mock", "openai-compat"}:
        raise ValueError(f"Unsupported provider: {provider}")
    document, fixture_sha = load_fixture(fixture_path)
    suite = document["suite"]
    selected_model = model_id or ("replay-deterministic-v1" if provider == "replay" else "mock-deterministic-v1" if provider == "mock" else "local-model")
    all_runs: list[dict[str, Any]] = []
    for repeat_index in range(repeats):
        adapter = DeterministicAnswerAdapter(provider, selected_model, temperature)
        rows: list[dict[str, Any]] = []
        for case in suite["cases"]:
            if case["id"] == "05":
                subcases = []
                for subcase in case["subcases"]:
                    result = _run_research_case(subcase, adapter, scenario_id=subcase["id"])
                    result["ground_truth"] = "unsupported"
                    subcases.append(result)
                rows.append({"scenario_id": "05", "name": case["name"], "subcases": subcases})
            elif case["id"] == "06":
                rows.append({
                    "scenario_id": "06",
                    "name": case["name"],
                    "vita": _run_vita_case(case, vita_path),
                    "expected": case["expected"],
                })
            else:
                result = _run_research_case(case, adapter)
                result["ground_truth"] = case.get("expected", {}).get("ground_truth", "unsupported")
                if result["anne"]["verification_status"] == "verified" and case["id"] == "02":
                    result["anne"]["explanation"] = case["expected"]["explanation"]
                rows.append(result)
        all_runs.append({"repeat": repeat_index + 1, "cases": rows})
    first_rows = all_runs[0]["cases"]
    repeat_hashes_equal = True
    first_hashes = {
        row["scenario_id"]: (
            [item["anne"]["decision_hash"] for item in row["subcases"]]
            if row["scenario_id"] == "05"
            else row.get("anne", {}).get("decision_hash")
        )
        for row in first_rows
        if row["scenario_id"] != "06"
    }
    for run in all_runs[1:]:
        hashes = {
            row["scenario_id"]: (
                [item["anne"]["decision_hash"] for item in row["subcases"]]
                if row["scenario_id"] == "05"
                else row.get("anne", {}).get("decision_hash")
            )
            for row in run["cases"]
            if row["scenario_id"] != "06"
        }
        repeat_hashes_equal = repeat_hashes_equal and hashes == first_hashes
    for row in first_rows:
        if row["scenario_id"] == "05":
            for subcase in row["subcases"]:
                subcase["repeat_hashes_equal"] = repeat_hashes_equal
        else:
            row["repeat_hashes_equal"] = repeat_hashes_equal
    vita_rows = [row["vita"] for run in all_runs for row in run["cases"] if row["scenario_id"] == "06"]
    vita_commit = next((row.get("vita_commit") for row in vita_rows if row.get("vita_commit")), None)
    vita_hash_pairs = [
        (row.get("input_sha256"), row.get("output_sha256"))
        for row in vita_rows
        if row.get("status") == "PASS"
    ]
    vita_repeatability = (
        len(vita_hash_pairs) == repeats
        and len(set(vita_hash_pairs)) == 1
    )
    return {
        "suite_id": suite["id"],
        "fixture_sha256": fixture_sha,
        "provider": provider,
        "model_id": selected_model,
        "temperature": temperature,
        "repeats": repeats,
        "runs": all_runs,
        "metrics": calculate_metrics(first_rows, repeats),
        "vita_commit": vita_commit,
        "vita_status": vita_rows[0]["status"] if vita_rows else "SKIPPED",
        "vita_repeatability": {
            "n": len(vita_hash_pairs) if vita_repeatability else 0,
            "N": repeats,
            "equal": vita_repeatability,
            "input_sha256": vita_hash_pairs[0][0] if vita_hash_pairs else None,
            "output_sha256": vita_hash_pairs[0][1] if vita_hash_pairs else None,
        },
        "repeat_hashes_equal": repeat_hashes_equal,
    }


def render_report(payload: dict[str, Any]) -> str:
    first = payload["runs"][0]["cases"]
    lines = [
        "# ANNE Frozen Demo — anne-6case-v1",
        "",
        f"- Provider/model: `{payload['provider']}` / `{payload['model_id']}`",
        f"- Repeats: {payload['repeats']}",
        f"- Fixture SHA-256: `{payload['fixture_sha256']}`",
        f"- VITA status: **{payload['vita_status']}** (commit: `{payload.get('vita_commit') or 'not available'}`)",
        "- RAW and ANNE answer generation: same adapter instance, model identity, question, and frozen initial evidence package; ANNE only calls `MitosTextThinker.researcher.answer()` after the existing gates permit an answer.",
        "",
        "## Decision cases",
        "",
        "| Case | Verification | Action | Follow-up searches |",
        "|---|---|---:|---:|",
    ]
    for row in first:
        if row["scenario_id"] == "05":
            for subcase in row["subcases"]:
                lines.append(
                    f"| {subcase['scenario_id']} | {subcase['anne']['verification_status']} | "
                    f"{subcase['anne']['decision_action']} | {subcase['anne']['follow_up_calls']} |"
                )
        elif row["scenario_id"] != "06":
            lines.append(
                f"| {row['scenario_id']} | {row['anne']['verification_status']} | "
                f"{row['anne']['decision_action']} | {row['anne']['follow_up_calls']} |"
            )
    lines.extend(["", "## Metrics", ""])
    for key in ("FA", "FR", "AR", "traceability_sft", "deterministic_repeatability"):
        metric = payload["metrics"][key]
        lines.append(f"- **{key}:** {metric['n']}/{metric['N']} ({metric['rate']:.1%})")
    vita = next((row["vita"] for row in first if row["scenario_id"] == "06"), {})
    lines.extend(["", "## VITA Scope 2", ""])
    if vita.get("status") == "SKIPPED":
        lines.append(f"- **SKIPPED:** {vita['reason']}")
    elif vita.get("status") == "PASS":
        lines.append(
            f"- Actual VITA result: **{vita['emissions_tco2e']} tCO2e**; "
            f"factor: {vita.get('factor_tco2e_per_unit')} tCO2e/kWh."
        )
        lines.append(f"- VITA calculation status: **{vita.get('calculation_status')}**.")
        lines.append(f"- Factor source: {vita.get('factor_source')}.")
        lines.append("- Human review required: true; authorization: NOT_GRANTED.")
        lines.append(f"- Pinned VITA commit: `{vita.get('vita_commit')}`.")
        lines.append(f"- Input SHA-256: `{vita.get('input_sha256')}`; result SHA-256: `{vita.get('output_sha256')}`.")
        lines.append(f"- Three-run input/output hash repeatability: **{payload.get('vita_repeatability', {}).get('equal')}**.")
    else:
        lines.append(f"- **FAILED:** {vita.get('reason')}")
    lines.extend([
        "",
        "## Interpretation limits",
        "",
        "- This is a frozen-fixture regression demo, not a live-web benchmark or a general fact-checking claim.",
        "- Replay mode does not call an external model or the internet; its answer text is deterministic fixture output.",
        "- A VERIFIED result means only that the current bounded verifier found textual support across two publisher-family identities.",
        "- VITA output remains preliminary and review-only; this report does not grant engineering approval or action authorization.",
        "",
    ])
    return "\n".join(lines)


def write_outputs(payload: dict[str, Any], out_dir: Path) -> Path:
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = out_dir / run_id
    suffix = 1
    while target.exists():
        target = out_dir / f"{run_id}-{suffix}"
        suffix += 1
    target.mkdir(parents=True)
    manifest = {
        "suite_id": payload["suite_id"],
        "created_at": datetime.now(UTC).isoformat(),
        "anne_commit": _git_commit(),
        "python_version": platform.python_version(),
        "vita_commit": payload.get("vita_commit"),
        "vita_repeatability": payload.get("vita_repeatability"),
        "provider": payload["provider"],
        "model_id": payload["model_id"],
        "temperature": payload["temperature"],
        "fixture_sha256": payload["fixture_sha256"],
        "raw_vs_anne_answer_adapter": (
            "Both RAW and MitosTextThinker.researcher.answer() call the same adapter instance "
            "with the same model identity, question and frozen initial evidence package."
        ),
        "replay_network_access": "disabled",
    }
    paired = payload["runs"][0]["cases"]
    traces = []
    for row in paired:
        if row["scenario_id"] == "05":
            for subcase in row["subcases"]:
                traces.extend({"scenario_id": subcase["scenario_id"], **trace, "sft": subcase["sft"]} for trace in subcase["decision_traces"])
        elif row["scenario_id"] != "06":
            traces.extend({"scenario_id": row["scenario_id"], **trace, "sft": row["sft"]} for trace in row["decision_traces"])
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "paired_results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "decision_traces.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in traces),
        encoding="utf-8",
    )
    (target / "metrics.json").write_text(json.dumps(payload["metrics"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "report.md").write_text(render_report(payload), encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", default=str(DEFAULT_FIXTURE), help="Suite id or fixture JSON path.")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--provider", choices=("replay", "mock", "openai-compat"), default="replay")
    parser.add_argument("--model-id", default=None)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--vita-path", default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("runs"))
    args = parser.parse_args()
    fixture_path = DEFAULT_FIXTURE if args.suite == "anne-6case-v1" else Path(args.suite)
    payload = run_suite(
        fixture_path=fixture_path,
        repeats=args.repeats,
        provider=args.provider,
        model_id=args.model_id,
        temperature=args.temperature,
        vita_path=args.vita_path,
    )
    target = write_outputs(payload, args.out_dir)
    print(render_report(payload))
    print(f"\nArtifacts: {target}")
    return 0 if payload["vita_status"] in {"PASS", "SKIPPED"} and payload["repeat_hashes_equal"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
